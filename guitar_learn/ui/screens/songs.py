"""Tela de Seleção de Músicas — estilo jogo de ritmo arcade com capas, prévia visual da música e recordes."""
from __future__ import annotations

import math
from typing import Dict, List, Tuple
import pygame

from guitar_learn.config import (
    CHART_EXT,
    COLOR_ACCENT,
    COLOR_ACCENT_2,
    COLOR_BG,
    COLOR_BG_ALT,
    COLOR_BORDER,
    COLOR_DANGER,
    COLOR_MAGENTA,
    COLOR_PANEL,
    COLOR_PANEL_LIGHT,
    COLOR_SUCCESS,
    COLOR_TEXT,
    COLOR_TEXT_DIM,
    COLOR_WARNING,
    EXPORT_DIR,
    IMPORT_DIR,
    RANK_COLORS,
    SKIN_EXT,
    STRING_COLORS,
    compute_arcade_rank,
    compute_max_possible_score,
)
from guitar_learn.music.chart_io import slugify
from guitar_learn.music.cifra_importer import delete_imported_lesson
from guitar_learn.music.lessons import Lesson
from guitar_learn.packs import PackError, export_chart
from guitar_learn.ui import filedialog
from guitar_learn.ui.assets import cover_key_for_lesson, get_sprites
from guitar_learn.ui.theme import (
    draw_amp_divider,
    draw_arcade_button,
    draw_arcade_header,
    draw_arcade_panel,
    draw_difficulty_pips,
    draw_mic_meter,
    draw_rank_badge,
    draw_stars,
    draw_text,
    draw_vector_icon,
    get_font,
)


class SongSelectScreen:
    """Seleção de músicas inspirada em jogos musicais arcade (capas, BPM, estrelas, recorde e prévia visual)."""

    ROW_H = 82
    ROW_GAP = 8

    def __init__(self, app) -> None:
        self.app = app
        self.selected_lesson_id: str = app.lessons[0].id if app.lessons else ""
        self.active_tier: int = 0
        self.wait_mode: bool = app.settings.wait_mode_default
        self.speed: float = app.settings.speed_multiplier
        self.scroll_y: float = 0.0
        self._target_scroll: float = 0.0
        self._view_h: int = 500
        self.search_text: str = ""
        self._search_focused: bool = False
        self._search_rect: pygame.Rect = pygame.Rect(0, 0, 0, 0)
        self._t: float = 0.0
        self._last_hover_id: str = ""
        self._lesson_rects: List[Tuple[str, pygame.Rect]] = []
        self._btn_rects: Dict[str, pygame.Rect] = {}

    def on_enter(self) -> None:
        self.wait_mode = self.app.settings.wait_mode_default
        self.speed = self.app.settings.speed_multiplier
        self._search_focused = False
        filtered = self._filtered_lessons()
        if filtered:
            idx = next((i for i, ls in enumerate(filtered) if ls.id == self.selected_lesson_id), 0)
            self._ensure_visible(idx)

    def _filtered_lessons(self) -> List[Lesson]:
        base = list(self.app.lessons) if self.active_tier == 0 else [ls for ls in self.app.lessons if ls.tier == self.active_tier]
        q = self.search_text.strip().lower()
        if not q:
            return base
        return [
            ls for ls in base
            if q in ls.title.lower() or q in (ls.artist or "").lower() or q in (ls.category or "").lower()
        ]

    def selected_lesson(self) -> Lesson:
        filtered = self._filtered_lessons()
        for ls in filtered:
            if ls.id == self.selected_lesson_id:
                return ls
        if filtered:
            self.selected_lesson_id = filtered[0].id
            return filtered[0]
        return self.app.lessons[0]

    def _max_scroll(self) -> float:
        total_h = len(self._filtered_lessons()) * (self.ROW_H + self.ROW_GAP)
        return float(max(0, total_h - max(200, self._view_h) + 12))

    def _ensure_visible(self, idx: int) -> None:
        step = self.ROW_H + self.ROW_GAP
        item_top = idx * step
        item_bot = item_top + self.ROW_H
        view_h = max(200, self._view_h)
        if item_top < self._target_scroll:
            self._target_scroll = max(0.0, float(item_top))
        elif item_bot > self._target_scroll + view_h:
            self._target_scroll = min(self._max_scroll(), float(item_bot - view_h))

    def handle_event(self, event: pygame.event.Event) -> None:
        filtered = self._filtered_lessons()
        if event.type == pygame.TEXTINPUT and self._search_focused:
            ch = event.text
            if ch and ord(ch[0]) >= 32 and len(self.search_text) < 36:
                self.search_text += ch
                self.scroll_y = 0.0
                self._target_scroll = 0.0
            return
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                if self._search_focused or self.search_text:
                    self._search_focused = False
                    self.search_text = ""
                    self.scroll_y = 0.0
                    self._target_scroll = 0.0
                    return
                self.app.play_ui_sfx("back")
                self.app.goto("menu")
                return
            if self._search_focused and event.key == pygame.K_BACKSPACE:
                self.search_text = self.search_text[:-1]
                self.scroll_y = 0.0
                self._target_scroll = 0.0
                return
            if not self._search_focused and event.key == pygame.K_SLASH:
                self._search_focused = True
                pygame.key.start_text_input()
                return
            if filtered:
                cur_idx = next((i for i, ls in enumerate(filtered) if ls.id == self.selected_lesson_id), 0)
                if event.key == pygame.K_DOWN:
                    nxt = min(len(filtered) - 1, cur_idx + 1)
                    if nxt != cur_idx:
                        self.selected_lesson_id = filtered[nxt].id
                        self._ensure_visible(nxt)
                        self.app.play_ui_sfx("hover")
                elif event.key == pygame.K_UP:
                    prv = max(0, cur_idx - 1)
                    if prv != cur_idx:
                        self.selected_lesson_id = filtered[prv].id
                        self._ensure_visible(prv)
                        self.app.play_ui_sfx("hover")
                elif event.key == pygame.K_PAGEDOWN:
                    nxt = min(len(filtered) - 1, cur_idx + 6)
                    self.selected_lesson_id = filtered[nxt].id
                    self._ensure_visible(nxt)
                elif event.key == pygame.K_PAGEUP:
                    prv = max(0, cur_idx - 6)
                    self.selected_lesson_id = filtered[prv].id
                    self._ensure_visible(prv)
                elif event.key == pygame.K_RETURN or (event.key == pygame.K_SPACE and not self._search_focused):
                    self._start_selected()
        elif event.type == pygame.MOUSEWHEEL:
            self._target_scroll = max(0.0, min(self._max_scroll(), self._target_scroll - event.y * 78.0))
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = event.pos
            if self._search_rect.collidepoint(pos):
                self._search_focused = True
                pygame.key.start_text_input()
                return
            self._search_focused = False
            for lid, rect in self._lesson_rects:
                if rect.collidepoint(pos):
                    if self.selected_lesson_id == lid:
                        self._start_selected()
                    else:
                        self.selected_lesson_id = lid
                        self.app.play_ui_sfx("click")
                    return
            for name, rect in self._btn_rects.items():
                if rect.collidepoint(pos):
                    self._on_button(name)
                    return

    def _on_button(self, name: str) -> None:
        if name == "back":
            self.app.play_ui_sfx("back")
            self.app.goto("menu")
        elif name == "play":
            self._start_selected()
        elif name == "cifra_import":
            self.app.play_ui_sfx("click")
            self.app.goto("cifra_import")
        elif name == "editor_new":
            self.app.play_ui_sfx("click")
            self.app.screens["editor"].open_new()
        elif name == "editor_edit":
            self.app.play_ui_sfx("click")
            sel = self.selected_lesson()
            self.app.screens["editor"].open_lesson(sel, as_copy=(sel.source == "builtin"))
        elif name == "pack_import":
            self.app.play_ui_sfx("click")
            if filedialog.dialogs_available():
                path = filedialog.pick_open_file("Importar música ou skin", [CHART_EXT, SKIN_EXT])
                if path:
                    self.app.import_files([str(path)])
            else:
                from guitar_learn.packs import scan_import_folder
                files = scan_import_folder()
                if files:
                    self.app.import_files([str(f) for f in files])
                else:
                    filedialog.open_folder(IMPORT_DIR)
                    self.app.toast(f"Coloque os arquivos em {IMPORT_DIR} (ou arraste para a janela).", "err", 5)
        elif name == "pack_export":
            self.app.play_ui_sfx("click")
            sel = self.selected_lesson()
            fname = f"{slugify(sel.title)}{CHART_EXT}"
            dest = None
            if filedialog.dialogs_available():
                dest = filedialog.pick_save_file("Exportar música", fname, CHART_EXT)
                if dest is None:
                    return
            try:
                self.app.toast(f"Exportada: {export_chart(sel, dest or (EXPORT_DIR / fname))}")
            except (PackError, OSError) as exc:
                self.app.toast(str(exc), "err")
        elif name == "delete_custom":
            sel = self.selected_lesson()
            if sel.source != "builtin" and delete_imported_lesson(sel.id):
                self.app.play_ui_sfx("back")
                self.app.reload_lessons()
                if not self._filtered_lessons():
                    self.active_tier = 0
        elif name.startswith("tier_"):
            self.app.play_ui_sfx("click")
            self.active_tier = int(name.split("_")[1])
            self.scroll_y = 0.0
            self._target_scroll = 0.0
            filt = self._filtered_lessons()
            if filt and all(ls.id != self.selected_lesson_id for ls in filt):
                self.selected_lesson_id = filt[0].id
        elif name == "mode_wait":
            self.app.play_ui_sfx("click")
            self.wait_mode = True
            self.app.settings.wait_mode_default = True
            self.app.settings.save()
        elif name == "mode_arcade":
            self.app.play_ui_sfx("click")
            self.wait_mode = False
            self.app.settings.wait_mode_default = False
            self.app.settings.save()
        elif name.startswith("speed_"):
            self.app.play_ui_sfx("click")
            self.speed = float(name.split("_")[1])
            self.app.settings.speed_multiplier = self.speed
            self.app.settings.save()
        elif name == "toggle_drums":
            self.app.play_ui_sfx("click")
            self.app.settings.backing_drums_enabled = not self.app.settings.backing_drums_enabled
            self.app.settings.save()
        elif name == "toggle_kb":
            self.app.play_ui_sfx("click")
            self.app.settings.keyboard_sim_mode = not self.app.settings.keyboard_sim_mode
            self.app.settings.save()
        elif name == "clear_search":
            self.app.play_ui_sfx("click")
            self.search_text = ""
            self._search_focused = False
            self.scroll_y = 0.0
            self._target_scroll = 0.0

    def _start_selected(self) -> None:
        self.app.play_ui_sfx("start")
        lesson = self.selected_lesson()
        self.app.start_lesson(lesson, wait_mode=self.wait_mode, speed=self.speed, return_to="songs")

    def update(self, dt: float) -> None:
        self._t += min(dt, 0.05)
        self.scroll_y += (self._target_scroll - self.scroll_y) * min(1.0, dt * 14.0)

    def draw(self, surf: pygame.Surface) -> None:
        w, h = surf.get_size()
        mouse = pygame.mouse.get_pos()
        self._btn_rects.clear()
        self._lesson_rects.clear()

        analysis = self.app.audio.get_analysis()
        self.app.backdrop.draw(surf, dim=True, energy=min(1.0, analysis.rms * 4.0))

        # Barra superior unificada
        total_stars = sum(r.best_stars for r in self.app.progress.records.values())
        max_stars = len(self.app.lessons) * 3
        r_back = draw_arcade_header(
            surf,
            w,
            "SELEÇÃO DE MÚSICAS",
            f"{len(self.app.lessons)} faixas disponíveis  •  Estrelas: {total_stars}/{max_stars}  •  Duplo clique ou ENTER para tocar",
            mouse,
            back_label="MENU",
            accent=COLOR_ACCENT,
        )
        self._btn_rects["back"] = r_back

        # Botões utilitários no topo direito
        r_imp = pygame.Rect(w - 134, 15, 116, 38)
        r_new = pygame.Rect(r_imp.left - 132, 15, 124, 38)
        r_cif = pygame.Rect(r_new.left - 146, 15, 138, 38)
        draw_arcade_button(surf, r_cif, "CIFRA CLUB", mouse, accent=COLOR_MAGENTA, filled=True, font_size=14, icon="plus", cut=7)
        draw_arcade_button(surf, r_new, "CRIAR FASE", mouse, accent=COLOR_ACCENT_2, font_size=14, icon="editor", cut=7)
        draw_arcade_button(surf, r_imp, "IMPORTAR", mouse, accent=COLOR_ACCENT, font_size=14, icon="import", cut=7)
        self._btn_rects["cifra_import"] = r_cif
        self._btn_rects["editor_new"] = r_new
        self._btn_rects["pack_import"] = r_imp

        # Mini medidor de mic ao lado dos botões se houver espaço
        if r_cif.left > 560:
            mic_w = min(195, r_cif.left - 440)
            mic_r = pygame.Rect(r_cif.left - mic_w - 12, 18, mic_w, 32)
            mic_lbl = f"{analysis.note_name}" if (analysis.is_musical and analysis.note_name) else "Mic Pronto"
            draw_mic_meter(
                surf, mic_r, analysis.rms, analysis.effective_gate, self.app.audio.mic_ok,
                mic_lbl, is_musical=analysis.is_musical if analysis.is_active else None, is_pluck=analysis.onset_detected,
            )

        # Coluna esquerda: Filtros + Lista arcade de faixas com capas
        list_x = 22
        list_y = 82
        list_w = int(w * 0.55) - 28
        list_h = h - list_y - 18

        tabs = [
            (0, "TODAS", COLOR_ACCENT),
            (1, "DEDILHADO", COLOR_SUCCESS),
            (2, "RIFFS", COLOR_WARNING),
            (3, "ACORDES", COLOR_ACCENT_2),
            (4, "MÚSICAS", COLOR_MAGENTA),
            (5, "COMUNIDADE", COLOR_DANGER),
        ]
        tab_gap = 6
        tab_w = (list_w - tab_gap * (len(tabs) - 1)) // len(tabs)
        for i, (tid, tlabel, tcol) in enumerate(tabs):
            tr = pygame.Rect(list_x + i * (tab_w + tab_gap), list_y, tab_w, 34)
            is_act = self.active_tier == tid
            draw_arcade_button(surf, tr, tlabel, mouse, accent=tcol, filled=is_act, font_size=12, style="display", cut=6)
            self._btn_rects[f"tier_{tid}"] = tr

        # Barra de busca rápida (encontre Titanic, Michael Jackson, Nirvana, Queen... em 1 segundo!)
        filtered = self._filtered_lessons()
        search_y = list_y + 40
        clr_w = 68 if self.search_text else 0
        self._search_rect = pygame.Rect(list_x, search_y, list_w - (clr_w + 6 if clr_w else 0), 30)
        draw_arcade_panel(
            surf,
            self._search_rect,
            bg=(10, 12, 22),
            border=COLOR_ACCENT if self._search_focused else (46, 54, 86),
            cut=6,
            border_width=2 if self._search_focused else 1,
            alpha=248,
        )
        if self.search_text:
            cur = "|" if (self._search_focused and int(self._t * 2) % 2 == 0) else ""
            draw_text(surf, f"BUSCA: {self.search_text}{cur}", (self._search_rect.left + 12, self._search_rect.centery), size=13, color=COLOR_TEXT, bold=True, align="midleft", style="mono")
            r_clr = pygame.Rect(self._search_rect.right + 6, search_y, clr_w, 30)
            draw_arcade_button(surf, r_clr, "LIMPAR", mouse, accent=COLOR_DANGER, font_size=11, cut=5)
            self._btn_rects["clear_search"] = r_clr
        else:
            ph = "Buscar música ou artista (ex: Titanic, Michael Jackson, Queen...)  [/]"
            draw_text(surf, ph, (self._search_rect.left + 12, self._search_rect.centery), size=12, color=COLOR_TEXT_DIM, align="midleft", style="ui")
        draw_text(surf, f"{len(filtered)} faixas", (self._search_rect.right - 12, self._search_rect.centery), size=11, color=COLOR_ACCENT, bold=True, align="midright", style="mono")

        clip_rect = pygame.Rect(list_x, search_y + 38, list_w, list_h - 78)
        self._view_h = clip_rect.height
        prev_clip = surf.get_clip()
        surf.set_clip(clip_rect)

        if not filtered and self.active_tier == 5 and not self.search_text:
            surf.set_clip(prev_clip)
            empty_box = pygame.Rect(clip_rect.left, clip_rect.top + 18, clip_rect.width, 174)
            draw_arcade_panel(surf, empty_box, bg=COLOR_PANEL, border=COLOR_MAGENTA, cut=12, border_width=2, accent_edge="top", accent_color=COLOR_MAGENTA)
            draw_text(surf, "NENHUMA MÚSICA IMPORTADA AINDA", (empty_box.centerx, empty_box.top + 38), size=20, color=COLOR_MAGENTA, bold=True, align="center", style="display")
            draw_text(surf, "Importe cifras do Cifra Club, arquivos .vfchart ou crie sua própria fase no Editor.", (empty_box.centerx, empty_box.top + 74), size=13, color=COLOR_TEXT_DIM, align="center")
            r_cta = pygame.Rect(empty_box.centerx - 125, empty_box.top + 108, 250, 42)
            draw_arcade_button(surf, r_cta, "IMPORTAR DO CIFRA CLUB", mouse, accent=COLOR_MAGENTA, filled=True, font_size=15, icon="plus")
            self._btn_rects["cifra_import"] = r_cta

        selected_lesson = self.selected_lesson()
        sprites = get_sprites()
        hovered_lid = ""

        for idx, lesson in enumerate(filtered):
            cy = int(clip_rect.top + idx * (self.ROW_H + self.ROW_GAP) - self.scroll_y)
            card_rect = pygame.Rect(clip_rect.left, cy, clip_rect.width - 8, self.ROW_H)
            if card_rect.bottom < clip_rect.top or card_rect.top > clip_rect.bottom:
                continue

            is_sel = lesson.id == selected_lesson.id
            hovered = card_rect.collidepoint(mouse) and clip_rect.collidepoint(mouse)
            if hovered:
                hovered_lid = lesson.id

            # Destaque luminoso especial na música selecionada
            if is_sel:
                draw_rect = card_rect.move(6, 0)
                draw_rect.width -= 6
                bg = (26, 30, 56)
                border = COLOR_ACCENT
            elif hovered:
                draw_rect = card_rect.move(3, 0)
                draw_rect.width -= 3
                bg = (22, 26, 44)
                border = COLOR_ACCENT_2
            else:
                draw_rect = card_rect
                bg = (14, 17, 29)
                border = (40, 46, 74)

            draw_arcade_panel(
                surf,
                draw_rect,
                bg=bg,
                border=border,
                cut=9,
                border_width=2 if is_sel else 1,
                accent_edge="left" if is_sel else None,
                accent_color=COLOR_MAGENTA if is_sel else COLOR_ACCENT,
                alpha=246,
            )

            # Varredura de brilho controlada apenas no item selecionado
            if is_sel:
                glint_p = (self._t * 0.65) % 1.6
                if glint_p < 1.0:
                    gx = int(draw_rect.left + glint_p * draw_rect.width)
                    ov = pygame.Surface(draw_rect.size, pygame.SRCALPHA)
                    lx = gx - draw_rect.left
                    pygame.draw.polygon(ov, (*COLOR_ACCENT, 26), [(lx - 18, 0), (lx + 18, 0), (lx - 4, draw_rect.height), (lx - 40, draw_rect.height)])
                    surf.blit(ov, draw_rect.topleft)

            # Mini capa da música (58x58) com moldura neon
            cov_r = pygame.Rect(draw_rect.left + 12, draw_rect.top + 12, 58, 58)
            cov_spr = sprites.get_ui_scaled(cover_key_for_lesson(lesson), cov_r.width, cov_r.height)
            if cov_spr is not None:
                surf.blit(cov_spr, cov_r)
            else:
                pygame.draw.rect(surf, COLOR_BG_ALT, cov_r)
            pygame.draw.rect(surf, COLOR_ACCENT if is_sel else (62, 70, 106), cov_r, 2 if is_sel else 1)

            # Modo badge compacto no topo esquerdo da capa
            b_txt, b_col = self._mode_badge(lesson)
            tx = cov_r.right + 14
            # Título & Artista
            title_s = lesson.title if len(lesson.title) <= 30 else lesson.title[:28] + "..."
            draw_text(surf, title_s, (tx, draw_rect.top + 10), size=19, color=COLOR_TEXT if is_sel else (228, 232, 248), bold=True, style="display")
            art_s = lesson.artist or lesson.category
            draw_text(surf, art_s, (tx, draw_rect.top + 33), size=13, color=COLOR_ACCENT if is_sel else COLOR_TEXT_DIM, bold=is_sel)

            # Linha inferior: Badge de modo + Dificuldade + BPM
            tag_r = pygame.Rect(tx, draw_rect.top + 54, 72, 18)
            pygame.draw.rect(surf, (18, 22, 38), tag_r)
            pygame.draw.rect(surf, b_col, tag_r, 1)
            draw_text(surf, b_txt, tag_r.center, size=10, color=b_col, bold=True, align="center", style="mono")

            draw_difficulty_pips(surf, (tag_r.right + 10, draw_rect.top + 53), lesson.difficulty, show_label=False)
            bpm_txt = f"{int(lesson.bpm)} BPM"
            draw_text(surf, bpm_txt, (tag_r.right + 62, draw_rect.top + 55), size=11, color=COLOR_TEXT_DIM, bold=True, style="mono")

            # Direita da faixa: Rank + Estrelas + Recorde Pessoal
            rec = self.app.progress.records.get(lesson.id)
            rank = rec.best_rank if (rec and rec.plays > 0) else ""
            if not rank and rec and rec.plays > 0:
                rank = compute_arcade_rank(rec.best_accuracy)
            draw_rank_badge(surf, (draw_rect.right - 34, draw_rect.centery), rank, size=38, pulse=math.sin(self._t * 4.0) if is_sel and rank else 0.0)

            stars = rec.best_stars if rec else 0
            draw_stars(surf, draw_rect.right - 98, draw_rect.top + 26, stars, size=15, spacing=19)
            if rec and rec.plays > 0:
                score_s = f"{rec.best_score:,}".replace(",", ".") + " PTS"
                draw_text(surf, score_s, (draw_rect.right - 66, draw_rect.top + 48), size=12, color=COLOR_WARNING, bold=True, align="topright", style="mono")
            else:
                dur_s = lesson.duration_seconds(self.speed)
                dur_txt = f"{int(dur_s // 60)}:{int(dur_s % 60):02d}"
                draw_text(surf, dur_txt, (draw_rect.right - 66, draw_rect.top + 48), size=12, color=COLOR_TEXT_DIM, align="topright", style="mono")

            self._lesson_rects.append((lesson.id, draw_rect))

        if hovered_lid and hovered_lid != self._last_hover_id:
            self.app.play_ui_sfx("hover")
        self._last_hover_id = hovered_lid

        # Mini barra de rolagem lateral
        max_sc = self._max_scroll()
        if max_sc > 0:
            sb_x = clip_rect.right - 4
            pygame.draw.rect(surf, (24, 28, 46), (sb_x, clip_rect.top, 4, clip_rect.height))
            thumb_h = max(36, int(clip_rect.height * (clip_rect.height / (clip_rect.height + max_sc))))
            thumb_y = int(clip_rect.top + (self.scroll_y / max_sc) * (clip_rect.height - thumb_h))
            pygame.draw.rect(surf, COLOR_ACCENT, (sb_x, thumb_y, 4, thumb_h))

        surf.set_clip(prev_clip)

        # Coluna direita: Palco de Prévia Visual da Música Selecionada + Deck de Lançamento
        self._draw_preview_panel(surf, w, h, list_x + list_w + 18, list_y, selected_lesson, mouse)

    def _draw_preview_panel(
        self,
        surf: pygame.Surface,
        w: int,
        h: int,
        px: int,
        py: int,
        lesson: Lesson,
        mouse: Tuple[int, int],
    ) -> None:
        pw = w - px - 22
        ph = h - py - 18
        panel = pygame.Rect(px, py, pw, ph)
        draw_arcade_panel(surf, panel, bg=(14, 17, 30), border=COLOR_ACCENT, cut=14, border_width=2, accent_edge="top", accent_color=COLOR_ACCENT, alpha=246)

        ix = panel.left + 20
        iy = panel.top + 18
        inner_w = panel.width - 40

        # Cabeçalho da música selecionada: Capa grande + pulso no BPM + Metadados
        beat_phase = (self._t * (lesson.bpm * self.speed / 60.0)) % 1.0
        beat_kick = max(0.0, 1.0 - beat_phase * 4.0)

        cov_sz = 104
        cov_r = pygame.Rect(ix, iy, cov_sz, cov_sz)
        # Borda pulsante sincronizada ao BPM real da música!
        if beat_kick > 0.05:
            halo = cov_r.inflate(int(6 * beat_kick), int(6 * beat_kick))
            pygame.draw.rect(surf, COLOR_MAGENTA, halo, 2)
        cov_spr = get_sprites().get_ui_scaled(cover_key_for_lesson(lesson), cov_sz, cov_sz)
        if cov_spr is not None:
            surf.blit(cov_spr, cov_r)
        pygame.draw.rect(surf, COLOR_ACCENT, cov_r, 2)

        tx = cov_r.right + 16
        b_txt, b_col = self._mode_badge(lesson)
        draw_text(surf, b_txt, (tx, iy), size=12, color=b_col, bold=True, style="mono")
        if lesson.source != "builtin":
            r_del = pygame.Rect(panel.right - 92, iy - 2, 72, 24)
            draw_arcade_button(surf, r_del, "EXCLUIR", mouse, accent=COLOR_DANGER, font_size=11, cut=5)
            self._btn_rects["delete_custom"] = r_del

        title_max = max(14, (panel.right - tx - 22) // 12)
        t_disp = lesson.title if len(lesson.title) <= title_max else lesson.title[:title_max - 2] + "..."
        draw_text(surf, t_disp, (tx, iy + 18), size=25, color=COLOR_TEXT, bold=True, style="display", shadow=True)
        draw_text(surf, lesson.artist or lesson.category, (tx, iy + 48), size=15, color=COLOR_ACCENT, bold=True)

        draw_difficulty_pips(surf, (tx, iy + 74), lesson.difficulty, show_label=True)
        dur_s = lesson.duration_seconds(self.speed)
        dur_txt = f"{int(dur_s // 60)}:{int(dur_s % 60):02d}"
        meta_txt = f"{int(lesson.bpm * self.speed)} BPM  •  {dur_txt}  •  {len(lesson.events)} notas"
        draw_text(surf, meta_txt, (tx, iy + 96), size=12, color=COLOR_TEXT_DIM, style="mono")

        # Prévia Visual da Pista (mapa real das notas/acordes da música com scanner no BPM!)
        prev_y = cov_r.bottom + 18
        draw_text(surf, "PRÉVIA VISUAL DA PARTITURA", (ix, prev_y), size=11, color=COLOR_ACCENT, bold=True, style="mono")
        prev_r = pygame.Rect(ix, prev_y + 18, inner_w, 66)
        self._draw_chart_preview(surf, prev_r, lesson)

        # Painel de Recorde Pessoal vs Pontuação Máxima
        rec_y = prev_r.bottom + 14
        rec_r = pygame.Rect(ix, rec_y, inner_w, 74)
        draw_arcade_panel(surf, rec_r, bg=(10, 12, 22), border=(46, 54, 86), cut=8, alpha=250)

        rec = self.app.progress.records.get(lesson.id)
        max_pts = compute_max_possible_score(len(lesson.events))
        best_pts = rec.best_score if rec else 0
        best_acc = rec.best_accuracy if rec else 0.0
        best_rank = (rec.best_rank or compute_arcade_rank(best_acc)) if (rec and rec.plays > 0) else ""

        draw_rank_badge(surf, (rec_r.left + 38, rec_r.centery), best_rank, size=48, pulse=beat_kick if best_rank else 0.0)
        mx = rec_r.left + 80
        col_w = (rec_r.right - mx - 14) // 3
        stats = [
            ("RECORDE PESSOAL", f"{best_pts:,}".replace(",", ".") if best_pts > 0 else "---", COLOR_WARNING),
            ("PONTUAÇÃO MÁXIMA", f"{max_pts:,}".replace(",", "."), COLOR_ACCENT),
            ("MELHOR PRECISÃO", f"{best_acc:.1f}%" if (rec and rec.plays > 0) else "---", COLOR_SUCCESS),
        ]
        for i, (slbl, sval, scol) in enumerate(stats):
            sx = mx + i * col_w
            draw_text(surf, slbl, (sx, rec_r.top + 13), size=10, color=COLOR_TEXT_DIM, bold=True, style="mono")
            draw_text(surf, sval, (sx, rec_r.top + 31), size=19, color=scol, bold=True, style="arcade")

        # Barra fina de domínio da pontuação máxima na base do card de recorde
        if max_pts > 0:
            ratio = min(1.0, best_pts / max_pts)
            bar_r = pygame.Rect(mx, rec_r.bottom - 10, rec_r.right - mx - 14, 4)
            pygame.draw.rect(surf, (24, 28, 46), bar_r)
            if ratio > 0:
                pygame.draw.rect(surf, COLOR_MAGENTA if ratio > 0.85 else COLOR_ACCENT, (bar_r.left, bar_r.top, int(bar_r.width * ratio), bar_r.height))

        # Divisor estilo amplificador
        div_y = rec_r.bottom + 14
        draw_amp_divider(surf, ix, panel.right - 20, div_y, accent=COLOR_ACCENT_2)

        # Controles de Modo e Velocidade
        ctl_y = div_y + 12
        draw_text(surf, "MODO DE JOGO", (ix, ctl_y), size=11, color=COLOR_TEXT_DIM, bold=True, style="mono")
        half_w = (inner_w - 10) // 2
        r_arc = pygame.Rect(ix, ctl_y + 18, half_w, 38)
        r_wait = pygame.Rect(ix + half_w + 10, ctl_y + 18, half_w, 38)
        draw_arcade_button(surf, r_arc, "ARCADE (RITMO)", mouse, accent=COLOR_ACCENT, filled=not self.wait_mode, font_size=14, icon="lightning", cut=7)
        draw_arcade_button(surf, r_wait, "TREINO (ESPERA)", mouse, accent=COLOR_SUCCESS, filled=self.wait_mode, font_size=14, icon="check", cut=7)
        self._btn_rects["mode_arcade"] = r_arc
        self._btn_rects["mode_wait"] = r_wait

        spd_y = r_arc.bottom + 12
        draw_text(surf, "VELOCIDADE", (ix, spd_y), size=11, color=COLOR_TEXT_DIM, bold=True, style="mono")
        sw = (inner_w - 16) // 3
        for i, (val, lbl) in enumerate([(0.5, "50% LENTO"), (0.75, "75% MÉDIO"), (1.0, "100% REAL")]):
            sr = pygame.Rect(ix + i * (sw + 8), spd_y + 18, sw, 32)
            draw_arcade_button(surf, sr, lbl, mouse, accent=COLOR_ACCENT_2, filled=(abs(self.speed - val) < 0.01), font_size=12, cut=6)
            self._btn_rects[f"speed_{val}"] = sr

        # Toggles + Ações de comunidade
        tog_y = spd_y + 60
        qw = (inner_w - 16) // 4
        r_drums = pygame.Rect(ix, tog_y, qw, 30)
        r_kb = pygame.Rect(ix + qw + 6, tog_y, qw, 30)
        r_edit = pygame.Rect(ix + 2 * (qw + 6), tog_y, qw, 30)
        r_exp = pygame.Rect(ix + 3 * (qw + 6), tog_y, inner_w - 3 * (qw + 6), 30)
        draw_arcade_button(surf, r_drums, f"BAT: {'ON' if self.app.settings.backing_drums_enabled else 'OFF'}", mouse, accent=COLOR_ACCENT_2, filled=self.app.settings.backing_drums_enabled, font_size=11, cut=5)
        draw_arcade_button(surf, r_kb, f"TECL: {'ON' if self.app.settings.keyboard_sim_mode else 'OFF'}", mouse, accent=COLOR_ACCENT, filled=self.app.settings.keyboard_sim_mode, font_size=11, cut=5)
        draw_arcade_button(surf, r_edit, "EDITAR", mouse, accent=COLOR_TEXT_DIM, font_size=11, cut=5)
        draw_arcade_button(surf, r_exp, "EXPORTAR", mouse, accent=COLOR_WARNING, font_size=11, cut=5)
        self._btn_rects.update({"toggle_drums": r_drums, "toggle_kb": r_kb, "editor_edit": r_edit, "pack_export": r_exp})

        # Botão Hero de Lançamento TOCAR MÚSICA
        r_play = pygame.Rect(ix, panel.bottom - 72, inner_w, 54)
        draw_arcade_button(
            surf,
            r_play,
            "TOCAR MÚSICA",
            mouse,
            accent=COLOR_ACCENT,
            filled=True,
            font_size=22,
            icon="play",
            style="arcade",
            cut=12,
        )
        # Friso magenta na base do botão jogar para assinatura visual forte
        pygame.draw.line(surf, COLOR_MAGENTA, (r_play.left + 14, r_play.bottom - 3), (r_play.right - 14, r_play.bottom - 3), 3)
        self._btn_rects["play"] = r_play

    def _draw_chart_preview(self, surf: pygame.Surface, rect: pygame.Rect, lesson: Lesson) -> None:
        """Miniatura visual da partitura real (6 cordas + blocos de acordes + scanner animado no BPM)."""
        draw_arcade_panel(surf, rect, bg=(8, 10, 18), border=(44, 52, 84), cut=7, alpha=250)
        pad_x, pad_y = 10, 8
        inner = rect.inflate(-pad_x * 2, -pad_y * 2)

        # 6 linhas das cordas
        for s in range(6):
            sy = int(inner.bottom - (s / 5.0) * inner.height)
            pygame.draw.line(surf, (28, 34, 56), (inner.left, sy), (inner.right, sy), 1)

        events = lesson.events
        if events:
            # Mostra os primeiros 32 compassos/tempos para visualização nítida
            span = max(16.0, min(64.0, events[-1].beat + 4.0))
            for ev in events:
                if ev.beat > span:
                    break
                fx = inner.left + int((ev.beat / span) * inner.width)
                if ev.kind == "chord":
                    pygame.draw.line(surf, COLOR_ACCENT_2, (fx, inner.top + 1), (fx, inner.bottom - 1), 3)
                    pygame.draw.circle(surf, COLOR_MAGENTA, (fx, inner.centery), 3)
                else:
                    sy = int(inner.bottom - (ev.string_idx / 5.0) * inner.height)
                    col = STRING_COLORS[max(0, min(5, ev.string_idx))]
                    pygame.draw.circle(surf, col, (fx, sy), 3)

        # Scanner luminoso deslizando no ritmo da música selecionada
        scan_frac = (self._t * (lesson.bpm / 60.0) / 16.0) % 1.0
        sx = inner.left + int(scan_frac * inner.width)
        pygame.draw.line(surf, COLOR_ACCENT, (sx, rect.top + 3), (sx, rect.bottom - 3), 2)

    @staticmethod
    def _mode_badge(lesson: Lesson) -> Tuple[str, Tuple[int, int, int]]:
        if lesson.source == "imported":
            return "CIFRA CLUB", COLOR_WARNING
        if lesson.source in ("created", "pack"):
            return "COMUNIDADE", COLOR_WARNING
        if lesson.mode == "mixed":
            return "HÍBRIDO", COLOR_MAGENTA
        if lesson.category == "Dedilhado":
            return "DEDILHADO", COLOR_SUCCESS
        if lesson.category == "Riffs":
            return "RIFFS", COLOR_ACCENT
        return "ACORDES", COLOR_ACCENT_2
