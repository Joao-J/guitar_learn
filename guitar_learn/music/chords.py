"""Biblioteca de acordes reais de violão com dedilhado e templates de chromagrama."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple
import numpy as np
from pychord import Chord as PyChord

from guitar_learn.config import STRING_OPEN_MIDI


@dataclass(frozen=True)
class ChordDef:
    id: str
    name: str
    frets: Tuple[int, int, int, int, int, int]    # 6ª -> 1ª corda (-1=X, 0=solta, >0=casa)
    fingers: Tuple[int, int, int, int, int, int]  # 0=sem dedo, 1..4=indicador..mínimo
    difficulty: int                               # 1=Fácil, 2=Médio, 3=Pestana
    tip: str
    color: Tuple[int, int, int]
    barre: Optional[Tuple[int, int, int]] = None  # (casa, corda_inicio, corda_fim)

    @property
    def midi_notes(self) -> List[int]:
        notes = []
        for s_idx, f in enumerate(self.frets):
            if f >= 0:
                notes.append(STRING_OPEN_MIDI[s_idx] + f)
        return notes

    @property
    def pitch_classes(self) -> List[int]:
        return sorted({n % 12 for n in self.midi_notes})

    @property
    def bass_pitch_class(self) -> int:
        return self.midi_notes[0] % 12

    def to_pychord(self) -> PyChord:
        """Retorna o objeto `pychord.Chord` correspondente a este acorde."""
        return PyChord(self.id)

    @property
    def theoretical_notes(self) -> List[str]:
        """Notas teóricas do acorde segundo a biblioteca `pychord` (ex: ['E', 'G', 'B'])."""
        return list(self.to_pychord().components())

    def build_chroma_template(self) -> np.ndarray:
        """Cria um vetor de 12 posições (C..B) representando o perfil espectral do acorde no violão.

        Inclui as notas tocadas no voicing real do violão + leve contribuição do 3º harmônico
        (quinta justa acima), refletindo a física real das cordas de aço/nylon.
        """
        vec = np.zeros(12, dtype=np.float64)
        notes = self.midi_notes
        for idx, midi in enumerate(notes):
            pc = midi % 12
            # A nota mais grave (baixo/fundamental) soa com destaque no violão
            weight = 1.35 if idx == 0 else 1.0
            vec[pc] += weight
            # 3º harmônico (1 oitava + quinta justa = +7 semitons) aparece naturalmente em cordas
            vec[(pc + 7) % 12] += 0.18 * weight

        norm = np.linalg.norm(vec)
        if norm > 0:
            vec /= norm
        return vec


CHORDS: Dict[str, ChordDef] = {
    "Em": ChordDef(
        id="Em",
        name="Mi Menor",
        frets=(0, 2, 2, 0, 0, 0),
        fingers=(0, 2, 3, 0, 0, 0),
        difficulty=1,
        tip="O acorde mais fácil! Dedo 2 na 5ª corda e dedo 3 na 4ª corda (2ª casa). Toque todas as 6 cordas.",
        color=(56, 189, 248),
    ),
    "Am": ChordDef(
        id="Am",
        name="Lá Menor",
        frets=(-1, 0, 2, 2, 1, 0),
        fingers=(0, 0, 2, 3, 1, 0),
        difficulty=1,
        tip="Toque da 5ª corda para baixo (evite a 6ª corda). Dedo 1 na 2ª corda, casa 1.",
        color=(168, 85, 247),
    ),
    "C": ChordDef(
        id="C",
        name="Dó Maior",
        frets=(-1, 3, 2, 0, 1, 0),
        fingers=(0, 3, 2, 0, 1, 0),
        difficulty=1,
        tip="Escadinha clássica! Curve bem os dedos para a 1ª e 3ª cordas soarem limpas.",
        color=(46, 213, 115),
    ),
    "G": ChordDef(
        id="G",
        name="Sol Maior",
        frets=(3, 2, 0, 0, 0, 3),
        fingers=(2, 1, 0, 0, 0, 3),
        difficulty=1,
        tip="Toque todas as 6 cordas. Dedo 2 na 6ª (casa 3), dedo 1 na 5ª (casa 2), dedo 3 na 1ª (casa 3).",
        color=(255, 195, 18),
    ),
    "D": ChordDef(
        id="D",
        name="Ré Maior",
        frets=(-1, -1, 0, 2, 3, 2),
        fingers=(0, 0, 0, 1, 3, 2),
        difficulty=1,
        tip="Forma um triângulo nas 3 cordas mais finas. Toque da 4ª corda (Ré solta) para baixo.",
        color=(255, 127, 80),
    ),
    "E": ChordDef(
        id="E",
        name="Mi Maior",
        frets=(0, 2, 2, 1, 0, 0),
        fingers=(0, 2, 3, 1, 0, 0),
        difficulty=1,
        tip="Igual ao Em, só adicionando o dedo 1 na 3ª corda, casa 1. Toque todas as 6 cordas!",
        color=(255, 71, 87),
    ),
    "A": ChordDef(
        id="A",
        name="Lá Maior",
        frets=(-1, 0, 2, 2, 2, 0),
        fingers=(0, 0, 1, 2, 3, 0),
        difficulty=1,
        tip="Dedos 1, 2 e 3 enfileirados na 2ª casa (cordas 4, 3 e 2). Toque da 5ª corda para baixo.",
        color=(250, 204, 21),
    ),
    "Dm": ChordDef(
        id="Dm",
        name="Ré Menor",
        frets=(-1, -1, 0, 2, 3, 1),
        fingers=(0, 0, 0, 2, 3, 1),
        difficulty=2,
        tip="Toque da 4ª corda para baixo. Dedo 1 na 1ª corda (casa 1), dedo 2 na 3ª (casa 2), dedo 3 na 2ª (casa 3).",
        color=(244, 114, 182),
    ),
    "F": ChordDef(
        id="F",
        name="Fá Maior (Simplificado)",
        frets=(-1, -1, 3, 2, 1, 1),
        fingers=(0, 0, 3, 2, 1, 1),
        difficulty=2,
        tip="Mini-pestana com dedo 1 na 1ª e 2ª cordas (casa 1). Toque da 4ª corda para baixo.",
        color=(251, 146, 60),
        barre=(1, 4, 5),
    ),
    "Bm": ChordDef(
        id="Bm",
        name="Si Menor",
        frets=(-1, 2, 4, 4, 3, 2),
        fingers=(0, 1, 3, 4, 2, 1),
        difficulty=3,
        tip="Pestana com dedo 1 na 2ª casa (da 5ª à 1ª corda) + desenho de Am à frente.",
        color=(99, 102, 241),
        barre=(2, 1, 5),
    ),
    "B": ChordDef(
        id="B",
        name="Si Maior",
        frets=(-1, 2, 4, 4, 4, 2),
        fingers=(0, 1, 2, 3, 4, 1),
        difficulty=3,
        tip="Pestana na 2ª casa (5ª à 1ª corda) + desenho de A na 4ª casa.",
        color=(129, 140, 248),
        barre=(2, 1, 5),
    ),
    "Bb": ChordDef(
        id="Bb",
        name="Si Bemol Maior",
        frets=(-1, 1, 3, 3, 3, 1),
        fingers=(0, 1, 2, 3, 4, 1),
        difficulty=3,
        tip="Pestana na 1ª casa (da 5ª à 1ª corda) + desenho de A na 3ª casa.",
        color=(232, 121, 249),
        barre=(1, 1, 5),
    ),
    "F#m": ChordDef(
        id="F#m",
        name="Fá# Menor",
        frets=(2, 4, 4, 2, 2, 2),
        fingers=(1, 3, 4, 1, 1, 1),
        difficulty=3,
        tip="Pestana completa na 2ª casa + desenho de Em na 4ª casa. Muito usado em Rock e Sertanejo!",
        color=(45, 212, 191),
        barre=(2, 0, 5),
    ),
    "C#m": ChordDef(
        id="C#m",
        name="Dó# Menor",
        frets=(-1, 4, 6, 6, 5, 4),
        fingers=(0, 1, 3, 4, 2, 1),
        difficulty=3,
        tip="Mesma forma do Bm, deslizada para a 4ª casa! Toque da 5ª corda para baixo.",
        color=(34, 211, 238),
        barre=(4, 1, 5),
    ),
    "Gm": ChordDef(
        id="Gm",
        name="Sol Menor",
        frets=(3, 5, 5, 3, 3, 3),
        fingers=(1, 3, 4, 1, 1, 1),
        difficulty=3,
        tip="Pestana completa na 3ª casa + dedos 3 e 4 na 5ª casa (cordas 5 e 4).",
        color=(251, 191, 36),
        barre=(3, 0, 5),
    ),
    "Cm": ChordDef(
        id="Cm",
        name="Dó Menor",
        frets=(-1, 3, 5, 5, 4, 3),
        fingers=(0, 1, 3, 4, 2, 1),
        difficulty=3,
        tip="Forma do Bm na 3ª casa. Toque da 5ª corda para baixo.",
        color=(52, 211, 153),
        barre=(3, 1, 5),
    ),
    "Fm": ChordDef(
        id="Fm",
        name="Fá Menor",
        frets=(1, 3, 3, 1, 1, 1),
        fingers=(1, 3, 4, 1, 1, 1),
        difficulty=3,
        tip="Pestana completa na 1ª casa + dedos 3 e 4 na 3ª casa (cordas 5 e 4).",
        color=(251, 113, 133),
        barre=(1, 0, 5),
    ),
    "F#": ChordDef(
        id="F#",
        name="Fá# Maior",
        frets=(2, 4, 4, 3, 2, 2),
        fingers=(1, 3, 4, 2, 1, 1),
        difficulty=3,
        tip="Pestana completa na 2ª casa + forma de E à frente.",
        color=(249, 115, 22),
        barre=(2, 0, 5),
    ),
    "G#m": ChordDef(
        id="G#m",
        name="Sol# Menor",
        frets=(4, 6, 6, 4, 4, 4),
        fingers=(1, 3, 4, 1, 1, 1),
        difficulty=3,
        tip="Pestana na 4ª casa + dedos 3 e 4 na 6ª casa (cordas 5 e 4).",
        color=(192, 132, 252),
        barre=(4, 0, 5),
    ),
    "Eb": ChordDef(
        id="Eb",
        name="Mi Bemol Maior",
        frets=(-1, -1, 1, 3, 4, 3),
        fingers=(0, 0, 1, 2, 4, 3),
        difficulty=3,
        tip="Toque da 4ª corda para baixo (ou pestana na 6ª casa com forma de A).",
        color=(56, 189, 248),
    ),
    "Ab": ChordDef(
        id="Ab",
        name="Lá Bemol Maior",
        frets=(4, 6, 6, 5, 4, 4),
        fingers=(1, 3, 4, 2, 1, 1),
        difficulty=3,
        tip="Pestana na 4ª casa + forma de E à frente.",
        color=(244, 114, 182),
        barre=(4, 0, 5),
    ),
    "C#": ChordDef(
        id="C#",
        name="Dó# Maior",
        frets=(-1, 4, 6, 6, 6, 4),
        fingers=(0, 1, 2, 3, 4, 1),
        difficulty=3,
        tip="Pestana na 4ª casa + desenho de A na 6ª casa.",
        color=(163, 230, 53),
        barre=(4, 1, 5),
    ),
    "Bbm": ChordDef(
        id="Bbm",
        name="Si Bemol Menor",
        frets=(-1, 1, 3, 3, 2, 1),
        fingers=(0, 1, 3, 4, 2, 1),
        difficulty=3,
        tip="Pestana na 1ª casa (da 5ª à 1ª corda) + desenho de Am à frente.",
        color=(148, 163, 184),
        barre=(1, 1, 5),
    ),
    "Ebm": ChordDef(
        id="Ebm",
        name="Mi Bemol Menor",
        frets=(-1, -1, 1, 3, 4, 2),
        fingers=(0, 0, 1, 3, 4, 2),
        difficulty=3,
        tip="Forma de Dm avançada uma casa (1ª a 4ª casa). Toque da 4ª corda para baixo.",
        color=(103, 232, 249),
    ),
}

CHORD_ORDER = [
    "Em", "Am", "C", "G", "D", "E", "A", "Dm", "F", "Bm",
    "B", "Bb", "F#m", "C#m", "Gm", "Cm", "Fm", "F#", "G#m", "Eb", "Ab", "C#", "Bbm", "Ebm",
]

CHORD_TEMPLATES: Dict[str, np.ndarray] = {
    cid: cdef.build_chroma_template() for cid, cdef in CHORDS.items()
}


def get_chord(chord_id: str) -> ChordDef:
    return CHORDS[chord_id]
