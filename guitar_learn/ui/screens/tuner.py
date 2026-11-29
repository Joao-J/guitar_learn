"""Afinador cromático de violão em tempo real (6 cordas E A D G B e) com som de referência."""
from __future__ import annotations

from typing import Dict, Optional
import pygame

from guitar_learn.config import (
    COLOR_ACCENT,
    COLOR_BG,
    COLOR_BG_ALT,
    COLOR_BORDER,
    COLOR_DANGER,
    COLOR_PANEL,
    COLOR_PANEL_LIGHT,
    COLOR_SUCCESS,
    COLOR_TEXT,
    COLOR_TEXT_DIM,
    COLOR_WARNING,
    STRING_COLORS,
)
from guitar_learn.music.theory import STANDARD_TUNING, cents_between, nearest_guitar_string
from guitar_learn.ui.theme import (
    draw_arcade_button,
    draw_arcade_header,
    draw_arcade_panel,
    draw_button,
    draw_mic_meter,
    draw_rounded_panel,
    draw_text,
)


class TunerScreen:
    def __init__(self, app) -> None:
        self.app = app
        self.locked_string_idx: Optional[int] = None  # None = detecção automática
        self._smooth_cents: float = 0.0
        self._btn_rects: Dict[str, pygame.Rect] = {}

    def on_enter(self) -> None:
        self._smooth_cents = 0.0

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.app.goto("menu")
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = event.pos
            for name, rect in self._btn_rects.items():
                if rect.collidepoint(pos):
                    if name == "back":
                        self.app.goto("menu")
                    elif name == "auto":
                        self.locked_string_idx = None
                    elif name == "open_string_cal":
                        self.app.goto("settings")
                        self.app.screens["settings"].show_string_cal = True
                    elif name.startswith("str_"):
                        idx = int(name.split("_")[1])
                        self.locked_string_idx = idx
                        self.app.audio.play_note(STANDARD_TUNING[idx]["midi"], duration=1.5, volume=0.40)
                    return

    def update(self, dt: float) -> None:
        pass

    def draw(self, surf: pygame.Surface) -> None:
        w, h = surf.get_size()
        mouse = pygame.mouse.get_pos()
        self._btn_rects.clear()
        analysis = self.app.audio.get_analysis()
        self.app.backdrop.draw(surf, dim=True, energy=min(1.0, analysis.rms * 4.0) if analysis.is_active else 0.1)

        # Cabeçalho unificado arcade
        r_back = draw_arcade_header(
            surf,
            w,
            "AFINADOR CROMÁTICO (E A D G B e)",
            "Toque uma corda solta ou clique nos módulos abaixo para ouvir a referência",
            mouse,
            back_label="MENU",
            accent=COLOR_SUCCESS,
        )
        self._btn_rects["back"] = r_back
        target_str = None
        cents_diff = 0.0
        has_pitch = analysis.is_active and analysis.freq > 0 and analysis.pitch_confidence >= 0.55

        if self.locked_string_idx is not None:
            target_str = STANDARD_TUNING[self.locked_string_idx]
        elif has_pitch:
            target_str = nearest_guitar_string(analysis.freq)

        if has_pitch and target_str is not None:
            raw_cents = cents_between(analysis.freq, target_str["midi"])
            # Clampa para exibição no medidor (-50..+50)
            clamped = max(-50.0, min(50.0, raw_cents))
            self._smooth_cents = 0.72 * self._smooth_cents + 0.28 * clamped
            cents_diff = raw_cents
        else:
            self._smooth_cents *= 0.90

        # Card principal do medidor
        card = pygame.Rect(w // 2 - 360, 102, 720, 340)
        draw_rounded_panel(surf, card, bg=COLOR_PANEL, border=COLOR_BORDER, radius=18)

        if has_pitch and target_str is not None:
            in_tune = abs(cents_diff) <= 8.0
            status_col = COLOR_SUCCESS if in_tune else (COLOR_WARNING if abs(cents_diff) <= 22.0 else COLOR_DANGER)
            draw_text(surf, target_str["name"], (card.centerx, card.top + 56), size=62, color=status_col, bold=True, align="center")
            draw_text(
                surf,
                f"{target_str['label']}  •  Detectado: {analysis.note_name} ({analysis.freq:.1f} Hz)",
                (card.centerx, card.top + 114),
                size=16,
                color=COLOR_TEXT_DIM,
                align="center",
            )
            if in_tune:
                advice = "AFINADO PERFEITAMENTE!"
            elif cents_diff < -8.0:
                advice = f"GRAVE DEMAIS ({cents_diff:+.0f} cents) — APERTE A TARRAXA (+)"
            else:
                advice = f"AGUDO DEMAIS ({cents_diff:+.0f} cents) — AFROUXE A TARRAXA (-)"
            draw_text(surf, advice, (card.centerx, card.top + 152), size=18, color=status_col, bold=True, align="center", style="display")
        else:
            lbl = target_str["name"] if target_str else "--"
            draw_text(surf, lbl, (card.centerx, card.top + 56), size=62, color=COLOR_TEXT_DIM, bold=True, align="center")
            draw_text(
                surf,
                "Toque uma corda do violão perto do microfone...",
                (card.centerx, card.top + 132),
                size=17,
                color=COLOR_TEXT_DIM,
                align="center",
            )

        # Barra de afinação (-50 cents ... 0 ... +50 cents)
        bar_rect = pygame.Rect(card.left + 50, card.top + 206, card.width - 100, 44)
        draw_rounded_panel(surf, bar_rect, bg=COLOR_BG, border=COLOR_BORDER, radius=12)

        # Zona verde central (±8 cents)
        zone_w = int((8.0 / 50.0) * (bar_rect.width / 2))
        zone_rect = pygame.Rect(bar_rect.centerx - zone_w, bar_rect.top + 4, zone_w * 2, bar_rect.height - 8)
        pygame.draw.rect(surf, (24, 72, 48), zone_rect, border_radius=6)
        pygame.draw.line(surf, COLOR_SUCCESS, (bar_rect.centerx, bar_rect.top), (bar_rect.centerx, bar_rect.bottom), 3)

        # Marcações
        for c_mark in (-40, -20, 0, 20, 40):
            mx = int(bar_rect.centerx + (c_mark / 50.0) * (bar_rect.width * 0.46))
            pygame.draw.line(surf, COLOR_BORDER, (mx, bar_rect.bottom), (mx, bar_rect.bottom + 8), 2)
            draw_text(surf, f"{c_mark:+d}" if c_mark != 0 else "0", (mx, bar_rect.bottom + 20), size=12, color=COLOR_TEXT_DIM, align="center")

        # Agulha móvel
        needle_x = int(bar_rect.centerx + (self._smooth_cents / 50.0) * (bar_rect.width * 0.46))
        needle_col = COLOR_SUCCESS if abs(self._smooth_cents) <= 8.0 and has_pitch else (COLOR_ACCENT if has_pitch else COLOR_TEXT_DIM)
        pygame.draw.rect(surf, needle_col, (needle_x - 5, bar_rect.top - 4, 10, bar_rect.height + 8), border_radius=5)

        # Medidor de volume do microfone
        mic_r = pygame.Rect(card.centerx - 160, card.bottom - 48, 320, 30)
        draw_mic_meter(surf, mic_r, analysis.rms, self.app.settings.noise_gate, self.app.audio.mic_ok, "Nível do Microfone")

        # Botões das 6 cordas (tocar referência + travar corda)
        draw_text(surf, "CLIQUE EM UMA CORDA PARA OUVIR O SOM DE REFERÊNCIA E TRAVAR:", (w // 2, 476), size=14, color=COLOR_TEXT_DIM, bold=True, align="center")

        total_w = 6 * 144 + 5 * 14
        start_x = (w - total_w) // 2
        for s in STANDARD_TUNING:
            idx = s["index"]
            bx = start_x + idx * (144 + 14)
            br = pygame.Rect(bx, 502, 144, 92)
            locked = self.locked_string_idx == idx
            col = STRING_COLORS[idx]
            hovered = br.collidepoint(mouse)
            bg = COLOR_PANEL_LIGHT if (locked or hovered) else COLOR_PANEL
            draw_rounded_panel(surf, br, bg=bg, border=col if (locked or hovered) else COLOR_BORDER, radius=14, border_width=3 if locked else 1)
            draw_text(surf, f"{s['string_num']}ª Corda", (br.centerx, br.top + 18), size=13, color=COLOR_TEXT_DIM, align="center")
            draw_text(surf, s["name"], (br.centerx, br.top + 46), size=26, color=col, bold=True, align="center")
            draw_text(surf, f"{s['freq']:.1f} Hz", (br.centerx, br.top + 74), size=12, color=COLOR_TEXT_DIM, align="center", style="mono")
            self._btn_rects[f"str_{idx}"] = br

        r_auto = pygame.Rect(w // 2 - 286, 616, 280, 42)
        r_cal = pygame.Rect(w // 2 + 8, 616, 278, 42)
        draw_button(
            surf,
            r_auto,
            "Modo Automático (Qualquer Corda)",
            mouse,
            accent=COLOR_ACCENT,
            filled=(self.locked_string_idx is None),
            font_size=13,
        )
        cal_cnt = self.app.settings.calibrated_strings_count
        cal_lbl = f"Calibrar Hz do Meu Violão ({cal_cnt}/6)" if cal_cnt > 0 else "Calibrar Hz das 6 Cordas"
        draw_button(
            surf,
            r_cal,
            cal_lbl,
            mouse,
            accent=COLOR_WARNING,
            filled=True,
            font_size=13,
        )
        self._btn_rects["auto"] = r_auto
        self._btn_rects["open_string_cal"] = r_cal
