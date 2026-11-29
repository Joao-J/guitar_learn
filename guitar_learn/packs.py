"""Pacotes de compartilhamento do Violão Flash: `.vfchart` (músicas/fases) e `.vfskin` (aparência).

Ambos são arquivos ZIP com um `manifest.json`, então qualquer pessoa consegue abrir, inspecionar e até
criar um à mão. Ao IMPORTAR, o arquivo é tratado como não confiável:

* só nomes de arquivo esperados são aceitos (nada de caminhos, `..`, subpastas ou executáveis);
* limites de tamanho (descompactado também - proteção contra "zip bomb");
* o chart passa por `chart_io.lesson_from_dict(strict=True)`;
* PNGs são decodificados e têm o tamanho conferido.

Estrutura de um `.vfchart`:   manifest.json, chart.json, [cover.png]
Estrutura de um `.vfskin`:    manifest.json, skin.json, [preview.png], [<sprite>.png ...]
"""
from __future__ import annotations

import io
import json
import re
import zipfile
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Set

import pygame

from guitar_learn.config import CHART_EXT, EXPORT_DIR, IMPORT_DIR, SKIN_EXT, SKINS_DIR, SONGS_DIR
from guitar_learn.music.chart_io import (
    ChartError,
    lesson_from_dict,
    lesson_to_dict,
    slugify,
)
from guitar_learn.music.lessons import Lesson, build_builtin_lessons
from guitar_learn.skins import (
    Skin,
    SkinError,
    allowed_sprite_keys,
    save_skin,
    skin_from_dict,
)

PACK_FORMAT_VERSION = 1
MAX_PACK_FILE_BYTES = 30 * 1024 * 1024       # tamanho do .vf* em disco
MAX_TOTAL_UNCOMPRESSED = 40 * 1024 * 1024
MAX_JSON_BYTES = 6 * 1024 * 1024
MAX_PNG_BYTES = 4 * 1024 * 1024
MAX_PNG_SIDE = 2048
MAX_ENTRIES = 80


class PackError(ValueError):
    """Pacote inválido ou inseguro (mensagem pronta para o usuário)."""


@dataclass
class ImportResult:
    kind: str          # "chart" ou "skin"
    id: str
    title: str
    updated: bool = False   # True se já existia e foi atualizado
    path: Optional[Path] = None

    @property
    def message(self) -> str:
        verb = "atualizada" if self.updated else "importada"
        what = "Música" if self.kind == "chart" else "Skin"
        return f"{what} {verb}: {self.title}"


# ---------------------------------------------------------------------------------------------------
# utilidades de ZIP seguro
# ---------------------------------------------------------------------------------------------------
_SAFE_NAME = re.compile(r"^[A-Za-z0-9_\-]{1,64}\.(json|png)$")


def _open_zip(path: Path) -> zipfile.ZipFile:
    path = Path(path)
    if not path.is_file():
        raise PackError("Arquivo não encontrado.")
    if path.stat().st_size > MAX_PACK_FILE_BYTES:
        raise PackError("Arquivo grande demais.")
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise PackError("O arquivo está corrompido ou não é um pacote do Violão Flash.")
    infos = zf.infolist()
    if len(infos) > MAX_ENTRIES:
        zf.close()
        raise PackError("Pacote com arquivos demais.")
    total = 0
    for info in infos:
        if info.is_dir():
            zf.close()
            raise PackError("Pacotes não podem ter subpastas.")
        if not _SAFE_NAME.match(info.filename):
            zf.close()
            raise PackError(f"Nome de arquivo não permitido no pacote: {info.filename[:40]!r}")
        total += info.file_size
    if total > MAX_TOTAL_UNCOMPRESSED:
        zf.close()
        raise PackError("Pacote descompactado grande demais.")
    return zf


def _read_limited(zf: zipfile.ZipFile, name: str, limit: int) -> bytes:
    """Lê um arquivo do zip SEM confiar no tamanho declarado no cabeçalho."""
    try:
        with zf.open(name) as fh:
            data = fh.read(limit + 1)
    except KeyError:
        raise PackError(f"Falta o arquivo '{name}' no pacote.")
    if len(data) > limit:
        raise PackError(f"'{name}' é grande demais.")
    return data


def _read_json(zf: zipfile.ZipFile, name: str) -> Dict:
    raw = _read_limited(zf, name, MAX_JSON_BYTES)
    try:
        obj = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise PackError(f"'{name}' não é um JSON válido.")
    if not isinstance(obj, dict):
        raise PackError(f"'{name}' tem formato inesperado.")
    return obj


def _validate_png(data: bytes, name: str) -> None:
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise PackError(f"'{name}' não é um PNG.")
    try:
        surf = pygame.image.load(io.BytesIO(data), "x.png")
    except Exception:
        raise PackError(f"Não consegui ler a imagem '{name}'.")
    w, h = surf.get_size()
    if w > MAX_PNG_SIDE or h > MAX_PNG_SIDE or w < 1 or h < 1:
        raise PackError(f"'{name}' deve ter no máximo {MAX_PNG_SIDE}x{MAX_PNG_SIDE} pixels.")


def _check_manifest(zf: zipfile.ZipFile, expected: str) -> Dict:
    manifest = _read_json(zf, "manifest.json")
    if manifest.get("format") != expected:
        raise PackError(f"Este arquivo não é um pacote '{expected}'.")
    try:
        ver = int(manifest.get("format_version", 1))
    except (TypeError, ValueError):
        raise PackError("manifest.json com versão inválida.")
    if ver > PACK_FORMAT_VERSION:
        raise PackError("Pacote criado numa versão mais nova do jogo. Atualize o Violão Flash.")
    return manifest


@lru_cache(maxsize=1)
def _builtin_ids() -> Set[str]:
    return {ls.id for ls in build_builtin_lessons()}


# ---------------------------------------------------------------------------------------------------
# CHARTS (.vfchart)
# ---------------------------------------------------------------------------------------------------
def export_chart(lesson: Lesson, dest: Optional[Path] = None, author: str = "") -> Path:
    """Empacota uma música como `.vfchart`. Sem `dest`, grava em data/export/."""
    dest = Path(dest) if dest else EXPORT_DIR / f"{slugify(lesson.title)}{CHART_EXT}"
    if dest.suffix.lower() != CHART_EXT:
        dest = dest.with_suffix(CHART_EXT)
    dest.parent.mkdir(parents=True, exist_ok=True)
    chart = lesson_to_dict(lesson)
    chart["source"] = "pack"
    chart["tier"] = 5
    if author:
        chart["credits"] = author[:80]
    manifest = {
        "format": "vfchart",
        "format_version": PACK_FORMAT_VERSION,
        "id": lesson.id,
        "title": lesson.title,
        "artist": lesson.artist,
        "author": chart.get("credits", ""),
        "bpm": lesson.bpm,
        "events": len(lesson.events),
        "created": date.today().isoformat(),
    }
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
        zf.writestr("chart.json", json.dumps(chart, indent=2, ensure_ascii=False))
    return dest


def import_chart(path: Path) -> ImportResult:
    zf = _open_zip(path)
    try:
        _check_manifest(zf, "vfchart")
        raw = _read_json(zf, "chart.json")
        if "cover.png" in zf.namelist():
            _validate_png(_read_limited(zf, "cover.png", MAX_PNG_BYTES), "cover.png")
    finally:
        zf.close()
    try:
        lesson = lesson_from_dict(raw, default_source="pack", strict=True)
    except ChartError as exc:
        raise PackError(str(exc))
    lesson.tier = 5
    lesson.source = "pack"
    if lesson.id in _builtin_ids() or lesson.id.startswith("custom_"):
        lesson.id = f"pack_{lesson.id}"
    SONGS_DIR.mkdir(parents=True, exist_ok=True)
    target = SONGS_DIR / f"{lesson.id}.json"
    updated = target.exists()
    target.write_text(json.dumps(lesson_to_dict(lesson), indent=2, ensure_ascii=False), encoding="utf-8")
    return ImportResult("chart", lesson.id, lesson.title, updated=updated, path=target)


# ---------------------------------------------------------------------------------------------------
# SKINS (.vfskin)
# ---------------------------------------------------------------------------------------------------
def export_skin(skin: Skin, dest: Optional[Path] = None) -> Path:
    if skin.builtin or skin.directory is None:
        raise PackError("A skin Clássica já vem com o jogo. Duplique-a para criar a sua e exportar.")
    dest = Path(dest) if dest else EXPORT_DIR / f"{skin.id}{SKIN_EXT}"
    if dest.suffix.lower() != SKIN_EXT:
        dest = dest.with_suffix(SKIN_EXT)
    dest.parent.mkdir(parents=True, exist_ok=True)
    manifest = {
        "format": "vfskin",
        "format_version": PACK_FORMAT_VERSION,
        "id": skin.id,
        "name": skin.name,
        "author": skin.author,
        "created": date.today().isoformat(),
    }
    default_dir = skin.directory
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
        zf.writestr("skin.json", json.dumps(skin.to_dict(), indent=2, ensure_ascii=False))
        # Só leva os PNGs que realmente diferem do padrão (pacote pequeno)
        from guitar_learn.skins import SPRITES_DIR

        for key in skin.custom_sprites():
            f = default_dir / f"{key}.png"
            orig = SPRITES_DIR / f"{key}.png"
            if orig.exists() and orig.read_bytes() == f.read_bytes():
                continue
            if f.stat().st_size <= MAX_PNG_BYTES:
                zf.write(f, f"{key}.png")
        if (default_dir / "preview.png").exists() and (default_dir / "preview.png").stat().st_size <= MAX_PNG_BYTES:
            zf.write(default_dir / "preview.png", "preview.png")
    return dest


def import_skin(path: Path) -> ImportResult:
    zf = _open_zip(path)
    try:
        _check_manifest(zf, "vfskin")
        raw = _read_json(zf, "skin.json")
        try:
            skin = skin_from_dict(raw)
        except SkinError as exc:
            raise PackError(str(exc))
        allowed = set(allowed_sprite_keys()) | {"preview"}
        pngs: Dict[str, bytes] = {}
        for name in zf.namelist():
            if name in ("manifest.json", "skin.json"):
                continue
            stem, _, ext = name.rpartition(".")
            if ext != "png" or stem not in allowed:
                raise PackError(f"Arquivo não reconhecido na skin: {name!r}")
            data = _read_limited(zf, name, MAX_PNG_BYTES)
            _validate_png(data, name)
            pngs[name] = data
    finally:
        zf.close()
    if skin.id == "default":
        skin.id = "skin_default"
    folder = SKINS_DIR / skin.id
    updated = folder.exists()
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.png"):          # atualização limpa: remove sprites antigos
        old.unlink()
    for name, data in pngs.items():
        (folder / name).write_bytes(data)
    skin.directory = folder
    save_skin(skin)
    return ImportResult("skin", skin.id, skin.name, updated=updated, path=folder)


# ---------------------------------------------------------------------------------------------------
# entrada única (arrastar e soltar, menu, linha de comando)
# ---------------------------------------------------------------------------------------------------
def import_any(path: Path) -> ImportResult:
    path = Path(path)
    ext = path.suffix.lower()
    if ext == CHART_EXT:
        return import_chart(path)
    if ext == SKIN_EXT:
        return import_skin(path)
    raise PackError(f"Extensão não suportada ({ext or 'sem extensão'}). Use {CHART_EXT} ou {SKIN_EXT}.")


def scan_import_folder() -> List[Path]:
    IMPORT_DIR.mkdir(parents=True, exist_ok=True)
    return sorted(p for p in IMPORT_DIR.iterdir() if p.suffix.lower() in (CHART_EXT, SKIN_EXT))
