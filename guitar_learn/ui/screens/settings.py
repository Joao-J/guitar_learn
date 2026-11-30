"""Tela de Configurações de Microfone, Calibração Automática de Ruído e Sensibilidade DSP."""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple
import pygame

from guitar_learn.audio.engine import AudioEngine
from guitar_learn.config import (
    COLOR_ACCENT,
    COLOR_ACCENT_2,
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
    STRING_NAMES,
)
from guitar_learn.music.theory import STANDARD_TUNING, cents_between_freqs
from guitar_learn.ui.theme import (
    draw_amp_divider,
    draw_arcade_button,
    draw_arcade_header,
    draw_arcade_panel,
    draw_button,
    draw_mic_meter,
    draw_rounded_panel,
    draw_text,
)


class SettingsScreen:
    def __init__(self, app) -> None:
        self.app = app
        self.devices: List[Tuple[int, str]] = []
        self.dev_scroll: int = 0
        self.show_string_cal: bool = False
        self._btn_rects: Dict[str, pygame.Rect] = {}
        self._dev_rects: List[Tuple[Optional[int], pygame.Rect]] = []

    def on_enter(self) -> None:
        self.devices = AudioEngine.list_input_devices()
        self.dev_scroll = 0

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                if self.show_string_cal:
                    self.app.audio.cancel_calibration()
                    self.show_string_cal = False
                else:
                    self.app.goto("menu")
        elif event.type == pygame.MOUSEWHEEL and not self.show_string_cal:
            max_sc = max(0, len(self.devices) - 4)
            self.dev_scroll = max(0, min(max_sc, self.dev_scroll - event.y))
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = event.pos
            if not self.show_string_cal:
                for dev_id, rect in self._dev_rects:
                    if rect.collidepoint(pos):
                        self.app.audio.set_input_device(dev_id)
                        return

            for name, rect in self._btn_rects.items():
                if rect.collidepoint(pos):
                    self._on_btn(name)
                    return

    def _on_btn(self, name: str) -> None:
        s = self.app.settings
        if name == "back":
            self.app.audio.cancel_calibration()
            self.show_string_cal = False
            self.app.goto("menu")
            return
        elif name == "open_string_cal":
            self.show_string_cal = True
            return
        elif name in ("close_string_cal", "close_string_cal_top"):
            self.app.audio.cancel_calibration()
            self.show_string_cal = False
            return
        elif name == "cal_all_strings":
            if self.app.audio.calibrating_string_idx is not None:
                self.app.audio.cancel_calibration()
                self.app.audio.calibration_message = "Calibração de cordas cancelada."
            else:
                self.app.audio.start_all_strings_calibration()
            return
        elif name.startswith("cal_str_"):
            s_idx = int(name.split("_")[2])
            self.app.audio.start_string_calibration(s_idx, duration=4.5, auto_advance=False)
            return
        elif name == "reset_strings_hz":
            self.app.audio.cancel_calibration()
            s.calibrated_string_hz = [0.0] * 6
            s.save()
            self.app.audio.calibration_message = "Hz das 6 cordas restaurado para o padrão (A = 440 Hz)."
            return
        elif name == "refresh":
            self.devices = AudioEngine.list_input_devices()
            return
        elif name == "calibrate_noise":
            self.app.audio.start_noise_calibration(duration=2.5)
            return
        elif name == "calibrate_guitar":
            self.app.audio.start_guitar_calibration(duration=3.0)
            return
        elif name == "reset_noise":
            s.calibrated_noise_floor = 0.0
            s.noise_gate = 0.030
            s.mic_gain = 1.0
            s.pitch_tolerance_cents = 44.0
            s.chord_threshold = 0.66
            s.audio_latency_ms = 140.0
            s.pluck_only_mode = True
            self.app.audio.dsp.reset_state()
            self.app.audio.calibration_message = "Sensibilidade restaurada para o padrão anti-voz."
        elif name == "gain_down":
            s.mic_gain = round(max(0.4, s.mic_gain - 0.2), 2)
        elif name == "gain_up":
            s.mic_gain = round(min(4.0, s.mic_gain + 0.2), 2)
        elif name == "gate_down":
            s.noise_gate = round(max(0.005, s.noise_gate - 0.004), 4)
        elif name == "gate_up":
            s.noise_gate = round(min(0.150, s.noise_gate + 0.004), 4)
        elif name == "cents_down":
            s.pitch_tolerance_cents = max(20.0, s.pitch_tolerance_cents - 5.0)
        elif name == "cents_up":
            s.pitch_tolerance_cents = min(75.0, s.pitch_tolerance_cents + 5.0)
        elif name == "chord_down":
            s.chord_threshold = round(max(0.45, s.chord_threshold - 0.04), 2)
        elif name == "chord_up":
            s.chord_threshold = round(min(0.85, s.chord_threshold + 0.04), 2)
        elif name == "lat_down":
            s.audio_latency_ms = max(0.0, s.audio_latency_ms - 20.0)
        elif name == "lat_up":
            s.audio_latency_ms = min(450.0, s.audio_latency_ms + 20.0)
        elif name == "toggle_pluck":
            s.pluck_only_mode = not s.pluck_only_mode
        elif name == "toggle_drums":
            s.backing_drums_enabled = not s.backing_drums_enabled
        elif name == "toggle_metro":
            s.metronome_enabled = not s.metronome_enabled
        elif name == "toggle_guide":
            s.guide_audio_enabled = not s.guide_audio_enabled
        elif name == "toggle_kb":
            s.keyboard_sim_mode = not s.keyboard_sim_mode
        elif name == "toggle_ui_sfx":
            s.ui_sfx_enabled = not s.ui_sfx_enabled
        elif name == "toggle_menu_bgm":
            s.menu_music_enabled = not s.menu_music_enabled
            self.app.sync_bgm()
        elif name == "toggle_sway":
            s.highway_sway_enabled = not s.highway_sway_enabled
        s.save()
        self.app.play_ui_sfx("click")

    def update(self, dt: float) -> None:
        pass

    def draw(self, surf: pygame.Surface) -> None:
        w, h = surf.get_size()
        mouse = pygame.mouse.get_pos()
        self._btn_rects.clear()
        self._dev_rects.clear()
        self.app.backdrop.draw(surf, dim=True, energy=0.12)

        # Topo unificado arcade
        r_back = draw_arcade_header(
            surf,
            w,
            "CONFIGURAÇÕES & CALIBRAÇÃO",
            "Microfone, filtro anti-voz, latência, efeitos sonoros e tom exato (Hz) das 6 cordas",
            mouse,
            back_label="MENU",
            accent=COLOR_ACCENT,
        )
        self._btn_rects["back"] = r_back

        # Coluna esquerda: Microfone + Calibração Automática + Osciloscópio filtrado
        left_p = pygame.Rect(24, 86, int(w * 0.48) - 20, h - 106)
        draw_rounded_panel(surf, left_p, bg=COLOR_PANEL, border=COLOR_BORDER, radius=16)

        lx = left_p.left + 18
        ly = left_p.top + 16
        draw_text(surf, "MICROFONE DE ENTRADA", (lx, ly), size=12, color=COLOR_TEXT_DIM, bold=True)
        r_ref = pygame.Rect(left_p.right - 122, ly - 6, 104, 28)
        draw_button(surf, r_ref, "Atualizar", mouse, accent=COLOR_ACCENT, font_size=12)
        self._btn_rects["refresh"] = r_ref

        visible_devs = self.devices[self.dev_scroll : self.dev_scroll + 3]
        entries: List[Tuple[Optional[int], str]] = [(None, "Padrão do Sistema (Windows)")] + visible_devs
        dy = ly + 28
        for dev_id, label in entries:
            dr = pygame.Rect(lx, dy, left_p.width - 36, 34)
            selected = self.app.settings.input_device == dev_id
            hovered = dr.collidepoint(mouse) and not self.show_string_cal
            bg = COLOR_PANEL_LIGHT if (selected or hovered) else COLOR_BG_ALT
            border = COLOR_SUCCESS if selected else (COLOR_ACCENT if hovered else COLOR_BORDER)
            draw_rounded_panel(surf, dr, bg=bg, border=border, radius=8, border_width=2 if selected else 1)
            short = label if len(label) <= 50 else label[:47] + "..."
            draw_text(surf, short, (dr.left + 12, dr.centery), size=13, color=COLOR_TEXT, bold=selected, align="midleft")
            self._dev_rects.append((dev_id, dr))
            dy += 38

        # Card de Calibração em 3 Passos (Ambiente/Voz + Volume do Violão + Hz Exato das 6 Cordas!)
        cal_box = pygame.Rect(lx, dy + 6, left_p.width - 36, 154)
        draw_rounded_panel(surf, cal_box, bg=COLOR_BG_ALT, border=COLOR_WARNING, radius=12)
        draw_text(surf, "CALIBRAÇÃO ANTI-VOZ E TOM DO VIOLÃO", (cal_box.left + 14, cal_box.top + 10), size=12, color=COLOR_WARNING, bold=True)
        draw_text(
            surf,
            "1) Bloqueie o ruído  2) Meça o volume  3) Guarde o Hz exato de cada corda solta!",
            (cal_box.left + 14, cal_box.top + 28),
            size=11,
            color=COLOR_TEXT_DIM,
        )

        is_cal = self.app.audio.is_calibrating
        cal_mode = self.app.audio.calibration_mode
        pct = int(self.app.audio.calibration_progress * 100)
        bw_cal = (cal_box.width - 42) // 3
        r_cal_n = pygame.Rect(cal_box.left + 14, cal_box.top + 52, bw_cal + 16, 38)
        r_cal_g = pygame.Rect(r_cal_n.right + 8, cal_box.top + 52, bw_cal + 16, 38)
        r_rst = pygame.Rect(r_cal_g.right + 8, cal_box.top + 52, cal_box.right - r_cal_g.right - 22, 38)

        lbl_n = f"Medindo... {pct}%" if (is_cal and cal_mode == "noise") else "1. Voz / Ruído"
        lbl_g = f"Toque! {pct}%" if (is_cal and cal_mode == "guitar") else "2. Toque Violão"
        draw_button(surf, r_cal_n, lbl_n, mouse, accent=COLOR_WARNING, filled=(is_cal and cal_mode == "noise"), font_size=12)
        draw_button(surf, r_cal_g, lbl_g, mouse, accent=COLOR_SUCCESS, filled=True, font_size=12)
        draw_button(surf, r_rst, "Padrão", mouse, accent=COLOR_TEXT_DIM, font_size=12)
        self._btn_rects["calibrate_noise"] = r_cal_n
        self._btn_rects["calibrate_guitar"] = r_cal_g
        self._btn_rects["reset_noise"] = r_rst

        # Botão destaque: Calibrar Hz exato de cada uma das 6 cordas soltas!
        cal_cnt = self.app.settings.calibrated_strings_count
        str_btn_lbl = (
            f"3. Calibrar Hz das 6 Cordas ({cal_cnt}/6 salvas)"
            if cal_cnt > 0
            else "3. Calibrar Hz Exato das 6 Cordas (Recomendado!)"
        )
        r_str_cal = pygame.Rect(cal_box.left + 14, cal_box.top + 100, cal_box.width - 28, 42)
        draw_button(
            surf,
            r_str_cal,
            str_btn_lbl,
            mouse,
            accent=COLOR_ACCENT,
            filled=True,
            font_size=13,
        )
        self._btn_rects["open_string_cal"] = r_str_cal

        # Osciloscópio filtrado (banda do violão 75-2600Hz)
        wave_y = max(cal_box.bottom + 14, left_p.bottom - 188)
        analysis = self.app.audio.get_analysis()
        status_note = self.app.audio.calibration_message or (
            "✓ TOQUE MUSICAL DETECTADO!" if analysis.onset_detected
            else ("Ruído não-musical bloqueado" if (analysis.is_active and not analysis.is_musical)
                  else "Filtro Violão ativo (75 Hz – 2600 Hz)")
        )
        status_col = COLOR_SUCCESS if analysis.onset_detected else (COLOR_WARNING if (analysis.is_active and not analysis.is_musical) else COLOR_TEXT_DIM)
        draw_text(surf, "MONITOR EM TEMPO REAL", (lx, wave_y), size=11, color=COLOR_TEXT_DIM, bold=True)
        draw_text(surf, status_note, (left_p.right - 18, wave_y), size=11, color=status_col, bold=True, align="topright")

        wave_rect = pygame.Rect(lx, wave_y + 20, left_p.width - 36, 86)
        draw_rounded_panel(surf, wave_rect, bg=COLOR_BG, border=COLOR_BORDER, radius=10)
        samples = self.app.audio.get_waveform_preview(120)
        pts = []
        mid_y = wave_rect.centery
        for i, val in enumerate(samples):
            px_w = wave_rect.left + 8 + (i / max(1, len(samples) - 1)) * (wave_rect.width - 16)
            py_w = mid_y - float(val) * (wave_rect.height * 0.42)
            pts.append((px_w, py_w))
        if len(pts) >= 2:
            pygame.draw.lines(surf, COLOR_SUCCESS if analysis.is_musical else COLOR_ACCENT, False, pts, 2)

        lbl = (
            f"Nota: {analysis.note_name} ({analysis.freq:.0f}Hz)  •  Acorde: {analysis.best_chord or '--'}  •  Tom: {int(analysis.tonality * 100)}%"
            if analysis.is_musical
            else (
                f"Ruído ignorado (tonalidade {int(analysis.tonality * 100)}%)"
                if analysis.is_active
                else f"Silêncio • Piso: {self.app.settings.calibrated_noise_floor:.3f}"
            )
        )
        mic_r = pygame.Rect(lx, wave_rect.bottom + 10, left_p.width - 36, 34)
        draw_mic_meter(
            surf,
            mic_r,
            analysis.rms,
            analysis.effective_gate,
            self.app.audio.mic_ok,
            lbl,
            is_musical=analysis.is_musical if analysis.is_active else None,
            is_pluck=analysis.onset_detected,
        )

        # Coluna direita: Ajustes DSP e Opções de Jogo
        right_p = pygame.Rect(left_p.right + 18, 86, w - left_p.right - 42, h - 106)
        draw_rounded_panel(surf, right_p, bg=COLOR_PANEL, border=COLOR_BORDER, radius=16)

        rx = right_p.left + 22
        ry = right_p.top + 16
        draw_text(surf, "AJUSTE FINO DO DETECTOR DE VIOLÃO", (rx, ry), size=12, color=COLOR_TEXT_DIM, bold=True)

        s = self.app.settings
        rows = [
            ("Tempo de Resposta Mic", f"+{int(s.audio_latency_ms)} ms", "Compensa atraso do mic (aumente se a nota 'passar' antes)", "lat"),
            ("Ganho do Microfone", f"{s.mic_gain:.2f}x", "Deixe em 1.0x; aumente só se o violão estiver baixo", "gain"),
            ("Filtro de Ruído (Gate)", f"{s.noise_gate:.3f}", "Linha vermelha: aumente se captar barulho de fundo", "gate"),
            ("Tolerância de Afinação", f"±{int(s.pitch_tolerance_cents)} cents", "Maior = aceita violão levemente fora do tom", "cents"),
            ("Sensibilidade Acordes", f"{int(s.chord_threshold * 100)}%", "Menor = aceita acordes mais facilmente", "chord"),
        ]

        cy = ry + 26
        for title, val_str, desc, key in rows:
            draw_text(surf, title, (rx, cy), size=15, color=COLOR_TEXT, bold=True)
            draw_text(surf, desc, (rx, cy + 20), size=11, color=COLOR_TEXT_DIM)

            r_minus = pygame.Rect(right_p.right - 186, cy + 1, 40, 32)
            r_val = pygame.Rect(right_p.right - 140, cy + 1, 74, 32)
            r_plus = pygame.Rect(right_p.right - 60, cy + 1, 40, 32)
            draw_button(surf, r_minus, "-", mouse, accent=COLOR_ACCENT, font_size=19)
            draw_rounded_panel(surf, r_val, bg=COLOR_BG_ALT, border=COLOR_BORDER, radius=8)
            draw_text(surf, val_str, r_val.center, size=13, color=COLOR_WARNING, bold=True, align="center")
            draw_button(surf, r_plus, "+", mouse, accent=COLOR_ACCENT, font_size=19)

            self._btn_rects[f"{key}_down"] = r_minus
            self._btn_rects[f"{key}_up"] = r_plus
            cy += 53

        draw_amp_divider(surf, rx, right_p.right - 22, cy + 2, accent=COLOR_ACCENT_2)
        cy += 12
        draw_text(surf, "FILTROS E ÁUDIO DO JOGO", (rx, cy), size=11, color=COLOR_ACCENT, bold=True, style="mono")
        cy += 20

        toggles = [
            ("Somente Toques (Ignora Voz/Ruído Contínuo)", s.pluck_only_mode, "toggle_pluck", COLOR_SUCCESS),
            ("Balanço 3D das Notas no Ritmo [V]", s.highway_sway_enabled, "toggle_sway", COLOR_ACCENT),
            ("Bateria de Fundo (Ritmo Arcade)", s.backing_drums_enabled, "toggle_drums", COLOR_ACCENT_2),
            ("Música Ambiente na Tela Inicial", s.menu_music_enabled, "toggle_menu_bgm", COLOR_ACCENT),
            ("Efeitos Sonoros nos Botões e Menus", s.ui_sfx_enabled, "toggle_ui_sfx", COLOR_ACCENT),
            ("Metrônomo (Clique Seco)", s.metronome_enabled, "toggle_metro", COLOR_ACCENT),
            ("Som Guia das Notas (use fone de ouvido!)", s.guide_audio_enabled, "toggle_guide", COLOR_WARNING),
            ("Modo Simulação Teclado (1-6 / ESPAÇO)", s.keyboard_sim_mode, "toggle_kb", COLOR_ACCENT),
        ]
        for label, enabled, key, col in toggles:
            draw_text(surf, label, (rx, cy + 4), size=13, color=COLOR_TEXT)
            rt = pygame.Rect(right_p.right - 108, cy, 86, 25)
            draw_arcade_button(surf, rt, "ON" if enabled else "OFF", mouse, accent=col, filled=enabled, font_size=12, cut=5)
            self._btn_rects[key] = rt
            cy += 28

        if self.show_string_cal:
            self._draw_string_cal_overlay(surf, w, h, mouse, analysis)

    def _draw_string_cal_overlay(self, surf: pygame.Surface, w: int, h: int, mouse: Tuple[int, int], analysis) -> None:
        """Overlay interativo para guardar o Hz exato de cada uma das 6 cordas soltas do violão."""
        # Limpa botões de fundo para evitar cliques atravessando o modal
        self._btn_rects.clear()

        dim = pygame.Surface((w, h), pygame.SRCALPHA)
        dim.fill((6, 9, 18, 210))
        surf.blit(dim, (0, 0))

        box_w = min(860, w - 80)
        box_h = min(560, h - 70)
        box = pygame.Rect((w - box_w) // 2, (h - box_h) // 2, box_w, box_h)
        draw_rounded_panel(surf, box, bg=COLOR_PANEL, border=COLOR_ACCENT, radius=18, border_width=2)

        px = box.left + 26
        py = box.top + 20
        draw_text(surf, "CALIBRADOR DE TOM EXATO DAS 6 CORDAS (Hz)", (px, py), size=22, color=COLOR_ACCENT, bold=True)
        draw_text(
            surf,
            "Toque cada corda solta para o programa memorizar o Hz exato do seu violão (reduz muito falhas de detecção!).",
            (px, py + 30),
            size=13,
            color=COLOR_TEXT_DIM,
        )

        r_close = pygame.Rect(box.right - 106, py, 82, 34)
        draw_button(surf, r_close, "Fechar", mouse, accent=COLOR_TEXT_DIM, font_size=13)
        self._btn_rects["close_string_cal_top"] = r_close

        # Grade 3x2 com as 6 cordas (6ª E -> 1ª e)
        active_s = self.app.audio.calibrating_string_idx
        live_hz = self.app.audio.calibrating_live_hz
        cols = 3
        gap_x, gap_y = 16, 14
        grid_w = box.width - 52
        card_w = (grid_w - gap_x * (cols - 1)) // cols
        card_h = 132
        grid_top = py + 66

        cal_list = self.app.settings.calibrated_string_hz
        for s_idx in range(6):
            row = s_idx // cols
            col = s_idx % cols
            cr = pygame.Rect(px + col * (card_w + gap_x), grid_top + row * (card_h + gap_y), card_w, card_h)
            scol = STRING_COLORS[s_idx]
            std_info = STANDARD_TUNING[s_idx]
            std_hz = std_info["freq"]
            saved_hz = float(cal_list[s_idx]) if s_idx < len(cal_list) else 0.0
            is_saved = 55.0 <= saved_hz <= 500.0
            is_listening = (active_s == s_idx)
            hovered = cr.collidepoint(mouse)

            bg = (24, 46, 62) if is_listening else (COLOR_PANEL_LIGHT if hovered else COLOR_BG_ALT)
            border = COLOR_WARNING if is_listening else (COLOR_SUCCESS if is_saved else (scol if hovered else COLOR_BORDER))
            draw_rounded_panel(surf, cr, bg=bg, border=border, radius=12, border_width=3 if is_listening else (2 if is_saved or hovered else 1))

            # Título da corda + ponto colorido
            pygame.draw.circle(surf, scol, (cr.left + 20, cr.top + 22), 7)
            draw_text(surf, f"{STRING_NAMES[s_idx]}  ({std_info['name']})", (cr.left + 34, cr.top + 12), size=16, color=COLOR_TEXT, bold=True)

            if is_listening:
                draw_text(surf, "TOQUE SOLTA AGORA!", (cr.centerx, cr.top + 48), size=15, color=COLOR_WARNING, bold=True, align="center")
                sub_l = f"Captando: {live_hz:.1f} Hz" if live_hz > 0 else "Aguardando toque..."
                draw_text(surf, sub_l, (cr.centerx, cr.top + 76), size=14, color=COLOR_ACCENT, bold=True, align="center")
                # Mini barra de progresso
                pct = self.app.audio.calibration_progress
                pb = pygame.Rect(cr.left + 16, cr.bottom - 24, cr.width - 32, 10)
                draw_rounded_panel(surf, pb, bg=COLOR_BG, border=COLOR_BORDER, radius=5)
                if pct > 0:
                    pygame.draw.rect(surf, COLOR_WARNING, (pb.left + 1, pb.top + 1, int((pb.width - 2) * pct), pb.height - 2), border_radius=4)
            else:
                if is_saved:
                    c_diff = cents_between_freqs(saved_hz, std_hz)
                    draw_text(surf, f"{saved_hz:.1f} Hz", (cr.centerx, cr.top + 52), size=26, color=COLOR_SUCCESS, bold=True, align="center")
                    draw_text(
                        surf,
                        f"Calibrada ({c_diff:+.0f}c vs {std_hz:.1f} Hz)",
                        (cr.centerx, cr.top + 82),
                        size=12,
                        color=COLOR_TEXT_DIM,
                        align="center",
                    )
                    draw_text(surf, "Clique para recalibrar", (cr.centerx, cr.bottom - 18), size=11, color=COLOR_ACCENT, align="center")
                else:
                    draw_text(surf, f"{std_hz:.1f} Hz", (cr.centerx, cr.top + 52), size=24, color=COLOR_TEXT_DIM, bold=True, align="center")
                    draw_text(surf, "Usando padrão 440 Hz", (cr.centerx, cr.top + 82), size=12, color=(120, 134, 165), align="center")
                    draw_text(surf, "Clique para calibrar esta corda", (cr.centerx, cr.bottom - 18), size=11, color=COLOR_WARNING, align="center")

            self._btn_rects[f"cal_str_{s_idx}"] = cr

        # Barra de status + medidor ao vivo do microfone
        st_y = grid_top + 2 * (card_h + gap_y) + 4
        msg = self.app.audio.calibration_message or "Clique em 'Calibrar Todas (6ª → 1ª)' ou clique diretamente em qualquer corda acima."
        st_col = COLOR_SUCCESS if msg.startswith("✓") else (COLOR_WARNING if active_s is not None else COLOR_TEXT)
        draw_text(surf, msg, (box.centerx, st_y), size=14, color=st_col, bold=True, align="midtop")

        mic_r = pygame.Rect(px, st_y + 28, grid_w, 32)
        det_lbl = (
            f"Ouvindo: {analysis.note_name} ({analysis.freq:.1f} Hz)"
            if (analysis.is_musical and analysis.freq > 0)
            else "Microfone pronto — toque a corda solta perto do mic"
        )
        draw_mic_meter(
            surf,
            mic_r,
            analysis.rms,
            analysis.effective_gate,
            self.app.audio.mic_ok,
            det_lbl,
            is_musical=analysis.is_musical if analysis.is_active else None,
            is_pluck=analysis.onset_detected,
        )

        # Botões de ação na base do modal
        btn_y = box.bottom - 58
        r_all = pygame.Rect(px, btn_y, 300, 42)
        r_rst_s = pygame.Rect(r_all.right + 14, btn_y, 240, 42)
        r_ok = pygame.Rect(box.right - 26 - 160, btn_y, 160, 42)

        all_lbl = "Cancelar Captura" if active_s is not None else "Calibrar Todas (6ª → 1ª)"
        draw_button(
            surf,
            r_all,
            all_lbl,
            mouse,
            accent=COLOR_DANGER if active_s is not None else COLOR_SUCCESS,
            filled=True,
            font_size=14,
        )
        draw_button(surf, r_rst_s, "Restaurar Padrão (440 Hz)", mouse, accent=COLOR_WARNING, font_size=13)
        draw_button(surf, r_ok, "Concluir", mouse, accent=COLOR_ACCENT, filled=True, font_size=14)
        self._btn_rects["cal_all_strings"] = r_all
        self._btn_rects["reset_strings_hz"] = r_rst_s
        self._btn_rects["close_string_cal"] = r_ok
