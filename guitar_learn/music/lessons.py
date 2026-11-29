"""Trilha progressiva estilo Guitar Hero: do dedilhado iniciante a músicas completas de duração real."""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from typing import List, Optional, Sequence, Tuple

from guitar_learn.audio.grooves import infer_groove_for_custom_song
from guitar_learn.config import SONGS_DIR
from guitar_learn.music.chords import CHORDS
from guitar_learn.music.theory import midi_to_name, string_fret_to_midi


TIER_NAMES = {
    1: "Fase 1: Dedilhado",
    2: "Fase 2: Riffs",
    3: "Fase 3: Acordes",
    4: "Fase 4: Músicas Reais",
    5: "Importadas (Cifra Club)",
}


@dataclass
class ChartEvent:
    """Um evento na pista: ou uma nota individual (corda + casa) ou um acorde completo."""
    beat: float                      # Posição em batidas (começando em 0.0)
    kind: str                        # "note" ou "chord"
    duration_beats: float = 1.0
    # Para kind == "note"
    string_idx: int = 0              # 0=6ª(E2) .. 5=1ª(E4)
    fret: int = 0
    # Para kind == "chord"
    chord_id: Optional[str] = None
    strum: str = "down"              # "down" (↓) ou "up" (↑)
    # Rótulo amigável opcional (dica / letra) e seção musical ("INTRO — DEDILHADO", "REFRÃO", etc.)
    hint: str = ""
    section: str = ""

    @property
    def target_midi(self) -> int:
        if self.kind == "note":
            return string_fret_to_midi(self.string_idx, self.fret)
        return 0

    @property
    def display_label(self) -> str:
        if self.kind == "chord" and self.chord_id:
            return self.chord_id
        return midi_to_name(self.target_midi, with_octave=False)


@dataclass
class Lesson:
    id: str
    title: str
    subtitle: str
    category: str          # "Dedilhado", "Riffs", "Acordes", "Música Completa"
    difficulty: int        # 1..4
    mode: str              # "notes", "chords" ou "mixed" (híbrido: dedilhado + acordes!)
    bpm: float
    description: str
    events: List[ChartEvent] = field(default_factory=list)
    tier: int = 1          # 1..4 (progressivo), 5 (importadas)
    artist: str = ""
    time_sig: int = 4      # 4 (4/4) ou 6 (6/8)
    groove: str = "acoustic_pop"  # Estilo da bateria/percussão que segue o ritmo real da música
    drum_style: str = "auto"      # "auto" (arranjo adaptativo), "classic" (compasso fixo) ou "off"
    source: str = "builtin"       # "builtin", "imported" (cifra), "created" (editor) ou "pack" (.vfchart)
    credits: str = ""             # Autor do chart (quando vem de um pacote da comunidade)

    def duration_seconds(self, speed: float = 1.0) -> float:
        if not self.events:
            return 0.0
        last_beat = max(e.beat + e.duration_beats for e in self.events)
        sec_per_beat = 60.0 / (self.bpm * speed)
        return (last_beat + 2.0) * sec_per_beat


def _n(
    beat: float,
    string_idx: int,
    fret: int,
    dur: float = 1.0,
    hint: str = "",
    section: str = "",
) -> ChartEvent:
    return ChartEvent(
        beat=beat,
        kind="note",
        string_idx=string_idx,
        fret=fret,
        duration_beats=dur,
        hint=hint,
        section=section,
    )


def _c(
    beat: float,
    chord_id: str,
    dur: float = 4.0,
    strum: str = "down",
    hint: str = "",
    section: str = "",
) -> ChartEvent:
    return ChartEvent(
        beat=beat,
        kind="chord",
        chord_id=chord_id,
        duration_beats=dur,
        strum=strum,
        hint=hint or (CHORDS[chord_id].name if chord_id in CHORDS else ""),
        section=section,
    )


def _append_chord_section(
    events: List[ChartEvent],
    beat: float,
    section_name: str,
    seq: Sequence[Tuple[str, float]],
) -> float:
    for idx, (cid, dur) in enumerate(seq):
        events.append(_c(beat, cid, dur=dur, section=section_name if idx == 0 else ""))
        beat += dur
    return beat


def _append_note_phrase(
    events: List[ChartEvent],
    beat: float,
    section_name: str,
    notes: Sequence[Tuple[int, int, float, str]],
) -> float:
    for idx, (s, f, dur, hint) in enumerate(notes):
        events.append(_n(beat, s, f, dur, hint, section_name if idx == 0 else ""))
        beat += dur
    return beat


def build_builtin_lessons() -> List[Lesson]:
    """Cria a trilha completa estilo Guitar Hero com arranjos longos (1m45s a 3m00s)."""
    lessons: List[Lesson] = []

    # =========================================================================
    # FASE 1 — DEDILHADO INICIANTE (Cordas soltas, arpejos e melodias completas)
    # =========================================================================

    # 1. Aquecimento: Cordas Soltas e Dedilhado P-i-m-a (~1m45s)
    ev1: List[ChartEvent] = []
    b = 0.0
    # Primeiras 6 notas: 6 cordas soltas subindo (E2 -> E4)
    for s in range(6):
        sec = "AQUECIMENTO — SUBINDO AS 6 CORDAS" if s == 0 else ""
        ev1.append(_n(b, s, 0, 1.5, f"{6 - s}ª corda solta", sec))
        b += 2.0
    # Descendo das agudas às graves
    for idx, s in enumerate([5, 4, 3, 2, 1, 0]):
        ev1.append(_n(b, s, 0, 1.5, f"{6 - s}ª corda solta", "DESCENDO AS 6 CORDAS" if idx == 0 else ""))
        b += 2.0
    # Ciclo 1 e 2: Dedilhado clássico P-i-m-a (6-3-4-5-4-3, 5-3-4-5-4-3, 4-3-4-5-4-3)
    pima_cycle = [
        (0, "Polegar na 6ª (Mi)"), (3, ""), (4, ""), (5, ""), (4, ""), (3, ""),
        (1, "Polegar na 5ª (Lá)"), (3, ""), (4, ""), (5, ""), (4, ""), (3, ""),
        (2, "Polegar na 4ª (Ré)"), (3, ""), (4, ""), (5, ""), (4, ""), (3, ""),
        (1, "Volta na 5ª (Lá)"), (3, ""), (4, ""), (5, ""), (4, ""), (3, ""),
    ]
    for rep in range(3):
        sec = (
            "DEDILHADO CLÁSSICO (P-i-m-a)" if rep == 0
            else ("CICLO 2 — MANTENHA O BALANÇO!" if rep == 1 else "CICLO 3 — FLUINDO NO RITMO!")
        )
        for i, (s, h) in enumerate(pima_cycle):
            ev1.append(_n(b, s, 0, 1.0, h, sec if i == 0 else ""))
            b += 1.0
    # Dedilhado alternado de polegares + arpejo final
    alt_bass = [
        (0, "6ª"), (4, ""), (1, "5ª"), (4, ""), (2, "4ª"), (5, ""), (1, "5ª"), (4, ""),
        (0, "6ª"), (3, ""), (4, ""), (5, ""), (4, ""), (3, ""), (1, "5ª"), (3, ""),
        (4, ""), (5, ""), (4, ""), (3, ""), (0, "Final em Mi!"), (3, ""), (4, ""), (5, "Deixe soar!"),
    ]
    for i, (s, h) in enumerate(alt_bass):
        dur = 2.5 if i == len(alt_bass) - 1 else 1.0
        ev1.append(_n(b, s, 0, dur, h, "FINALIZAÇÃO — ALTERNANDO OS BAIXOS" if i == 0 else ""))
        b += dur

    lessons.append(
        Lesson(
            id="01_cordas_soltas",
            title="1. Aquecimento: Dedilhado nas 6 Cordas",
            subtitle="Sessão completa de cordas soltas e dedilhado P-i-m-a (~1m45s)",
            category="Dedilhado",
            tier=1,
            difficulty=1,
            mode="notes",
            bpm=78.0,
            artist="Treino Essencial",
            groove="soft_acoustic",
            description="Aqueça a mão direita com subidas, descidas e 3 ciclos completos do padrão clássico de dedilhado P-i-m-a.",
            events=ev1,
        )
    )

    # 2. Nothing Else Matters (Arranjo Longo em Dedilhado) — Metallica (~2m05s)
    ev2: List[ChartEvent] = []
    b = 0.0
    em_open = [0, 3, 4, 5, 4, 3]
    # Intro: 4 compassos de Em solto
    for bar in range(4):
        sec = "INTRO — ARPEJO EM Em (CORDAS SOLTAS)" if bar == 0 else ""
        for idx, s in enumerate(em_open):
            ev2.append(_n(b, s, 0, 1.0, "Cordas soltas!" if (bar == 0 and idx == 0) else "", sec if idx == 0 else ""))
            b += 1.0
    # Melodia principal (duas voltas completas!)
    mel_bars = [
        [(0, 0, "Solta"), (3, 0, ""), (4, 0, ""), (5, 7, "1ª corda, casa 7!"), (4, 0, ""), (3, 0, "")],
        [(0, 0, ""), (3, 0, ""), (4, 0, ""), (5, 7, "Casa 7"), (5, 8, "Casa 8"), (5, 7, "Casa 7")],
        [(1, 0, "5ª solta (Lá)"), (3, 0, ""), (4, 0, ""), (5, 5, "Casa 5"), (5, 3, "Casa 3"), (5, 2, "Casa 2")],
        [(0, 0, "Volta Em"), (3, 0, ""), (4, 0, ""), (5, 0, "Solta!"), (4, 0, ""), (3, 0, "")],
    ]
    for rep in range(2):
        for bi, bar_notes in enumerate(mel_bars):
            sec = (
                "MELODIA PRINCIPAL — 1ª CORDA" if (rep == 0 and bi == 0)
                else ("SEGUNDA VOLTA — MELODIA" if (rep == 1 and bi == 0) else "")
            )
            for ni, (s, f, h) in enumerate(bar_notes):
                ev2.append(_n(b, s, f, 1.0, h, sec if ni == 0 else ""))
                b += 1.0
    # Verso dedilhado: Em -> D -> C -> Em (3 voltas!)
    nem_verse = [
        ("Em", [(0, 0), (3, 0), (4, 0), (5, 0), (4, 0), (3, 0)]),
        ("D",  [(2, 0), (3, 2), (4, 3), (5, 2), (4, 3), (3, 2)]),
        ("C",  [(1, 3), (2, 2), (3, 0), (4, 1), (3, 0), (2, 2)]),
        ("Em", [(0, 0), (3, 0), (4, 0), (5, 0), (4, 0), (3, 0)]),
    ]
    for rep in range(3):
        for ci, (cname, seq) in enumerate(nem_verse):
            sec = (
                "VERSO 1 — DEDILHADO (Em → D → C)" if (rep == 0 and ci == 0)
                else ("VERSO 2 — SO CLOSE NO MATTER HOW FAR" if (rep == 1 and ci == 0)
                      else ("PONTE — EMOÇÃO NO ARPEJO" if (rep == 2 and ci == 0) else ""))
            )
            for ni, (s, f) in enumerate(seq):
                ev2.append(_n(b, s, f, 1.0, f"Posição de {cname}" if ni == 0 else "", sec if ni == 0 else ""))
                b += 1.0
    # Ponte G -> B7(B) -> Em (2x)
    nem_bridge = [
        ("G",  [(0, 3), (3, 0), (4, 0), (5, 3), (4, 0), (3, 0)]),
        ("D",  [(2, 0), (3, 2), (4, 3), (5, 2), (4, 3), (3, 2)]),
        ("C",  [(1, 3), (2, 2), (3, 0), (4, 1), (5, 0), (4, 1)]),
        ("Em", [(0, 0), (3, 0), (4, 0), (5, 0), (4, 0), (3, 0)]),
    ]
    for rep in range(2):
        for ci, (cname, seq) in enumerate(nem_bridge):
            sec = "REFRÃO — NOTHING ELSE MATTERS!" if (rep == 0 and ci == 0) else ""
            for ni, (s, f) in enumerate(seq):
                ev2.append(_n(b, s, f, 1.0, f"Arpejo {cname}" if ni == 0 else "", sec if ni == 0 else ""))
                b += 1.0
    # Outro: reprise da melodia + Em final
    for bi, bar_notes in enumerate(mel_bars):
        sec = "OUTRO — REPRISE FINAL" if bi == 0 else ""
        for ni, (s, f, h) in enumerate(bar_notes):
            ev2.append(_n(b, s, f, 1.0, h, sec if ni == 0 else ""))
            b += 1.0
    for idx, s in enumerate([0, 3, 4, 5, 4, 3, 0]):
        dur = 3.0 if idx == 6 else 1.0
        ev2.append(_n(b, s, 0, dur, "Deixe soar!" if idx == 6 else "", ""))
        b += dur

    lessons.append(
        Lesson(
            id="02_nothing_else_matters",
            title="2. Nothing Else Matters",
            subtitle="Arranjo completo em dedilhado: Intro, Melodia, Versos, Refrão e Outro",
            category="Dedilhado",
            tier=1,
            difficulty=1,
            mode="notes",
            bpm=108.0,
            artist="Metallica",
            time_sig=6,
            groove="ballad_68",
            description="Toque o arranjo estendido do dedilhado mais icônico do Rock — da intro em cordas soltas aos arpejos de verso e refrão!",
            events=ev2,
        )
    )

    # 3. Asa Branca — Luiz Gonzaga (EXATO em compassos 4/4 de Baião: 16 tempos por seção!)
    asa_parte_a = [
        # Compasso 1 (4.0): Sol-Lá-Si-Ré-Ré
        (3, 0, 0.5, "Sol (3ª solta)"), (3, 2, 0.5, "Lá (casa 2)"), (4, 0, 1.0, "Si (2ª solta)"),
        (4, 3, 1.0, "Ré (casa 3)"), (4, 3, 1.0, "Ré"),
        # Compasso 2 (4.0): Si-Dó-Dó
        (4, 0, 1.0, "Si"), (4, 1, 1.5, "Dó (casa 1)"), (4, 1, 1.5, "Dó"),
        # Compasso 3 (4.0): Sol-Lá-Si-Ré-Ré
        (3, 0, 0.5, "Sol"), (3, 2, 0.5, "Lá"), (4, 0, 1.0, "Si"),
        (4, 3, 1.0, "Ré"), (4, 3, 1.0, "Ré"),
        # Compasso 4 (4.0): Dó-Si (sustenta)
        (4, 1, 1.0, "Dó"), (4, 0, 3.0, "Si (sustenta)"),
    ]
    asa_parte_b = [
        # Compasso 1 (4.0): Sol-Sol-Lá-Si-Ré-Ré
        (3, 0, 0.5, "Sol"), (3, 0, 0.5, "Sol"), (3, 2, 0.5, "Lá"), (4, 0, 0.5, "Si"),
        (4, 3, 1.0, "Ré"), (4, 3, 1.0, "Ré"),
        # Compasso 2 (4.0): Dó-Si-Sol-Dó
        (4, 1, 1.0, "Dó"), (4, 0, 1.0, "Si"), (3, 0, 1.0, "Sol"), (4, 1, 1.0, "Dó"),
        # Compasso 3 (4.0): Si-Si-Lá-Lá-Si
        (4, 0, 0.75, "Si"), (4, 0, 0.75, "Si"), (3, 2, 1.0, "Lá"), (3, 2, 0.75, "Lá"), (4, 0, 0.75, "Si"),
        # Compasso 4 (4.0): Lá-Lá-Sol-Sol
        (3, 2, 0.75, "Lá"), (3, 2, 0.75, "Lá"), (3, 0, 1.0, "Sol"), (3, 0, 1.5, "Sol"),
    ]
    asa_interludio = [
        (0, 3, 1.0, "Baixo Sol"), (3, 0, 1.0, ""), (4, 0, 1.0, ""), (5, 3, 1.0, "Sol agudo"),
        (1, 3, 1.0, "Baixo Dó"), (3, 0, 1.0, ""), (4, 1, 1.0, ""), (5, 0, 1.0, ""),
        (2, 0, 1.0, "Baixo Ré"), (3, 2, 1.0, ""), (4, 3, 1.0, ""), (5, 2, 1.0, ""),
        (0, 3, 1.0, "Baixo Sol"), (3, 0, 1.0, ""), (4, 0, 1.0, ""), (3, 0, 1.0, ""),
    ]
    ev3: List[ChartEvent] = []
    b = 0.0
    b = _append_note_phrase(ev3, b, "INTRO — TEMA ASA BRANCA", asa_parte_a)
    b = _append_note_phrase(ev3, b, "REFRÃO 1 — QUANDO OLHEI A TERRA ARDENDO", asa_parte_b)
    b = _append_note_phrase(ev3, b, "INTERLÚDIO — BAIXOS E ARPEJOS", asa_interludio)
    b = _append_note_phrase(ev3, b, "VERSO 2 — TEMA PRINCIPAL", asa_parte_a)
    b = _append_note_phrase(ev3, b, "REFRÃO 2 — SEGURA O BAIÃO!", asa_parte_b)
    b = _append_note_phrase(ev3, b, "INTERLÚDIO 2 — BAIXOS", asa_interludio)
    b = _append_note_phrase(ev3, b, "VERSO FINAL — ASA BRANCA", asa_parte_a)
    b = _append_note_phrase(ev3, b, "REFRÃO FINAL — ASA BRANCA", asa_parte_b)

    lessons.append(
        Lesson(
            id="03_asa_branca",
            title="3. Asa Branca",
            subtitle="Versão completa no ritmo real de Baião (~1m35s)",
            category="Dedilhado",
            tier=1,
            difficulty=1,
            mode="notes",
            bpm=82.0,
            artist="Luiz Gonzaga",
            groove="baiao",
            description="Toque Asa Branca sincronizada com a levada autêntica de Baião (zabumba + ganzá) usando apenas as casas 0 a 3!",
            events=ev3,
        )
    )

    # =========================================================================
    # FASE 2 — RIFFS & MELODIAS CLÁSSICAS (Versões completas!)
    # =========================================================================

    # 4. Come As You Are — Nirvana (EXATO em 8 tempos = 2 compassos 4/4 p/ travar na caixa!)
    caya_riff = [
        (0.0, 0, 0), (0.5, 0, 0), (1.0, 0, 1), (1.5, 0, 2),
        (2.0, 1, 0), (2.5, 0, 2), (3.0, 1, 0), (3.5, 0, 2),
        (4.0, 0, 2), (4.5, 0, 1), (5.0, 0, 0), (5.5, 1, 2),
        (6.0, 0, 0), (7.0, 0, 0),
    ]
    caya_chorus = [
        # Memória / Refrão (F# -> A em 2 compassos 4/4)
        (0.0, 0, 2), (1.0, 0, 2), (2.0, 1, 0), (3.0, 1, 0),
        (4.0, 0, 2), (5.0, 0, 2), (6.0, 1, 0), (7.0, 1, 0),
    ]
    caya_bridge = [
        # "And I swear that I don't have a gun..." (B -> D em 2 compassos 4/4)
        (0.0, 1, 2), (1.0, 1, 2), (2.0, 2, 0), (3.0, 2, 0),
        (4.0, 1, 2), (5.0, 1, 2), (6.0, 2, 0), (7.0, 2, 0),
    ]
    ev4: List[ChartEvent] = []
    caya_blocks = [
        ("INTRO — RIFF PRINCIPAL", caya_riff),
        ("INTRO — SEGUNDA VOLTA", caya_riff),
        ("VERSO 1 — COME AS YOU ARE", caya_riff),
        ("", caya_riff),
        ("", caya_riff),
        ("REFRÃO 1 — MEMORIA!", caya_chorus),
        ("", caya_chorus),
        ("VERSO 2 — AS A FRIEND", caya_riff),
        ("", caya_riff),
        ("", caya_riff),
        ("REFRÃO 2 — MEMORIA!", caya_chorus),
        ("", caya_chorus),
        ("PONTE — AND I SWEAR...", caya_bridge),
        ("", caya_bridge),
        ("SOLO — RIFF PRINCIPAL", caya_riff),
        ("", caya_riff),
        ("REFRÃO FINAL!", caya_chorus),
        ("OUTRO — RIFF CLÁSSICO", caya_riff),
    ]
    for bi, (sec_name, blk) in enumerate(caya_blocks):
        off = bi * 8.0
        for idx, (dt, s, f) in enumerate(blk):
            ev4.append(_n(off + dt, s, f, 0.5, "6ª e 5ª cordas" if (bi == 0 and idx == 0) else "", sec_name if idx == 0 else ""))

    lessons.append(
        Lesson(
            id="04_come_as_you_are",
            title="4. Come As You Are",
            subtitle="Música completa com levada Grunge real (Intro, Versos, Refrão e Ponte)",
            category="Riffs",
            tier=2,
            difficulty=2,
            mode="notes",
            bpm=90.0,
            artist="Nirvana",
            groove="grunge",
            description="Toque a estrutura completa do clássico dos anos 90 perfeitamente encaixada no groove grunge!",
            events=ev4,
        )
    )

    # 5. Seven Nation Army — The White Stripes (~2m05s)
    sna_a = [
        (0.0, 2, 2, 1.5), (1.5, 2, 2, 0.5), (2.0, 3, 0, 0.75),
        (2.75, 2, 2, 0.75), (3.5, 2, 0, 0.5), (4.0, 1, 3, 2.0), (6.0, 1, 2, 2.0),
    ]
    sna_b = [
        (0.0, 2, 2, 1.5), (1.5, 2, 2, 0.5), (2.0, 3, 0, 0.75),
        (2.75, 2, 2, 0.75), (3.5, 2, 0, 0.5), (4.0, 1, 3, 0.75),
        (4.75, 2, 0, 0.75), (5.5, 1, 3, 0.5), (6.0, 1, 2, 2.0),
    ]
    sna_pre = [
        # Pré-refrão crescente (G -> A na 6ª/5ª cordas!)
        (0.0, 0, 3, 1.0), (1.0, 0, 3, 1.0), (2.0, 0, 3, 1.0), (3.0, 0, 3, 1.0),
        (4.0, 1, 0, 1.0), (5.0, 1, 0, 1.0), (6.0, 1, 0, 1.0), (7.0, 1, 0, 1.0),
    ]
    sna_high = [
        # Solo uma oitava acima na 1ª e 2ª cordas!
        (0.0, 5, 0, 1.5), (1.5, 5, 0, 0.5), (2.0, 5, 3, 0.75),
        (2.75, 5, 0, 0.75), (3.5, 4, 3, 0.5), (4.0, 4, 1, 2.0), (6.0, 4, 0, 2.0),
    ]
    sna_structure = [
        ("INTRO — RIFF DE ESTÁDIO", sna_a),
        ("", sna_a),
        ("VERSO 1 — I'M GONNA FIGHT 'EM ALL", sna_a),
        ("", sna_a),
        ("VARIAÇÃO RÍTMICA", sna_b),
        ("", sna_a),
        ("PRÉ-REFRÃO — SUBINDO A ENERGIA!", sna_pre),
        ("REFRÃO 1 — EXPLOSÃO!", sna_a),
        ("", sna_b),
        ("", sna_a),
        ("", sna_b),
        ("VERSO 2 — MANTENHA O COMBO!", sna_a),
        ("", sna_a),
        ("", sna_b),
        ("PRÉ-REFRÃO 2!", sna_pre),
        ("SOLO — OITAVA ACIMA (1ª E 2ª CORDAS)!", sna_high),
        ("", sna_high),
        ("REFRÃO FINAL — ESTÁDIO INTEIRO!", sna_a),
        ("", sna_b),
        ("OUTRO — FINALIZAÇÃO!", sna_a),
    ]
    ev5: List[ChartEvent] = []
    for rep, (sec_name, phrase) in enumerate(sna_structure):
        off = rep * 8.0
        for idx, (dt, s, f, dur) in enumerate(phrase):
            ev5.append(_n(off + dt, s, f, dur, "", sec_name if idx == 0 else ""))

    lessons.append(
        Lesson(
            id="05_seven_nation_army",
            title="5. Seven Nation Army",
            subtitle="Versão de estádio completa com bateria 4-no-chão, Pré-Refrão e Solo!",
            category="Riffs",
            tier=2,
            difficulty=2,
            mode="notes",
            bpm=108.0,
            artist="The White Stripes",
            groove="stomp_rock",
            description="Sinta a energia completa de show com o bumbo 4-no-chão de estádio: intro, versos, pré-refrão crescente, solo e refrão!",
            events=ev5,
        )
    )

    # 6. Smoke on the Water — Deep Purple (EXATO em 16 tempos = 4 compassos 4/4!)
    riff_phrase = [
        # Compasso 1: 0 - 3 - 5
        (0.0, 0), (1.0, 3), (2.0, 5),
        # Compasso 2: 0 - 3 - 6-5 (sincopado!)
        (4.0, 0), (5.0, 3), (6.0, 6), (6.5, 5),
        # Compasso 3: 0 - 3 - 5
        (8.0, 0), (9.0, 3), (10.0, 5),
        # Compasso 4: 3 - 0
        (12.0, 3), (13.0, 0),
    ]
    smoke_verse = [
        (0.0, 0, 0), (2.0, 0, 0), (4.0, 0, 3), (6.0, 0, 5),
        (8.0, 0, 0), (10.0, 0, 0), (12.0, 0, 3), (14.0, 0, 0),
    ]
    smoke_chorus = [
        (0.0, 1, 3), (2.0, 1, 3), (4.0, 0, 3), (6.0, 0, 3),
        (8.0, 0, 0), (10.0, 0, 3), (12.0, 0, 5), (14.0, 0, 0),
    ]
    ev6: List[ChartEvent] = []
    b = 0.0
    for idx, (dt, fret) in enumerate(riff_phrase):
        ev6.append(_n(b + dt, 0, fret, 1.0, "0-3-5 na 6ª corda" if idx == 0 else "", "INTRO — RIFF NA 6ª CORDA" if idx == 0 else ""))
    b += 16.0
    for idx, (dt, fret) in enumerate(riff_phrase):
        ev6.append(_n(b + dt, 2, fret, 1.0, "Agora na 4ª corda (Ré)" if idx == 0 else "", "INTRO 2 — NA 4ª CORDA!" if idx == 0 else ""))
    b += 16.0
    for rep in range(2):
        sec = "VERSO 1 — WE ALL CAME OUT TO MONTREUX" if rep == 0 else ""
        for idx, (dt, s, fret) in enumerate(smoke_verse):
            ev6.append(_n(b + dt, s, fret, 1.5, "", sec if idx == 0 else ""))
        b += 16.0
    for idx, (dt, s, fret) in enumerate(smoke_chorus):
        ev6.append(_n(b + dt, s, fret, 1.5, "", "REFRÃO 1 — SMOKE ON THE WATER!" if idx == 0 else ""))
    b += 16.0
    for idx, (dt, fret) in enumerate(riff_phrase):
        ev6.append(_n(b + dt, 0, fret, 1.0, "", "RIFF PRINCIPAL!" if idx == 0 else ""))
    b += 16.0
    for rep in range(2):
        sec = "VERSO 2 — FRANK ZAPPA AND THE MOTHERS" if rep == 0 else ""
        for idx, (dt, s, fret) in enumerate(smoke_verse):
            ev6.append(_n(b + dt, s, fret, 1.5, "", sec if idx == 0 else ""))
        b += 16.0
    for idx, (dt, s, fret) in enumerate(smoke_chorus):
        ev6.append(_n(b + dt, s, fret, 1.5, "", "REFRÃO 2 — FIRE IN THE SKY!" if idx == 0 else ""))
    b += 16.0
    for idx, (dt, fret) in enumerate(riff_phrase):
        ev6.append(_n(b + dt, 2, fret, 1.0, "", "SOLO — RIFF AGUDO NA 4ª CORDA!" if idx == 0 else ""))
    b += 16.0
    for idx, (dt, fret) in enumerate(riff_phrase):
        ev6.append(_n(b + dt, 0, fret, 1.0, "", "OUTRO — FINAL CLÁSSICO!" if idx == 0 else ""))

    lessons.append(
        Lesson(
            id="06_smoke_on_the_water",
            title="6. Smoke on the Water",
            subtitle="Versão rock completa cravada no compasso 4/4 (~1m45s)",
            category="Riffs",
            tier=2,
            difficulty=2,
            mode="notes",
            bpm=108.0,
            artist="Deep Purple",
            groove="classic_rock",
            description="Domine o clássico padrão 0-3-5 perfeitamente encaixado na bateria de rock clássico!",
            events=ev6,
        )
    )

    # 7. Ode à Alegria — Beethoven (~1m55s)
    ode_a1 = [
        (5, 0, 1.0, ""), (5, 0, 1.0, ""), (5, 1, 1.0, ""), (5, 3, 1.0, ""),
        (5, 3, 1.0, ""), (5, 1, 1.0, ""), (5, 0, 1.0, ""), (4, 3, 1.0, ""),
        (4, 1, 1.0, ""), (4, 1, 1.0, ""), (4, 3, 1.0, ""), (5, 0, 1.0, ""),
        (5, 0, 1.5, ""), (4, 3, 0.5, ""), (4, 3, 2.0, ""),
    ]
    ode_a2 = [
        (5, 0, 1.0, ""), (5, 0, 1.0, ""), (5, 1, 1.0, ""), (5, 3, 1.0, ""),
        (5, 3, 1.0, ""), (5, 1, 1.0, ""), (5, 0, 1.0, ""), (4, 3, 1.0, ""),
        (4, 1, 1.0, ""), (4, 1, 1.0, ""), (4, 3, 1.0, ""), (5, 0, 1.0, ""),
        (4, 3, 1.5, ""), (4, 1, 0.5, ""), (4, 1, 2.0, ""),
    ]
    ode_b = [
        (4, 3, 1.0, "Ré"), (4, 3, 1.0, ""), (5, 0, 1.0, "Mi"), (4, 1, 1.0, "Dó"),
        (4, 3, 1.0, ""), (5, 0, 0.5, ""), (5, 1, 0.5, ""), (5, 0, 1.0, ""), (4, 1, 1.0, ""),
        (4, 3, 1.0, ""), (5, 0, 0.5, ""), (5, 1, 0.5, ""), (5, 0, 1.0, ""), (4, 3, 1.0, ""),
        (4, 1, 1.0, ""), (4, 3, 1.0, ""), (3, 0, 2.0, "Sol (3ª solta)"),
    ]
    ode_low = [
        # Variação nas cordas médias (3ª e 4ª)
        (2, 2, 1.0, "Mi grave"), (2, 2, 1.0, ""), (2, 3, 1.0, "Fá"), (3, 0, 1.0, "Sol"),
        (3, 0, 1.0, ""), (2, 3, 1.0, ""), (2, 2, 1.0, ""), (2, 0, 1.0, "Ré"),
        (1, 3, 1.0, "Dó"), (1, 3, 1.0, ""), (2, 0, 1.0, ""), (2, 2, 1.0, ""),
        (2, 0, 1.5, ""), (1, 3, 0.5, ""), (1, 3, 2.0, "Dó"),
    ]
    ev7: List[ChartEvent] = []
    b = 0.0
    b = _append_note_phrase(ev7, b, "TEMA CLÁSSICO — PARTE A1", ode_a1)
    b = _append_note_phrase(ev7, b, "PARTE A2 — RESOLUÇÃO", ode_a2)
    b = _append_note_phrase(ev7, b, "PARTE B — DESENVOLVIMENTO", ode_b)
    b = _append_note_phrase(ev7, b, "RETORNO DO TEMA PRINCIPAL", ode_a2)
    b = _append_note_phrase(ev7, b, "VARIAÇÃO NAS CORDAS GRAVES (3ª/4ª/5ª)", ode_low)
    b = _append_note_phrase(ev7, b, "PONTE CLÁSSICA", ode_b)
    b = _append_note_phrase(ev7, b, "GRANDE FINAL — PARTE 1", ode_a1)
    b = _append_note_phrase(ev7, b, "GRANDE FINAL — RESOLUÇÃO!", ode_a2)

    lessons.append(
        Lesson(
            id="07_ode_a_alegria",
            title="7. Ode à Alegria",
            subtitle="Peça completa da 9ª Sinfonia (Partes A, B, variação grave e final)",
            category="Dedilhado",
            tier=2,
            difficulty=2,
            mode="notes",
            bpm=96.0,
            artist="Beethoven",
            groove="soft_acoustic",
            description="Execute a peça inteira de Beethoven com desenvolvimento melódico, variação nas cordas médias e grande final!",
            events=ev7,
        )
    )

    # =========================================================================
    # FASE 3 — PRIMEIROS ACORDES & MÚSICAS COMPLETAS ACESSÍVEIS
    # =========================================================================

    # 8. Primeiros Acordes: Em, Am, C, G (~2m05s)
    ev8: List[ChartEvent] = []
    b = 0.0
    b = _append_chord_section(ev8, b, "BLOCO 1 — CONHECENDO Em E Am", [("Em", 4.0), ("Em", 4.0), ("Am", 4.0), ("Am", 4.0)] * 2)
    b = _append_chord_section(ev8, b, "BLOCO 2 — ENTRANDO O DÓ MAIOR (C)", [("Em", 4.0), ("C", 4.0), ("Am", 4.0), ("Em", 4.0)] * 2)
    b = _append_chord_section(ev8, b, "BLOCO 3 — ADICIONANDO SOL MAIOR (G)", [("G", 4.0), ("Em", 4.0), ("C", 4.0), ("Am", 4.0)] * 2)
    b = _append_chord_section(ev8, b, "BLOCO 4 — LEVADA EM 2 TEMPOS!", [("Em", 2.0), ("Em", 2.0), ("C", 2.0), ("C", 2.0), ("G", 2.0), ("G", 2.0), ("Am", 2.0), ("Am", 2.0)] * 2)
    b = _append_chord_section(ev8, b, "FINAL — SEQUÊNCIA POP COMPLETA!", [("G", 4.0), ("Em", 4.0), ("C", 4.0), ("Am", 4.0), ("Em", 4.0)])

    lessons.append(
        Lesson(
            id="08_primeiros_acordes",
            title="8. Primeiros Acordes (Em, Am, C, G)",
            subtitle="Treino completo de 2 minutos para fixar trocas reais de acordes",
            category="Acordes",
            tier=3,
            difficulty=2,
            mode="chords",
            bpm=78.0,
            artist="Treino de Acordes",
            groove="slow_ballad",
            description="Evolua de trocas lentas (4 tempos) até batidas em 2 tempos com os 4 acordes que tocam centenas de músicas!",
            events=ev8,
        )
    )

    # 9. Knockin' on Heaven's Door — Bob Dylan / Guns N' Roses (~2m35s)
    ev9: List[ChartEvent] = []
    b = 0.0
    kod_slow = [("G", 2.0), ("D", 2.0), ("Am", 4.0), ("G", 2.0), ("D", 2.0), ("C", 4.0)]
    kod_strum = [("G", 2.0), ("D", 2.0), ("Am", 2.0), ("Am", 2.0), ("G", 2.0), ("D", 2.0), ("C", 2.0), ("C", 2.0)]
    b = _append_chord_section(ev9, b, "INTRO — BATIDA CALMA", kod_slow)
    b = _append_chord_section(ev9, b, "VERSO 1 — MAMA TAKE THIS BADGE FROM ME", kod_slow * 2)
    b = _append_chord_section(ev9, b, "REFRÃO 1 — KNOCK, KNOCK, KNOCKIN'!", kod_strum * 2)
    b = _append_chord_section(ev9, b, "VERSO 2 — MAMA PUT MY GUNS IN THE GROUND", kod_strum * 2)
    b = _append_chord_section(ev9, b, "REFRÃO 2 — SEGURA O COMBO!", kod_strum * 2)
    b = _append_chord_section(ev9, b, "PONTE SUAVE — QUASE SUSSURRANDO", kod_slow)
    b = _append_chord_section(ev9, b, "REFRÃO FINAL — COM FORÇA!", kod_strum * 2)
    b = _append_chord_section(ev9, b, "OUTRO — FINALIZAÇÃO", [("G", 2.0), ("D", 2.0), ("C", 4.0), ("G", 4.0)])

    lessons.append(
        Lesson(
            id="09_knockin_heavens_door",
            title="9. Knockin' on Heaven's Door",
            subtitle="Música completa (~2m35s) com 4 acordes: G, D, Am e C",
            category="Acordes",
            tier=3,
            difficulty=2,
            mode="chords",
            bpm=74.0,
            artist="Bob Dylan / Guns N' Roses",
            groove="slow_ballad",
            description="Toque a música inteira do começo ao fim alternando G → D → Am e G → D → C nos versos, ponte e refrões!",
            events=ev9,
        )
    )

    # 10. Stand By Me — Ben E. King (HÍBRIDO COMPLETO: ~2m40s)
    ev10: List[ChartEvent] = []
    b = 0.0
    sbm_bass = [
        (0, 3, 1.5, "Sol (6ª, casa 3)"), (0, 3, 1.5, "Sol"), (0, 2, 0.5, "Fá#"), (0, 0, 0.5, "Mi"),
        (0, 0, 1.5, "Mi (6ª solta)"), (0, 0, 1.5, "Mi"), (0, 2, 0.5, "Fá#"), (1, 3, 0.5, "Dó"),
        (1, 3, 1.5, "Dó (5ª, casa 3)"), (1, 3, 0.5, "Dó"), (2, 0, 1.5, "Ré (4ª solta)"), (2, 0, 0.5, "Ré"),
        (0, 3, 1.5, "Sol (6ª, casa 3)"), (0, 3, 2.5, "Sol"),
    ]
    sbm_prog = [("G", 4.0), ("G", 4.0), ("Em", 4.0), ("Em", 4.0), ("C", 4.0), ("D", 4.0), ("G", 4.0), ("G", 4.0)]
    sbm_chorus = [("G", 2.0), ("G", 2.0), ("G", 2.0), ("G", 2.0), ("Em", 2.0), ("Em", 2.0), ("Em", 2.0), ("Em", 2.0), ("C", 2.0), ("C", 2.0), ("D", 2.0), ("D", 2.0), ("G", 2.0), ("G", 2.0), ("G", 4.0)]

    b = _append_note_phrase(ev10, b, "INTRO — DEDILHADO DO BAIXO (1/2)", sbm_bass)
    b = _append_note_phrase(ev10, b, "INTRO — PREPARE O ACORDE G! (2/2)", sbm_bass)
    b = _append_chord_section(ev10, b, "VERSO 1 — WHEN THE NIGHT HAS COME", sbm_prog)
    b = _append_chord_section(ev10, b, "REFRÃO 1 — SO DARLIN', STAND BY ME!", sbm_chorus)
    b = _append_chord_section(ev10, b, "VERSO 2 — IF THE SKY THAT WE LOOK UPON", sbm_prog)
    b = _append_chord_section(ev10, b, "REFRÃO 2 — OH STAND BY ME!", sbm_chorus)
    b = _append_note_phrase(ev10, b, "INTERLÚDIO — VOLTA AO BAIXO DEDILHADO!", sbm_bass)
    b = _append_chord_section(ev10, b, "REFRÃO FINAL — STAND BY ME!", sbm_chorus)
    b = _append_note_phrase(ev10, b, "OUTRO — LINHA DE BAIXO FINAL", sbm_bass)

    lessons.append(
        Lesson(
            id="10_stand_by_me",
            title="10. Stand By Me",
            subtitle="HÍBRIDO COMPLETO (~2m40s): Baixo dedilhado + Versos, Refrões e Interlúdio",
            category="Música Completa",
            tier=3,
            difficulty=3,
            mode="mixed",
            bpm=96.0,
            artist="Ben E. King",
            groove="soul_groove",
            description="Versão completa misturando a famosa linha de baixo dedilhada (intro, interlúdio e outro) com os acordes G, Em, C e D!",
            events=ev10,
        )
    )

    # 11. Pais e Filhos — Legião Urbana (HÍBRIDO COMPLETO: ~2m50s)
    ev11: List[ChartEvent] = []
    b = 0.0
    pf_arp = [
        (1, 3, 1.0, "C"), (2, 2, 1.0, ""), (3, 0, 1.0, ""), (4, 1, 1.0, ""),
        (2, 0, 1.0, "D"), (3, 2, 1.0, ""), (4, 3, 1.0, ""), (5, 2, 1.0, ""),
        (0, 3, 1.0, "G"), (3, 0, 1.0, ""), (4, 0, 1.0, ""), (5, 3, 1.0, ""),
        (4, 0, 1.0, ""), (3, 0, 1.0, ""), (4, 0, 1.0, ""), (3, 0, 1.0, ""),
    ]
    pf_verse = [("C", 4.0), ("D", 4.0), ("G", 4.0), ("G", 4.0)] * 2
    pf_chorus = [
        ("C", 2.0), ("C", 2.0), ("D", 2.0), ("D", 2.0), ("G", 2.0), ("G", 2.0), ("Em", 2.0), ("Em", 2.0),
        ("C", 2.0), ("C", 2.0), ("D", 2.0), ("D", 2.0), ("G", 2.0), ("G", 2.0), ("G", 4.0),
    ]
    pf_bridge = [("Em", 4.0), ("C", 4.0), ("G", 4.0), ("D", 4.0)] * 2

    b = _append_note_phrase(ev11, b, "INTRO — DEDILHADO (C → D → G)", pf_arp)
    b = _append_note_phrase(ev11, b, "", pf_arp)
    b = _append_chord_section(ev11, b, "VERSO 1 — ESTÁTUAS E COFRES...", pf_verse)
    b = _append_chord_section(ev11, b, "REFRÃO 1 — É PRECISO AMAR AS PESSOAS...", pf_chorus)
    b = _append_note_phrase(ev11, b, "INTERLÚDIO — DEDILHADO SUAVE", pf_arp)
    b = _append_chord_section(ev11, b, "VERSO 2 — ME DIZ POR QUE QUE O CÉU É AZUL", pf_verse)
    b = _append_chord_section(ev11, b, "PONTE — SOU UMA GOTA D'ÁGUA", pf_bridge)
    b = _append_chord_section(ev11, b, "REFRÃO 2 — COMO SE NÃO HOUVESSE AMANHÃ!", pf_chorus)
    b = _append_chord_section(ev11, b, "VERSO 3 — VOCÊ ME CULPA PELOS SEUS ERROS", pf_verse)
    b = _append_chord_section(ev11, b, "REFRÃO FINAL — TODO MUNDO JUNTO!", pf_chorus)
    b = _append_note_phrase(ev11, b, "OUTRO — DEDILHADO FINAL EM G", pf_arp)

    lessons.append(
        Lesson(
            id="11_pais_e_filhos",
            title="11. Pais e Filhos",
            subtitle="HÍBRIDO COMPLETO (~2m50s): Dedilhado + 3 Versos, Ponte e Refrões",
            category="Música Completa",
            tier=3,
            difficulty=3,
            mode="mixed",
            bpm=98.0,
            artist="Legião Urbana",
            groove="rock_nacional",
            description="Toque o hino completo do rock brasileiro! Alterna dedilhados suaves com a batida aberta nos versos, ponte e refrões.",
            events=ev11,
        )
    )

    # =========================================================================
    # FASE 4 — MÚSICAS COMPLETAS ESTILO GUITAR HERO (2m40s a 3m00s)
    # =========================================================================

    # 12. Zombie — The Cranberries (HÍBRIDO COMPLETO: ~2m50s)
    ev12: List[ChartEvent] = []
    b = 0.0
    z_arp = [
        (0, 0, 1.0, "Em"), (2, 2, 1.0, ""), (3, 0, 1.0, ""), (4, 0, 1.0, ""),
        (1, 3, 1.0, "C"),  (2, 2, 1.0, ""), (3, 0, 1.0, ""), (4, 1, 1.0, ""),
        (0, 3, 1.0, "G"),  (2, 0, 1.0, ""), (3, 0, 1.0, ""), (4, 0, 1.0, ""),
        (2, 0, 1.0, "D"),  (3, 2, 1.0, ""), (4, 3, 1.0, ""), (5, 2, 1.0, ""),
    ]
    z_verse = [("Em", 4.0), ("C", 4.0), ("G", 4.0), ("D", 4.0)] * 2
    z_chorus = [("Em", 2.0), ("Em", 2.0), ("C", 2.0), ("C", 2.0), ("G", 2.0), ("G", 2.0), ("D", 2.0), ("D", 2.0)] * 2
    z_solo = [
        (5, 7, 1.0, "Casa 7"), (5, 7, 0.5, ""), (5, 8, 0.5, "Casa 8"), (5, 7, 1.0, ""), (5, 5, 1.0, "Casa 5"),
        (5, 3, 1.0, "Casa 3"), (5, 3, 0.5, ""), (5, 5, 0.5, ""), (5, 3, 1.0, ""), (5, 2, 1.0, "Casa 2"),
        (5, 0, 1.5, "Solta"), (4, 3, 0.5, ""), (4, 1, 1.0, ""), (4, 0, 1.0, ""),
        (3, 2, 1.5, ""), (3, 0, 1.0, ""), (2, 2, 1.5, "Mi"),
    ]

    b = _append_note_phrase(ev12, b, "INTRO — DEDILHADO ATMOSFÉRICO (Em→C→G→D)", z_arp)
    b = _append_note_phrase(ev12, b, "", z_arp)
    b = _append_chord_section(ev12, b, "VERSO 1 — ANOTHER HEAD HANGS LOWLY", z_verse)
    b = _append_chord_section(ev12, b, "REFRÃO 1 — IN YOUR HEAD, ZOMBIE!", z_chorus)
    b = _append_note_phrase(ev12, b, "INTERLÚDIO — DEDILHADO", z_arp)
    b = _append_chord_section(ev12, b, "VERSO 2 — ANOTHER MOTHER'S BREAKING", z_verse)
    b = _append_chord_section(ev12, b, "REFRÃO 2 — BATIDA ROCK PESADA!", z_chorus)
    b = _append_note_phrase(ev12, b, "SOLO MELÓDICO — 1ª CORDA!", z_solo)
    b = _append_chord_section(ev12, b, "REFRÃO FINAL — EXPLOSÃO ROCK!", z_chorus)
    b = _append_note_phrase(ev12, b, "OUTRO — DEDILHADO FINAL", z_arp)
    ev12.append(_c(b, "Em", dur=4.0, section="FINAL EM Em!"))

    lessons.append(
        Lesson(
            id="12_zombie",
            title="12. Zombie",
            subtitle="HÍBRIDO COMPLETO (~2m50s): Dedilhado, Versos, Refrões Rock e Solo!",
            category="Música Completa",
            tier=4,
            difficulty=3,
            mode="mixed",
            bpm=86.0,
            artist="The Cranberries",
            groove="alt_rock",
            description="Versão completa de show com introdução dedilhada, versos, refrões pesados, solo na 1ª corda e outro!",
            events=ev12,
        )
    )

    # 13. Wish You Were Here — Pink Floyd (HÍBRIDO COMPLETO: ~3m00s)
    ev13: List[ChartEvent] = []
    b = 0.0
    wywh_riff = [
        (0, 3, 1.0, "Sol (6ª, casa 3)"), (1, 0, 0.5, "Lá"), (1, 2, 0.5, "Si"),
        (2, 0, 1.0, "Ré"), (2, 2, 1.0, "Mi"), (3, 0, 2.0, "Sol (3ª solta)"),
        (2, 2, 1.0, "Mi"), (2, 0, 1.0, "Ré"), (1, 2, 1.0, "Si"), (1, 0, 1.0, "Lá"),
        (0, 3, 2.0, "Sol"),
    ]
    wywh_base = [("Em", 4.0), ("G", 4.0), ("Em", 4.0), ("G", 4.0), ("Em", 4.0), ("A", 4.0), ("Em", 4.0), ("A", 4.0), ("G", 4.0)]
    wywh_verse = [("C", 4.0), ("D", 4.0), ("Am", 4.0), ("G", 4.0), ("D", 4.0), ("C", 4.0), ("Am", 4.0), ("G", 4.0)]

    b = _append_note_phrase(ev13, b, "INTRO — DEDILHADO LENDÁRIO (1/2)", wywh_riff)
    b = _append_note_phrase(ev13, b, "INTRO — REPRISE DO RIFF (2/2)", wywh_riff)
    b = _append_chord_section(ev13, b, "INTRO — BASE DE ACORDES (Em → G → A)", wywh_base)
    b = _append_chord_section(ev13, b, "VERSO 1 — SO, SO YOU THINK YOU CAN TELL...", wywh_verse)
    b = _append_note_phrase(ev13, b, "INTERLÚDIO — VOLTA AO RIFF CLÁSSICO", wywh_riff)
    b = _append_chord_section(ev13, b, "VERSO 2 — HOW I WISH YOU WERE HERE...", wywh_verse)
    b = _append_chord_section(ev13, b, "PONTE PROGRESSIVA — Em → G → A", wywh_base)
    b = _append_chord_section(ev13, b, "VERSO FINAL — WE'RE JUST TWO LOST SOULS", wywh_verse)
    b = _append_note_phrase(ev13, b, "OUTRO — DESPEDIDA NO RIFF ORIGINAL", wywh_riff)
    ev13.append(_c(b, "G", dur=4.0, section="FINAL EM SOL MAIOR!"))

    lessons.append(
        Lesson(
            id="13_wish_you_were_here",
            title="13. Wish You Were Here",
            subtitle="HÍBRIDO COMPLETO (~3m00s): Intro, Base Em-G-A, 3 Versos e Interlúdios",
            category="Música Completa",
            tier=4,
            difficulty=4,
            mode="mixed",
            bpm=78.0,
            artist="Pink Floyd",
            groove="folk_rock",
            description="Experiência completa do clássico do Pink Floyd: 3 minutos unindo o riff lendário com toda a progressão de acordes!",
            events=ev13,
        )
    )

    # 14. House of the Rising Sun — The Animals (HÍBRIDO COMPLETO: ~2m50s)
    ev14: List[ChartEvent] = []
    b = 0.0
    hotrs_arps = [
        ("Am", [(1, 0), (2, 2), (3, 2), (4, 1), (5, 0), (4, 1)]),
        ("C",  [(1, 3), (2, 2), (3, 0), (4, 1), (5, 0), (4, 1)]),
        ("D",  [(2, 0), (3, 2), (4, 3), (5, 2), (4, 3), (3, 2)]),
        ("F",  [(2, 3), (3, 2), (4, 1), (5, 1), (4, 1), (3, 2)]),
        ("Am", [(1, 0), (2, 2), (3, 2), (4, 1), (5, 0), (4, 1)]),
        ("C",  [(1, 3), (2, 2), (3, 0), (4, 1), (5, 0), (4, 1)]),
        ("E",  [(0, 0), (2, 2), (3, 1), (4, 0), (5, 0), (4, 0)]),
        ("E",  [(0, 0), (2, 2), (3, 1), (4, 0), (5, 0), (4, 0)]),
    ]
    hotrs_arps_end = [
        ("Am", [(1, 0), (2, 2), (3, 2), (4, 1), (5, 0), (4, 1)]),
        ("C",  [(1, 3), (2, 2), (3, 0), (4, 1), (5, 0), (4, 1)]),
        ("D",  [(2, 0), (3, 2), (4, 3), (5, 2), (4, 3), (3, 2)]),
        ("F",  [(2, 3), (3, 2), (4, 1), (5, 1), (4, 1), (3, 2)]),
        ("Am", [(1, 0), (2, 2), (3, 2), (4, 1), (5, 0), (4, 1)]),
        ("E",  [(0, 0), (2, 2), (3, 1), (4, 0), (5, 0), (4, 0)]),
        ("Am", [(1, 0), (2, 2), (3, 2), (4, 1), (5, 0), (4, 1)]),
        ("E",  [(0, 0), (2, 2), (3, 1), (4, 0), (5, 0), (4, 0)]),
    ]

    def _add_hotrs_arp_block(sec_label: str, block) -> None:
        nonlocal b
        for bi, (cname, notes) in enumerate(block):
            for ni, (s, f) in enumerate(notes):
                ev14.append(_n(b, s, f, 1.0, f"Forma de {cname}" if ni == 0 else "", sec_label if (bi == 0 and ni == 0) else ""))
                b += 1.0

    _add_hotrs_arp_block("INTRO — ARPEJO CLÁSSICO EM 6/8", hotrs_arps)
    _add_hotrs_arp_block("VERSO 1 — THERE IS A HOUSE IN NEW ORLEANS", hotrs_arps_end)
    b = _append_chord_section(
        ev14,
        b,
        "VERSO 2 — ACORDES CHEIOS!",
        [("Am", 6.0), ("C", 6.0), ("D", 6.0), ("F", 6.0), ("Am", 6.0), ("C", 6.0), ("E", 6.0), ("E", 6.0)],
    )
    b = _append_chord_section(
        ev14,
        b,
        "REFRÃO 1 — IT'S BEEN THE RUIN OF MANY A POOR BOY",
        [("Am", 6.0), ("C", 6.0), ("D", 6.0), ("F", 6.0), ("Am", 6.0), ("E", 6.0), ("Am", 6.0), ("E", 6.0)],
    )
    _add_hotrs_arp_block("VERSO 3 — VOLTA AO ARPEJO DEDILHADO!", hotrs_arps)
    b = _append_chord_section(
        ev14,
        b,
        "CLÍMAX FINAL — ACORDES COM ENERGIA TOTAL!",
        [("Am", 3.0), ("Am", 3.0), ("C", 3.0), ("C", 3.0), ("D", 3.0), ("D", 3.0), ("F", 3.0), ("F", 3.0),
         ("Am", 3.0), ("Am", 3.0), ("E", 3.0), ("E", 3.0), ("Am", 6.0)],
    )
    _add_hotrs_arp_block("OUTRO — ARPEJO DE ENCERRAMENTO", hotrs_arps_end[:4])
    ev14.append(_c(b, "Am", dur=6.0, section="FINAL EM Am!"))

    lessons.append(
        Lesson(
            id="14_house_of_rising_sun",
            title="14. House of the Rising Sun",
            subtitle="HÍBRIDO EXPERT (~2m50s): Arpejos completos em 6/8 + Clímax de Acordes",
            category="Música Completa",
            tier=4,
            difficulty=4,
            mode="mixed",
            bpm=116.0,
            artist="The Animals",
            time_sig=6,
            groove="blues_68",
            description="A jornada definitiva de violão: alterne os famosos arpejos de 6/8 com batidas intensas em Am, C, D, F e E!",
            events=ev14,
        )
    )

    # 15. Tempo Perdido — Legião Urbana (~2m45s)
    ev15: List[ChartEvent] = []
    b = 0.0
    tp_base = [("C", 4.0), ("Am", 4.0), ("Bm", 4.0), ("Em", 4.0)]
    tp_fast = [("C", 2.0), ("C", 2.0), ("Am", 2.0), ("Am", 2.0), ("Bm", 2.0), ("Bm", 2.0), ("Em", 2.0), ("Em", 2.0)]
    tp_bridge = [("C", 4.0), ("D", 4.0), ("Em", 4.0), ("Em", 4.0), ("C", 4.0), ("D", 4.0), ("Bm", 4.0), ("Em", 4.0)]

    b = _append_chord_section(ev15, b, "INTRO — TODOS OS DIAS QUANDO ACORDO", tp_base * 2)
    b = _append_chord_section(ev15, b, "VERSO 1 — NÃO TENHO MAIS O TEMPO QUE PASSOU", tp_base * 2)
    b = _append_chord_section(ev15, b, "REFRÃO 1 — TEMOS TODO O TEMPO DO MUNDO!", tp_fast * 2)
    b = _append_chord_section(ev15, b, "VERSO 2 — TODOS OS DIAS ANTES DE DORMIR", tp_base * 2)
    b = _append_chord_section(ev15, b, "PONTE — VEJA O SOL DESSA MANHÃ TÃO CINZA", tp_bridge)
    b = _append_chord_section(ev15, b, "REFRÃO 2 — SOMOS TÃO JOVENS!", tp_fast * 2)
    b = _append_chord_section(ev15, b, "VERSO 3 — ENTÃO ME ABRAÇA FORTE", tp_base * 2)
    b = _append_chord_section(ev15, b, "CLÍMAX FINAL — SEGURA A PESTANA Bm!", tp_fast * 2)
    b = _append_chord_section(ev15, b, "OUTRO — FINALIZAÇÃO", [("C", 4.0), ("Am", 4.0), ("Bm", 4.0), ("D", 4.0), ("Em", 4.0)])

    lessons.append(
        Lesson(
            id="15_tempo_perdido",
            title="15. Tempo Perdido",
            subtitle="Música completa (~2m45s) com Pestana Bm — C, Am, Bm, Em e D",
            category="Acordes",
            tier=4,
            difficulty=4,
            mode="chords",
            bpm=100.0,
            artist="Legião Urbana",
            groove="rock_nacional",
            description="Toque a música inteira do começo ao fim dominando a troca para a pestana Bm em versos, ponte e refrões!",
            events=ev15,
        )
    )

    # =========================================================================
    # NOVAS MÚSICAS: KONAI, KAMAITACHI, BACO EXU DO BLUES, NIRVANA,
    # LED ZEPPELIN, LEGIÃO URBANA, MATUÊ, MOB79, CBJR, RHCP & ARCTIC MONKEYS!
    # =========================================================================

    # 16. Te Vi na Rua Ontem — Konai (HÍBRIDO Lo-Fi Trap: ~2m25s)
    ev16: List[ChartEvent] = []
    b = 0.0
    konai_arp = [
        # Am (4.0)
        (1, 0, 1.0, "Am — 5ª solta"), (2, 2, 1.0, ""), (3, 2, 1.0, ""), (4, 1, 1.0, ""),
        # F (4.0)
        (2, 3, 1.0, "F — 4ª casa 3"), (3, 2, 1.0, ""), (4, 1, 1.0, ""), (5, 1, 1.0, ""),
        # C (4.0)
        (1, 3, 1.0, "C — 5ª casa 3"), (2, 2, 1.0, ""), (3, 0, 1.0, ""), (4, 1, 1.0, ""),
        # G (4.0)
        (0, 3, 1.0, "G — 6ª casa 3"), (3, 0, 1.0, ""), (4, 0, 1.0, ""), (5, 3, 1.0, ""),
    ]
    konai_prog = [("Am", 4.0), ("F", 4.0), ("C", 4.0), ("G", 4.0)]
    konai_chorus = [
        ("Am", 2.0), ("Am", 2.0), ("F", 2.0), ("F", 2.0),
        ("C", 2.0), ("C", 2.0), ("G", 2.0), ("G", 2.0),
    ]
    b = _append_note_phrase(ev16, b, "INTRO — DEDILHADO LO-FI (Am → F → C → G)", konai_arp)
    b = _append_note_phrase(ev16, b, "", konai_arp)
    b = _append_chord_section(ev16, b, "VERSO 1 — EU TE VI NA RUA ONTEM", konai_prog * 2)
    b = _append_chord_section(ev16, b, "REFRÃO 1 — LEVADA LO-FI TRAP!", konai_chorus * 2)
    b = _append_note_phrase(ev16, b, "INTERLÚDIO — DEDILHADO SUAVE", konai_arp)
    b = _append_chord_section(ev16, b, "VERSO 2 — MANTENHA O BALANÇO", konai_prog * 2)
    b = _append_chord_section(ev16, b, "REFRÃO 2 — SEGURA O COMBO!", konai_chorus * 2)
    b = _append_note_phrase(ev16, b, "OUTRO — DEDILHADO FINAL", konai_arp)
    ev16.append(_c(b, "Am", dur=4.0, section="FINAL EM Am!"))

    lessons.append(
        Lesson(
            id="16_te_vi_na_rua_ontem",
            title="16. Te Vi na Rua Ontem",
            subtitle="HÍBRIDO Lo-Fi Trap: Dedilhado suave + Acordes Am, F, C e G",
            category="Música Completa",
            tier=3,
            difficulty=2,
            mode="mixed",
            bpm=86.0,
            artist="Konai",
            groove="lofi_trap",
            description="Clássico do Lo-Fi Trap brasileiro no violão: comece no dedilhado melancólico e siga para os acordes no beat trap!",
            events=ev16,
        )
    )

    # 17. Cabelos Arco-Íris — Kamaitachi (HÍBRIDO Acústico Emo/Lo-Fi: ~2m30s)
    ev17: List[ChartEvent] = []
    b = 0.0
    kam_arp = [
        # Em (4.0)
        (0, 0, 1.0, "Em"), (3, 0, 1.0, ""), (4, 0, 1.0, ""), (5, 0, 1.0, ""),
        # C (4.0)
        (1, 3, 1.0, "C"), (2, 2, 1.0, ""), (3, 0, 1.0, ""), (4, 1, 1.0, ""),
        # G (4.0)
        (0, 3, 1.0, "G"), (2, 0, 1.0, ""), (3, 0, 1.0, ""), (4, 0, 1.0, ""),
        # D (4.0)
        (2, 0, 1.0, "D"), (3, 2, 1.0, ""), (4, 3, 1.0, ""), (5, 2, 1.0, ""),
    ]
    kam_melody = [
        (5, 3, 1.0, "Sol agudo"), (5, 2, 1.0, "Fá#"), (5, 0, 1.0, "Mi"), (4, 3, 1.0, "Ré"),
        (4, 1, 1.5, "Dó"), (4, 0, 0.5, "Si"), (4, 1, 1.0, "Dó"), (4, 3, 1.0, "Ré"),
        (5, 0, 1.0, "Mi"), (5, 2, 1.0, "Fá#"), (5, 3, 2.0, "Sol"),
        (5, 2, 1.0, "Fá#"), (5, 0, 1.0, "Mi"), (4, 3, 2.0, "Ré"),
    ]
    kam_verse = [("Em", 4.0), ("C", 4.0), ("G", 4.0), ("D", 4.0)] * 2
    kam_chorus = [
        ("Em", 2.0), ("Em", 2.0), ("C", 2.0), ("C", 2.0),
        ("G", 2.0), ("G", 2.0), ("D", 2.0), ("D", 2.0),
    ] * 2
    b = _append_note_phrase(ev17, b, "INTRO — DEDILHADO (Em → C → G → D)", kam_arp)
    b = _append_note_phrase(ev17, b, "", kam_arp)
    b = _append_chord_section(ev17, b, "VERSO 1 — CABELOS ARCO-ÍRIS", kam_verse)
    b = _append_chord_section(ev17, b, "REFRÃO 1 — CORES NO VIOLÃO!", kam_chorus)
    b = _append_note_phrase(ev17, b, "INTERLÚDIO — MELODIA NAS AGUDAS", kam_melody)
    b = _append_chord_section(ev17, b, "VERSO 2 — CONTINUA NO RITMO", kam_verse)
    b = _append_chord_section(ev17, b, "REFRÃO 2 — EMOÇÃO TOTAL!", kam_chorus)
    b = _append_note_phrase(ev17, b, "OUTRO — ARPEJO SUAVE", kam_arp)
    ev17.append(_c(b, "Em", dur=4.0, section="FINAL EM Em!"))

    lessons.append(
        Lesson(
            id="17_cabelos_arco_iris",
            title="17. Cabelos Arco-Íris",
            subtitle="HÍBRIDO: Dedilhado delicado, interlúdio melódico e acordes Em, C, G, D",
            category="Música Completa",
            tier=3,
            difficulty=2,
            mode="mixed",
            bpm=90.0,
            artist="Kamaitachi",
            groove="lofi_trap",
            description="Um dos violões mais pedidos do Kamaitachi! Mistura dedilhado atmosférico, tema agudo e batida envolvente.",
            events=ev17,
        )
    )

    # 18. Te Amo Disgraça — Baco Exu do Blues (HÍBRIDO Blues/Trap: ~2m30s)
    ev18: List[ChartEvent] = []
    b = 0.0
    baco_arp = [
        # Am (4.0)
        (1, 0, 1.0, "Am"), (3, 2, 1.0, ""), (4, 1, 1.0, ""), (5, 0, 1.0, ""),
        # Dm (4.0)
        (2, 0, 1.0, "Dm"), (3, 2, 1.0, ""), (4, 3, 1.0, ""), (5, 1, 1.0, ""),
        # F (4.0)
        (2, 3, 1.0, "F"), (3, 2, 1.0, ""), (4, 1, 1.0, ""), (5, 1, 1.0, ""),
        # E (4.0)
        (0, 0, 1.0, "E"), (2, 2, 1.0, ""), (3, 1, 1.0, ""), (4, 0, 1.0, ""),
    ]
    baco_verse = [("Am", 4.0), ("Dm", 4.0), ("F", 4.0), ("E", 4.0)] * 2
    baco_chorus = [
        ("Am", 2.0), ("Am", 2.0), ("Dm", 2.0), ("Dm", 2.0),
        ("F", 2.0), ("F", 2.0), ("E", 2.0), ("E", 2.0),
    ] * 2
    baco_blues_lick = [
        (0, 5, 1.0, "Lá (6ª, casa 5)"), (1, 3, 1.0, "Dó"), (1, 5, 1.0, "Ré"), (2, 2, 1.0, "Mi"),
        (2, 5, 1.0, "Sol"), (3, 2, 1.0, "Lá"), (3, 5, 1.0, "Dó"), (4, 3, 1.0, "Ré"),
        (4, 5, 1.0, "Mi"), (4, 3, 1.0, "Ré"), (3, 5, 1.0, "Dó"), (3, 2, 1.0, "Lá"),
        (2, 5, 1.0, "Sol"), (2, 2, 1.0, "Mi"), (1, 3, 1.0, "Dó"), (1, 0, 1.0, "Lá solta"),
    ]
    b = _append_note_phrase(ev18, b, "INTRO — BLUES NO VIOLÃO (Am → Dm → F → E)", baco_arp)
    b = _append_note_phrase(ev18, b, "", baco_arp)
    b = _append_chord_section(ev18, b, "VERSO 1 — BLUESMAN NO BEAT", baco_verse)
    b = _append_chord_section(ev18, b, "REFRÃO 1 — TE AMO DISGRAÇA!", baco_chorus)
    b = _append_note_phrase(ev18, b, "SOLO PENTATÔNICO BLUES (Am)!", baco_blues_lick)
    b = _append_chord_section(ev18, b, "VERSO 2 — SEGURA O GROOVE", baco_verse)
    b = _append_chord_section(ev18, b, "REFRÃO 2 — CLÍMAX FINAL!", baco_chorus)
    b = _append_note_phrase(ev18, b, "OUTRO — ARPEJO BLUES FINAL", baco_arp)
    ev18.append(_c(b, "Am", dur=4.0, section="FINAL EM Am!"))

    lessons.append(
        Lesson(
            id="18_te_amo_disgraca",
            title="18. Te Amo Disgraça",
            subtitle="HÍBRIDO Blues/Trap: Dedilhado, lick pentatônico e acordes Am, Dm, F, E",
            category="Música Completa",
            tier=3,
            difficulty=3,
            mode="mixed",
            bpm=80.0,
            artist="Baco Exu do Blues",
            groove="lofi_trap",
            description="Harmonia blues menor com beat trap envolvente e um solo pentatônico clássico em Lá Menor!",
            events=ev18,
        )
    )

    # 19. About a Girl (MTV Unplugged) — Nirvana (Acordes: ~2m25s)
    ev19: List[ChartEvent] = []
    b = 0.0
    aag_verse = [("Em", 2.0), ("Em", 2.0), ("G", 2.0), ("G", 2.0)] * 4
    aag_chorus = [
        ("C#m", 2.0), ("G#m", 2.0), ("F#m", 4.0),
        ("C#m", 2.0), ("G#m", 2.0), ("F#m", 4.0),
        ("E", 4.0), ("A", 2.0), ("C", 2.0),
        ("E", 4.0), ("A", 2.0), ("C", 2.0),
    ]
    b = _append_chord_section(ev19, b, "INTRO — UNPLUGGED (Em → G)", [("Em", 4.0), ("G", 4.0)] * 2)
    b = _append_chord_section(ev19, b, "VERSO 1 — I NEED AN EASY FRIEND", aag_verse)
    b = _append_chord_section(ev19, b, "REFRÃO 1 — I'LL TAKE ADVANTAGE WHILE...", aag_chorus)
    b = _append_chord_section(ev19, b, "VERSO 2 — I'M STANDING IN YOUR LINE", aag_verse)
    b = _append_chord_section(ev19, b, "REFRÃO 2 — SEGURA A PESTANA!", aag_chorus)
    b = _append_chord_section(ev19, b, "SOLO BASE — Em → G", aag_verse)
    b = _append_chord_section(ev19, b, "REFRÃO FINAL — UNPLUGGED!", aag_chorus)
    b = _append_chord_section(ev19, b, "OUTRO — FINALIZAÇÃO", [("Em", 4.0), ("G", 4.0), ("Em", 4.0), ("E", 4.0)])

    lessons.append(
        Lesson(
            id="19_about_a_girl",
            title="19. About a Girl (Unplugged)",
            subtitle="Clássico acústico do Nirvana: Em, G + refrão com C#m, G#m, F#m, E, A, C",
            category="Acordes",
            tier=4,
            difficulty=3,
            mode="chords",
            bpm=112.0,
            artist="Nirvana",
            groove="grunge",
            description="O famoso arranjo do MTV Unplugged em Nova York! Verso leve em Em-G e refrão marcante com pestanas!",
            events=ev19,
        )
    )

    # 20. Smells Like Teen Spirit (Acústico) — Nirvana (HÍBRIDO Expert: ~2m35s)
    ev20: List[ChartEvent] = []
    b = 0.0
    slts_verse_riff = [
        # O famoso 2-notas atmosférico do verso na 2ª e 1ª cordas (casa 1 = F/C ou casa 6/6)
        (4, 6, 1.0, "2ª corda, casa 6"), (5, 6, 3.0, "1ª corda, casa 6"),
        (4, 6, 1.0, ""), (5, 6, 3.0, ""),
        (4, 6, 1.0, ""), (5, 6, 3.0, ""),
        (4, 6, 1.0, ""), (5, 6, 3.0, ""),
    ]
    slts_solo = [
        (3, 5, 1.0, "Dó"), (4, 6, 1.0, "Fá"), (4, 4, 1.0, "Mib"), (3, 6, 1.0, "Réb"),
        (3, 5, 1.0, "Dó"), (3, 6, 0.5, ""), (3, 5, 0.5, ""), (3, 3, 1.0, "Sib"), (2, 6, 1.0, "Láb"),
        (3, 3, 1.0, "Sib"), (3, 5, 1.0, "Dó"), (3, 3, 1.0, "Sib"), (2, 6, 1.0, "Láb"),
        (2, 5, 1.0, "Sol"), (2, 6, 1.0, "Láb"), (2, 3, 2.0, "Fá"),
    ]
    slts_prog = [("Fm", 2.0), ("Fm", 2.0), ("Bb", 2.0), ("Bb", 2.0), ("Ab", 2.0), ("Ab", 2.0), ("C#", 2.0), ("C#", 2.0)]
    b = _append_chord_section(ev20, b, "INTRO — O RIFF DOS ANOS 90 (Fm → Bb → Ab → C#)", slts_prog * 2)
    b = _append_note_phrase(ev20, b, "VERSO 1 — LOAD UP ON GUNS...", slts_verse_riff)
    b = _append_note_phrase(ev20, b, "PRÉ-REFRÃO — HELLO, HELLO, HELLO!", slts_verse_riff)
    b = _append_chord_section(ev20, b, "REFRÃO 1 — WITH THE LIGHTS OUT!", slts_prog * 2)
    b = _append_note_phrase(ev20, b, "VERSO 2 — I'M WORSE AT WHAT I DO BEST", slts_verse_riff)
    b = _append_chord_section(ev20, b, "REFRÃO 2 — HERE WE ARE NOW, ENTERTAIN US!", slts_prog * 2)
    b = _append_note_phrase(ev20, b, "SOLO CLÁSSICO DE GUITARRA!", slts_solo)
    b = _append_note_phrase(ev20, b, "SOLO — SEGUNDA VOLTA!", slts_solo)
    b = _append_chord_section(ev20, b, "REFRÃO FINAL — EXPLOSÃO GRUNGE!", slts_prog * 2)
    ev20.append(_c(b, "Fm", dur=4.0, section="OUTRO — FINAL EM Fm!"))

    lessons.append(
        Lesson(
            id="20_smells_like_teen_spirit",
            title="20. Smells Like Teen Spirit",
            subtitle="HÍBRIDO EXPERT no tom original: Fm, Bb, Ab, C# + Verso e Solo!",
            category="Música Completa",
            tier=4,
            difficulty=4,
            mode="mixed",
            bpm=112.0,
            artist="Nirvana",
            groove="grunge",
            description="Toque o maior hino do grunge no tom original com acordes de pestana, verso minimalista e solo melódico!",
            events=ev20,
        )
    )

    # 21. Stairway to Heaven — Led Zeppelin (HÍBRIDO ÉPICO: ~3m00s)
    ev21: List[ChartEvent] = []
    b = 0.0
    # Intro lendária em dedilhado descendente no baixo (Am -> E/G# -> C/G -> D/F# -> F -> G -> Am)
    sth_intro = [
        # Compasso 1 — Am (baixo na 4ª casa 7 -> 3ª casa 5 -> 2ª casa 5 -> 1ª casa 5)
        (2, 7, 1.0, "Am — 4ª casa 7"), (3, 5, 1.0, "3ª casa 5"), (4, 5, 1.0, "2ª casa 5"), (5, 5, 1.0, "1ª casa 5"),
        # Compasso 2 — Descida cromática no baixo (casa 6 -> 1ª casa 7)
        (2, 6, 1.0, "4ª casa 6"), (5, 7, 1.0, "1ª casa 7"), (4, 5, 1.0, ""), (3, 5, 1.0, ""),
        # Compasso 3 — Baixo na 4ª casa 5 -> 1ª casa 8
        (2, 5, 1.0, "4ª casa 5"), (5, 8, 1.0, "1ª casa 8"), (4, 5, 1.0, ""), (3, 5, 1.0, ""),
        # Compasso 4 — D/F# (4ª casa 4 -> 3ª casa 2 -> 2ª casa 3 -> 1ª casa 2)
        (2, 4, 1.0, "D/F# — 4ª casa 4"), (3, 2, 1.0, ""), (4, 3, 1.0, ""), (5, 2, 1.0, ""),
        # Compasso 5 — F7M (4ª casa 3 -> 3ª casa 2 -> 2ª casa 1 -> 1ª solta)
        (2, 3, 1.0, "F — 4ª casa 3"), (3, 2, 1.0, ""), (4, 1, 1.0, ""), (5, 0, 1.0, "1ª solta"),
        # Compasso 6 — Retorno F -> G -> Am
        (4, 1, 1.0, ""), (3, 2, 1.0, ""), (1, 2, 1.0, "5ª casa 2 (Si)"), (1, 0, 1.0, "5ª solta (Lá)"),
    ]
    sth_folk_verse = [
        ("C", 4.0), ("D", 4.0), ("F", 4.0), ("Am", 4.0),
        ("C", 4.0), ("G", 4.0), ("D", 4.0), ("D", 4.0),
    ]
    sth_bridge = [
        ("Am", 4.0), ("G", 4.0), ("F", 4.0), ("G", 4.0),
        ("Am", 4.0), ("G", 4.0), ("F", 4.0), ("C", 4.0),
    ]
    sth_climax = [
        ("Am", 2.0), ("Am", 2.0), ("G", 2.0), ("G", 2.0),
        ("F", 2.0), ("F", 2.0), ("G", 2.0), ("Am", 2.0),
    ]
    b = _append_note_phrase(ev21, b, "INTRO LENDÁRIA — DEDILHADO EM Am (1/2)", sth_intro)
    b = _append_note_phrase(ev21, b, "INTRO LENDÁRIA — SEGUNDA VOLTA (2/2)", sth_intro)
    b = _append_chord_section(ev21, b, "VERSO 1 — THERE'S A LADY WHO'S SURE...", sth_folk_verse)
    b = _append_note_phrase(ev21, b, "INTERLÚDIO — REPRISE DO DEDILHADO", sth_intro)
    b = _append_chord_section(ev21, b, "VERSO 2 — THERE'S A SIGN ON THE WALL", sth_folk_verse)
    b = _append_chord_section(ev21, b, "PONTE FOLK — OOH IT MAKES ME WONDER", sth_bridge)
    b = _append_chord_section(ev21, b, "CLÍMAX ROCK — AND AS WE WIND ON DOWN THE ROAD!", sth_climax * 2)
    b = _append_note_phrase(ev21, b, "OUTRO — AND SHE'S BUYING A STAIRWAY TO HEAVEN", sth_intro[:16])
    ev21.append(_c(b, "Am", dur=4.0, section="FINAL EM Am!"))

    lessons.append(
        Lesson(
            id="21_stairway_to_heaven",
            title="21. Stairway to Heaven",
            subtitle="HÍBRIDO ÉPICO (~3m00s): Intro lendária descendente + Versos Folk + Clímax!",
            category="Música Completa",
            tier=4,
            difficulty=4,
            mode="mixed",
            bpm=82.0,
            artist="Led Zeppelin",
            groove="folk_rock",
            description="O dedilhado mais lendário da história do rock! Comece no arpejo cromático em Am até explodir no clímax final.",
            events=ev21,
        )
    )

    # 22. Que País É Este — Legião Urbana (Acordes Rock Nacional: ~2m15s)
    ev22: List[ChartEvent] = []
    b = 0.0
    qpe_cycle = [("Em", 2.0), ("Em", 2.0), ("C", 2.0), ("D", 2.0)]
    qpe_chorus = [("Em", 2.0), ("Em", 2.0), ("C", 2.0), ("D", 2.0)] * 4
    b = _append_chord_section(ev22, b, "INTRO — ROCK NACIONAL! (Em → C → D)", qpe_cycle * 4)
    b = _append_chord_section(ev22, b, "VERSO 1 — NAS FAVELAS, NO SENADO...", qpe_cycle * 4)
    b = _append_chord_section(ev22, b, "REFRÃO 1 — QUE PAÍS É ESTE?!", qpe_chorus)
    b = _append_chord_section(ev22, b, "VERSO 2 — NO AMAZONAS, NO ARAGUAIA...", qpe_cycle * 4)
    b = _append_chord_section(ev22, b, "REFRÃO 2 — SEGURA A BATIDA!", qpe_chorus)
    b = _append_chord_section(ev22, b, "PONTE — TERCEIRO MUNDO SE FOR...", [("Em", 4.0), ("C", 4.0), ("D", 4.0), ("Em", 4.0)] * 2)
    b = _append_chord_section(ev22, b, "REFRÃO FINAL — ENERGIA MÁXIMA!", qpe_chorus)
    b = _append_chord_section(ev22, b, "OUTRO — FINALIZAÇÃO", [("Em", 2.0), ("C", 2.0), ("D", 2.0), ("Em", 2.0), ("Em", 4.0)])

    lessons.append(
        Lesson(
            id="22_que_pais_e_este",
            title="22. Que País É Este",
            subtitle="Energia pura do Rock Nacional com apenas 3 acordes: Em, C e D!",
            category="Acordes",
            tier=3,
            difficulty=2,
            mode="chords",
            bpm=118.0,
            artist="Legião Urbana",
            groove="rock_nacional",
            description="Apenas 3 acordes em ritmo acelerado de punk/rock brasileiro — perfeito para ganhar velocidade na mão direita!",
            events=ev22,
        )
    )

    # 23. Máquina do Tempo — Matuê (HÍBRIDO Trap Violão: ~2m30s)
    ev23: List[ChartEvent] = []
    b = 0.0
    matue_arp = [
        # Em (4.0)
        (0, 0, 0.5, "Em"), (2, 2, 0.5, ""), (3, 0, 0.5, ""), (4, 0, 0.5, ""), (5, 0, 1.0, ""), (4, 0, 1.0, ""),
        # C (4.0)
        (1, 3, 0.5, "C"), (2, 2, 0.5, ""), (3, 0, 0.5, ""), (4, 1, 0.5, ""), (5, 0, 1.0, ""), (4, 1, 1.0, ""),
        # Am (4.0)
        (1, 0, 0.5, "Am"), (2, 2, 0.5, ""), (3, 2, 0.5, ""), (4, 1, 0.5, ""), (5, 0, 1.0, ""), (4, 1, 1.0, ""),
        # B / Bm (4.0)
        (1, 2, 0.5, "Bm"), (2, 4, 0.5, ""), (3, 4, 0.5, ""), (4, 3, 0.5, ""), (5, 2, 1.0, ""), (4, 3, 1.0, ""),
    ]
    matue_verse = [("Em", 4.0), ("C", 4.0), ("Am", 4.0), ("Bm", 4.0)] * 2
    matue_chorus = [
        ("Em", 2.0), ("Em", 2.0), ("C", 2.0), ("C", 2.0),
        ("Am", 2.0), ("Am", 2.0), ("Bm", 2.0), ("Bm", 2.0),
    ] * 2
    b = _append_note_phrase(ev23, b, "INTRO — VIOLÃO TRAP (Em → C → Am → Bm)", matue_arp)
    b = _append_note_phrase(ev23, b, "", matue_arp)
    b = _append_chord_section(ev23, b, "VERSO 1 — ENTRA O 808!", matue_verse)
    b = _append_chord_section(ev23, b, "REFRÃO 1 — MÁQUINA DO TEMPO!", matue_chorus)
    b = _append_note_phrase(ev23, b, "INTERLÚDIO — ARPEJO HYPNOTIC", matue_arp)
    b = _append_chord_section(ev23, b, "VERSO 2 — MANTENHA O FLOW", matue_verse)
    b = _append_chord_section(ev23, b, "REFRÃO 2 — SEGURA A PESTANA Bm!", matue_chorus)
    b = _append_note_phrase(ev23, b, "OUTRO — DEDILHADO FINAL", matue_arp)
    ev23.append(_c(b, "Em", dur=4.0, section="FINAL EM Em!"))

    lessons.append(
        Lesson(
            id="23_maquina_do_tempo",
            title="23. Máquina do Tempo",
            subtitle="HÍBRIDO Trap Acústico: Arpejo hipnótico + Acordes Em, C, Am e Bm",
            category="Música Completa",
            tier=4,
            difficulty=3,
            mode="mixed",
            bpm=94.0,
            artist="Matuê",
            groove="lofi_trap",
            description="Violão atmosférico de trap com arpejos rápidos na introdução e refrão marcante no groove half-time!",
            events=ev23,
        )
    )

    # 24. A Noite Toda — MOB79 (HÍBRIDO Lo-Fi Acústico: ~2m25s)
    ev24: List[ChartEvent] = []
    b = 0.0
    mob_arp = [
        # C (4.0)
        (1, 3, 1.0, "C"), (2, 2, 1.0, ""), (3, 0, 1.0, ""), (4, 1, 1.0, ""),
        # G (4.0)
        (0, 3, 1.0, "G"), (2, 0, 1.0, ""), (3, 0, 1.0, ""), (4, 0, 1.0, ""),
        # Am (4.0)
        (1, 0, 1.0, "Am"), (2, 2, 1.0, ""), (3, 2, 1.0, ""), (4, 1, 1.0, ""),
        # F (4.0)
        (2, 3, 1.0, "F"), (3, 2, 1.0, ""), (4, 1, 1.0, ""), (5, 1, 1.0, ""),
    ]
    mob_verse = [("C", 4.0), ("G", 4.0), ("Am", 4.0), ("F", 4.0)] * 2
    mob_chorus = [
        ("C", 2.0), ("C", 2.0), ("G", 2.0), ("G", 2.0),
        ("Am", 2.0), ("Am", 2.0), ("F", 2.0), ("F", 2.0),
    ] * 2
    b = _append_note_phrase(ev24, b, "INTRO — VIOLÃO LO-FI (C → G → Am → F)", mob_arp)
    b = _append_note_phrase(ev24, b, "", mob_arp)
    b = _append_chord_section(ev24, b, "VERSO 1 — A NOITE TODA", mob_verse)
    b = _append_chord_section(ev24, b, "REFRÃO 1 — LEVADA LO-FI!", mob_chorus)
    b = _append_note_phrase(ev24, b, "INTERLÚDIO — DEDILHADO", mob_arp)
    b = _append_chord_section(ev24, b, "VERSO 2 — CONTINUA SUAVE", mob_verse)
    b = _append_chord_section(ev24, b, "REFRÃO 2 — FINALIZAÇÃO!", mob_chorus)
    b = _append_note_phrase(ev24, b, "OUTRO — ARPEJO EM C", mob_arp)
    ev24.append(_c(b, "C", dur=4.0, section="FINAL EM C!"))

    lessons.append(
        Lesson(
            id="24_a_noite_toda",
            title="24. A Noite Toda",
            subtitle="HÍBRIDO Lo-Fi Acústico: Dedilhado suave + Acordes C, G, Am e F",
            category="Música Completa",
            tier=3,
            difficulty=2,
            mode="mixed",
            bpm=88.0,
            artist="MOB79",
            groove="lofi_trap",
            description="Clima romântico de violão + lo-fi trap com a progressão clássica C → G → Am → F do começo ao fim!",
            events=ev24,
        )
    )

    # 25. Céu Azul — Charlie Brown Jr. (HÍBRIDO Pop/Rock Brasileiro: ~2m30s)
    ev25: List[ChartEvent] = []
    b = 0.0
    cbjr_arp = [
        # C (4.0)
        (1, 3, 1.0, "C"), (3, 0, 1.0, ""), (4, 1, 1.0, ""), (5, 0, 1.0, ""),
        # Em (4.0)
        (0, 0, 1.0, "Em"), (3, 0, 1.0, ""), (4, 0, 1.0, ""), (5, 0, 1.0, ""),
        # Am (4.0)
        (1, 0, 1.0, "Am"), (3, 2, 1.0, ""), (4, 1, 1.0, ""), (5, 0, 1.0, ""),
        # F (4.0)
        (2, 3, 1.0, "F"), (3, 2, 1.0, ""), (4, 1, 1.0, ""), (5, 1, 1.0, ""),
    ]
    cbjr_verse = [("C", 4.0), ("Em", 4.0), ("Am", 4.0), ("F", 4.0)] * 2
    cbjr_chorus = [
        ("C", 2.0), ("C", 2.0), ("G", 2.0), ("G", 2.0),
        ("Am", 2.0), ("Am", 2.0), ("F", 2.0), ("F", 2.0),
    ] * 2
    b = _append_note_phrase(ev25, b, "INTRO — DEDILHADO PRAIANO (C → Em → Am → F)", cbjr_arp)
    b = _append_note_phrase(ev25, b, "", cbjr_arp)
    b = _append_chord_section(ev25, b, "VERSO 1 — TÃO NATURAL QUANTO A LUZ DO DIA", cbjr_verse)
    b = _append_chord_section(ev25, b, "REFRÃO 1 — MAS QUE PREGUIÇA BOA...", cbjr_chorus)
    b = _append_note_phrase(ev25, b, "INTERLÚDIO — VIOLÃO LIMPO", cbjr_arp)
    b = _append_chord_section(ev25, b, "VERSO 2 — EU FAÇO DA DIFICULDADE A MINHA MOTIVAÇÃO", cbjr_verse)
    b = _append_chord_section(ev25, b, "REFRÃO 2 — CÉU AZUL!", cbjr_chorus)
    b = _append_note_phrase(ev25, b, "OUTRO — DEDILHADO FINAL", cbjr_arp)
    ev25.append(_c(b, "C", dur=4.0, section="FINAL EM C!"))

    lessons.append(
        Lesson(
            id="25_ceu_azul",
            title="25. Céu Azul",
            subtitle="HÍBRIDO Acústico: Intro dedilhada + Acordes C, Em, Am, G e F",
            category="Música Completa",
            tier=3,
            difficulty=2,
            mode="mixed",
            bpm=96.0,
            artist="Charlie Brown Jr.",
            groove="acoustic_pop",
            description="Um dos maiores sucessos do violão brasileiro! Dedilhado leve na intro e batida gostosa no refrão.",
            events=ev25,
        )
    )

    # 26. Californication — Red Hot Chili Peppers (HÍBRIDO: ~2m35s)
    ev26: List[ChartEvent] = []
    b = 0.0
    cali_riff = [
        # Compasso 1: Am (5ª solta -> 4ª casa 2 -> 2ª casa 1 -> 2ª solta -> 3ª casa 2)
        (1, 0, 0.5, "Am — 5ª solta"), (2, 2, 0.5, ""), (4, 1, 1.0, "2ª casa 1"),
        (4, 0, 1.0, "2ª solta"), (3, 2, 1.0, "3ª casa 2"),
        # Compasso 2: F (6ª casa 1 -> 5ª casa 3 -> 3ª casa 2 -> 4ª casa 3)
        (0, 1, 0.5, "F — 6ª casa 1"), (1, 3, 0.5, ""), (3, 2, 1.0, ""),
        (2, 3, 1.0, ""), (3, 0, 1.0, ""),
    ]
    cali_chorus = [
        ("C", 4.0), ("G", 4.0), ("Dm", 4.0), ("Am", 4.0),
        ("C", 4.0), ("G", 4.0), ("Dm", 4.0), ("Am", 4.0),
    ]
    cali_bridge = [("F#m", 4.0), ("D", 4.0), ("F#m", 4.0), ("D", 4.0), ("Bm", 4.0), ("D", 4.0), ("A", 4.0), ("E", 4.0)]
    b = _append_note_phrase(ev26, b, "INTRO — RIFF LENDÁRIO (Am → F)", cali_riff)
    b = _append_note_phrase(ev26, b, "", cali_riff)
    b = _append_note_phrase(ev26, b, "VERSO 1 — PSYCHIC SPIES FROM CHINA", cali_riff)
    b = _append_note_phrase(ev26, b, "", cali_riff)
    b = _append_note_phrase(ev26, b, "", cali_riff)
    b = _append_note_phrase(ev26, b, "", cali_riff)
    b = _append_chord_section(ev26, b, "REFRÃO 1 — DREAM OF CALIFORNICATION!", cali_chorus)
    b = _append_note_phrase(ev26, b, "VERSO 2 — MARRY ME GIRL, BE MY FAIRY", cali_riff)
    b = _append_note_phrase(ev26, b, "", cali_riff)
    b = _append_note_phrase(ev26, b, "", cali_riff)
    b = _append_chord_section(ev26, b, "REFRÃO 2 — CALIFORNICATION!", cali_chorus)
    b = _append_chord_section(ev26, b, "PONTE / SOLO BASE (F#m → D → Bm)", cali_bridge)
    b = _append_chord_section(ev26, b, "REFRÃO FINAL!", cali_chorus)
    b = _append_note_phrase(ev26, b, "OUTRO — RIFF ORIGINAL", cali_riff)
    ev26.append(_c(b, "Am", dur=4.0, section="FINAL EM Am!"))

    lessons.append(
        Lesson(
            id="26_californication",
            title="26. Californication",
            subtitle="HÍBRIDO: Riff inconfundível de dedilhado + Refrão C, G, Dm, Am",
            category="Música Completa",
            tier=4,
            difficulty=3,
            mode="mixed",
            bpm=96.0,
            artist="Red Hot Chili Peppers",
            groove="alt_rock",
            description="Toque o riff mais famoso de John Frusciante nos versos e abra nos acordes cheios do refrão!",
            events=ev26,
        )
    )

    # 27. 505 — Arctic Monkeys (Acordes Indie Rock: ~2m25s)
    ev27: List[ChartEvent] = []
    b = 0.0
    am505_slow = [("Dm", 8.0), ("Em", 8.0)] * 2
    am505_drive = [("Dm", 4.0), ("Dm", 4.0), ("Em", 4.0), ("Em", 4.0)] * 2
    am505_climax = [("Dm", 2.0), ("Dm", 2.0), ("Dm", 2.0), ("Dm", 2.0), ("Em", 2.0), ("Em", 2.0), ("Em", 2.0), ("Em", 2.0)] * 2
    b = _append_chord_section(ev27, b, "INTRO — I'M GOING BACK TO 505 (Dm → Em)", am505_slow)
    b = _append_chord_section(ev27, b, "VERSO 1 — IF IT'S A SEVEN HOUR FLIGHT...", am505_drive)
    b = _append_chord_section(ev27, b, "VERSO 2 — STOP AND WAIT A SEC", am505_drive)
    b = _append_chord_section(ev27, b, "PONTE — CRESCENDO A ENERGIA!", am505_drive)
    b = _append_chord_section(ev27, b, "CLÍMAX — BUT I CRUMBLE COMPLETELY WHEN YOU CRY!", am505_climax)
    b = _append_chord_section(ev27, b, "REFRÃO FINAL — EXPLOSÃO INDIE!", am505_climax)
    b = _append_chord_section(ev27, b, "OUTRO — VOLTANDO PARA 505", [("Dm", 8.0), ("Em", 8.0), ("Dm", 8.0), ("Em", 8.0), ("Dm", 4.0)])

    lessons.append(
        Lesson(
            id="27_505",
            title="27. 505",
            subtitle="Hino indie com apenas 2 acordes (Dm e Em) crescendo até o clímax!",
            category="Acordes",
            tier=3,
            difficulty=2,
            mode="chords",
            bpm=122.0,
            artist="Arctic Monkeys",
            groove="alt_rock",
            description="Apenas Dm e Em do início ao fim, começando suave e crescendo até a explosão final no clímax!",
            events=ev27,
        )
    )

    from guitar_learn.music.catalog_extra import build_extra_lessons

    lessons.extend(build_extra_lessons(start_num=len(lessons) + 1))
    return lessons


def load_all_lessons() -> List[Lesson]:
    """Retorna as lições embutidas + músicas importadas/criadas em data/songs/*.json."""
    from guitar_learn.music.chart_io import ChartError, lesson_from_dict  # import tardio (evita ciclo)

    lessons = build_builtin_lessons()
    builtin_ids = {ls.id for ls in lessons}
    if SONGS_DIR.exists():
        for path in sorted(SONGS_DIR.glob("*.json")):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                default_src = "imported" if str(raw.get("id", "")).startswith("custom_") else "pack"
                lesson = lesson_from_dict(raw, default_source=default_src, strict=False)
                if lesson.id in builtin_ids:   # nunca deixa um arquivo sobrescrever uma lição embutida
                    lesson.id = f"user_{lesson.id}"
                lessons.append(lesson)
            except (ChartError, ValueError, OSError, KeyError, TypeError):
                continue
    return lessons
