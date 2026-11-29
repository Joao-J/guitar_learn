"""Teoria musical, conversões de frequência/MIDI e mapeamento do braço do violão."""
from __future__ import annotations

import math
from typing import List, Optional, Tuple

from guitar_learn.config import STRING_OPEN_MIDI

NOTE_NAMES_SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
NOTE_NAMES_PT = ["Dó", "Dó#", "Ré", "Ré#", "Mi", "Fá", "Fá#", "Sol", "Sol#", "Lá", "Lá#", "Si"]

# Afinação padrão do violão: 6ª corda (índice 0) até 1ª corda (índice 5)
STANDARD_TUNING = [
    {"index": 0, "string_num": 6, "name": "E2", "label": "6ª Corda (Mi grave)", "midi": 40, "freq": 82.4069},
    {"index": 1, "string_num": 5, "name": "A2", "label": "5ª Corda (Lá)", "midi": 45, "freq": 110.0000},
    {"index": 2, "string_num": 4, "name": "D3", "label": "4ª Corda (Ré)", "midi": 50, "freq": 146.8324},
    {"index": 3, "string_num": 3, "name": "G3", "label": "3ª Corda (Sol)", "midi": 55, "freq": 195.9977},
    {"index": 4, "string_num": 2, "name": "B3", "label": "2ª Corda (Si)", "midi": 59, "freq": 246.9417},
    {"index": 5, "string_num": 1, "name": "E4", "label": "1ª Corda (Mi agudo)", "midi": 64, "freq": 329.6276},
]


def midi_to_freq(midi: float) -> float:
    return 440.0 * (2.0 ** ((midi - 69.0) / 12.0))


def freq_to_midi_float(freq: float) -> float:
    if freq <= 0:
        return 0.0
    return 69.0 + 12.0 * math.log2(freq / 440.0)


def freq_to_note_info(freq: float) -> Tuple[int, str, str, float]:
    """Retorna (midi_int, nome_en_com_oitava, nome_pt, desvio_em_cents)."""
    midi_f = freq_to_midi_float(freq)
    midi_int = int(round(midi_f))
    cents = (midi_f - midi_int) * 100.0
    pc = midi_int % 12
    octave = (midi_int // 12) - 1
    name_en = f"{NOTE_NAMES_SHARP[pc]}{octave}"
    name_pt = NOTE_NAMES_PT[pc]
    return midi_int, name_en, name_pt, cents


def midi_to_name(midi: int, with_octave: bool = True) -> str:
    pc = midi % 12
    if not with_octave:
        return NOTE_NAMES_SHARP[pc]
    octave = (midi // 12) - 1
    return f"{NOTE_NAMES_SHARP[pc]}{octave}"


def midi_to_pt_name(midi: int) -> str:
    return NOTE_NAMES_PT[midi % 12]


def string_fret_to_midi(string_idx: int, fret: int) -> int:
    """Converte (corda 0..5, casa 0..20) para nota MIDI."""
    return STRING_OPEN_MIDI[string_idx] + fret


def cents_between_freqs(freq_detected: float, target_freq: float) -> float:
    """Diferença em cents entre duas frequências em Hz."""
    if freq_detected <= 0 or target_freq <= 0:
        return 9999.0
    return 1200.0 * math.log2(freq_detected / target_freq)


def cents_between(freq_detected: float, target_midi: int) -> float:
    """Diferença em cents entre frequência detectada e nota MIDI alvo."""
    return cents_between_freqs(freq_detected, midi_to_freq(target_midi))


def is_freq_match(
    freq_detected: float,
    target_freq: float,
    tolerance_cents: float = 44.0,
    allow_octave_harmonic: bool = False,
) -> bool:
    """Verifica se a frequência detectada bate com `target_freq` (Hz exato calibrado ou padrão)."""
    if freq_detected <= 0 or target_freq <= 0:
        return False
    diff = abs(cents_between_freqs(freq_detected, target_freq))
    if diff <= tolerance_cents:
        return True
    if allow_octave_harmonic:
        diff_oct = abs(cents_between_freqs(freq_detected, target_freq * 2.0))
        if diff_oct <= tolerance_cents * 0.85:
            return True
    return False


def is_pitch_match(
    freq_detected: float,
    target_midi: int,
    tolerance_cents: float = 48.0,
    allow_octave_harmonic: bool = True,
) -> bool:
    """Verifica se a frequência detectada bate com a nota alvo.

    Para violão acústico, cordas graves ocasionalmente destacam o 2º harmônico
    (1 oitava acima); quando `allow_octave_harmonic=True`, aceita também 1 oitava
    exata acima nas 3 cordas mais grossas (6ª E2, 5ª A2, 4ª D3).
    """
    return is_freq_match(
        freq_detected,
        midi_to_freq(target_midi),
        tolerance_cents=tolerance_cents,
        allow_octave_harmonic=(allow_octave_harmonic and target_midi <= 54),
    )


def nearest_guitar_string(freq: float) -> Optional[dict]:
    """Retorna o dicionário da corda solta mais próxima para o afinador."""
    if freq <= 0:
        return None
    best = None
    best_abs = 99999.0
    for s in STANDARD_TUNING:
        c = abs(cents_between(freq, s["midi"]))
        if c < best_abs:
            best_abs = c
            best = s
    return best


def find_positions_for_midi(midi: int, max_fret: int = 12) -> List[Tuple[int, int]]:
    """Lista todas as posições (string_idx, fret) possíveis no braço para uma nota MIDI."""
    positions = []
    for s_idx, open_midi in enumerate(STRING_OPEN_MIDI):
        fret = midi - open_midi
        if 0 <= fret <= max_fret:
            positions.append((s_idx, fret))
    return positions
