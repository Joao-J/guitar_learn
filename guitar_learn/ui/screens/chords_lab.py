"""Laboratório Interativo de Acordes — estude o diagrama, ouça e toque ao vivo no microfone."""
from __future__ import annotations

from typing import Dict
import pygame

from guitar_learn.config import (
    COLOR_ACCENT,
    COLOR_ACCENT_2,
    COLOR_BG,
    COLOR_BG_ALT,
    COLOR_BORDER,
    COLOR_PANEL,
    COLOR_SUCCESS,
    COLOR_TEXT,
    COLOR_TEXT_DIM,
    COLOR_WARNING,
)
from guitar_learn.music.chords import CHORDS, CHORD_ORDER
from guitar_learn.music.theory import NOTE_NAMES_SHARP
from guitar_learn.ui.theme import (
    draw_arcade_button,
    draw_arcade_header,
    draw_arcade_panel,
    draw_button,
    draw_chord_diagram,
    draw_mic_meter,
    draw_rounded_panel,
    draw_text,
)


class ChordsLabScreen:
    def __init__(self, app) -> None:
        self.app = app
        self.selected_id: str = "Em"
        self._btn_rects: Dict[str, pygame.Rect] = {}

    def on_enter(self) -> None:
        pass

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.app.goto("menu")
            elif event.key == pygame.K_SPACE:
                self.app.audio.play_chord(self.selected_id, duration=1.6, volume=0.40)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = event.pos
            for name, rect in self._btn_rects.items():
                if rect.collidepoint(pos):
                    if name == "back":
                        self.app.goto("menu")
                    elif name == "hear":
                        self.app.audio.play_chord(self.selected_id, duration=1.6, volume=0.40)
                    elif name.startswith("chord_"):
                        self.selected_id = name.split("_", 1)[1]
                        self.app.audio.play_chord(self.selected_id, duration=1.4, volume=0.34)
                    return

    def update(self, dt: float) -> None:
        pass

    def draw(self, surf: pygame.Surface) -> None:
        w, h = surf.get_size()
        mouse = pygame.mouse.get_pos()
        self._btn_rects.clear()
        self.app.backdrop.draw(surf, dim=True, energy=0.14)

        # Topo unificado arcade
        r_back = draw_arcade_header(
            surf,
            w,
            "LABORATÓRIO DE ACORDES AO VIVO",
            "Estude todos os 24 acordes maiores e menores com reconhecimento polifônico em tempo real",
            mouse,
            back_label="MENU",
            accent=COLOR_ACCENT_2,
        )
        self._btn_rects["back"] = r_back

        # Grade de seleção dos 24 acordes (2 fileiras limpas de 12!)
        cols = 12
        gap = 8
        margin = 36
        btn_w = max(68, (w - margin * 2 - gap * (cols - 1)) // cols)
        btn_h = 34
        grid_w = cols * btn_w + (cols - 1) * gap
        sx = (w - grid_w) // 2
        for i, cid in enumerate(CHORD_ORDER):
            row = i // cols
            col = i % cols
            r = pygame.Rect(sx + col * (btn_w + gap), 80 + row * (btn_h + 7), btn_w, btn_h)
            cdef = CHORDS[cid]
            draw_button(surf, r, cid, mouse, accent=cdef.color, filled=(cid == self.selected_id), font_size=15)
            self._btn_rects[f"chord_{cid}"] = r

        chord = CHORDS[self.selected_id]
        analysis = self.app.audio.get_analysis()

        # Esquerda: Diagrama grande do acorde selecionado + botão ouvir
        diag_rect = pygame.Rect(42, 168, 360, 412)
        target_score = analysis.chord_scores.get(chord.id, 0.0) if analysis.is_active else 0.0
        matched = (
            analysis.is_active
            and target_score >= self.app.settings.chord_threshold
            and (analysis.best_chord == chord.id or (analysis.best_chord_score - target_score) <= 0.045)
        )
        draw_chord_diagram(surf, diag_rect, chord, title_prefix="DESENHO DO ACORDE", highlight=matched)

        r_hear = pygame.Rect(42, 594, 360, 50)
        draw_button(surf, r_hear, "Ouvir Acorde (ESPAÇO)", mouse, accent=chord.color, filled=True, font_size=17)
        self._btn_rects["hear"] = r_hear

        # Direita: Reconhecimento ao vivo + Dica + Chromagrama
        rp = pygame.Rect(428, 168, w - 470, 476)
        draw_rounded_panel(surf, rp, bg=COLOR_PANEL, border=COLOR_SUCCESS if matched else COLOR_BORDER, radius=16, border_width=2 if matched else 1)

        rx = rp.left + 28
        ry = rp.top + 24
        draw_text(surf, f"{chord.id} — {chord.name}", (rx, ry), size=28, color=chord.color, bold=True)
        notes_str = ", ".join(NOTE_NAMES_SHARP[pc] for pc in chord.pitch_classes)
        draw_text(surf, f"Notas do acorde: {notes_str}", (rx, ry + 38), size=15, color=COLOR_TEXT_DIM)
        draw_text(surf, f"Dica: {chord.tip}", (rx, ry + 66), size=14, color=COLOR_WARNING)

        # Feedback de detecção ao vivo
        det_box = pygame.Rect(rx, ry + 106, rp.width - 56, 110)
        draw_rounded_panel(
            surf,
            det_box,
            bg=(20, 48, 36) if matched else COLOR_BG_ALT,
            border=COLOR_SUCCESS if matched else COLOR_BORDER,
            radius=12,
            border_width=2 if matched else 1,
        )

        if matched:
            draw_text(surf, f"ACORDE {chord.id} RECONHECIDO!", (det_box.centerx, det_box.top + 26), size=26, color=COLOR_SUCCESS, bold=True, align="center", style="arcade")
            extra_py = f" • pychord: {analysis.pychord_best}" if analysis.pychord_best else ""
            draw_text(surf, f"Similaridade: {int(target_score * 100)}%{extra_py} — Excelente!", (det_box.centerx, det_box.top + 66), size=15, color=COLOR_TEXT, align="center")
            if analysis.detected_notes:
                draw_text(surf, f"Notas ouvidas: {', '.join(analysis.detected_notes)}", (det_box.centerx, det_box.top + 88), size=12, color=COLOR_TEXT_DIM, align="center")
        elif analysis.is_active and (analysis.pychord_best or analysis.best_chord):
            heard_lbl = analysis.pychord_best or analysis.best_chord
            if analysis.pychord_best and analysis.best_chord and analysis.pychord_best != analysis.best_chord:
                heard_txt = f"Ouvindo: {analysis.pychord_best} (base {analysis.best_chord} {int(analysis.best_chord_score * 100)}%)"
            else:
                heard_txt = f"Ouvindo: {heard_lbl} ({int(analysis.best_chord_score * 100)}%)"
            draw_text(
                surf,
                heard_txt,
                (det_box.centerx, det_box.top + 26),
                size=21,
                color=COLOR_ACCENT,
                bold=True,
                align="center",
            )
            draw_text(
                surf,
                f"Precisão em {chord.id}: {int(target_score * 100)}% (meta: {int(self.app.settings.chord_threshold * 100)}%)",
                (det_box.centerx, det_box.top + 62),
                size=14,
                color=COLOR_TEXT_DIM,
                align="center",
            )
            if analysis.detected_notes:
                draw_text(
                    surf,
                    f"Notas ouvidas: {', '.join(analysis.detected_notes)}",
                    (det_box.centerx, det_box.top + 86),
                    size=12,
                    color=COLOR_TEXT_DIM,
                    align="center",
                )
        else:
            draw_text(surf, f"Toque {chord.id} no seu violão!", (det_box.centerx, det_box.top + 36), size=22, color=COLOR_TEXT_DIM, bold=True, align="center")
            draw_text(surf, "O reconhecimento funciona em tempo real pelo microfone (pychord).", (det_box.centerx, det_box.top + 72), size=14, color=COLOR_TEXT_DIM, align="center")

        # Gráfico de barras do Chromagrama (12 notas C..B)
        ch_top = ry + 236
        draw_text(surf, "ESPECTRO DE NOTAS (CHROMAGRAMA AO VIVO)", (rx, ch_top), size=12, color=COLOR_TEXT_DIM, bold=True)
        draw_text(surf, "Notas verdes pertencem ao acorde selecionado", (rp.right - 28, ch_top), size=12, color=COLOR_SUCCESS, align="topright")

        chart = pygame.Rect(rx, ch_top + 24, rp.width - 56, 134)
        draw_rounded_panel(surf, chart, bg=COLOR_BG, border=COLOR_BORDER, radius=10)

        bar_area_w = chart.width - 28
        step = bar_area_w / 12.0
        chord_pcs = set(chord.pitch_classes)
        for pc in range(12):
            val = float(analysis.chroma[pc]) if analysis.is_active else 0.0
            bx = int(chart.left + 14 + pc * step + 6)
            bw = max(12, int(step - 12))
            bh = int(min(1.0, val * 1.45) * (chart.height - 44))
            by = chart.bottom - 28 - bh
            in_chord = pc in chord_pcs
            col = COLOR_SUCCESS if in_chord else COLOR_ACCENT_2
            if bh > 2:
                pygame.draw.rect(surf, col, (bx, by, bw, bh), border_radius=4)
            draw_text(
                surf,
                NOTE_NAMES_SHARP[pc],
                (bx + bw // 2, chart.bottom - 14),
                size=13,
                color=COLOR_SUCCESS if in_chord else COLOR_TEXT_DIM,
                bold=in_chord,
                align="center",
            )

        # Medidor de microfone na base
        mic_r = pygame.Rect(rx, rp.bottom - 48, rp.width - 56, 30)
        draw_mic_meter(surf, mic_r, analysis.rms, self.app.settings.noise_gate, self.app.audio.mic_ok, "Volume do Microfone")
