"""Leitura/escrita e VALIDAÇÃO de charts (músicas) em JSON.

É a única porta de entrada de charts vindos de fora (Cifra Club, editor, arquivos `.vfchart`
compartilhados por outras pessoas). Tudo que entra é validado e limitado, para que um arquivo
mal feito (ou malicioso) nunca derrube o jogo.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

from guitar_learn.audio.grooves import _GROOVES_44, _GROOVES_68, infer_groove_for_custom_song
from guitar_learn.music.chords import CHORDS
from guitar_learn.music.lessons import ChartEvent, Lesson

CHART_SCHEMA_VERSION = 1
MAX_EVENTS = 20000
MAX_BEAT = 4000.0
VALID_TIME_SIGS = (3, 4, 6)
VALID_DRUM_STYLES = ("auto", "classic", "off")
ALL_GROOVES = sorted(set(_GROOVES_44) | set(_GROOVES_68))
GROOVES_44 = list(_GROOVES_44)
GROOVES_68 = list(_GROOVES_68)

_EVENT_KEYS = ("beat", "kind", "duration_beats", "string_idx", "fret", "chord_id", "strum", "hint", "section")


class ChartError(ValueError):
    """Chart inválido (mensagem já em português e pronta para mostrar ao usuário)."""


def slugify(text: str, fallback: str = "musica") -> str:
    s = re.sub(r"[^a-z0-9]+", "_", (text or "").lower().encode("ascii", "ignore").decode()).strip("_")
    return (s or fallback)[:48]


def _clip_text(value: Any, limit: int) -> str:
    return str(value if value is not None else "").replace("\r", " ").replace("\n", " ").strip()[:limit]


def _num(value: Any, name: str, lo: float, hi: float, default: float | None = None) -> float:
    if value is None and default is not None:
        return default
    try:
        x = float(value)
    except (TypeError, ValueError):
        raise ChartError(f"Campo '{name}' inválido.")
    if x != x or not (lo <= x <= hi):  # NaN ou fora do intervalo
        raise ChartError(f"Campo '{name}' fora do intervalo ({lo:g} a {hi:g}).")
    return x


def event_from_dict(raw: Dict[str, Any]) -> ChartEvent:
    if not isinstance(raw, dict):
        raise ChartError("Evento inválido.")
    kind = raw.get("kind", "note")
    if kind not in ("note", "chord"):
        raise ChartError(f"Tipo de evento desconhecido: {kind!r}.")
    beat = _num(raw.get("beat"), "beat", 0.0, MAX_BEAT)
    dur = _num(raw.get("duration_beats"), "duration_beats", 0.05, 64.0, default=1.0)
    strum = raw.get("strum", "down")
    if strum not in ("down", "up"):
        strum = "down"
    ev = ChartEvent(
        beat=round(beat, 4),
        kind=kind,
        duration_beats=round(dur, 4),
        strum=strum,
        hint=_clip_text(raw.get("hint"), 80),
        section=_clip_text(raw.get("section"), 80),
    )
    if kind == "note":
        ev.string_idx = int(_num(raw.get("string_idx"), "string_idx", 0, 5))
        ev.fret = int(_num(raw.get("fret"), "fret", 0, 24, default=0))
    else:
        cid = raw.get("chord_id")
        if cid not in CHORDS:
            raise ChartError(f"Acorde desconhecido: {cid!r}.")
        ev.chord_id = cid
    return ev


def event_to_dict(ev: ChartEvent) -> Dict[str, Any]:
    return {
        "beat": round(float(ev.beat), 4),
        "kind": ev.kind,
        "duration_beats": round(float(ev.duration_beats), 4),
        "string_idx": int(ev.string_idx),
        "fret": int(ev.fret),
        "chord_id": ev.chord_id,
        "strum": ev.strum,
        "hint": ev.hint,
        "section": ev.section,
    }


def infer_mode(events: List[ChartEvent]) -> str:
    kinds = {e.kind for e in events}
    if kinds == {"note"}:
        return "notes"
    if kinds == {"chord"}:
        return "chords"
    return "mixed"


def lesson_to_dict(lesson: Lesson) -> Dict[str, Any]:
    return {
        "schema": CHART_SCHEMA_VERSION,
        "id": lesson.id,
        "title": lesson.title,
        "subtitle": lesson.subtitle,
        "category": lesson.category,
        "difficulty": lesson.difficulty,
        "mode": lesson.mode,
        "bpm": lesson.bpm,
        "description": lesson.description,
        "tier": lesson.tier,
        "artist": lesson.artist,
        "time_sig": lesson.time_sig,
        "groove": lesson.groove,
        "drum_style": lesson.drum_style,
        "source": lesson.source,
        "credits": lesson.credits,
        "events": [event_to_dict(e) for e in sorted(lesson.events, key=lambda e: (e.beat, e.string_idx))],
    }


def lesson_from_dict(raw: Dict[str, Any], default_source: str = "pack", strict: bool = False) -> Lesson:
    """Converte e valida um dict em `Lesson`.

    strict=True  -> qualquer evento ruim derruba o chart (usado ao importar pacotes de terceiros).
    strict=False -> eventos ruins são descartados (compatível com arquivos antigos do Cifra Club).
    """
    if not isinstance(raw, dict):
        raise ChartError("O arquivo não contém um chart válido.")
    schema = int(raw.get("schema", 1) or 1)
    if schema > CHART_SCHEMA_VERSION:
        raise ChartError("Este chart foi criado numa versão mais nova do jogo. Atualize o Violão Flash.")
    raw_events = raw.get("events")
    if not isinstance(raw_events, list) or not raw_events:
        raise ChartError("O chart não tem nenhuma nota ou acorde.")
    if len(raw_events) > MAX_EVENTS:
        raise ChartError(f"Chart grande demais (máximo {MAX_EVENTS} eventos).")

    events: List[ChartEvent] = []
    for item in raw_events:
        try:
            events.append(event_from_dict(item))
        except ChartError:
            if strict:
                raise
    if not events:
        raise ChartError("Nenhum evento válido encontrado no chart.")
    events.sort(key=lambda e: (e.beat, e.string_idx))

    title = _clip_text(raw.get("title"), 60)
    if not title:
        raise ChartError("O chart precisa de um título.")
    lesson_id = slugify(str(raw.get("id") or title), fallback="chart")
    bpm = _num(raw.get("bpm"), "bpm", 30.0, 300.0, default=88.0)
    tsig = int(_num(raw.get("time_sig"), "time_sig", 3, 6, default=4))
    if tsig not in VALID_TIME_SIGS:
        tsig = 4
    mode = raw.get("mode") if raw.get("mode") in ("notes", "chords", "mixed") else infer_mode(events)
    groove = raw.get("groove")
    if groove not in ALL_GROOVES:
        groove = infer_groove_for_custom_song(bpm, mode, time_sig=tsig)
    drum_style = raw.get("drum_style", "auto")
    if drum_style not in VALID_DRUM_STYLES:
        drum_style = "auto"
    difficulty = int(_num(raw.get("difficulty"), "difficulty", 1, 4, default=2))
    return Lesson(
        id=lesson_id,
        title=title,
        subtitle=_clip_text(raw.get("subtitle"), 90) or "Chart da comunidade",
        category=_clip_text(raw.get("category"), 40) or "Música Completa",
        difficulty=difficulty,
        mode=mode,
        bpm=bpm,
        description=_clip_text(raw.get("description"), 400),
        events=events,
        tier=int(_num(raw.get("tier"), "tier", 1, 5, default=5)),
        artist=_clip_text(raw.get("artist"), 60),
        time_sig=tsig,
        groove=groove,
        drum_style=drum_style,
        source=_clip_text(raw.get("source"), 20) or default_source,
        credits=_clip_text(raw.get("credits"), 80),
    )
