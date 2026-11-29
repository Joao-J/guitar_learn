"""Fundo animado de palco rock, partículas discretas e transições suaves entre telas."""
from __future__ import annotations

import math
import random
from typing import Dict, List, Optional, Tuple
import pygame

from guitar_learn.config import (
    COLOR_ACCENT,
    COLOR_ACCENT_2,
    COLOR_BG,
    COLOR_DANGER,
    COLOR_MAGENTA,
)
from guitar_learn.ui.assets import get_sprites


class StageBackdrop:
    """Palco escuro estilizado com textura sutil, feixes de luz controlados e partículas leves."""

    def __init__(self, particle_count: int = 26) -> None:
        self._t: float = 0.0
        self._cached_size: Tuple[int, int] = (0, 0)
        self._cached_bg: Optional[pygame.Surface] = None
        self._cached_dim_bg: Optional[pygame.Surface] = None
        rng = random.Random(2009)
        self._particles: List[dict] = []
        palette = (COLOR_ACCENT, COLOR_ACCENT_2, COLOR_MAGENTA, (180, 210, 255))
        for i in range(particle_count):
            self._particles.append({
                "x": rng.random(),
                "y": rng.random(),
                "vy": 0.012 + rng.random() * 0.024,
                "vx": (rng.random() - 0.5) * 0.008,
                "r": 1.3 + rng.random() * 1.9,
                "phase": rng.random() * 6.283,
                "color": palette[i % len(palette)],
                "alpha": 40 + int(rng.random() * 65),
            })

    def update(self, dt: float) -> None:
        self._t += min(dt, 0.06)
        for p in self._particles:
            p["y"] -= p["vy"] * dt
            p["x"] += (p["vx"] + math.sin(self._t * 0.9 + p["phase"]) * 0.003) * dt
            if p["y"] < -0.02:
                p["y"] = 1.03
            if p["x"] < -0.02:
                p["x"] = 1.02
            elif p["x"] > 1.02:
                p["x"] = -0.02

    def _ensure_cache(self, size: Tuple[int, int]) -> None:
        if size == self._cached_size and self._cached_bg is not None:
            return
        w, h = size
        self._cached_size = size

        base = pygame.Surface((w, h))
        base.fill(COLOR_BG)

        bg_art = get_sprites().get_ui_scaled("stage_bg", w, h)
        if bg_art is not None:
            base.blit(bg_art, (0, 0))
            # Escurece sutilmente o centro para garantir altíssimo contraste dos menus
            vignette = pygame.Surface((w, h), pygame.SRCALPHA)
            vignette.fill((5, 6, 12, 92))
            base.blit(vignette, (0, 0))
        else:
            # Fallback procedural de textura carbono caso a imagem não exista
            for y in range(0, h, 4):
                col = (9, 10, 18) if (y // 4) % 2 == 0 else (11, 13, 22)
                pygame.draw.line(base, col, (0, y), (w, y))

        # Textura sutil de grade de amplificador / scanline fina (discreta, dá acabamento de hardware)
        tex = pygame.Surface((w, h), pygame.SRCALPHA)
        for y in range(0, h, 4):
            pygame.draw.line(tex, (0, 0, 0, 24), (0, y), (w, y))
        base.blit(tex, (0, 0))

        self._cached_bg = base

        # Versão mais escura para telas densas (Seleção de Músicas, Configurações, Recordes, Editor)
        dim = base.copy()
        shade = pygame.Surface((w, h), pygame.SRCALPHA)
        shade.fill((4, 5, 11, 105))
        dim.blit(shade, (0, 0))
        self._cached_dim_bg = dim

    def draw(
        self,
        surf: pygame.Surface,
        dim: bool = False,
        energy: float = 0.0,
        show_beams: bool = True,
    ) -> None:
        w, h = surf.get_size()
        self._ensure_cache((w, h))
        bg = self._cached_dim_bg if dim else self._cached_bg
        if bg is not None:
            surf.blit(bg, (0, 0))
        else:
            surf.fill(COLOR_BG)

        # Feixes sutis de iluminação de palco sincronizados suavemente com o tempo / áudio
        if show_beams:
            sway1 = math.sin(self._t * 0.55) * (w * 0.06)
            sway2 = math.cos(self._t * 0.43 + 1.1) * (w * 0.06)
            boost = min(1.0, max(0.0, energy))
            beam_surf = pygame.Surface((w, h), pygame.SRCALPHA)

            a1 = int((14 if dim else 24) + boost * 18)
            p1 = [
                (w * 0.14, 0),
                (w * 0.21, 0),
                (w * 0.44 + sway1, h),
                (w * 0.22 + sway1, h),
            ]
            pygame.draw.polygon(beam_surf, (*COLOR_ACCENT, a1), p1)

            a2 = int((12 if dim else 22) + boost * 16)
            p2 = [
                (w * 0.80, 0),
                (w * 0.87, 0),
                (w * 0.72 + sway2, h),
                (w * 0.50 + sway2, h),
            ]
            pygame.draw.polygon(beam_surf, (*COLOR_ACCENT_2, a2), p2)

            if not dim:
                a3 = int(10 + boost * 14)
                p3 = [
                    (w * 0.68, 0),
                    (w * 0.71, 0),
                    (w * 0.56 - sway1 * 0.5, h),
                    (w * 0.49 - sway1 * 0.5, h),
                ]
                pygame.draw.polygon(beam_surf, (*COLOR_MAGENTA, a3), p3)

            surf.blit(beam_surf, (0, 0))

        # Partículas discretas flutuando na luz do palco
        p_surf = pygame.Surface((w, h), pygame.SRCALPHA)
        alpha_scale = 0.55 if dim else 1.0
        for p in self._particles:
            px = int(p["x"] * w)
            py = int(p["y"] * h)
            twinkle = 0.65 + 0.35 * math.sin(self._t * 2.4 + p["phase"])
            al = int(p["alpha"] * twinkle * alpha_scale)
            r = max(1, int(p["r"]))
            pygame.draw.circle(p_surf, (*p["color"], al), (px, py), r)
        surf.blit(p_surf, (0, 0))


class ScreenTransition:
    """Transição rápida e fluida entre telas (feixe diagonal neon + crossfade)."""

    DURATION = 0.20

    def __init__(self) -> None:
        self._active: bool = False
        self._t: float = 0.0
        self._snapshot: Optional[pygame.Surface] = None
        self._accent: Tuple[int, int, int] = COLOR_ACCENT

    def trigger(self, prev_surface: Optional[pygame.Surface], accent: Tuple[int, int, int] = COLOR_ACCENT) -> None:
        if prev_surface is None:
            return
        self._snapshot = prev_surface.copy()
        self._active = True
        self._t = 0.0
        self._accent = accent

    def update(self, dt: float) -> None:
        if not self._active:
            return
        self._t += min(dt, 0.05)
        if self._t >= self.DURATION:
            self._active = False
            self._snapshot = None

    def draw(self, surf: pygame.Surface) -> None:
        if not self._active or self._snapshot is None:
            return
        prog = min(1.0, self._t / self.DURATION)
        # Curva ease-out suave
        ease = 1.0 - (1.0 - prog) ** 3
        w, h = surf.get_size()

        if self._snapshot.get_size() == (w, h):
            alpha = int(215 * (1.0 - ease))
            if alpha > 4:
                self._snapshot.set_alpha(alpha)
                surf.blit(self._snapshot, (0, 0))

        # Varredura sutil de feixe neon diagonal na troca de tela
        sweep_x = int(-140 + ease * (w + 280))
        beam_al = int(95 * math.sin(prog * math.pi))
        if beam_al > 4:
            ov = pygame.Surface((w, h), pygame.SRCALPHA)
            pts = [
                (sweep_x, 0),
                (sweep_x + 42, 0),
                (sweep_x - 36, h),
                (sweep_x - 78, h),
            ]
            pygame.draw.polygon(ov, (*self._accent, beam_al), pts)
            pygame.draw.line(ov, (*COLOR_MAGENTA, min(160, beam_al + 30)), (sweep_x + 42, 0), (sweep_x - 36, h), 2)
            surf.blit(ov, (0, 0))
