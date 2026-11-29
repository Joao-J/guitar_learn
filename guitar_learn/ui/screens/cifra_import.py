"""Tela de Importação de Cifras e Tablaturas (Cifra Club, Letras, Ultimate Guitar e texto colado)."""
from __future__ import annotations

import threading
from typing import Dict, Optional, Tuple
import pygame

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
)
from guitar_learn.music.cifra_importer import (
    FetchedCifra,
    ParseSummary,
    fetch_cifra_from_url,
    parse_cifra_text,
    save_imported_lesson,
)
from guitar_learn.ui.theme import (
    draw_arcade_button,
    draw_arcade_header,
    draw_button,
    draw_rounded_panel,
    draw_text,
    get_font,
)


SAMPLE_CIFRA_CLUB = """Tom: G
[Intro]
e|---3---2---0-------0-------|
B|-----0---0---0---1---1-----|
G|---0-------0---0-------0---|
D|---------------------------|
A|---------------3-----------|
E|-3-------------------------|

[Primeira Parte]
G                D
Quando a noite cai sobre a cidade
Em               C
Pego o violão e começo a tocar
G                D
Cada acorde traz uma saudade
C                D
E o ritmo nunca vai parar

[Refrão]
G       D       Em      C
Toca o som, deixa a música fluir (2x)
G       D       C       D
No compasso certo até o fim
"""


def _read_clipboard_text() -> str:
    """Lê texto UTF-8 da área de transferência no Windows (pygame.scrap -> tkinter fallback)."""
    try:
        if hasattr(pygame, "scrap") and hasattr(pygame.scrap, "get_text"):
            txt = pygame.scrap.get_text()
            if txt:
                return txt
    except Exception:
        pass
    try:
        import tkinter as tk

        root = tk.Tk()
        root.withdraw()
        try:
            txt = root.clipboard_get()
        finally:
            root.destroy()
        return str(txt)
    except Exception:
        return ""


class CifraImportScreen:
    """Permite importar músicas por link do Cifra Club ou colando a cifra/tablatura diretamente."""

    def __init__(self, app) -> None:
        self.app = app
        self.url_text: str = ""
        self.title_text: str = ""
        self.artist_text: str = ""
        self.raw_cifra: str = ""
        self.bpm: float = 88.0
        self.beats_per_chord: float = 4.0
        self.import_mode: str = "auto"  # "auto", "chords", "tabs"

        self.active_field: str = "url"  # "url", "title", "artist"
        self.preview_scroll: int = 0
        self.status_msg: str = "Cole um link do Cifra Club ou copie a cifra no navegador e clique em 'Colar Cifra (Ctrl+V)'."
        self.status_color: Tuple[int, int, int] = COLOR_TEXT_DIM

        self._fetching: bool = False
        self._fetch_lock = threading.Lock()
        self._fetch_result: Optional[FetchedCifra] = None
        self._fetch_error: Optional[str] = None

        self._summary: Optional[ParseSummary] = None
        self._btn_rects: Dict[str, pygame.Rect] = {}
        self._field_rects: Dict[str, pygame.Rect] = {}
        self._cursor_t: float = 0.0

    def on_enter(self) -> None:
        pygame.key.start_text_input()
        self._reparse()

    def _reparse(self) -> None:
        if not self.raw_cifra.strip():
            self._summary = None
            return
        self._summary = parse_cifra_text(
            self.raw_cifra,
            title=self.title_text or "Música Importada",
            artist=self.artist_text or "Cifra Club",
            bpm=self.bpm,
            beats_per_chord=self.beats_per_chord,
            import_mode=self.import_mode,
            source_url=self.url_text.strip(),
        )

    def _start_fetch_url(self) -> None:
        url = self.url_text.strip()
        if not url:
            self.status_msg = "Digite ou cole primeiro o link do Cifra Club no campo de URL!"
            self.status_color = COLOR_WARNING
            return
        if self._fetching:
            return

        self._fetching = True
        self.status_msg = "Baixando cifra da internet... aguarde um instante."
        self.status_color = COLOR_ACCENT

        def _worker() -> None:
            try:
                res = fetch_cifra_from_url(url)
                with self._fetch_lock:
                    self._fetch_result = res
                    self._fetch_error = None
            except Exception as exc:
                with self._fetch_lock:
                    self._fetch_result = None
                    self._fetch_error = str(exc)

        threading.Thread(target=_worker, daemon=True).start()

    def _paste_into_field_or_cifra(self, force_cifra: bool = False) -> None:
        txt = _read_clipboard_text()
        if not txt or not txt.strip():
            self.status_msg = "Área de transferência vazia! Copie um link ou uma cifra (Ctrl+C) primeiro."
            self.status_color = COLOR_WARNING
            return

        clean = txt.strip()
        # Se for uma URL única e não forçou cifra, coloca no campo URL automaticamente!
        if (
            not force_cifra
            and "\n" not in clean
            and (clean.startswith(("http://", "https://", "www.", "cifraclub.com")) or ".com" in clean[:40])
            and self.active_field == "url"
        ):
            self.url_text = clean[:260]
            self.status_msg = "Link colado! Clique em 'Baixar Link' para importar automaticamente."
            self.status_color = COLOR_SUCCESS
            return

        if not force_cifra and self.active_field in ("title", "artist") and "\n" not in clean and len(clean) <= 80:
            if self.active_field == "title":
                self.title_text = clean
            else:
                self.artist_text = clean
            self._reparse()
            return

        # Cola o texto completo da cifra/tablatura!
        self.raw_cifra = txt
        self.preview_scroll = 0
        if not self.title_text:
            self._guess_title_from_text(txt)
        self._reparse()
        if self._summary and self._summary.lesson.events:
            self.status_msg = (
                f"Cifra lida com sucesso! {self._summary.chord_count} acordes e "
                f"{self._summary.note_count} notas de tablatura detectadas."
            )
            self.status_color = COLOR_SUCCESS
        else:
            self.status_msg = "Texto colado, mas não encontrei acordes ou tablaturas válidas nele."
            self.status_color = COLOR_WARNING

    def _guess_title_from_text(self, txt: str) -> None:
        lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
        if not lines:
            return
        first = lines[0]
        if len(first) <= 60 and not first.startswith("[") and "|" not in first and ":" not in first:
            if " - " in first:
                p1, p2 = first.split(" - ", 1)
                self.title_text = p1.strip()
                if not self.artist_text:
                    self.artist_text = p2.strip()
            else:
                self.title_text = first

    def _save_current(self, play_now: bool = False) -> None:
        self._reparse()
        if self._summary is None or not self._summary.lesson.events:
            self.status_msg = "Adicione uma cifra ou baixe um link com acordes/tablaturas antes de salvar."
            self.status_color = COLOR_DANGER
            return

        lesson = self._summary.lesson
        save_imported_lesson(lesson)
        self.app.reload_lessons(select_id=lesson.id)
        self.status_msg = f"Música '{lesson.title}' salva na sua biblioteca!"
        self.status_color = COLOR_SUCCESS
        if play_now:
            self.app.start_lesson(
                lesson,
                wait_mode=self.app.settings.wait_mode_default,
                speed=self.app.settings.speed_multiplier,
            )

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN:
            mods = pygame.key.get_mods()
            if event.key == pygame.K_ESCAPE:
                self.app.goto("menu")
                return
            if (mods & pygame.KMOD_CTRL) and event.key == pygame.K_v:
                self._paste_into_field_or_cifra(force_cifra=False)
                return
            if event.key == pygame.K_RETURN and self.active_field == "url":
                self._start_fetch_url()
                return
            if event.key == pygame.K_BACKSPACE:
                if self.active_field == "url":
                    self.url_text = self.url_text[:-1]
                elif self.active_field == "title":
                    self.title_text = self.title_text[:-1]
                    self._reparse()
                elif self.active_field == "artist":
                    self.artist_text = self.artist_text[:-1]
                    self._reparse()
                return
            if event.key == pygame.K_TAB:
                order = ["url", "title", "artist"]
                idx = order.index(self.active_field) if self.active_field in order else 0
                self.active_field = order[(idx + 1) % len(order)]
                return

        elif event.type == pygame.TEXTINPUT:
            ch = event.text
            if ch and ord(ch[0]) >= 32:
                if self.active_field == "url" and len(self.url_text) < 260:
                    self.url_text += ch
                elif self.active_field == "title" and len(self.title_text) < 60:
                    self.title_text += ch
                    self._reparse()
                elif self.active_field == "artist" and len(self.artist_text) < 50:
                    self.artist_text += ch
                    self._reparse()

        elif event.type == pygame.MOUSEWHEEL:
            lines_count = len(self.raw_cifra.splitlines()) if self.raw_cifra else 0
            max_sc = max(0, lines_count - 14)
            self.preview_scroll = max(0, min(max_sc, self.preview_scroll - event.y * 3))

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = event.pos
            for fname, rect in self._field_rects.items():
                if rect.collidepoint(pos):
                    self.active_field = fname
                    return
            for name, rect in self._btn_rects.items():
                if rect.collidepoint(pos):
                    self._on_button(name)
                    return

    def _on_button(self, name: str) -> None:
        if name == "back":
            self.app.goto("menu")
        elif name == "paste_url":
            txt = _read_clipboard_text().strip()
            if txt:
                self.url_text = txt.splitlines()[0][:260]
                self.active_field = "url"
                self.status_msg = "Link colado! Clique em 'Baixar Link' para carregar."
                self.status_color = COLOR_SUCCESS
            else:
                self.status_msg = "Nenhum link na área de transferência."
                self.status_color = COLOR_WARNING
        elif name == "fetch_url":
            self._start_fetch_url()
        elif name == "paste_cifra":
            self._paste_into_field_or_cifra(force_cifra=True)
        elif name == "load_sample":
            self.title_text = "Noite de Violão (Exemplo)"
            self.artist_text = "Cifra Club Demo"
            self.bpm = 88.0
            self.raw_cifra = SAMPLE_CIFRA_CLUB
            self.preview_scroll = 0
            self._reparse()
            self.status_msg = "Exemplo com tablatura + acordes carregado! Clique em 'Salvar e Tocar'."
            self.status_color = COLOR_SUCCESS
        elif name == "clear_all":
            self.url_text = ""
            self.title_text = ""
            self.artist_text = ""
            self.raw_cifra = ""
            self._summary = None
            self.preview_scroll = 0
            self.status_msg = "Campos limpos."
            self.status_color = COLOR_TEXT_DIM
        elif name == "bpm_down":
            self.bpm = max(50.0, self.bpm - 4.0)
            self._reparse()
        elif name == "bpm_up":
            self.bpm = min(180.0, self.bpm + 4.0)
            self._reparse()
        elif name.startswith("bpc_"):
            self.beats_per_chord = float(name.split("_")[1])
            self._reparse()
        elif name.startswith("mode_"):
            self.import_mode = name.split("_")[1]
            self._reparse()
        elif name == "save_only":
            self._save_current(play_now=False)
        elif name == "save_play":
            self._save_current(play_now=True)

    def update(self, dt: float) -> None:
        self._cursor_t += dt
        with self._fetch_lock:
            res = self._fetch_result
            err = self._fetch_error
            if res is not None or err is not None:
                self._fetch_result = None
                self._fetch_error = None
                self._fetching = False
                if err is not None:
                    self.status_msg = err
                    self.status_color = COLOR_WARNING
                elif res is not None:
                    self.title_text = res.title
                    self.artist_text = res.artist
                    self.bpm = res.bpm
                    self.raw_cifra = res.raw_text
                    self.preview_scroll = 0
                    self._reparse()
                    if self._summary and self._summary.lesson.events:
                        extra = f" • Tom {res.key}" if res.key else ""
                        self.status_msg = (
                            f"Baixado do site! {self._summary.chord_count} acordes, "
                            f"{self._summary.note_count} notas{extra}."
                        )
                        self.status_color = COLOR_SUCCESS
                    else:
                        self.status_msg = "Página baixada, mas não detectei acordes. Tente copiar e usar 'Colar Cifra'."
                        self.status_color = COLOR_WARNING

    def draw(self, surf: pygame.Surface) -> None:
        w, h = surf.get_size()
        mouse = pygame.mouse.get_pos()
        self._btn_rects.clear()
        self._field_rects.clear()
        self.app.backdrop.draw(surf, dim=True, energy=0.12)

        # Topo unificado arcade
        r_back = draw_arcade_header(
            surf,
            w,
            "IMPORTAR DO CIFRA CLUB / TABLATURAS",
            "Cole links do Cifra Club, Letras, Ultimate Guitar ou qualquer cifra/tablatura (Ctrl+V)",
            mouse,
            back_label="MENU",
            accent=COLOR_WARNING,
        )
        self._btn_rects["back"] = r_back

        # Painel esquerdo: Link + Botão Colar + Preview da Cifra
        left_w = int(w * 0.56) - 26
        left_p = pygame.Rect(20, 84, left_w, h - 102)
        draw_rounded_panel(surf, left_p, bg=COLOR_PANEL, border=COLOR_BORDER, radius=16)

        lx = left_p.left + 18
        ly = left_p.top + 16
        inner_w = left_p.width - 36

        # 1. Campo de Link (URL do Cifra Club)
        draw_text(surf, "1. LINK DO SITE DE CIFRAS (EX: CIFRA CLUB)", (lx, ly), size=12, color=COLOR_ACCENT, bold=True)
        url_y = ly + 22
        btn_paste_w = 100
        btn_fetch_w = 128
        url_w = inner_w - btn_paste_w - btn_fetch_w - 16
        url_rect = pygame.Rect(lx, url_y, url_w, 38)
        is_url_act = self.active_field == "url"
        draw_rounded_panel(
            surf,
            url_rect,
            bg=COLOR_BG,
            border=COLOR_ACCENT if is_url_act else COLOR_BORDER,
            radius=8,
            border_width=2 if is_url_act else 1,
        )
        self._field_rects["url"] = url_rect

        show_url = self.url_text or "https://www.cifraclub.com.br/artista/musica/"
        url_col = COLOR_TEXT if self.url_text else (95, 108, 138)
        max_chars = max(24, int((url_w - 20) / 7.5))
        disp_url = show_url if len(show_url) <= max_chars else "..." + show_url[-(max_chars - 3):]
        if is_url_act and int(self._cursor_t * 2) % 2 == 0:
            disp_url = (disp_url if self.url_text else "") + "|"
        draw_text(surf, disp_url, (url_rect.left + 10, url_rect.centery), size=13, color=url_col, align="midleft")

        r_purl = pygame.Rect(url_rect.right + 8, url_y, btn_paste_w, 38)
        r_furl = pygame.Rect(r_purl.right + 8, url_y, btn_fetch_w, 38)
        draw_button(surf, r_purl, "Colar Link", mouse, accent=COLOR_ACCENT, font_size=12)
        draw_button(
            surf,
            r_furl,
            "Baixando..." if self._fetching else "Baixar Link",
            mouse,
            accent=COLOR_WARNING,
            filled=True,
            font_size=13,
            enabled=not self._fetching,
        )
        self._btn_rects["paste_url"] = r_purl
        self._btn_rects["fetch_url"] = r_furl

        # 2. Botões de Colar Cifra diretamente (Ctrl+V) + Exemplo + Limpar
        paste_y = url_y + 52
        draw_text(surf, "2. OU COLE A CIFRA / TABLATURA DIRETO DO NAVEGADOR", (lx, paste_y), size=12, color=COLOR_SUCCESS, bold=True)
        row2_y = paste_y + 22
        r_pcif = pygame.Rect(lx, row2_y, 224, 38)
        r_samp = pygame.Rect(r_pcif.right + 10, row2_y, 184, 38)
        r_clr = pygame.Rect(r_samp.right + 10, row2_y, inner_w - 224 - 184 - 20, 38)
        draw_button(surf, r_pcif, "Colar Cifra (Ctrl+V)", mouse, accent=COLOR_SUCCESS, filled=True, font_size=13)
        draw_button(surf, r_samp, "Carregar Exemplo", mouse, accent=COLOR_ACCENT_2, font_size=12)
        draw_button(surf, r_clr, "Limpar", mouse, accent=COLOR_DANGER, font_size=12)
        self._btn_rects["paste_cifra"] = r_pcif
        self._btn_rects["load_sample"] = r_samp
        self._btn_rects["clear_all"] = r_clr

        # Caixa de pré-visualização da cifra (com scroll do mouse)
        prev_y = row2_y + 52
        prev_h = left_p.bottom - prev_y - 54
        prev_rect = pygame.Rect(lx, prev_y, inner_w, max(120, prev_h))
        draw_rounded_panel(surf, prev_rect, bg=COLOR_BG, border=COLOR_BORDER, radius=10)

        prev_clip = surf.get_clip()
        surf.set_clip(prev_rect.inflate(-8, -8))
        if self.raw_cifra.strip():
            lines = self.raw_cifra.splitlines()
            vis = lines[self.preview_scroll : self.preview_scroll + 22]
            py_line = prev_rect.top + 10
            for ln in vis:
                s_ln = ln.strip()
                if s_ln.startswith("[") and s_ln.endswith("]"):
                    col = COLOR_WARNING
                elif "|" in ln and ln.count("-") >= 4:
                    col = COLOR_ACCENT
                else:
                    col = COLOR_TEXT_DIM
                draw_text(surf, ln[:88], (prev_rect.left + 12, py_line), size=12, color=col)
                py_line += 17
        else:
            draw_text(
                surf,
                "Nenhuma cifra carregada ainda.",
                (prev_rect.centerx, prev_rect.centery - 22),
                size=16,
                color=COLOR_TEXT_DIM,
                bold=True,
                align="center",
            )
            draw_text(
                surf,
                "Abra o Cifra Club, copie a URL ou o texto da cifra e clique acima!",
                (prev_rect.centerx, prev_rect.centery + 8),
                size=13,
                color=(110, 125, 155),
                align="center",
            )
        surf.set_clip(prev_clip)

        # Barra de status na base do painel esquerdo
        st_rect = pygame.Rect(lx, left_p.bottom - 44, inner_w, 32)
        draw_rounded_panel(surf, st_rect, bg=COLOR_BG_ALT, border=COLOR_BORDER, radius=8)
        msg_short = self.status_msg if len(self.status_msg) <= 84 else self.status_msg[:81] + "..."
        draw_text(surf, msg_short, (st_rect.left + 12, st_rect.centery), size=12, color=self.status_color, bold=True, align="midleft")

        # Painel direito: Metadados, Ajustes de Ritmo, Resumo e Botões de Salvar/Tocar
        right_p = pygame.Rect(left_p.right + 18, 84, w - left_p.right - 38, h - 102)
        draw_rounded_panel(surf, right_p, bg=COLOR_PANEL, border=COLOR_BORDER, radius=16)

        rx = right_p.left + 20
        ry = right_p.top + 16
        rw = right_p.width - 40

        draw_text(surf, "DETALHES DA MÚSICA IMPORTADA", (rx, ry), size=12, color=COLOR_TEXT_DIM, bold=True)

        # Campo Título
        ty = ry + 24
        draw_text(surf, "Título da Música", (rx, ty), size=12, color=COLOR_TEXT_DIM)
        r_title = pygame.Rect(rx, ty + 18, rw, 36)
        is_t_act = self.active_field == "title"
        draw_rounded_panel(surf, r_title, bg=COLOR_BG, border=COLOR_ACCENT if is_t_act else COLOR_BORDER, radius=8, border_width=2 if is_t_act else 1)
        self._field_rects["title"] = r_title
        t_disp = self.title_text or "Ex: Tempo Perdido"
        if is_t_act and int(self._cursor_t * 2) % 2 == 0:
            t_disp = self.title_text + "|"
        draw_text(surf, t_disp, (r_title.left + 10, r_title.centery), size=14, color=COLOR_TEXT if self.title_text else (95, 108, 138), align="midleft")

        # Campo Artista
        ay = ty + 64
        draw_text(surf, "Artista / Banda", (rx, ay), size=12, color=COLOR_TEXT_DIM)
        r_art = pygame.Rect(rx, ay + 18, rw, 36)
        is_a_act = self.active_field == "artist"
        draw_rounded_panel(surf, r_art, bg=COLOR_BG, border=COLOR_ACCENT if is_a_act else COLOR_BORDER, radius=8, border_width=2 if is_a_act else 1)
        self._field_rects["artist"] = r_art
        a_disp = self.artist_text or "Ex: Legião Urbana"
        if is_a_act and int(self._cursor_t * 2) % 2 == 0:
            a_disp = self.artist_text + "|"
        draw_text(surf, a_disp, (r_art.left + 10, r_art.centery), size=14, color=COLOR_TEXT if self.artist_text else (95, 108, 138), align="midleft")

        # BPM
        by = ay + 68
        draw_text(surf, "Velocidade (BPM)", (rx, by + 6), size=14, color=COLOR_TEXT, bold=True)
        r_bm = pygame.Rect(right_p.right - 186, by, 40, 34)
        r_bv = pygame.Rect(right_p.right - 140, by, 74, 34)
        r_bp = pygame.Rect(right_p.right - 60, by, 40, 34)
        draw_button(surf, r_bm, "-", mouse, accent=COLOR_ACCENT, font_size=19)
        draw_rounded_panel(surf, r_bv, bg=COLOR_BG_ALT, border=COLOR_BORDER, radius=8)
        draw_text(surf, f"{int(self.bpm)}", r_bv.center, size=15, color=COLOR_WARNING, bold=True, align="center")
        draw_button(surf, r_bp, "+", mouse, accent=COLOR_ACCENT, font_size=19)
        self._btn_rects["bpm_down"] = r_bm
        self._btn_rects["bpm_up"] = r_bp

        # Batidas por Acorde
        bpc_y = by + 48
        draw_text(surf, "TEMPO POR ACORDE", (rx, bpc_y), size=12, color=COLOR_TEXT_DIM, bold=True)
        bpc_opts = [(2.0, "2 tempos (Rápido)"), (3.0, "3 tempos"), (4.0, "4 tempos (Padrão)")]
        bw3 = (rw - 16) // 3
        for idx, (val, lbl) in enumerate(bpc_opts):
            rb = pygame.Rect(rx + idx * (bw3 + 8), bpc_y + 20, bw3, 34)
            draw_button(surf, rb, lbl, mouse, accent=COLOR_ACCENT, filled=(abs(self.beats_per_chord - val) < 0.01), font_size=11)
            self._btn_rects[f"bpc_{val}"] = rb

        # Modo de Importação
        my = bpc_y + 66
        draw_text(surf, "CONTEÚDO A IMPORTAR", (rx, my), size=12, color=COLOR_TEXT_DIM, bold=True)
        mode_opts = [("auto", "Tab + Acordes"), ("chords", "Só Acordes"), ("tabs", "Só Tablatura")]
        for idx, (mkey, mlbl) in enumerate(mode_opts):
            rm = pygame.Rect(rx + idx * (bw3 + 8), my + 20, bw3, 34)
            draw_button(surf, rm, mlbl, mouse, accent=COLOR_ACCENT_2, filled=(self.import_mode == mkey), font_size=12)
            self._btn_rects[f"mode_{mkey}"] = rm

        # Card de Resumo do Parser
        sum_y = my + 70
        sum_h = right_p.bottom - sum_y - 116
        sum_rect = pygame.Rect(rx, sum_y, rw, max(108, sum_h))
        has_events = bool(self._summary and self._summary.lesson.events)
        draw_rounded_panel(
            surf,
            sum_rect,
            bg=COLOR_BG_ALT,
            border=COLOR_SUCCESS if has_events else COLOR_BORDER,
            radius=12,
            border_width=2 if has_events else 1,
        )
        draw_text(surf, "ANÁLISE DA CIFRA", (sum_rect.left + 14, sum_rect.top + 10), size=12, color=COLOR_SUCCESS if has_events else COLOR_TEXT_DIM, bold=True)

        if has_events and self._summary is not None:
            sm = self._summary
            dur = sm.lesson.duration_seconds(1.0)
            dur_s = f"{int(dur // 60)}m{int(dur % 60):02d}s"
            draw_text(
                surf,
                f"Acordes: {sm.chord_count}   •   Notas Tab: {sm.note_count}   •   Duração: {dur_s}",
                (sum_rect.left + 14, sum_rect.top + 34),
                size=14,
                color=COLOR_TEXT,
                bold=True,
            )
            ch_list = ", ".join(sm.unique_chords[:10]) + ("..." if len(sm.unique_chords) > 10 else "")
            if ch_list:
                draw_text(surf, f"Acordes usados: {ch_list}", (sum_rect.left + 14, sum_rect.top + 60), size=12, color=COLOR_WARNING)
            if sm.sections_found:
                sec_s = " → ".join(sm.sections_found[:5])
                if len(sec_s) > 54:
                    sec_s = sec_s[:51] + "..."
                draw_text(surf, f"Partes: {sec_s}", (sum_rect.left + 14, sum_rect.top + 82), size=12, color=COLOR_ACCENT)
        else:
            draw_text(
                surf,
                "Cole uma cifra ou baixe um link do Cifra Club para ver o resumo aqui.",
                (sum_rect.left + 14, sum_rect.top + 42),
                size=12,
                color=COLOR_TEXT_DIM,
            )

        # Botões finais: Salvar na Biblioteca & Salvar e Tocar Agora!
        act_y = right_p.bottom - 100
        r_save = pygame.Rect(rx, act_y, rw, 38)
        r_play = pygame.Rect(rx, act_y + 46, rw, 44)
        draw_button(surf, r_save, "Salvar na Biblioteca", mouse, accent=COLOR_ACCENT, font_size=14, enabled=has_events)
        draw_button(surf, r_play, "Salvar e Tocar Agora!", mouse, accent=COLOR_SUCCESS, filled=True, font_size=16, enabled=has_events)
        self._btn_rects["save_only"] = r_save
        self._btn_rects["save_play"] = r_play
