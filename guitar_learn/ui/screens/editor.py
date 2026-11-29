"""Criador de Fases: editor visual de charts (notas, acordes, seções) com pré-escuta e teste no jogo.

Atalhos principais (F1 mostra todos na tela):
    clique esquerdo   põe nota/acorde (ou seleciona e arrasta o que já existe)
    clique direito    apaga            roda do mouse  rola         Ctrl+roda  zoom
    Espaço            toca/pausa       Ctrl+Z/Y       desfaz/refaz Ctrl+S    salva
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import pygame

from guitar_learn.audio.drum_arranger import build_drum_plan
from guitar_learn.config import (
    CHART_EXT,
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
    EXPORT_DIR,
    STRING_COLORS,
    STRING_NAMES,
    STRING_SHORT,
)
from guitar_learn.music.chart_editor import DURATION_CHOICES, SNAP_CHOICES, ChartDraft
from guitar_learn.music.chart_io import slugify
from guitar_learn.music.chords import CHORDS
from guitar_learn.music.lessons import ChartEvent, Lesson
from guitar_learn.music.theory import midi_to_name, string_fret_to_midi
from guitar_learn.packs import PackError, export_chart
from guitar_learn.ui import filedialog
from guitar_learn.ui.theme import draw_button, draw_rounded_panel, draw_text, get_font

LABEL_W = 70
RULER_H = 24
SECTION_H = 26
CHORD_H = 46
DRUM_LABELS = {"auto": "Bateria: Auto", "classic": "Bateria: Clássica", "off": "Bateria: Off"}

HELP_LINES = [
    ("Mouse", "Clique esquerdo: põe nota/acorde • arrasta para mover • clique direito: apaga • roda: rola • Ctrl+roda: zoom"),
    ("Régua", "Clique na régua (números dos compassos) para mover o cursor de reprodução"),
    ("Ferramentas", "N nota • C acorde • S seção (clique na faixa de seções) • X apagar"),
    ("Casa", "Teclas 0-9 mudam a casa da nota selecionada (e da próxima nota que você colocar)"),
    ("Seleção", "Setas ←/→ movem no tempo • ↑/↓ mudam de corda • +/- mudam a duração • Delete apaga"),
    ("Tocar", "Espaço toca/pausa a pré-escuta com a bateria da música • Home volta ao início • M metrônomo"),
    ("Compassos", "Ctrl+D duplica o compasso (Ctrl+Shift+D: 4 compassos) • Ctrl+Delete apaga o compasso"),
    ("Arquivo", "Ctrl+S salva (aparece no menu, aba Comunidade) • Exportar gera um arquivo .vfchart para compartilhar"),
    ("Outros", "Ctrl+Z desfaz • Ctrl+Y refaz • T renomeia/cria seção no cursor • F1 fecha esta ajuda"),
]


class EditorScreen:
    def __init__(self, app) -> None:
        self.app = app
        self.draft = ChartDraft()
        self.tool: str = "note"
        self.fret: int = 0
        self.dur_idx: int = 2
        self.chord_id: str = "C"
        self.snap_idx: int = 1
        self.ppb: float = 64.0
        self.scroll: float = 0.0
        self.selected: Optional[ChartEvent] = None
        self.playhead: float = 0.0
        self.playing: bool = False
        self.metronome: bool = False
        self.show_help: bool = False
        self.prompt: Optional[dict] = None
        self._rects: Dict[str, pygame.Rect] = {}
        self._drag: Optional[dict] = None
        self._plan = None
        self._plan_version: int = -1
        self._last_step: int = -1
        self._played: set = set()
        self._exit_armed_until: float = 0.0
        self._clock: float = 0.0
        self._hover: Tuple[Optional[str], float, Optional[int]] = (None, 0.0, None)
        self._geom: dict = {}

    # ------------------------------------------------------------------ abertura
    def open_new(self) -> None:
        self.draft = ChartDraft(title="Minha nova música", artist="", bpm=90.0)
        self._reset_view()
        self.app.goto("editor")

    def open_lesson(self, lesson: Lesson, as_copy: bool = False) -> None:
        self.draft = ChartDraft.from_lesson(lesson, as_copy=as_copy)
        self._reset_view()
        self.app.goto("editor")

    def _reset_view(self) -> None:
        self.selected = None
        self.playhead = 0.0
        self.playing = False
        self.scroll = 0.0
        self._plan = None
        self._plan_version = -1
        self._drag = None
        self.prompt = None

    def on_enter(self) -> None:
        self.playing = False

    # ------------------------------------------------------------------ utilidades
    @property
    def snap(self) -> float:
        return SNAP_CHOICES[self.snap_idx][0]

    @property
    def cur_dur(self) -> float:
        return DURATION_CHOICES[self.dur_idx][0]

    def _toast(self, msg: str, kind: str = "ok") -> None:
        self.app.toast(msg, kind)

    def _x_of(self, beat: float) -> float:
        return self._geom["tl"].left + LABEL_W + (beat - self.scroll) * self.ppb

    def _beat_of(self, x: float) -> float:
        return (x - self._geom["tl"].left - LABEL_W) / self.ppb + self.scroll

    def _lane_y(self, string_idx: int) -> float:
        row = 5 - string_idx  # convenção de tablatura: corda mais fina (e) em cima
        return self._geom["lanes_y"] + row * self._geom["lane_h"]

    def _zone_at(self, pos: Tuple[int, int]) -> Tuple[Optional[str], float, Optional[int]]:
        g = self._geom
        tl: pygame.Rect = g["tl"]
        if not tl.collidepoint(pos) or pos[0] < tl.left + LABEL_W:
            return (None, 0.0, None)
        beat = self._beat_of(pos[0])
        y = pos[1]
        if y < g["sec_y"]:
            return ("ruler", beat, None)
        if y < g["lanes_y"]:
            return ("section", beat, None)
        if y < g["chord_y"]:
            row = int((y - g["lanes_y"]) // g["lane_h"])
            return ("string", beat, 5 - max(0, min(5, row)))
        if y < g["chord_y"] + CHORD_H:
            return ("chord", beat, None)
        return (None, 0.0, None)

    def _snapped(self, beat: float) -> float:
        return max(0.0, round(round(beat / self.snap) * self.snap, 4))

    def _selected_bar(self) -> int:
        beat = self.selected.beat if self.selected is not None else self.playhead
        return max(0, int(beat // self.draft.beats_per_bar))

    # ------------------------------------------------------------------ áudio de feedback / pré-escuta
    def _sound_for(self, ev: ChartEvent, vol: float = 0.26) -> None:
        audio = self.app.audio
        if ev.kind == "note":
            audio.play_note(string_fret_to_midi(ev.string_idx, ev.fret), duration=0.8, volume=vol)
        elif ev.chord_id:
            audio.play_chord(ev.chord_id, duration=1.1, volume=vol + 0.02)

    def _ensure_plan(self) -> None:
        if self._plan is None or self._plan_version != self.draft.version:
            self._plan = build_drum_plan(self.draft.to_lesson())
            self._plan_version = self.draft.version

    def _start_playback(self) -> None:
        if not self.draft.events:
            self._toast("Coloque algumas notas ou acordes primeiro.", "err")
            return
        if self.playhead >= self.draft.last_beat:
            self.playhead = 0.0
        self.playing = True
        self._ensure_plan()
        self._last_step = int(math.floor(self.playhead * 4.0 + 1e-6)) - 1
        self._played = {id(e) for e in self.draft.events if e.beat < self.playhead - 1e-6}

    def _stop_playback(self) -> None:
        self.playing = False
        self.app.audio.clear_output()

    def _tick_playback(self, dt: float) -> None:
        d = self.draft
        prev = self.playhead
        self.playhead += dt * d.bpm / 60.0
        audio = self.app.audio
        if d.drum_style != "off" or self.metronome:
            self._ensure_plan()
            cur = int(math.floor(self.playhead * 4.0))
            for step in range(self._last_step + 1, cur + 1):
                if step >= 0 and step % 4 == 0 and self.metronome:
                    audio.play_metronome(accent=(step // 4) % d.beats_per_bar == 0)
                if d.drum_style != "off" and self._plan is not None:
                    for kind, vol in self._plan.hits(step):
                        audio.play_drum(kind, volume=vol)
            self._last_step = cur
        for ev in d.events:
            if id(ev) not in self._played and ev.beat <= self.playhead:
                self._played.add(id(ev))
                self._sound_for(ev, 0.24)
        # segue o cursor
        view_beats = (self._geom["tl"].width - LABEL_W) / self.ppb if self._geom else 12
        if self.playhead > self.scroll + view_beats * 0.85:
            self.scroll = max(0.0, self.playhead - view_beats * 0.2)
        if self.playhead > d.last_beat + 1.5:
            self._stop_playback()
            self.playhead = 0.0
            self.scroll = 0.0

    # ------------------------------------------------------------------ eventos
    def handle_event(self, event: pygame.event.Event) -> None:
        if self.prompt is not None:
            self._handle_prompt_event(event)
            return
        if event.type == pygame.KEYDOWN:
            self._on_key(event)
        elif event.type == pygame.MOUSEWHEEL:
            mods = pygame.key.get_mods()
            if mods & pygame.KMOD_CTRL:
                self._zoom(1.15 if event.y > 0 else 1 / 1.15)
            else:
                self.scroll = max(0.0, self.scroll - (event.y + event.x) * 1.5 * (80.0 / self.ppb))
        elif event.type == pygame.MOUSEBUTTONDOWN:
            if event.button == 1:
                self._on_left_click(event.pos)
            elif event.button == 3:
                self._on_right_click(event.pos)
        elif event.type == pygame.MOUSEMOTION:
            self._on_motion(event.pos)
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self._end_drag()

    def _zoom(self, factor: float) -> None:
        anchor = self.playhead if self.playing else self.scroll
        self.ppb = max(24.0, min(200.0, self.ppb * factor))
        if not self.playing:
            self.scroll = anchor

    def _on_key(self, event: pygame.event.Event) -> None:
        mods = pygame.key.get_mods()
        ctrl = bool(mods & pygame.KMOD_CTRL)
        shift = bool(mods & pygame.KMOD_SHIFT)
        key = event.key
        d = self.draft

        if self.show_help:
            if key in (pygame.K_F1, pygame.K_ESCAPE):
                self.show_help = False
            return
        if key == pygame.K_F1:
            self.show_help = True
        elif key == pygame.K_ESCAPE:
            if self.selected is not None:
                self.selected = None
            else:
                self._try_exit()
        elif ctrl and key == pygame.K_s:
            self._save()
        elif ctrl and key == pygame.K_z:
            if d.undo():
                self.selected = None
        elif ctrl and key == pygame.K_y:
            if d.redo():
                self.selected = None
        elif ctrl and key == pygame.K_d:
            self._duplicate_bars(4 if shift else 1)
        elif ctrl and key in (pygame.K_DELETE, pygame.K_BACKSPACE):
            n = d.delete_bars(self._selected_bar(), 1)
            if n:
                self.selected = None
                self._toast(f"Compasso apagado ({n} eventos).")
        elif key == pygame.K_SPACE:
            if self.playing:
                self._stop_playback()
            else:
                self._start_playback()
        elif key == pygame.K_HOME:
            self.playhead = 0.0
            self.scroll = 0.0
            self._played.clear()
            self._last_step = -1
        elif key == pygame.K_m:
            self.metronome = not self.metronome
        elif key == pygame.K_n:
            self.tool = "note"
        elif key == pygame.K_c:
            self.tool = "chord"
        elif key == pygame.K_s:
            self.tool = "section"
        elif key == pygame.K_x:
            self.tool = "erase"
        elif key == pygame.K_t:
            self._prompt_section(self._snapped(self.playhead if self.selected is None else self.selected.beat))
        elif key in (pygame.K_DELETE, pygame.K_BACKSPACE):
            if self.selected is not None:
                d.remove(self.selected)
                self.selected = None
        elif key in (pygame.K_LEFTBRACKET, pygame.K_MINUS) and not self.selected and not ctrl:
            self._zoom(1 / 1.15)
        elif key in (pygame.K_RIGHTBRACKET, pygame.K_EQUALS) and not self.selected and not ctrl:
            self._zoom(1.15)
        elif self.selected is not None and key in (pygame.K_LEFT, pygame.K_RIGHT):
            delta = -self.snap if key == pygame.K_LEFT else self.snap
            ev = self.selected
            d.move(ev, ev.beat + delta)
        elif self.selected is not None and key in (pygame.K_UP, pygame.K_DOWN) and self.selected.kind == "note":
            ev = self.selected
            d.move(ev, ev.beat, ev.string_idx + (1 if key == pygame.K_UP else -1))
            self._sound_for(ev)
        elif self.selected is not None and key in (pygame.K_PLUS, pygame.K_KP_PLUS, pygame.K_EQUALS, pygame.K_MINUS, pygame.K_KP_MINUS):
            sign = 1 if key in (pygame.K_PLUS, pygame.K_KP_PLUS, pygame.K_EQUALS) else -1
            d.set_duration(self.selected, self.selected.duration_beats + sign * self.snap)
        elif not ctrl and pygame.K_0 <= key <= pygame.K_9:
            fret = key - pygame.K_0
            self.fret = fret
            if self.selected is not None and self.selected.kind == "note":
                d.set_fret(self.selected, fret)
                self._sound_for(self.selected)
        elif key == pygame.K_LEFT:
            self.playhead = max(0.0, self.playhead - self.snap)
        elif key == pygame.K_RIGHT:
            self.playhead += self.snap

    def _try_exit(self) -> None:
        now = self._clock
        if self.draft.dirty and now > self._exit_armed_until:
            self._exit_armed_until = now + 3.0
            self._toast("Alterações não salvas! Pressione ESC de novo para sair sem salvar.", "err")
            return
        self._stop_playback()
        self.app.goto("menu")

    def _on_left_click(self, pos: Tuple[int, int]) -> None:
        for name, rect in self._rects.items():
            if rect.collidepoint(pos):
                self._on_button(name)
                return
        zone, beat_raw, s_idx = self._zone_at(pos)
        d = self.draft
        if zone == "ruler":
            self.playhead = self._snapped(beat_raw)
            self._played = {id(e) for e in d.events if e.beat < self.playhead - 1e-6}
            self._last_step = int(math.floor(self.playhead * 4.0 + 1e-6)) - 1
            return
        if zone == "section":
            self._prompt_section(self._snapped(beat_raw))
            return
        if zone not in ("string", "chord"):
            return
        existing = d.event_at(beat_raw, s_idx if zone == "string" else None)
        if self.tool == "erase":
            if existing is not None:
                d.remove(existing)
                if self.selected is existing:
                    self.selected = None
            return
        if existing is not None:
            self.selected = existing
            self._drag = {
                "ev": existing,
                "offset": beat_raw - existing.beat,
                "snapshot": d.begin_drag(),
                "changed": False,
            }
            self._sound_for(existing, 0.18)
            return
        snapped = self._snapped(beat_raw)
        if zone == "string":
            ev = d.add_note(snapped, s_idx, self.fret, duration=self.cur_dur)
        else:
            ev = d.add_chord(snapped, self.chord_id, duration=max(1.0, self.cur_dur))
        self.selected = ev
        self._sound_for(ev)

    def _on_right_click(self, pos: Tuple[int, int]) -> None:
        zone, beat_raw, s_idx = self._zone_at(pos)
        if zone in ("string", "chord"):
            ev = self.draft.event_at(beat_raw, s_idx if zone == "string" else None)
            if ev is not None:
                self.draft.remove(ev)
                if self.selected is ev:
                    self.selected = None
        elif zone == "section":
            sec = self.draft.section_at(beat_raw)
            if sec is not None:
                self.draft.set_section(sec[0], "")

    def _on_motion(self, pos: Tuple[int, int]) -> None:
        self._hover = self._zone_at(pos)
        if self._drag is None:
            return
        zone, beat_raw, s_idx = self._zone_at((max(pos[0], self._geom["tl"].left + LABEL_W + 1), pos[1]))
        ev: ChartEvent = self._drag["ev"]
        new_beat = self._snapped(beat_raw - self._drag["offset"])
        new_string = s_idx if (zone == "string" and ev.kind == "note") else None
        if self.draft.move_live(ev, new_beat, new_string):
            self._drag["changed"] = True

    def _end_drag(self) -> None:
        if self._drag is not None:
            self.draft.commit_drag(self._drag["snapshot"], self._drag["changed"])
            if self._drag["changed"]:
                self._sound_for(self._drag["ev"], 0.2)
            self._drag = None

    def _duplicate_bars(self, count: int) -> None:
        n = self.draft.duplicate_bars(self._selected_bar(), count, 1)
        if n:
            self._toast(f"Duplicado: {count} compasso(s) • {n} eventos.")
        else:
            self._toast("Nada para duplicar neste compasso.", "err")

    # ------------------------------------------------------------------ botões
    def _on_button(self, name: str) -> None:
        d = self.draft
        if name == "back":
            self._try_exit()
        elif name == "play":
            if self.playing:
                self._stop_playback()
            else:
                self._start_playback()
        elif name == "test":
            self._test_in_game()
        elif name == "save":
            self._save()
        elif name == "export":
            self._export()
        elif name == "help":
            self.show_help = True
        elif name == "undo":
            d.undo()
            self.selected = None
        elif name == "redo":
            d.redo()
            self.selected = None
        elif name == "bpm_dec":
            d.set_bpm(d.bpm - (5 if pygame.key.get_mods() & pygame.KMOD_SHIFT else 1))
        elif name == "bpm_inc":
            d.set_bpm(d.bpm + (5 if pygame.key.get_mods() & pygame.KMOD_SHIFT else 1))
        elif name == "bpm_edit":
            self.prompt = {"label": "BPM (40 a 220)", "text": str(int(d.bpm)), "max": 3, "numeric": True,
                           "cb": lambda t: d.set_bpm(float(t)) if t.isdigit() else None}
        elif name == "tsig":
            order = [4, 3, 6]
            d.set_time_sig(order[(order.index(d.time_sig) + 1) % 3] if d.time_sig in order else 4)
        elif name == "groove":
            d.cycle_groove(1)
        elif name == "drums":
            d.cycle_drum_style()
        elif name == "snap":
            self.snap_idx = (self.snap_idx + 1) % len(SNAP_CHOICES)
        elif name == "zoom_in":
            self._zoom(1.2)
        elif name == "zoom_out":
            self._zoom(1 / 1.2)
        elif name == "diff":
            d.set_difficulty(d.difficulty % 4 + 1)
        elif name == "metro":
            self.metronome = not self.metronome
        elif name == "title":
            self.prompt = {"label": "Título da música", "text": d.title, "max": 60,
                           "cb": lambda t: d.set_text("title", t) if t.strip() else None}
        elif name == "artist":
            self.prompt = {"label": "Artista / banda", "text": d.artist, "max": 60,
                           "cb": lambda t: d.set_text("artist", t)}
        elif name == "dup1":
            self._duplicate_bars(1)
        elif name == "dup4":
            self._duplicate_bars(4)
        elif name == "delbar":
            n = d.delete_bars(self._selected_bar(), 1)
            if n:
                self.selected = None
        elif name.startswith("tool_"):
            self.tool = name[5:]
        elif name.startswith("fret_"):
            self.fret = int(name[5:])
            if self.selected is not None and self.selected.kind == "note":
                d.set_fret(self.selected, self.fret)
                self._sound_for(self.selected)
        elif name.startswith("dur_"):
            self.dur_idx = int(name[4:])
            if self.selected is not None:
                d.set_duration(self.selected, self.cur_dur)
        elif name.startswith("chord_"):
            self.chord_id = name[6:]
            self.tool = "chord"
            if self.selected is not None and self.selected.kind == "chord":
                d.set_chord(self.selected, self.chord_id)
            self.app.audio.play_chord(self.chord_id, duration=0.9, volume=0.26)

    def _prompt_section(self, beat: float) -> None:
        sec = self.draft.section_at(beat)
        self.prompt = {
            "label": "Nome da seção (ex.: INTRO, VERSO 1, REFRÃO) — vazio remove",
            "text": sec[1] if sec else "",
            "max": 40,
            "cb": lambda t: self.draft.set_section(sec[0] if sec else beat, t),
        }

    def _save(self) -> Optional[str]:
        warns = [w for w in self.draft.warnings() if "vazia" in w]
        if warns:
            self._toast("Coloque pelo menos uma nota ou acorde antes de salvar.", "err")
            return None
        path = self.draft.save()
        self.app.reload_lessons(select_id=self.draft.id)
        menu = self.app.screens["menu"]
        menu.active_tier = 5
        self._toast(f"Salva! Aparece no menu, aba Comunidade. ({path.name})")
        return self.draft.id

    def _export(self) -> None:
        if self._save() is None:
            return
        lesson = self.draft.to_lesson()
        filename = f"{slugify(lesson.title)}{CHART_EXT}"
        dest = None
        if filedialog.dialogs_available():
            dest = filedialog.pick_save_file("Exportar música", filename, CHART_EXT)
            if dest is None:
                return
        try:
            out = export_chart(lesson, dest or (EXPORT_DIR / filename), author=self.draft.credits)
        except (PackError, OSError) as exc:
            self._toast(f"Não consegui exportar: {exc}", "err")
            return
        self._toast(f"Exportado: {out}")

    def _test_in_game(self) -> None:
        if not self.draft.events:
            self._toast("Coloque algumas notas ou acordes para testar.", "err")
            return
        self._stop_playback()
        lesson = self.draft.to_lesson()
        menu = self.app.screens["menu"]
        self.app.start_lesson(lesson, wait_mode=menu.wait_mode, speed=menu.speed, return_to="editor")

    # ------------------------------------------------------------------ prompt de texto
    def _handle_prompt_event(self, event: pygame.event.Event) -> None:
        p = self.prompt
        if p is None:
            return
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.prompt = None
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                cb = p["cb"]
                text = p["text"]
                self.prompt = None
                cb(text)
            elif event.key == pygame.K_BACKSPACE:
                p["text"] = p["text"][:-1]
        elif event.type == pygame.TEXTINPUT:
            ch = event.text
            if ch and ord(ch[0]) >= 32 and len(p["text"]) < p.get("max", 60):
                if not p.get("numeric") or ch.isdigit():
                    p["text"] += ch
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if not self._prompt_rect().collidepoint(event.pos):
                self.prompt = None

    def _prompt_rect(self) -> pygame.Rect:
        w, h = pygame.display.get_surface().get_size()
        return pygame.Rect(w // 2 - 260, h // 2 - 70, 520, 140)

    # ------------------------------------------------------------------ atualização
    def update(self, dt: float) -> None:
        self._clock += dt
        if self.playing:
            self._tick_playback(dt)

    # ------------------------------------------------------------------ desenho
    def _btn(self, surf, name: str, rect: pygame.Rect, label: str, mouse, accent=COLOR_ACCENT,
             filled: bool = False, size: int = 13, enabled: bool = True) -> None:
        draw_button(surf, rect, label, mouse, accent=accent, filled=filled, font_size=size, enabled=enabled)
        if enabled:
            self._rects[name] = rect

    def _compute_geom(self, w: int, h: int) -> None:
        top = 186
        tl = pygame.Rect(0, top, w, max(200, h - top - 30))
        sec_y = tl.top + RULER_H
        lanes_y = sec_y + SECTION_H
        avail = tl.bottom - lanes_y - CHORD_H
        lane_h = max(24.0, avail / 6.0)
        self._geom = {
            "tl": tl,
            "sec_y": sec_y,
            "lanes_y": lanes_y,
            "lane_h": lane_h,
            "chord_y": lanes_y + lane_h * 6,
        }

    def draw(self, surf: pygame.Surface) -> None:
        w, h = surf.get_size()
        mouse = pygame.mouse.get_pos()
        self._rects = {}
        self._compute_geom(w, h)
        self.app.backdrop.draw(surf, dim=True, energy=0.05, show_beams=False)
        d = self.draft

        self._draw_header(surf, w, mouse)
        self._draw_params(surf, w, mouse)
        self._draw_tools(surf, w, mouse)
        self._draw_palette(surf, w, mouse)
        self._draw_timeline(surf, w, h)
        self._draw_status(surf, w, h)
        if self.prompt is not None:
            self._draw_prompt(surf, w, h)
        elif self.show_help:
            self._draw_help(surf, w, h)

    def _draw_header(self, surf, w, mouse) -> None:
        d = self.draft
        pygame.draw.rect(surf, COLOR_BG_ALT, (0, 0, w, 54))
        pygame.draw.line(surf, COLOR_BORDER, (0, 54), (w, 54), 1)
        self._btn(surf, "back", pygame.Rect(12, 9, 92, 36), "← Menu", mouse, COLOR_ACCENT)
        draw_text(surf, "CRIADOR DE FASES" + ("  •  não salvo" if d.dirty else ""), (118, 8), size=12,
                  color=COLOR_WARNING if d.dirty else COLOR_TEXT_DIM, bold=True)
        title_r = draw_text(surf, d.title or "Sem título", (118, 24), size=19, color=COLOR_TEXT, bold=True)
        self._rects["title"] = title_r.inflate(8, 4)
        if d.artist:
            art_r = draw_text(surf, d.artist, (title_r.right + 14, 29), size=13, color=COLOR_WARNING, bold=True)
        else:
            art_r = draw_text(surf, "(clique para pôr artista)", (title_r.right + 14, 29), size=12, color=COLOR_TEXT_DIM)
        self._rects["artist"] = art_r.inflate(8, 4)

        x = w - 12
        for name, label, accent, filled, bw in (
            ("export", "Exportar", COLOR_ACCENT_2, False, 92),
            ("save", "Salvar", COLOR_SUCCESS, True, 82),
            ("test", "Testar no jogo", COLOR_WARNING, False, 130),
            ("play", "■ Parar" if self.playing else "▶ Tocar", COLOR_ACCENT, self.playing, 92),
        ):
            x -= bw
            self._btn(surf, name, pygame.Rect(x, 9, bw, 36), label, mouse, accent, filled)
            x -= 8
        x -= 2
        self._btn(surf, "help", pygame.Rect(x - 34, 9, 34, 36), "?", mouse, COLOR_TEXT_DIM)

    def _draw_params(self, surf, w, mouse) -> None:
        d = self.draft
        y = 60
        x = 12
        draw_text(surf, "BPM", (x, y + 13), size=11, color=COLOR_TEXT_DIM, bold=True)
        x += 32
        self._btn(surf, "bpm_dec", pygame.Rect(x, y + 4, 28, 32), "−", mouse, COLOR_ACCENT, size=16)
        r = pygame.Rect(x + 32, y + 4, 52, 32)
        self._btn(surf, "bpm_edit", r, str(int(d.bpm)), mouse, COLOR_ACCENT, size=15)
        self._btn(surf, "bpm_inc", pygame.Rect(x + 88, y + 4, 28, 32), "+", mouse, COLOR_ACCENT, size=16)
        x += 128
        items = [
            ("tsig", {3: "3/4", 4: "4/4", 6: "6/8"}.get(d.time_sig, "4/4"), COLOR_ACCENT, 52),
            ("groove", f"Ritmo: {d.groove}", COLOR_ACCENT_2, 176),
            ("drums", DRUM_LABELS.get(d.drum_style, "Bateria"), COLOR_ACCENT_2, 150),
            ("snap", f"Grade: {SNAP_CHOICES[self.snap_idx][1]}", COLOR_SUCCESS, 98),
            ("metro", "Metrônomo: ON" if self.metronome else "Metrônomo: off", COLOR_WARNING, 124),
            ("diff", "Dificuldade: " + "★" * d.difficulty + "☆" * (4 - d.difficulty), COLOR_WARNING, 170),
        ]
        for name, label, accent, bw in items:
            if x + bw > w - 330:
                break
            filled = (name == "metro" and self.metronome)
            self._btn(surf, name, pygame.Rect(x, y + 4, bw, 32), label, mouse, accent, filled, size=12)
            x += bw + 8
        bx = w - 12
        for name, label, bw in (("zoom_in", "Zoom +", 70), ("zoom_out", "Zoom −", 70), ("redo", "Refazer", 70), ("undo", "Desfazer", 78)):
            bx -= bw
            self._btn(surf, name, pygame.Rect(bx, y + 4, bw, 32), label, mouse, COLOR_TEXT_DIM, size=12)
            bx -= 6

    def _draw_tools(self, surf, w, mouse) -> None:
        y = 102
        pygame.draw.line(surf, COLOR_BORDER, (0, y), (w, y), 1)
        x = 12
        draw_text(surf, "FERRAMENTA", (x, y + 17), size=11, color=COLOR_TEXT_DIM, bold=True)
        x += 92
        for key, label, accent in (("note", "Nota [N]", COLOR_ACCENT), ("chord", "Acorde [C]", COLOR_SUCCESS),
                                   ("section", "Seção [S]", COLOR_WARNING), ("erase", "Apagar [X]", COLOR_DANGER)):
            self._btn(surf, f"tool_{key}", pygame.Rect(x, y + 6, 92, 32), label, mouse, accent, self.tool == key, size=12)
            x += 98
        x += 14
        draw_text(surf, "DURAÇÃO", (x, y + 17), size=11, color=COLOR_TEXT_DIM, bold=True)
        x += 66
        for i, (val, lab) in enumerate(DURATION_CHOICES):
            self._btn(surf, f"dur_{i}", pygame.Rect(x, y + 6, 36, 32), lab, mouse, COLOR_ACCENT, self.dur_idx == i, size=13)
            x += 40
        bx = w - 12
        for name, label, bw in (("delbar", "Apagar compasso", 130), ("dup4", "Duplicar ×4", 100), ("dup1", "Duplicar compasso", 134)):
            bx -= bw
            if bx > x + 10:
                self._btn(surf, name, pygame.Rect(bx, y + 6, bw, 32), label, mouse, COLOR_ACCENT_2, size=12)
            bx -= 6

    def _draw_palette(self, surf, w, mouse) -> None:
        y = 144
        pygame.draw.rect(surf, (16, 20, 32), (0, y, w, 40))
        pygame.draw.line(surf, COLOR_BORDER, (0, y + 40), (w, y + 40), 1)
        if self.tool == "note":
            draw_text(surf, "CASA", (12, y + 13), size=11, color=COLOR_TEXT_DIM, bold=True)
            x = 56
            bw = max(30, min(44, (w - 56 - 14 - 260) // 13))
            for fr in range(13):
                self._btn(surf, f"fret_{fr}", pygame.Rect(x, y + 5, bw, 30), str(fr), mouse, COLOR_ACCENT, self.fret == fr, size=13)
                x += bw + 3
            draw_text(surf, f"{self.fret == 0 and 'corda solta' or f'casa {self.fret}'} • clique numa faixa para pôr a nota",
                      (x + 10, y + 13), size=12, color=COLOR_TEXT_DIM)
        elif self.tool == "chord":
            ids = list(CHORDS.keys())
            bw = max(30, min(52, (w - 24) // len(ids) - 3))
            x = 12
            for cid in ids:
                self._btn(surf, f"chord_{cid}", pygame.Rect(x, y + 5, bw, 30), cid, mouse, CHORDS[cid].color,
                          self.chord_id == cid, size=11 if bw < 40 else 12)
                x += bw + 3
        elif self.tool == "section":
            draw_text(surf, "Clique na faixa SEÇÕES (acima das cordas) para nomear INTRO / VERSO / REFRÃO. "
                            "A bateria muda de energia conforme o nome.", (12, y + 13), size=12, color=COLOR_TEXT_DIM)
        else:
            draw_text(surf, "Clique numa nota ou acorde para apagar (ou use o botão direito do mouse em qualquer ferramenta).",
                      (12, y + 13), size=12, color=COLOR_TEXT_DIM)

    def _draw_timeline(self, surf, w, h) -> None:
        g = self._geom
        tl: pygame.Rect = g["tl"]
        d = self.draft
        bpb = d.beats_per_bar
        lane_h = g["lane_h"]
        left = tl.left + LABEL_W
        prev_clip = surf.get_clip()

        # faixas das cordas
        for s in range(6):
            y = int(self._lane_y(s))
            bg = (22, 27, 44) if (5 - s) % 2 == 0 else (19, 23, 38)
            pygame.draw.rect(surf, bg, (tl.left, y, w, int(lane_h)))
            pygame.draw.line(surf, tuple(int(c * 0.45) for c in STRING_COLORS[s]), (left, y + int(lane_h / 2)),
                             (w, y + int(lane_h / 2)), 1)
            pygame.draw.rect(surf, (14, 17, 28), (tl.left, y, LABEL_W, int(lane_h)))
            draw_text(surf, STRING_SHORT[s], (tl.left + 14, y + lane_h / 2), size=16, color=STRING_COLORS[s], bold=True, align="midleft")
            draw_text(surf, f"{6 - s}ª", (tl.left + 38, y + lane_h / 2), size=11, color=COLOR_TEXT_DIM, align="midleft")
        # faixa de seções, régua e acordes
        pygame.draw.rect(surf, (15, 19, 31), (tl.left, tl.top, w, RULER_H))
        pygame.draw.rect(surf, (28, 24, 18), (tl.left, g["sec_y"], w, SECTION_H))
        draw_text(surf, "SEÇÕES", (tl.left + 8, g["sec_y"] + SECTION_H / 2), size=10, color=COLOR_WARNING, bold=True, align="midleft")
        pygame.draw.rect(surf, (20, 30, 28), (tl.left, g["chord_y"], w, CHORD_H))
        draw_text(surf, "ACORDES", (tl.left + 8, g["chord_y"] + CHORD_H / 2), size=10, color=COLOR_SUCCESS, bold=True, align="midleft")

        surf.set_clip(pygame.Rect(left, tl.top, w - left, tl.height))
        first = int(math.floor(self.scroll / self.snap)) - 1
        last = int(math.ceil((self.scroll + (w - left) / self.ppb) / self.snap)) + 1
        for i in range(max(0, first), last + 1):
            beat = i * self.snap
            x = int(self._x_of(beat))
            is_bar = abs((beat / bpb) - round(beat / bpb)) < 1e-6
            is_beat = abs(beat - round(beat)) < 1e-6
            if is_bar:
                col, wd = (110, 125, 170), 2
            elif is_beat:
                col, wd = (52, 62, 92), 1
            else:
                col, wd = (34, 41, 64), 1
            pygame.draw.line(surf, col, (x, g["sec_y"]), (x, g["chord_y"] + CHORD_H), wd)
            if is_bar:
                draw_text(surf, str(int(beat // bpb) + 1), (x + 5, tl.top + 4), size=12, color=COLOR_TEXT, bold=True)
            elif is_beat and self.ppb >= 48:
                draw_text(surf, str(int(beat % bpb) + 1), (x + 4, tl.top + 6), size=10, color=COLOR_TEXT_DIM)

        # marcadores de seção
        for beat, name in d.sections:
            x = int(self._x_of(beat))
            pygame.draw.line(surf, COLOR_WARNING, (x, g["sec_y"]), (x, g["chord_y"] + CHORD_H), 2)
            tag = get_font(12, True).render(name, True, (30, 22, 10))
            r = pygame.Rect(x + 1, g["sec_y"] + 3, tag.get_width() + 12, SECTION_H - 6)
            pygame.draw.rect(surf, COLOR_WARNING, r, border_radius=5)
            surf.blit(tag, (r.left + 6, r.top + (r.height - tag.get_height()) // 2))

        # eventos
        for ev in d.events:
            x0 = self._x_of(ev.beat)
            wd = max(26.0, ev.duration_beats * self.ppb - 3)
            if x0 + wd < left or x0 > w:
                continue
            sel = ev is self.selected
            if ev.kind == "note":
                y = self._lane_y(ev.string_idx) + 4
                r = pygame.Rect(int(x0), int(y), int(wd), int(lane_h - 8))
                col = STRING_COLORS[ev.string_idx]
                pygame.draw.rect(surf, col, r, border_radius=7)
                pygame.draw.rect(surf, (255, 255, 255) if sel else tuple(int(c * 0.55) for c in col), r,
                                 width=3 if sel else 1, border_radius=7)
                draw_text(surf, str(ev.fret), (r.left + 13, r.centery), size=16, color=(14, 16, 24), bold=True, align="center")
                if wd > 60:
                    draw_text(surf, midi_to_name(string_fret_to_midi(ev.string_idx, ev.fret), with_octave=False),
                              (r.left + 28, r.centery), size=11, color=(14, 16, 24), align="midleft")
            else:
                r = pygame.Rect(int(x0), int(g["chord_y"] + 5), int(wd), CHORD_H - 10)
                col = CHORDS[ev.chord_id].color if ev.chord_id in CHORDS else COLOR_ACCENT
                pygame.draw.rect(surf, col, r, border_radius=8)
                pygame.draw.rect(surf, (255, 255, 255) if sel else tuple(int(c * 0.55) for c in col), r,
                                 width=3 if sel else 1, border_radius=8)
                draw_text(surf, ev.chord_id or "?", (r.left + 10, r.centery), size=17, color=(14, 16, 24), bold=True, align="midleft")

        # fantasma sob o mouse
        zone, beat_raw, s_idx = self._hover
        if self._drag is None and self.tool in ("note", "chord") and not self.prompt:
            ghost_beat = self._snapped(beat_raw)
            gx = self._x_of(ghost_beat)
            gw = max(26.0, self.cur_dur * self.ppb - 3)
            if zone == "string" and self.tool == "note":
                r = pygame.Rect(int(gx), int(self._lane_y(s_idx) + 4), int(gw), int(lane_h - 8))
                pygame.draw.rect(surf, STRING_COLORS[s_idx], r, width=2, border_radius=7)
            elif zone == "chord" and self.tool == "chord":
                r = pygame.Rect(int(gx), int(g["chord_y"] + 5), int(max(gw, self.ppb)), CHORD_H - 10)
                pygame.draw.rect(surf, CHORDS[self.chord_id].color, r, width=2, border_radius=8)

        # cursor de reprodução
        px = int(self._x_of(self.playhead))
        pygame.draw.line(surf, COLOR_DANGER, (px, tl.top), (px, g["chord_y"] + CHORD_H), 2)
        pygame.draw.polygon(surf, COLOR_DANGER, [(px - 6, tl.top), (px + 6, tl.top), (px, tl.top + 9)])
        surf.set_clip(prev_clip)
        pygame.draw.line(surf, COLOR_BORDER, (left, tl.top), (left, g["chord_y"] + CHORD_H), 1)

    def _draw_status(self, surf, w, h) -> None:
        d = self.draft
        r = pygame.Rect(0, h - 30, w, 30)
        pygame.draw.rect(surf, COLOR_BG_ALT, r)
        pygame.draw.line(surf, COLOR_BORDER, (0, r.top), (w, r.top), 1)
        zone, beat_raw, s_idx = self._hover
        bpb = d.beats_per_bar
        if zone in ("string", "chord", "section", "ruler"):
            sb = self._snapped(beat_raw)
            txt = f"Compasso {int(sb // bpb) + 1} • tempo {sb % bpb + 1:g}"
            if zone == "string" and s_idx is not None:
                txt += f" • {STRING_NAMES[s_idx]}"
        else:
            txt = "Clique numa faixa para colocar notas • F1 = ajuda"
        draw_text(surf, txt, (12, r.centery), size=12, color=COLOR_TEXT_DIM, align="midleft")
        if self.selected is not None:
            ev = self.selected
            if ev.kind == "note":
                desc = f"Selecionada: {STRING_NAMES[ev.string_idx]} casa {ev.fret} ({midi_to_name(string_fret_to_midi(ev.string_idx, ev.fret))})"
            else:
                desc = f"Selecionado: acorde {ev.chord_id}"
            draw_text(surf, desc, (w // 2, r.centery), size=12, color=COLOR_WARNING, bold=True, align="center")
        sec = d.duration_seconds()
        info = f"{len(d.events)} eventos • {d.bar_count} compassos • {int(sec // 60)}:{int(sec % 60):02d}"
        draw_text(surf, info, (w - 12, r.centery), size=12, color=COLOR_TEXT, align="midright")

    def _draw_prompt(self, surf, w, h) -> None:
        dim = pygame.Surface((w, h), pygame.SRCALPHA)
        dim.fill((6, 8, 16, 190))
        surf.blit(dim, (0, 0))
        box = self._prompt_rect()
        draw_rounded_panel(surf, box, bg=COLOR_PANEL, border=COLOR_WARNING, radius=14, border_width=2)
        draw_text(surf, self.prompt["label"], (box.left + 20, box.top + 16), size=14, color=COLOR_TEXT_DIM, bold=True)
        field = pygame.Rect(box.left + 20, box.top + 48, box.width - 40, 40)
        draw_rounded_panel(surf, field, bg=(14, 18, 30), border=COLOR_ACCENT, radius=8, border_width=2)
        cursor = "|" if int(self._clock * 2) % 2 == 0 else " "
        draw_text(surf, self.prompt["text"] + cursor, (field.left + 12, field.centery), size=18, color=COLOR_TEXT, align="midleft")
        draw_text(surf, "Enter confirma • Esc cancela", (box.left + 20, box.bottom - 30), size=12, color=COLOR_TEXT_DIM)

    def _draw_help(self, surf, w, h) -> None:
        dim = pygame.Surface((w, h), pygame.SRCALPHA)
        dim.fill((6, 8, 16, 215))
        surf.blit(dim, (0, 0))
        box = pygame.Rect(w // 2 - 430, h // 2 - 230, 860, 460)
        draw_rounded_panel(surf, box, bg=COLOR_PANEL, border=COLOR_ACCENT, radius=16, border_width=2)
        draw_text(surf, "COMO USAR O CRIADOR DE FASES", (box.centerx, box.top + 22), size=20, color=COLOR_ACCENT, bold=True, align="midtop")
        y = box.top + 64
        for head, body in HELP_LINES:
            draw_text(surf, head, (box.left + 24, y), size=13, color=COLOR_WARNING, bold=True)
            font = get_font(13)
            words, line, ly = body.split(" "), "", y
            for wd in words:
                test = f"{line} {wd}".strip()
                if font.size(test)[0] <= box.width - 190:
                    line = test
                else:
                    draw_text(surf, line, (box.left + 150, ly), size=13, color=COLOR_TEXT)
                    ly += 18
                    line = wd
            draw_text(surf, line, (box.left + 150, ly), size=13, color=COLOR_TEXT)
            y = ly + 30
        draw_text(surf, "Pressione F1 ou Esc para fechar", (box.centerx, box.bottom - 28), size=12, color=COLOR_TEXT_DIM, align="midtop")
