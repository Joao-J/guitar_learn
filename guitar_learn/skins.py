"""Skins: aparência personalizável (cores das cordas, fundo da pista e sprites PNG).

Uma skin é uma pasta em `data/skins/<id>/` com:

    skin.json        cores e opções (veja `Skin`)
    <sprite>.png     (opcional) qualquer sprite de `assets/sprites/` que você queira trocar,
                     com o MESMO nome do original (ex.: fretboard_neck.png, gem_red.png)

O que não for informado cai no visual padrão. Para compartilhar, exporte como `.vfskin`
(`guitar_learn/packs.py`).
"""
from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from guitar_learn.config import BASE_DIR, SKINS_DIR, STRING_COLORS

Color = Tuple[int, int, int]
SKIN_SCHEMA_VERSION = 1
SPRITES_DIR = BASE_DIR / "assets" / "sprites"

DEFAULT_STRING_COLORS: List[Color] = [tuple(c) for c in STRING_COLORS]  # copia as cores originais
DEFAULT_PLAY_BG: Color = (8, 9, 15)
DEFAULT_STAGE_BG: Color = (14, 15, 28)
DEFAULT_HIT_LINE: Color = (0, 212, 255)
DEFAULT_MEASURE_LINE: Color = (148, 72, 255)

COLOR_FIELDS = ("play_bg", "stage_bg", "hit_line", "measure_line")


class SkinError(ValueError):
    pass


def allowed_sprite_keys() -> List[str]:
    """Nomes de sprite que uma skin pode substituir (os mesmos arquivos de assets/sprites)."""
    return sorted(p.stem for p in SPRITES_DIR.glob("*.png"))


def _color(value, name: str) -> Color:
    try:
        r, g, b = (int(v) for v in value)
    except (TypeError, ValueError):
        raise SkinError(f"Cor inválida em '{name}'.")
    if not all(0 <= c <= 255 for c in (r, g, b)):
        raise SkinError(f"Cor fora de 0-255 em '{name}'.")
    return (r, g, b)


@dataclass
class Skin:
    id: str = "default"
    name: str = "Clássico"
    author: str = ""
    description: str = "O visual original do Violão Flash."
    string_colors: List[Color] = field(default_factory=lambda: list(DEFAULT_STRING_COLORS))
    play_bg: Color = DEFAULT_PLAY_BG
    stage_bg: Color = DEFAULT_STAGE_BG
    hit_line: Color = DEFAULT_HIT_LINE
    measure_line: Color = DEFAULT_MEASURE_LINE
    tint_gems: bool = False
    directory: Optional[Path] = None    # None = skin embutida

    @property
    def builtin(self) -> bool:
        return self.directory is None

    def custom_sprites(self) -> List[str]:
        if self.directory is None:
            return []
        keys = set(allowed_sprite_keys())
        return sorted(p.stem for p in self.directory.glob("*.png") if p.stem in keys)

    def to_dict(self) -> Dict:
        return {
            "schema": SKIN_SCHEMA_VERSION,
            "id": self.id,
            "name": self.name,
            "author": self.author,
            "description": self.description,
            "string_colors": [list(c) for c in self.string_colors],
            "play_bg": list(self.play_bg),
            "stage_bg": list(self.stage_bg),
            "hit_line": list(self.hit_line),
            "measure_line": list(self.measure_line),
            "tint_gems": bool(self.tint_gems),
        }


def skin_from_dict(raw: Dict, directory: Optional[Path] = None) -> Skin:
    if not isinstance(raw, dict):
        raise SkinError("skin.json inválido.")
    if int(raw.get("schema", 1) or 1) > SKIN_SCHEMA_VERSION:
        raise SkinError("Esta skin é de uma versão mais nova do jogo.")
    from guitar_learn.music.chart_io import slugify

    name = str(raw.get("name") or "Skin sem nome").strip()[:40]
    sid = slugify(str(raw.get("id") or name), fallback="skin")
    if sid == "default":
        sid = "skin_default"
    cols = raw.get("string_colors")
    if cols is None:
        string_colors = list(DEFAULT_STRING_COLORS)
    else:
        if not isinstance(cols, list) or len(cols) != 6:
            raise SkinError("'string_colors' precisa ter exatamente 6 cores.")
        string_colors = [_color(c, "string_colors") for c in cols]
    skin = Skin(
        id=sid,
        name=name,
        author=str(raw.get("author") or "").strip()[:40],
        description=str(raw.get("description") or "").strip()[:200],
        string_colors=string_colors,
        tint_gems=bool(raw.get("tint_gems", False)),
        directory=directory,
    )
    for f in COLOR_FIELDS:
        if raw.get(f) is not None:
            setattr(skin, f, _color(raw[f], f))
    return skin


def load_skin(directory: Path) -> Skin:
    path = directory / "skin.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SkinError(f"Não consegui ler {path.name}: {exc}")
    skin = skin_from_dict(raw, directory=directory)
    skin.id = directory.name if directory.name != "default" else skin.id   # a pasta manda no id
    return skin


def list_skins() -> List[Skin]:
    skins = [Skin()]
    if SKINS_DIR.exists():
        for d in sorted(p for p in SKINS_DIR.iterdir() if p.is_dir() and (p / "skin.json").exists()):
            try:
                skins.append(load_skin(d))
            except SkinError:
                continue
    return skins


def get_skin(skin_id: str) -> Skin:
    for sk in list_skins():
        if sk.id == skin_id:
            return sk
    return Skin()


def save_skin(skin: Skin) -> Path:
    """Grava (ou atualiza) a skin em data/skins/<id>/skin.json e devolve a pasta."""
    SKINS_DIR.mkdir(parents=True, exist_ok=True)
    folder = skin.directory or (SKINS_DIR / skin.id)
    folder.mkdir(parents=True, exist_ok=True)
    skin.directory = folder
    (folder / "skin.json").write_text(json.dumps(skin.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    return folder


def duplicate_skin(source: Skin, new_name: str) -> Skin:
    """Cria uma skin nova copiando a atual (com TODOS os sprites, prontos para você editar)."""
    from guitar_learn.music.chart_io import slugify

    base = slugify(new_name, fallback="minha_skin")
    sid, n = base, 2
    while (SKINS_DIR / sid).exists() or sid == "default":
        sid = f"{base}_{n}"
        n += 1
    folder = SKINS_DIR / sid
    folder.mkdir(parents=True, exist_ok=True)
    # sprites: os da skin de origem (se houver) por cima dos padrão
    for key in allowed_sprite_keys():
        src = None
        if source.directory is not None and (source.directory / f"{key}.png").exists():
            src = source.directory / f"{key}.png"
        elif (SPRITES_DIR / f"{key}.png").exists():
            src = SPRITES_DIR / f"{key}.png"
        if src is not None:
            shutil.copyfile(src, folder / f"{key}.png")
    new = Skin(
        id=sid,
        name=new_name.strip()[:40] or "Minha skin",
        author=source.author,
        description=f"Baseada em {source.name}.",
        string_colors=list(source.string_colors),
        play_bg=source.play_bg,
        stage_bg=source.stage_bg,
        hit_line=source.hit_line,
        measure_line=source.measure_line,
        tint_gems=False,
        directory=folder,
    )
    save_skin(new)
    return new


def delete_skin(skin: Skin) -> bool:
    if skin.builtin or skin.directory is None or skin.directory.parent != SKINS_DIR:
        return False
    shutil.rmtree(skin.directory, ignore_errors=True)
    return True


# ---------------------------------------------------------------------------------------------------
# Skin ativa (estado global lido pelas telas)
# ---------------------------------------------------------------------------------------------------
_ACTIVE: Skin = Skin()


def active() -> Skin:
    return _ACTIVE


def apply_skin(skin: Skin) -> None:
    """Ativa a skin: atualiza as cores de corda NO LUGAR (todos os módulos enxergam) e os sprites."""
    global _ACTIVE
    from guitar_learn.ui.assets import get_sprites

    _ACTIVE = skin
    STRING_COLORS[:] = [tuple(c) for c in skin.string_colors]
    get_sprites().set_skin(skin.directory, tint_gems=skin.tint_gems)
