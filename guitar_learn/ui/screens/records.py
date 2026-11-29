"""Tela de Recordes / Hall da Fama Arcade — estatísticas globais, classificação S/A/B/C/D e ranking por música."""
from __future__ import annotations

from typing import Dict, List, Tuple
import pygame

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
    LessonRecord,
    compute_arcade_rank,
    compute_max_possible_score,
)
from guitar_learn.music.lessons import Lesson
from guitar_learn.ui.assets import cover_key_for_lesson, get_sprites
from guitar_learn.ui.theme import (
    draw_amp_divider,
    draw_arcade_button,
    draw_arcade_header,
    draw_arcade_panel,
    draw_rank_badge,
    draw_stars,
    draw_text,
)


class RecordsScreen:
    """Painel arcade de recordes pessoais, pontuação total, estrelas e acesso rápido para bater recordes."""

    ROW_H = 66
    ROW_GAP = 8

    def __init__(self, app) -> None:
        self.app = app
        self.filter_mode: str = "played"  # "played", "all", "top"
        self.scroll_y: float = 0.0
        self._target_scroll: float = 0.0
        self._btn_rects: Dict[str, pygame.Rect] = {}
        self._play_rects: List[Tuple[Lesson, pygame.Rect]] = []

    def on_enter(self) -> None:
        self.scroll_y = 0.0
        self._target_scroll = 0.0
        # Se o jogador ainda não jogou nenhuma música, abre em "all" para mostrar os alvos
        has_played = any(r.plays > 0 for r in self.app.progress.records.values())
        self.filter_mode = "played" if has_played else "all"

    def _rows(self) -> List[Tuple[Lesson, LessonRecord]]:
        items: List[Tuple[Lesson, LessonRecord]] = []
        for ls in self.app.lessons:
            rec = self.app.progress.records.get(ls.id, LessonRecord())
            if self.filter_mode == "played" and rec.plays == 0:
                continue
            if self.filter_mode == "top" and (rec.plays == 0 or (rec.best_rank or compute_arcade_rank(rec.best_accuracy)) not in ("S", "A")):
                continue
            items.append((ls, rec))
        items.sort(key=lambda pair: (pair[1].best_score, pair[1].best_accuracy, pair[1].plays), reverse=True)
        return items

    def _max_scroll(self) -> float:
        return float(max(0, len(self._rows()) * (self.ROW_H + self.ROW_GAP) - 370))

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.app.play_ui_sfx("back")
                self.app.goto("menu")
        elif event.type == pygame.MOUSEWHEEL:
            self._target_scroll = max(0.0, min(self._max_scroll(), self._target_scroll - event.y * 54.0))
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = event.pos
            for lesson, rect in self._play_rects:
                if rect.collidepoint(pos):
                    self.app.play_ui_sfx("start")
                    self.app.screens["songs"].selected_lesson_id = lesson.id
                    self.app.start_lesson(
                        lesson,
                        wait_mode=self.app.settings.wait_mode_default,
                        speed=self.app.settings.speed_multiplier,
                        return_to="records",
                    )
                    return
            for name, rect in self._btn_rects.items():
                if rect.collidepoint(pos):
                    if name == "back":
                        self.app.play_ui_sfx("back")
                        self.app.goto("menu")
                    elif name == "goto_songs":
                        self.app.play_ui_sfx("click")
                        self.app.goto("songs")
                    elif name.startswith("flt_"):
                        self.app.play_ui_sfx("click")
                        self.filter_mode = name[4:]
                        self.scroll_y = 0.0
                        self._target_scroll = 0.0
                    return

    def update(self, dt: float) -> None:
        self.scroll_y += (self._target_scroll - self.scroll_y) * min(1.0, dt * 14.0)

    def draw(self, surf: pygame.Surface) -> None:
        w, h = surf.get_size()
        mouse = pygame.mouse.get_pos()
        self._btn_rects.clear()
        self._play_rects.clear()

        self.app.backdrop.draw(surf, dim=True, energy=0.15)
        r_back = draw_arcade_header(
            surf,
            w,
            "RECORDES & HALL DA FAMA",
            "Seus melhores desempenhos, pontuação acumulada e classificação arcade em cada música",
            mouse,
            back_label="MENU",
            accent=COLOR_WARNING,
        )
        self._btn_rects["back"] = r_back

        r_songs = pygame.Rect(w - 178, 15, 160, 38)
        draw_arcade_button(surf, r_songs, "VER MÚSICAS", mouse, accent=COLOR_ACCENT, filled=True, font_size=14, icon="music", cut=7)
        self._btn_rects["goto_songs"] = r_songs

        # Faixa superior de carreira (4 módulos estilo console arcade)
        recs = list(self.app.progress.records.values())
        played_recs = [r for r in recs if r.plays > 0]
        total_score = sum(r.best_score for r in recs)
        total_stars = sum(r.best_stars for r in recs)
        max_stars = len(self.app.lessons) * 3
        best_combo = max((r.best_combo for r in recs), default=0)
        avg_acc = (sum(r.best_accuracy for r in played_recs) / len(played_recs)) if played_recs else 0.0
        overall_rank = compute_arcade_rank(avg_acc) if played_recs else ""

        top_y = 84
        pad = 24
        gap = 14
        card_w = (w - pad * 2 - gap * 3) // 4
        cards = [
            ("CLASSIFICAÇÃO GERAL", overall_rank or "--", f"Precisão média: {avg_acc:.0f}%", COLOR_WARNING, True),
            ("PONTUAÇÃO TOTAL", f"{total_score:,}".replace(",", "."), f"{len(played_recs)}/{len(self.app.lessons)} músicas jogadas", COLOR_ACCENT, False),
            ("ESTRELAS", f"{total_stars} / {max_stars}", f"{int((total_stars / max(1, max_stars)) * 100)}% da campanha", COLOR_ACCENT_2, False),
            ("MELHOR COMBO", f"{best_combo}x" if best_combo > 0 else "--", f"{sum(r.plays for r in recs)} partidas totais", COLOR_MAGENTA, False),
        ]
        for i, (title, big_val, sub, col, is_rank) in enumerate(cards):
            cr = pygame.Rect(pad + i * (card_w + gap), top_y, card_w, 94)
            draw_arcade_panel(surf, cr, bg=(14, 17, 30), border=col, cut=10, border_width=1, accent_edge="top", accent_color=col, alpha=246)
            draw_text(surf, title, (cr.left + 16, cr.top + 12), size=11, color=COLOR_TEXT_DIM, bold=True, style="mono")
            if is_rank:
                draw_rank_badge(surf, (cr.right - 44, cr.centery + 4), overall_rank, size=50)
                draw_text(surf, f"RANK {overall_rank}" if overall_rank else "SEM RANK", (cr.left + 16, cr.top + 34), size=24, color=col, bold=True, style="arcade")
            else:
                draw_text(surf, big_val, (cr.left + 16, cr.top + 32), size=28, color=col, bold=True, style="arcade")
            draw_text(surf, sub, (cr.left + 16, cr.bottom - 22), size=12, color=COLOR_TEXT_DIM)

        # Filtros da tabela
        fy = top_y + 110
        draw_amp_divider(surf, pad, w - pad, fy, accent=COLOR_ACCENT)
        tab_y = fy + 12
        filters = [
            ("played", "JOGADAS", COLOR_ACCENT),
            ("all", "TODAS AS MÚSICAS", COLOR_ACCENT_2),
            ("top", "APENAS RANK S / A", COLOR_WARNING),
        ]
        fx = pad
        for fid, flbl, fcol in filters:
            fr = pygame.Rect(fx, tab_y, 172, 34)
            draw_arcade_button(surf, fr, flbl, mouse, accent=fcol, filled=(self.filter_mode == fid), font_size=13, cut=6)
            self._btn_rects[f"flt_{fid}"] = fr
            fx += 182

        # Lista de recordes
        list_rect = pygame.Rect(pad, tab_y + 44, w - pad * 2, h - (tab_y + 62))
        prev_clip = surf.get_clip()
        surf.set_clip(list_rect)

        rows = self._rows()
        if not rows:
            surf.set_clip(prev_clip)
            empty = pygame.Rect(list_rect.left, list_rect.top + 18, list_rect.width, 150)
            draw_arcade_panel(surf, empty, bg=COLOR_PANEL, border=COLOR_ACCENT_2, cut=12, border_width=1)
            draw_text(surf, "NENHUM RECORDE NESTA CATEGORIA AINDA", (empty.centerx, empty.top + 44), size=20, color=COLOR_TEXT, bold=True, align="center", style="display")
            draw_text(surf, "Toque qualquer música para registrar seu primeiro rank arcade (S, A, B, C ou D)!", (empty.centerx, empty.top + 84), size=14, color=COLOR_TEXT_DIM, align="center")
            return

        sprites = get_sprites()
        for idx, (lesson, rec) in enumerate(rows):
            ry = int(list_rect.top + idx * (self.ROW_H + self.ROW_GAP) - self.scroll_y)
            rr = pygame.Rect(list_rect.left, ry, list_rect.width - 8, self.ROW_H)
            if rr.bottom < list_rect.top or rr.top > list_rect.bottom:
                continue

            played = rec.plays > 0
            rank = (rec.best_rank or compute_arcade_rank(rec.best_accuracy)) if played else ""
            border_col = COLOR_WARNING if rank == "S" else (COLOR_ACCENT if rank == "A" else COLOR_BORDER)
            draw_arcade_panel(surf, rr, bg=(16, 19, 34) if played else (12, 14, 24), border=border_col, cut=8, border_width=1, alpha=245)

            # Posição + Capa + Rank
            pos_col = COLOR_WARNING if idx == 0 and played else (COLOR_ACCENT if idx < 3 and played else COLOR_TEXT_DIM)
            draw_text(surf, f"#{idx + 1}", (rr.left + 24, rr.centery), size=18, color=pos_col, bold=True, align="center", style="arcade")

            cov_r = pygame.Rect(rr.left + 48, rr.top + 10, 46, 46)
            cov = sprites.get_ui_scaled(cover_key_for_lesson(lesson), 46, 46)
            if cov is not None:
                surf.blit(cov, cov_r)
            pygame.draw.rect(surf, border_col, cov_r, 1)

            draw_rank_badge(surf, (cov_r.right + 30, rr.centery), rank, size=38)

            tx = cov_r.right + 62
            draw_text(surf, lesson.title, (tx, rr.top + 13), size=18, color=COLOR_TEXT, bold=True, style="display")
            art_s = f"{lesson.artist or lesson.category}  •  {int(lesson.bpm)} BPM  •  {rec.plays}x jogada"
            draw_text(surf, art_s, (tx, rr.top + 38), size=12, color=COLOR_TEXT_DIM)

            # Pontuação / Máximo + Precisão + Combo + Estrelas + Botão Tocar
            max_pts = compute_max_possible_score(len(lesson.events))
            right_x = rr.right - 122
            score_txt = f"{rec.best_score:,}".replace(",", ".") if played else "---"
            draw_text(surf, score_txt, (right_x - 190, rr.top + 12), size=19, color=COLOR_WARNING if played else COLOR_TEXT_DIM, bold=True, align="topright", style="arcade")
            draw_text(surf, f"/ {max_pts:,}".replace(",", "."), (right_x - 190, rr.top + 39), size=11, color=COLOR_TEXT_DIM, align="topright", style="mono")

            acc_txt = f"{rec.best_accuracy:.1f}%" if played else "--"
            combo_txt = f"Combo {rec.best_combo}x" if rec.best_combo > 0 else "--"
            draw_text(surf, acc_txt, (right_x - 95, rr.top + 14), size=15, color=COLOR_SUCCESS if played else COLOR_TEXT_DIM, bold=True, align="topright", style="mono")
            draw_text(surf, combo_txt, (right_x - 95, rr.top + 38), size=11, color=COLOR_MAGENTA if rec.best_combo >= 10 else COLOR_TEXT_DIM, align="topright", style="mono")

            draw_stars(surf, right_x - 42, rr.centery, rec.best_stars, size=15, spacing=18)

            r_go = pygame.Rect(rr.right - 104, rr.top + 15, 90, 36)
            draw_arcade_button(surf, r_go, "TOCAR", mouse, accent=COLOR_ACCENT, filled=False, font_size=13, icon="play", cut=6)
            if list_rect.collidepoint(r_go.center):
                self._play_rects.append((lesson, r_go))

        surf.set_clip(prev_clip)
