"""Modelo do criador de fases (sem UI): edição de notas/acordes, seções, desfazer/refazer e salvamento.

A tela (`ui/screens/editor.py`) só desenha e traduz mouse/teclado em chamadas deste módulo, então
toda a lógica de edição pode ser testada sem abrir janela.
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

from guitar_learn.config import SONGS_DIR
from guitar_learn.music.chart_io import GROOVES_44, GROOVES_68, infer_mode, lesson_to_dict, slugify
from guitar_learn.music.chords import CHORDS
from guitar_learn.music.lessons import ChartEvent, Lesson

MIN_BPM, MAX_BPM = 40.0, 220.0
SNAP_CHOICES: List[Tuple[float, str]] = [(1.0, "1"), (0.5, "1/2"), (0.25, "1/4")]
DURATION_CHOICES: List[Tuple[float, str]] = [(0.25, "¼"), (0.5, "½"), (1.0, "1"), (2.0, "2"), (4.0, "4")]
UNDO_LIMIT = 150


def _snap(value: float, step: float) -> float:
    return round(round(value / step) * step, 4)


@dataclass
class _Snapshot:
    events: List[ChartEvent]
    sections: List[Tuple[float, str]]
    meta: Tuple


@dataclass
class ChartDraft:
    id: str = ""
    title: str = "Minha música"
    artist: str = ""
    bpm: float = 90.0
    time_sig: int = 4
    groove: str = "acoustic_pop"
    drum_style: str = "auto"
    difficulty: int = 2
    description: str = ""
    credits: str = ""
    events: List[ChartEvent] = field(default_factory=list)
    sections: List[Tuple[float, str]] = field(default_factory=list)
    version: int = 0            # sobe a cada alteração (invalida cache do plano de bateria)
    dirty: bool = False
    _undo: List[_Snapshot] = field(default_factory=list, repr=False)
    _redo: List[_Snapshot] = field(default_factory=list, repr=False)

    # ------------------------------------------------------------------ conversão
    @classmethod
    def from_lesson(cls, lesson: Lesson, as_copy: bool = False) -> "ChartDraft":
        events: List[ChartEvent] = []
        sections: List[Tuple[float, str]] = []
        for ev in sorted(lesson.events, key=lambda e: (e.beat, e.string_idx)):
            clone = copy.copy(ev)
            if clone.section:
                sections.append((clone.beat, clone.section))
                clone.section = ""
            events.append(clone)
        draft = cls(
            id="" if as_copy else lesson.id,
            title=(lesson.title + " (cópia)") if as_copy else lesson.title,
            artist=lesson.artist,
            bpm=lesson.bpm,
            time_sig=lesson.time_sig if lesson.time_sig in (3, 4, 6) else 4,
            groove=lesson.groove,
            drum_style=lesson.drum_style,
            difficulty=lesson.difficulty,
            description=lesson.description,
            credits=lesson.credits,
            events=events,
            sections=sections,
        )
        return draft

    def ensure_id(self) -> str:
        if not self.id:
            base = f"user_{slugify(self.title)}"
            existing = {p.stem for p in SONGS_DIR.glob("*.json")} if SONGS_DIR.exists() else set()
            cand, n = base, 2
            while cand in existing:
                cand = f"{base}_{n}"
                n += 1
            self.id = cand
        return self.id

    def to_lesson(self) -> Lesson:
        """Gera o `Lesson` jogável: cada marcador de seção vira o rótulo do 1º evento a partir dele."""
        evs = [copy.copy(e) for e in sorted(self.events, key=lambda e: (e.beat, e.string_idx))]
        for e in evs:
            e.section = ""
        for beat, name in sorted(self.sections):
            target = next((e for e in evs if e.beat >= beat - 1e-4), None)
            if target is not None and not target.section:
                target.section = name
        mode = infer_mode(evs) if evs else "mixed"
        n_chords = len({e.chord_id for e in evs if e.kind == "chord"})
        return Lesson(
            id=self.id or f"user_{slugify(self.title)}",
            title=self.title.strip() or "Sem título",
            subtitle=f"Criada no editor • {len(evs)} eventos",
            category="Música Completa",
            difficulty=self.difficulty,
            mode=mode,
            bpm=self.bpm,
            description=self.description or (f"Fase criada no editor com {n_chords} acordes." if n_chords else "Fase criada no editor."),
            events=evs,
            tier=5,
            artist=self.artist,
            time_sig=self.time_sig,
            groove=self.groove,
            drum_style=self.drum_style,
            source="created",
            credits=self.credits,
        )

    def save(self) -> Path:
        self.ensure_id()
        SONGS_DIR.mkdir(parents=True, exist_ok=True)
        path = SONGS_DIR / f"{self.id}.json"
        path.write_text(json.dumps(lesson_to_dict(self.to_lesson()), indent=2, ensure_ascii=False), encoding="utf-8")
        self.dirty = False
        return path

    # ------------------------------------------------------------------ desfazer / refazer
    def _meta(self) -> Tuple:
        return (self.title, self.artist, self.bpm, self.time_sig, self.groove, self.drum_style, self.difficulty)

    def _snapshot(self) -> _Snapshot:
        return _Snapshot([copy.copy(e) for e in self.events], list(self.sections), self._meta())

    def _restore(self, snap: _Snapshot) -> None:
        self.events = [copy.copy(e) for e in snap.events]
        self.sections = list(snap.sections)
        (self.title, self.artist, self.bpm, self.time_sig, self.groove, self.drum_style, self.difficulty) = snap.meta

    def checkpoint(self) -> None:
        """Chame ANTES de uma alteração para que ela possa ser desfeita."""
        self._undo.append(self._snapshot())
        del self._undo[:-UNDO_LIMIT]
        self._redo.clear()

    def _touch(self) -> None:
        self.version += 1
        self.dirty = True

    def undo(self) -> bool:
        if not self._undo:
            return False
        self._redo.append(self._snapshot())
        self._restore(self._undo.pop())
        self._touch()
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._undo.append(self._snapshot())
        self._restore(self._redo.pop())
        self._touch()
        return True

    # ------------------------------------------------------------------ propriedades
    @property
    def beats_per_bar(self) -> int:
        return max(3, self.time_sig)

    @property
    def last_beat(self) -> float:
        return max((e.beat + e.duration_beats for e in self.events), default=0.0)

    @property
    def bar_count(self) -> int:
        return max(1, int(self.last_beat // self.beats_per_bar) + (1 if self.last_beat % self.beats_per_bar else 0))

    def duration_seconds(self) -> float:
        return (self.last_beat + 2.0) * 60.0 / self.bpm if self.events else 0.0

    # ------------------------------------------------------------------ edição de eventos
    def find_note(self, beat: float, string_idx: int) -> Optional[ChartEvent]:
        for e in self.events:
            if e.kind == "note" and e.string_idx == string_idx and abs(e.beat - beat) < 1e-3:
                return e
        return None

    def find_chord(self, beat: float) -> Optional[ChartEvent]:
        for e in self.events:
            if e.kind == "chord" and abs(e.beat - beat) < 1e-3:
                return e
        return None

    def event_at(self, beat: float, string_idx: Optional[int]) -> Optional[ChartEvent]:
        """Evento sob o cursor: `string_idx` 0..5 = faixa de notas, None = faixa de acordes."""
        best: Optional[ChartEvent] = None
        for e in self.events:
            if string_idx is None:
                if e.kind != "chord":
                    continue
            elif e.kind != "note" or e.string_idx != string_idx:
                continue
            if e.beat - 1e-3 <= beat <= e.beat + max(0.3, e.duration_beats):
                if best is None or e.beat > best.beat:
                    best = e
        return best

    def add_note(self, beat: float, string_idx: int, fret: int, duration: float = 1.0) -> ChartEvent:
        if not 0 <= string_idx <= 5:
            raise ValueError("corda inválida")
        self.checkpoint()
        beat = max(0.0, round(beat, 4))
        old = self.find_note(beat, string_idx)
        if old is not None:
            self.events.remove(old)
        ev = ChartEvent(beat=beat, kind="note", string_idx=string_idx, fret=max(0, min(24, fret)), duration_beats=duration)
        self.events.append(ev)
        self._sort()
        self._touch()
        return ev

    def add_chord(self, beat: float, chord_id: str, duration: float = 4.0) -> ChartEvent:
        if chord_id not in CHORDS:
            raise ValueError("acorde desconhecido")
        self.checkpoint()
        beat = max(0.0, round(beat, 4))
        old = self.find_chord(beat)
        if old is not None:
            self.events.remove(old)
        ev = ChartEvent(beat=beat, kind="chord", chord_id=chord_id, duration_beats=duration, hint=CHORDS[chord_id].name)
        self.events.append(ev)
        self._sort()
        self._touch()
        return ev

    def remove(self, ev: ChartEvent) -> bool:
        if ev in self.events:
            self.checkpoint()
            self.events.remove(ev)
            self._touch()
            return True
        return False

    def move(self, ev: ChartEvent, beat: float, string_idx: Optional[int] = None) -> bool:
        """Move um evento. Se o destino já estiver ocupado pelo mesmo tipo, recusa."""
        beat = max(0.0, round(beat, 4))
        new_string = ev.string_idx if (string_idx is None or ev.kind != "note") else max(0, min(5, string_idx))
        if abs(beat - ev.beat) < 1e-6 and new_string == ev.string_idx:
            return False
        for o in self.events:
            if o is ev or o.kind != ev.kind or abs(o.beat - beat) >= 1e-3:
                continue
            if ev.kind == "chord" or o.string_idx == new_string:
                return False
        self.checkpoint()
        ev.beat, ev.string_idx = beat, new_string
        self._sort()
        self._touch()
        return True

    # Arrastar com o mouse: move "ao vivo" sem poluir o histórico; só o fim do arrasto vira 1 desfazer.
    def begin_drag(self) -> _Snapshot:
        return self._snapshot()

    def move_live(self, ev: ChartEvent, beat: float, string_idx: Optional[int] = None) -> bool:
        beat = max(0.0, round(beat, 4))
        new_string = ev.string_idx if (string_idx is None or ev.kind != "note") else max(0, min(5, string_idx))
        if abs(beat - ev.beat) < 1e-6 and new_string == ev.string_idx:
            return False
        for o in self.events:
            if o is ev or o.kind != ev.kind or abs(o.beat - beat) >= 1e-3:
                continue
            if ev.kind == "chord" or o.string_idx == new_string:
                return False
        ev.beat, ev.string_idx = beat, new_string
        self.version += 1
        self.dirty = True
        return True

    def commit_drag(self, before: _Snapshot, changed: bool) -> None:
        if changed:
            self._undo.append(before)
            del self._undo[:-UNDO_LIMIT]
            self._redo.clear()
            self._sort()
            self._touch()

    def set_fret(self, ev: ChartEvent, fret: int) -> None:
        if ev.kind == "note" and ev.fret != fret:
            self.checkpoint()
            ev.fret = max(0, min(24, fret))
            self._touch()

    def set_chord(self, ev: ChartEvent, chord_id: str) -> None:
        if ev.kind == "chord" and chord_id in CHORDS and ev.chord_id != chord_id:
            self.checkpoint()
            ev.chord_id = chord_id
            ev.hint = CHORDS[chord_id].name
            self._touch()

    def set_duration(self, ev: ChartEvent, duration: float) -> None:
        duration = max(0.25, min(32.0, round(duration, 4)))
        if abs(ev.duration_beats - duration) > 1e-6:
            self.checkpoint()
            ev.duration_beats = duration
            self._touch()

    def _sort(self) -> None:
        self.events.sort(key=lambda e: (e.beat, e.kind != "chord", e.string_idx))

    # ------------------------------------------------------------------ seções
    def section_at(self, beat: float) -> Optional[Tuple[float, str]]:
        for b, name in self.sections:
            if abs(b - beat) < 0.26:
                return (b, name)
        return None

    def set_section(self, beat: float, name: str) -> None:
        """Cria/renomeia (nome vazio remove) o marcador de seção em `beat`."""
        self.checkpoint()
        beat = round(beat, 4)
        self.sections = [(b, n) for b, n in self.sections if abs(b - beat) >= 0.26]
        name = name.strip()[:40]
        if name:
            self.sections.append((beat, name))
        self.sections.sort()
        self._touch()

    # ------------------------------------------------------------------ operações em compassos
    def bar_range(self, bar: int, count: int = 1) -> Tuple[float, float]:
        bpb = self.beats_per_bar
        return bar * bpb, (bar + count) * bpb

    def duplicate_bars(self, bar: int, count: int = 1, times: int = 1) -> int:
        """Copia `count` compassos a partir de `bar` para logo depois, `times` vezes. Devolve nº de eventos novos."""
        start, end = self.bar_range(bar, count)
        src = [e for e in self.events if start - 1e-4 <= e.beat < end - 1e-4]
        src_sections = [(b, n) for b, n in self.sections if start - 1e-4 <= b < end - 1e-4]
        if not src:
            return 0
        self.checkpoint()
        span = end - start
        # empurra o que vem depois para abrir espaço
        shift = span * times
        for e in self.events:
            if e.beat >= end - 1e-4:
                e.beat = round(e.beat + shift, 4)
        self.sections = [((b + shift) if b >= end - 1e-4 else b, n) for b, n in self.sections]
        new_count = 0
        for t in range(1, times + 1):
            for e in src:
                clone = copy.copy(e)
                clone.beat = round(e.beat + span * t, 4)
                self.events.append(clone)
                new_count += 1
            for b, n in src_sections:
                self.sections.append((round(b + span * t, 4), n))
        self._sort()
        self.sections.sort()
        self._touch()
        return new_count

    def delete_bars(self, bar: int, count: int = 1) -> int:
        start, end = self.bar_range(bar, count)
        doomed = [e for e in self.events if start - 1e-4 <= e.beat < end - 1e-4]
        if not doomed:
            return 0
        self.checkpoint()
        span = end - start
        self.events = [e for e in self.events if e not in doomed]
        for e in self.events:
            if e.beat >= end - 1e-4:
                e.beat = round(e.beat - span, 4)
        self.sections = [((b - span) if b >= end - 1e-4 else b, n) for b, n in self.sections if not (start - 1e-4 <= b < end - 1e-4)]
        self._touch()
        return len(doomed)

    # ------------------------------------------------------------------ ajustes gerais
    def set_bpm(self, bpm: float) -> None:
        bpm = max(MIN_BPM, min(MAX_BPM, round(bpm)))
        if bpm != self.bpm:
            self.checkpoint()
            self.bpm = bpm
            self._touch()

    def set_time_sig(self, tsig: int) -> None:
        if tsig in (3, 4, 6) and tsig != self.time_sig:
            self.checkpoint()
            self.time_sig = tsig
            if tsig == 6 and self.groove not in GROOVES_68:
                self.groove = GROOVES_68[0]
            elif tsig != 6 and self.groove not in GROOVES_44:
                self.groove = "acoustic_pop"
            self._touch()

    def cycle_groove(self, direction: int = 1) -> str:
        options = GROOVES_68 if self.time_sig == 6 else GROOVES_44
        idx = options.index(self.groove) if self.groove in options else 0
        self.checkpoint()
        self.groove = options[(idx + direction) % len(options)]
        self._touch()
        return self.groove

    def cycle_drum_style(self) -> str:
        order = ["auto", "classic", "off"]
        self.checkpoint()
        self.drum_style = order[(order.index(self.drum_style) + 1) % 3] if self.drum_style in order else "auto"
        self._touch()
        return self.drum_style

    def set_text(self, field_name: str, value: str) -> None:
        if field_name in ("title", "artist", "description") and getattr(self, field_name) != value:
            self.checkpoint()
            setattr(self, field_name, value.strip()[:60 if field_name != "description" else 300])
            self._touch()

    def set_difficulty(self, value: int) -> None:
        value = max(1, min(4, value))
        if value != self.difficulty:
            self.checkpoint()
            self.difficulty = value
            self._touch()

    def warnings(self) -> List[str]:
        out: List[str] = []
        if not self.events:
            out.append("A fase está vazia.")
        if not self.title.strip():
            out.append("Dê um título à fase.")
        return out
