"""Carregador e cache de sprites PNG (braço de madeira, gemas 3D, medidor de rock, botões e faíscas)."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional, Tuple
import pygame

import numpy as np

from guitar_learn.config import BASE_DIR, STRING_COLORS

SPRITES_DIR = BASE_DIR / "assets" / "sprites"
UI_ART_DIR = BASE_DIR / "assets" / "ui"

# Mapeamento das 6 cordas (6ª E -> 1ª e) para os sprites de gemas 3D
STRING_GEM_KEYS = [
    "gem_red",     # 6ª E2
    "gem_yellow",  # 5ª A2
    "gem_blue",    # 4ª D3
    "gem_orange",  # 3ª G3
    "gem_green",   # 2ª B3
    "gem_purple",  # 1ª E4
]


class SpriteBank:
    """Carrega sprites transparentes sob demanda e faz cache de escalas suaves para manter 60 FPS."""

    def __init__(self, sprites_dir: Path = SPRITES_DIR) -> None:
        self.sprites_dir = sprites_dir
        self._raw: Dict[str, Optional[pygame.Surface]] = {}
        self._scaled: Dict[Tuple[str, int, int], pygame.Surface] = {}
        self.override_dir: Optional[Path] = None   # pasta da skin ativa (sprites que substituem os padrão)
        self.tint_gems: bool = False               # tinge as gemas com as cores de corda da skin

    def set_skin(self, override_dir: Optional[Path], tint_gems: bool = False) -> None:
        """Troca a skin: limpa os caches para que os novos sprites apareçam imediatamente."""
        self.override_dir = override_dir
        self.tint_gems = tint_gems
        self._raw.clear()
        self._scaled.clear()

    def _load_png(self, path: Path) -> Optional[pygame.Surface]:
        try:
            surf = pygame.image.load(str(path))
            if pygame.display.get_surface() is not None:
                surf = surf.convert_alpha()
            return surf
        except Exception:
            return None

    def get(self, key: str) -> Optional[pygame.Surface]:
        if key not in self._raw:
            surf: Optional[pygame.Surface] = None
            if self.override_dir is not None:
                custom = self.override_dir / f"{key}.png"
                if custom.exists():
                    surf = self._load_png(custom)
            if surf is None:
                path = self.sprites_dir / f"{key}.png"
                if path.exists():
                    surf = self._load_png(path)
                    if surf is not None and self.tint_gems and key in STRING_GEM_KEYS:
                        surf = tint_surface(surf, STRING_COLORS[STRING_GEM_KEYS.index(key)])
            self._raw[key] = surf
        return self._raw[key]

    def get_scaled(self, key: str, width: int, height: int) -> Optional[pygame.Surface]:
        width = max(1, int(width))
        height = max(1, int(height))
        cache_key = (key, width, height)
        if cache_key in self._scaled:
            return self._scaled[cache_key]
        raw = self.get(key)
        if raw is None:
            return None
        if len(self._scaled) > 360:
            self._scaled.clear()
        scaled = pygame.transform.smoothscale(raw, (width, height))
        self._scaled[cache_key] = scaled
        return scaled

    def get_gem(self, string_idx: int, width: int, height: int) -> Optional[pygame.Surface]:
        idx = max(0, min(5, string_idx))
        return self.get_scaled(STRING_GEM_KEYS[idx], width, height)

    def get_ui(self, key: str) -> Optional[pygame.Surface]:
        cache_key = f"__ui__{key}"
        if cache_key not in self._raw:
            path = UI_ART_DIR / f"{key}.png"
            self._raw[cache_key] = self._load_png(path) if path.exists() else None
        return self._raw[cache_key]

    def get_ui_scaled(self, key: str, width: int, height: int) -> Optional[pygame.Surface]:
        width = max(1, int(width))
        height = max(1, int(height))
        ck = (f"__ui__{key}", width, height)
        if ck in self._scaled:
            return self._scaled[ck]
        raw = self.get_ui(key)
        if raw is None:
            return None
        if len(self._scaled) > 380:
            self._scaled.clear()
        scaled = pygame.transform.smoothscale(raw, (width, height))
        self._scaled[ck] = scaled
        return scaled


def cover_key_for_lesson(lesson) -> str:
    """Escolhe a arte de capa arcade coerente com o estilo/artista da música."""
    artist = (getattr(lesson, "artist", "") or "").lower()
    cat = (getattr(lesson, "category", "") or "").lower()
    groove = (getattr(lesson, "groove", "") or "").lower()
    if any(k in artist for k in ("konai", "kamaitachi", "baco", "matuê", "matue", "mob79", "exu", "michael jackson", "gorillaz", "eurythmics", "a-ha", "ray parker", "henry mancini")):
        return "cover_urban"
    if any(k in artist for k in ("nirvana", "arctic", "charlie brown", "red hot", "chili", "cranberries", "radiohead", "black sabbath", "metallica")) or groove in ("grunge", "funk_rock", "alt_rock"):
        return "cover_grunge"
    if any(k in artist for k in ("led zeppelin", "legião", "legiao", "deep purple", "white stripes", "pink floyd", "oasis", "queen", "ac/dc", "guns", "rolling stones", "bon jovi", "europe", "survivor", "chuck berry", "capital", "los hermanos", "police", "cream")) or cat == "riffs" or groove in ("stomp_rock", "rock_nacional", "classic_rock"):
        return "cover_rock"
    return "cover_acoustic"


def tint_surface(surf: pygame.Surface, color: Tuple[int, int, int]) -> pygame.Surface:
    """Recolore um sprite mantendo luz/sombra: a luminância vira o "molde" da nova cor."""
    rgb = pygame.surfarray.array3d(surf).astype(np.float32)
    alpha = pygame.surfarray.array_alpha(surf)
    lum = (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]) / 255.0
    mask = alpha > 8
    mean = float(lum[mask].mean()) if mask.any() else 0.5
    norm = lum / max(mean, 1e-3) * 0.82
    col = np.asarray(color, dtype=np.float32)[None, None, :]
    out = col * norm[..., None] + np.clip(norm - 1.0, 0.0, None)[..., None] * 90.0
    out = np.clip(out, 0, 255).astype(np.uint8)
    result = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
    pygame.surfarray.blit_array(result, out)
    pygame.surfarray.pixels_alpha(result)[:, :] = alpha
    return result


_BANK: Optional[SpriteBank] = None


def get_sprites() -> SpriteBank:
    global _BANK
    if _BANK is None:
        _BANK = SpriteBank()
    return _BANK
