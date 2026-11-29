"""Menu Principal Arcade — entrada de palco rock com logo próprio, guitarra em destaque e navegação gamer."""
from __future__ import annotations

import math
from typing import Dict, List, Tuple
import pygame

from guitar_learn import skins as skins_mod
from guitar_learn.config import (
    COLOR_ACCENT,
    COLOR_ACCENT_2,
    COLOR_BORDER,
    COLOR_DANGER,
    COLOR_MAGENTA,
    COLOR_PANEL,
    COLOR_SUCCESS,
    COLOR_TEXT,
    COLOR_TEXT_DIM,
    COLOR_WARNING,
    compute_arcade_rank,
)
from guitar_learn.ui.assets import get_sprites
from guitar_learn.ui.theme import (
    draw_amp_divider,
    draw_arcade_button,
    draw_arcade_panel,
    draw_game_logo,
    draw_mic_meter,
    draw_rank_badge,
    draw_text,
    draw_vector_icon,
)


class MenuScreen:
    """Tela de entrada arcade do Violão Flash com 6 ações principais + guitarra hero e dock de estúdio."""

    MAIN_ITEMS = [
        ("play", "JOGAR", "play", COLOR_ACCENT),
        ("songs", "MÚSICAS", "music", COLOR_ACCENT_2),
        ("records", "RECORDES", "trophy", COLOR_WARNING),
        ("skins", "PERSONALIZAÇÃO", "palette", COLOR_MAGENTA),
        ("settings", "CONFIGURAÇÕES", "gear", COLOR_ACCENT),
        ("quit", "SAIR", "power", COLOR_DANGER),
    ]

    def __init__(self, app) -> None:
        self.app = app
        self.selected_idx: int = 0
        self._t: float = 0.0
        self._enter_t: float = 0.0
        self._hover_offsets: List[float] = [0.0] * len(self.MAIN_ITEMS)
        self._eq_levels: List[float] = [0.18] * 22
        self._btn_rects: Dict[str, pygame.Rect] = {}
        self._pressed_key: str = ""
        self._last_hover_key: str = ""

    # --- Compatibilidade transparente com código/testes que acessam menu.selected_lesson_id / active_tier
    @property
    def selected_lesson_id(self) -> str:
        songs = self.app.screens.get("songs")
        return songs.selected_lesson_id if songs is not None else (self.app.lessons[0].id if self.app.lessons else "")

    @selected_lesson_id.setter
    def selected_lesson_id(self, value: str) -> None:
        songs = self.app.screens.get("songs")
        if songs is not None:
            songs.selected_lesson_id = value

    @property
    def active_tier(self) -> int:
        songs = self.app.screens.get("songs")
        return songs.active_tier if songs is not None else 0

    @active_tier.setter
    def active_tier(self, value: int) -> None:
        songs = self.app.screens.get("songs")
        if songs is not None:
            songs.active_tier = value

    @property
    def wait_mode(self) -> bool:
        songs = self.app.screens.get("songs")
        return songs.wait_mode if songs is not None else self.app.settings.wait_mode_default

    @property
    def speed(self) -> float:
        songs = self.app.screens.get("songs")
        return songs.speed if songs is not None else self.app.settings.speed_multiplier

    def on_enter(self) -> None:
        self._enter_t = 0.0
        self._pressed_key = ""

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_DOWN:
                self.selected_idx = (self.selected_idx + 1) % len(self.MAIN_ITEMS)
                self.app.play_ui_sfx("hover")
            elif event.key == pygame.K_UP:
                self.selected_idx = (self.selected_idx - 1) % len(self.MAIN_ITEMS)
                self.app.play_ui_sfx("hover")
            elif event.key in (pygame.K_RETURN, pygame.K_SPACE):
                self._trigger_action(self.MAIN_ITEMS[self.selected_idx][0])
            elif event.key == pygame.K_ESCAPE:
                self.selected_idx = len(self.MAIN_ITEMS) - 1
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = event.pos
            for name, rect in self._btn_rects.items():
                if rect.collidepoint(pos):
                    self._pressed_key = name
                    return
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            pos = event.pos
            pressed = self._pressed_key
            self._pressed_key = ""
            if pressed and pressed in self._btn_rects and self._btn_rects[pressed].collidepoint(pos):
                self._trigger_action(pressed)

    def _trigger_action(self, key: str) -> None:
        if key == "play":
            self.app.play_ui_sfx("start")
            songs = self.app.screens["songs"]
            lesson = songs.selected_lesson()
            self.app.start_lesson(
                lesson,
                wait_mode=self.app.settings.wait_mode_default,
                speed=self.app.settings.speed_multiplier,
                return_to="menu",
            )
        elif key == "songs":
            self.app.play_ui_sfx("click")
            self.app.goto("songs")
        elif key == "records":
            self.app.play_ui_sfx("click")
            self.app.goto("records")
        elif key == "skins":
            self.app.play_ui_sfx("click")
            self.app.goto("skins")
        elif key == "settings":
            self.app.play_ui_sfx("click")
            self.app.goto("settings")
        elif key == "tuner":
            self.app.play_ui_sfx("click")
            self.app.goto("tuner")
        elif key == "chords":
            self.app.play_ui_sfx("click")
            self.app.goto("chords_lab")
        elif key == "cifra_import":
            self.app.play_ui_sfx("click")
            self.app.goto("cifra_import")
        elif key == "editor_new":
            self.app.play_ui_sfx("click")
            self.app.screens["editor"].open_new()
        elif key == "toggle_bgm":
            self.app.settings.menu_music_enabled = not self.app.settings.menu_music_enabled
            self.app.settings.save()
            self.app.sync_bgm()
            self.app.play_ui_sfx("click")
        elif key == "quit":
            self.app.play_ui_sfx("back")
            self.app.running = False

    def update(self, dt: float) -> None:
        dt = min(dt, 0.05)
        self._t += dt
        self._enter_t = min(1.0, self._enter_t + dt * 3.8)

        # Atualiza equalizador reativo ao microfone (ou pulso musical sutil em repouso)
        analysis = self.app.audio.get_analysis()
        rms = analysis.rms if analysis.is_active else 0.0
        chroma = analysis.chroma
        for i in range(len(self._eq_levels)):
            idle = 0.14 + 0.12 * math.sin(self._t * 2.6 + i * 0.48) ** 2
            c_val = float(chroma[i % 12]) if (analysis.is_active and len(chroma) == 12) else 0.0
            target = min(1.0, idle + rms * 2.6 + c_val * 0.72)
            rate = 16.0 if target > self._eq_levels[i] else 7.5
            self._eq_levels[i] += (target - self._eq_levels[i]) * min(1.0, dt * rate)

        # Animação suave de deslocamento lateral dos botões do menu
        mouse = pygame.mouse.get_pos()
        hovered_key = ""
        for idx, (key, _, _, _) in enumerate(self.MAIN_ITEMS):
            r = self._btn_rects.get(key)
            is_hov = r is not None and r.collidepoint(mouse)
            if is_hov:
                hovered_key = key
                self.selected_idx = idx
            goal = 14.0 if (is_hov or self.selected_idx == idx) else 0.0
            self._hover_offsets[idx] += (goal - self._hover_offsets[idx]) * min(1.0, dt * 15.0)

        if hovered_key and hovered_key != self._last_hover_key:
            self.app.play_ui_sfx("hover")
        self._last_hover_key = hovered_key

    def draw(self, surf: pygame.Surface) -> None:
        w, h = surf.get_size()
        mouse = pygame.mouse.get_pos()
        self._btn_rects.clear()

        analysis = self.app.audio.get_analysis()
        energy = min(1.0, (analysis.rms * 5.0) if analysis.is_active else (0.15 + 0.10 * math.sin(self._t * 1.8)))
        self.app.backdrop.draw(surf, dim=False, energy=energy, show_beams=True)

        # Animação de entrada suave (slide-in da esquerda)
        ease_in = 1.0 - (1.0 - self._enter_t) ** 3
        slide_left = int((1.0 - ease_in) * -42)
        slide_right = int((1.0 - ease_in) * 48)

        # --- COLUNA ESQUERDA: LOGO + OS 6 BOTÕES ARCADE PRINCIPAIS ---
        left_x = 46 + slide_left
        logo_y = 26
        pulse = 0.5 + 0.5 * math.sin(self._t * 3.0)
        draw_game_logo(surf, (left_x, logo_y), scale=min(1.0, w / 1280.0), pulse=pulse)

        # Dados para sublabels contextuais úteis nos botões
        songs_screen = self.app.screens["songs"]
        cur_lesson = songs_screen.selected_lesson()
        recs = list(self.app.progress.records.values())
        played_recs = [r for r in recs if r.plays > 0]
        total_score = sum(r.best_score for r in recs)
        total_stars = sum(r.best_stars for r in recs)
        max_stars = len(self.app.lessons) * 3
        avg_acc = (sum(r.best_accuracy for r in played_recs) / len(played_recs)) if played_recs else 0.0
        overall_rank = compute_arcade_rank(avg_acc) if played_recs else ""
        cal_cnt = self.app.settings.calibrated_strings_count

        sublabels = {
            "play": f"TOCAR AGORA: {cur_lesson.title[:26]}" + (f" — {cur_lesson.artist[:16]}" if cur_lesson.artist else ""),
            "songs": f"{len(self.app.lessons)} músicas  •  {total_stars}/{max_stars} estrelas",
            "records": f"Rank {overall_rank or '--'}  •  {total_score:,}".replace(",", ".") + " pts acumulados",
            "skins": f"Visual ativo: {skins_mod.active().name}",
            "settings": f"Microfone & Calibração ({cal_cnt}/6 cordas Hz)",
            "quit": "Encerrar Violão Flash",
        }

        btn_w = min(430, int(w * 0.36))
        start_y = 148
        avail_h = h - start_y - 84
        btn_gap = 10
        btn_h = max(52, min(68, (avail_h - btn_gap * (len(self.MAIN_ITEMS) - 1)) // len(self.MAIN_ITEMS)))

        for idx, (key, label, icon, accent) in enumerate(self.MAIN_ITEMS):
            off_x = int(self._hover_offsets[idx])
            is_sel = idx == self.selected_idx
            is_play = key == "play"
            y = start_y + idx * (btn_h + btn_gap)
            rect = pygame.Rect(left_x + off_x, y, btn_w, btn_h)

            # Indicador lateral de seleção (seta neon vibrante)
            if is_sel:
                cx_ind = left_x - 16 + int(4 * math.sin(self._t * 7.0))
                cy_ind = rect.centery
                pts = [(cx_ind, cy_ind - 9), (cx_ind + 12, cy_ind), (cx_ind, cy_ind + 9)]
                pygame.draw.polygon(surf, COLOR_MAGENTA if is_play else accent, pts)

            draw_arcade_button(
                surf,
                rect,
                label,
                mouse,
                accent=accent,
                filled=(is_play and is_sel),
                selected=is_sel,
                pressed=(self._pressed_key == key),
                font_size=24 if is_play else 20,
                icon=icon,
                style="arcade" if is_play else "display",
                sublabel=sublabels[key],
                cut=11,
            )

            # Acento magenta extra no botão JOGAR
            if is_play:
                pygame.draw.line(surf, COLOR_MAGENTA, (rect.left + 12, rect.bottom - 2), (rect.right - 12, rect.bottom - 2), 2)

            self._btn_rects[key] = rect

        # --- COLUNA DIREITA: GUITARRA HERO EM DESTAQUE + EQUALIZADOR REATIVO AO PALCO ---
        right_left = left_x + btn_w + 46 + slide_right
        right_w = max(340, w - right_left - 34)
        hero_cx = right_left + right_w // 2
        hero_cy = int(h * 0.42)

        # Equalizador de palco atrás da guitarra (reage ao vivo quando o jogador toca o violão!)
        eq_w = min(right_w - 20, 540)
        eq_h = 150
        eq_x0 = hero_cx - eq_w // 2
        eq_y_bot = hero_cy + 135
        n_bars = len(self._eq_levels)
        bw = max(8, (eq_w - (n_bars - 1) * 5) // n_bars)
        eq_s = pygame.Surface((w, h), pygame.SRCALPHA)
        for i, lv in enumerate(self._eq_levels):
            bh = max(8, int(lv * eq_h))
            bx = eq_x0 + i * (bw + 5)
            frac = i / max(1, n_bars - 1)
            col = COLOR_ACCENT if frac < 0.45 else (COLOR_ACCENT_2 if frac < 0.78 else COLOR_MAGENTA)
            pygame.draw.rect(eq_s, (*col, 72), (bx, eq_y_bot - bh, bw, bh))
            pygame.draw.rect(eq_s, (*col, 175), (bx, eq_y_bot - bh, bw, 3))
        surf.blit(eq_s, (0, 0))

        # Ilustração Hero da Guitarra flutuando suavemente sobre o palco
        guitar_w = min(right_w + 30, 620)
        guitar_h = int(guitar_w * (507.0 / 680.0))
        g_spr = get_sprites().get_ui_scaled("hero_guitar", guitar_w, guitar_h)
        if g_spr is not None:
            bob = int(math.sin(self._t * 1.9) * 7.0)
            g_rect = g_spr.get_rect(center=(hero_cx, hero_cy - 18 + bob))
            surf.blit(g_spr, g_rect)

        # Cartão de Carreira & Microfone ao vivo (chassi de amplificador abaixo da guitarra)
        card_w = min(right_w, 540)
        card_r = pygame.Rect(hero_cx - card_w // 2, h - 196, card_w, 114)
        draw_arcade_panel(surf, card_r, bg=(12, 14, 26), border=COLOR_ACCENT_2, cut=12, border_width=1, accent_edge="top", accent_color=COLOR_ACCENT, alpha=232)

        draw_rank_badge(surf, (card_r.left + 44, card_r.top + 42), overall_rank, size=48)
        cx_info = card_r.left + 84
        draw_text(surf, "STATUS DO GUITARRISTA", (cx_info, card_r.top + 12), size=11, color=COLOR_ACCENT, bold=True, style="mono")
        stat_line = f"{total_score:,}".replace(",", ".") + f" PTS   •   {total_stars}/{max_stars} ESTRELAS   •   {len(played_recs)} MÚSICAS"
        draw_text(surf, stat_line, (cx_info, card_r.top + 32), size=15, color=COLOR_TEXT, bold=True, style="display")

        # Medidor de microfone ao vivo dentro do chassi
        if analysis.is_active and not analysis.is_musical:
            mic_lbl = "Ruído ambiente bloqueado"
        elif analysis.is_musical and analysis.note_name:
            mic_lbl = f"Tocando: {analysis.note_name} ({analysis.note_pt})"
        elif analysis.is_musical and analysis.best_chord and analysis.best_chord_score >= 0.62:
            mic_lbl = f"Acorde detectado: {analysis.best_chord}"
        else:
            mic_lbl = "Toque seu violão para testar o palco ao vivo!"
        mic_r = pygame.Rect(card_r.left + 16, card_r.bottom - 38, card_r.width - 32, 26)
        draw_mic_meter(
            surf,
            mic_r,
            analysis.rms,
            analysis.effective_gate,
            self.app.audio.mic_ok,
            mic_lbl,
            is_musical=analysis.is_musical if analysis.is_active else None,
            is_pluck=analysis.onset_detected,
        )

        # --- BARRA INFERIOR DE FERRAMENTAS DE ESTÚDIO (acesso rápido sem poluir o menu principal) ---
        dock_h = 56
        dock_y = h - dock_h
        dock_bg = pygame.Surface((w, dock_h), pygame.SRCALPHA)
        dock_bg.fill((9, 11, 20, 232))
        surf.blit(dock_bg, (0, dock_y))
        draw_amp_divider(surf, 0, w, dock_y, accent=COLOR_ACCENT)

        draw_text(surf, "ESTÚDIO:", (24, dock_y + dock_h // 2), size=12, color=COLOR_TEXT_DIM, bold=True, align="midleft", style="mono")
        tools = [
            ("tuner", "AFINADOR", "tuner", COLOR_SUCCESS),
            ("chords", "LAB DE ACORDES", "chord", COLOR_ACCENT_2),
            ("cifra_import", "IMPORTAR CIFRA", "import", COLOR_MAGENTA),
            ("editor_new", "CRIAR FASE", "editor", COLOR_WARNING),
        ]
        tx = 104
        for tkey, tlbl, tico, tcol in tools:
            tw = 152 if len(tlbl) > 10 else 128
            tr = pygame.Rect(tx, dock_y + 10, tw, 36)
            draw_arcade_button(surf, tr, tlbl, mouse, accent=tcol, font_size=13, icon=tico, cut=7)
            self._btn_rects[tkey] = tr
            tx += tw + 10

        bgm_on = getattr(self.app.settings, "menu_music_enabled", True)
        r_bgm = pygame.Rect(w - 158, dock_y + 10, 138, 36)
        draw_arcade_button(
            surf,
            r_bgm,
            "SOM: ON" if bgm_on else "SOM: OFF",
            mouse,
            accent=COLOR_ACCENT if bgm_on else COLOR_TEXT_DIM,
            filled=bgm_on,
            font_size=13,
            icon="sound",
            cut=7,
        )
        self._btn_rects["toggle_bgm"] = r_bgm

        draw_text(
            surf,
            "SETAS NAVEGAR  •  ENTER SELECIONAR",
            (r_bgm.left - 18, dock_y + dock_h // 2),
            size=11,
            color=COLOR_TEXT_DIM,
            align="midright",
            style="mono",
        )
