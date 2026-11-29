"""Síntese leve de violão acústico (Karplus-Strong), acordes, bateria e metrônomo em NumPy."""
from __future__ import annotations

from functools import lru_cache
from typing import Tuple
import numpy as np

from guitar_learn.config import SAMPLE_RATE
from guitar_learn.music.chords import CHORDS
from guitar_learn.music.theory import midi_to_freq


@lru_cache(maxsize=96)
def synthesize_guitar_note(
    midi: int,
    duration: float = 1.15,
    volume: float = 0.38,
    sample_rate: int = SAMPLE_RATE,
) -> np.ndarray:
    """Sintetiza uma corda dedilhada de violão acústico usando Karplus-Strong."""
    freq = midi_to_freq(midi)
    n_samples = int(duration * sample_rate)
    period = max(2, int(round(sample_rate / freq)))

    rng = np.random.default_rng(seed=midi * 131 + 7)
    noise = rng.uniform(-1.0, 1.0, period).astype(np.float64)
    noise = 0.5 * noise + 0.5 * np.roll(noise, 1)

    out = np.zeros(n_samples, dtype=np.float64)
    out[:period] = noise

    decay = 0.9965 if freq < 160.0 else (0.9950 if freq < 260.0 else 0.9935)

    pos = period
    prev = noise.copy()
    while pos < n_samples:
        nxt = decay * 0.5 * (prev + np.roll(prev, 1))
        nxt[0] = decay * 0.5 * (prev[0] + prev[-1])
        end = min(pos + period, n_samples)
        out[pos:end] = nxt[: end - pos]
        prev = nxt
        pos = end

    fade_in = min(int(0.003 * sample_rate), n_samples)
    if fade_in > 1:
        out[:fade_in] *= np.linspace(0.0, 1.0, fade_in)
    fade_out = min(int(0.08 * sample_rate), n_samples)
    if fade_out > 1:
        out[-fade_out:] *= np.linspace(1.0, 0.0, fade_out)

    peak = float(np.max(np.abs(out)))
    if peak > 1e-9:
        out = (out / peak) * volume
    return out.astype(np.float32)


@lru_cache(maxsize=32)
def synthesize_chord(
    chord_id: str,
    duration: float = 1.6,
    strum_delay: float = 0.028,
    volume: float = 0.42,
    sample_rate: int = SAMPLE_RATE,
) -> np.ndarray:
    """Sintetiza uma batida (strum) realista de acorde de violão."""
    cdef = CHORDS[chord_id]
    notes = cdef.midi_notes
    total_samples = int((duration + strum_delay * len(notes)) * sample_rate)
    mix = np.zeros(total_samples, dtype=np.float64)

    for idx, midi in enumerate(notes):
        note_audio = synthesize_guitar_note(midi, duration=duration, volume=1.0, sample_rate=sample_rate)
        offset = int(idx * strum_delay * sample_rate)
        end = min(offset + len(note_audio), total_samples)
        weight = 1.15 if idx == 0 else 0.92
        mix[offset:end] += note_audio[: end - offset] * weight

    peak = float(np.max(np.abs(mix)))
    if peak > 1e-9:
        mix = (mix / peak) * volume
    return mix.astype(np.float32)


@lru_cache(maxsize=4)
def synthesize_metronome_click(
    accent: bool = False,
    volume: float = 0.25,
    sample_rate: int = SAMPLE_RATE,
) -> np.ndarray:
    """Gera um clique seco e agradável estilo woodblock para o metrônomo."""
    dur = 0.045
    t = np.linspace(0.0, dur, int(dur * sample_rate), endpoint=False)
    freq = 1280.0 if accent else 880.0
    env = np.exp(-t * 95.0)
    wave = (np.sin(2.0 * np.pi * freq * t) + 0.35 * np.sin(2.0 * np.pi * freq * 1.5 * t)) * env
    return (wave * volume).astype(np.float32)


@lru_cache(maxsize=4)
def synthesize_feedback_chime(
    kind: str = "hit",
    volume: float = 0.18,
    sample_rate: int = SAMPLE_RATE,
) -> np.ndarray:
    """Som sutil de feedback (acerto / vitória)."""
    if kind == "win":
        freqs: Tuple[float, ...] = (523.25, 659.25, 783.99, 1046.50)
        step = 0.09
        dur = 0.55
    else:
        freqs = (880.0, 1318.5)
        step = 0.03
        dur = 0.14

    n = int(dur * sample_rate)
    out = np.zeros(n, dtype=np.float64)
    for i, f in enumerate(freqs):
        start = int(i * step * sample_rate)
        rem = n - start
        if rem <= 0:
            break
        t = np.arange(rem) / sample_rate
        out[start:] += np.sin(2.0 * np.pi * f * t) * np.exp(-t * 18.0)

    peak = float(np.max(np.abs(out)))
    if peak > 1e-9:
        out = (out / peak) * volume
    return out.astype(np.float32)


@lru_cache(maxsize=24)
def synthesize_drum_hit(
    kind: str = "kick",
    volume: float = 0.20,
    sample_rate: int = SAMPLE_RATE,
) -> np.ndarray:
    """Sintetiza bateria/percussão musical desenhada para NÃO interferir no DSP do violão.

    - kick / tom: sub-grave abaixo de 72Hz (cortado pelo passa-faixa do violão).
    - snare / hat / open_hat / shaker / crash: ruído filtrado agudo (baixa tonalidade, bloqueado).
    - rim: clique amadeirado ultracurto (>2.8kHz, fora da faixa fundamental do violão).
    """
    seeds = {
        "kick": 11,
        "snare": 23,
        "hat": 37,
        "open_hat": 41,
        "rim": 53,
        "shaker": 61,
        "crash": 71,
        "tom": 83,
    }
    rng = np.random.default_rng(seed=seeds.get(kind, 51))
    if kind == "kick":
        dur = 0.135
        n = int(dur * sample_rate)
        t = np.arange(n, dtype=np.float64) / sample_rate
        freq = 40.0 + 44.0 * np.exp(-t * 38.0)
        phase = 2.0 * np.pi * np.cumsum(freq) / sample_rate
        env = np.exp(-t * 22.0)
        # Leve clique de batedor agudo (>3.5kHz) para dar definição sem gerar nota musical
        click = (rng.uniform(-1.0, 1.0, n) - np.roll(rng.uniform(-1.0, 1.0, n), 1)) * np.exp(-t * 220.0) * 0.12
        wave = np.sin(phase) * env + click
    elif kind == "tom":
        dur = 0.14
        n = int(dur * sample_rate)
        t = np.arange(n, dtype=np.float64) / sample_rate
        freq = 52.0 + 26.0 * np.exp(-t * 28.0)
        phase = 2.0 * np.pi * np.cumsum(freq) / sample_rate
        wave = np.sin(phase) * np.exp(-t * 20.0)
    elif kind == "snare":
        dur = 0.105
        n = int(dur * sample_rate)
        t = np.arange(n, dtype=np.float64) / sample_rate
        noise = rng.uniform(-1.0, 1.0, n)
        hp_noise = noise - 0.88 * np.roll(noise, 1)
        body = np.sin(2.0 * np.pi * 62.0 * t) * np.exp(-t * 48.0) * 0.25
        env = np.exp(-t * 34.0)
        wave = hp_noise * env * 0.78 + body
    elif kind == "rim":
        # Sidestick / baqueta seca ultracurta (>3kHz -> invisível ao detector de violão!)
        dur = 0.028
        n = int(dur * sample_rate)
        t = np.arange(n, dtype=np.float64) / sample_rate
        noise = rng.uniform(-1.0, 1.0, n)
        hp = noise - np.roll(noise, 1)
        tone = np.sin(2.0 * np.pi * 3150.0 * t) * 0.45
        wave = (hp * 0.7 + tone) * np.exp(-t * 165.0)
    elif kind == "shaker":
        # Ganzá / triângulo suave p/ Baião, Acústico e Folk (alta frequência, zero tonalidade)
        dur = 0.052
        n = int(dur * sample_rate)
        t = np.arange(n, dtype=np.float64) / sample_rate
        noise = rng.uniform(-1.0, 1.0, n)
        hp = noise - np.roll(noise, 1)
        hp = hp - 0.85 * np.roll(hp, 1)
        env = np.minimum(1.0, t / 0.008) * np.exp(-t * 68.0)
        wave = hp * env * 0.45
    elif kind == "open_hat":
        dur = 0.165
        n = int(dur * sample_rate)
        t = np.arange(n, dtype=np.float64) / sample_rate
        noise = rng.uniform(-1.0, 1.0, n)
        hp = noise - np.roll(noise, 1)
        hp = hp - 0.82 * np.roll(hp, 1)
        wave = hp * np.exp(-t * 24.0) * 0.55
    elif kind == "crash":
        dur = 0.36
        n = int(dur * sample_rate)
        t = np.arange(n, dtype=np.float64) / sample_rate
        noise = rng.uniform(-1.0, 1.0, n)
        hp = noise - np.roll(noise, 1)
        hp = hp - 0.75 * np.roll(hp, 1)
        wave = hp * np.exp(-t * 11.5) * 0.62
    else:  # "hat" (chimbal fechado)
        dur = 0.042
        n = int(dur * sample_rate)
        t = np.arange(n, dtype=np.float64) / sample_rate
        noise = rng.uniform(-1.0, 1.0, n)
        hp = noise - np.roll(noise, 1)
        hp = hp - 0.78 * np.roll(hp, 1)
        env = np.exp(-t * 88.0)
        wave = hp * env * 0.52

    peak = float(np.max(np.abs(wave)))
    if peak > 1e-9:
        wave = (wave / peak) * volume
    return wave.astype(np.float32)


@lru_cache(maxsize=16)
def synthesize_ui_sfx(kind: str = "hover", sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    """Efeitos sonoros leves e nítidos de interface arcade (hover, click, back, start, record)."""
    if kind == "hover":
        dur = 0.032
        t = np.arange(int(dur * sample_rate), dtype=np.float64) / sample_rate
        wave = (
            0.65 * np.sin(2.0 * np.pi * 1180.0 * t)
            + 0.35 * np.sin(2.0 * np.pi * 1770.0 * t)
        ) * np.exp(-t * 135.0) * 0.09
    elif kind == "back":
        dur = 0.085
        t = np.arange(int(dur * sample_rate), dtype=np.float64) / sample_rate
        freq = np.linspace(640.0, 390.0, len(t))
        phase = 2.0 * np.pi * np.cumsum(freq) / sample_rate
        wave = np.sin(phase) * np.exp(-t * 36.0) * 0.14
    elif kind == "start":
        # Power-chord arcade sweep curto de entrada
        dur = 0.24
        t = np.arange(int(dur * sample_rate), dtype=np.float64) / sample_rate
        wave = (
            0.45 * np.sin(2.0 * np.pi * 440.0 * t)
            + 0.35 * np.sin(2.0 * np.pi * 659.25 * t)
            + 0.25 * np.sin(2.0 * np.pi * 880.0 * t)
        ) * np.exp(-t * 11.5) * 0.22
    elif kind == "record":
        dur = 0.42
        t = np.arange(int(dur * sample_rate), dtype=np.float64) / sample_rate
        freqs = [523.25, 659.25, 783.99, 1046.5]
        wave = np.zeros_like(t)
        step = len(t) // len(freqs)
        for i, f in enumerate(freqs):
            s = i * step
            seg_t = t[s:] - t[s]
            wave[s:] += np.sin(2.0 * np.pi * f * seg_t) * np.exp(-seg_t * 10.0) * 0.14
    else:  # "click"
        dur = 0.055
        t = np.arange(int(dur * sample_rate), dtype=np.float64) / sample_rate
        freq = np.linspace(780.0, 1240.0, len(t))
        phase = 2.0 * np.pi * np.cumsum(freq) / sample_rate
        wave = (0.7 * np.sin(phase) + 0.3 * np.sin(phase * 1.5)) * np.exp(-t * 68.0) * 0.15
    return np.clip(wave, -0.6, 0.6).astype(np.float32)


@lru_cache(maxsize=2)
def synthesize_menu_bgm(sample_rate: int = SAMPLE_RATE, volume: float = 0.22) -> np.ndarray:
    """Trilha ambiente arcade/acústica em loop contínuo (8 compassos em Mi menor, 96 BPM = 20s)."""
    bpm = 96.0
    beat_s = 60.0 / bpm
    total_beats = 32  # 8 compassos 4/4 (Em -> C -> G -> D x2)
    total_samples = int(round(total_beats * beat_s * sample_rate))
    mix = np.zeros(total_samples, dtype=np.float64)

    def _add_wrapped(buf: np.ndarray, start_idx: int) -> None:
        n = len(buf)
        if n == 0:
            return
        start = start_idx % total_samples
        end = start + n
        if end <= total_samples:
            mix[start:end] += buf
        else:
            first = total_samples - start
            mix[start:] += buf[:first]
            rest = min(n - first, total_samples)
            mix[:rest] += buf[first : first + rest]

    # 1. Camada de violão acústico dedilhado (Em9 -> Cmaj7 -> G -> Dsus2, 2 ciclos com melodia no 2º)
    chords_arp = [
        # Ciclo 1 (suave atmosférico)
        (0,  [40, 47, 52, 55, 59, 64, 59, 55]),  # Em
        (4,  [48, 52, 55, 59, 64, 59, 55, 52]),  # Cmaj7
        (8,  [43, 47, 50, 55, 59, 62, 59, 55]),  # G
        (12, [50, 57, 62, 64, 66, 64, 62, 57]),  # Dadd9
        # Ciclo 2 (variação melódica mais brilhante)
        (16, [40, 52, 55, 59, 64, 67, 64, 59]),  # Em
        (20, [48, 55, 59, 64, 67, 64, 59, 55]),  # Cmaj7
        (24, [43, 50, 55, 59, 62, 67, 62, 59]),  # G
        (28, [50, 57, 62, 66, 69, 66, 62, 57]),  # D
    ]
    for bar_beat, notes in chords_arp:
        for step, midi in enumerate(notes):
            t_beat = bar_beat + step * 0.5
            dur = 1.45 if step == 0 else 0.95
            vel = 0.28 if step == 0 else (0.21 if step % 2 == 0 else 0.16)
            note_buf = synthesize_guitar_note(midi, duration=dur, sample_rate=sample_rate, volume=vel).astype(np.float64)
            _add_wrapped(note_buf, int(round(t_beat * beat_s * sample_rate)))

    # 2. Pad atmosférico quente de palco + sub-baixo suave
    t_all = np.arange(total_samples, dtype=np.float64) / sample_rate
    roots = [
        (0, 4, 40, [52, 59, 64]),   # Em
        (4, 8, 36, [48, 55, 64]),   # C
        (8, 12, 43, [55, 59, 62]),  # G
        (12, 16, 38, [50, 57, 62]), # D
        (16, 20, 40, [52, 59, 67]), # Em
        (20, 24, 36, [48, 55, 64]), # C
        (24, 28, 43, [55, 59, 62]), # G
        (28, 32, 38, [50, 57, 66]), # D
    ]
    for b0, b1, bass_m, pad_notes in roots:
        i0 = int(round(b0 * beat_s * sample_rate))
        i1 = int(round(b1 * beat_s * sample_rate))
        n = i1 - i0
        seg_t = np.arange(n, dtype=np.float64) / sample_rate
        # Envelope suave sem estalos nas trocas de acorde
        fade = max(1, int(0.08 * sample_rate))
        env = np.ones(n, dtype=np.float64)
        env[:fade] = np.linspace(0.0, 1.0, fade)
        env[-fade:] = np.linspace(1.0, 0.0, fade)

        f_bass = midi_to_freq(bass_m)
        bass = (0.78 * np.sin(2.0 * np.pi * f_bass * seg_t) + 0.22 * np.sin(2.0 * np.pi * f_bass * 2.0 * seg_t))
        mix[i0:i1] += bass * env * 0.14

        pad = np.zeros(n, dtype=np.float64)
        lfo = 0.80 + 0.20 * np.sin(2.0 * np.pi * 0.35 * seg_t)
        for pm in pad_notes:
            fp = midi_to_freq(pm)
            pad += np.sin(2.0 * np.pi * fp * seg_t) + 0.25 * np.sin(2.0 * np.pi * (fp * 1.003) * seg_t)
        mix[i0:i1] += (pad / max(1, len(pad_notes))) * env * lfo * 0.085

    # 3. Pulso rítmico discreto estilo lounge/arcade (bumbo suave + shaker/chimbal leve)
    for beat_i in range(total_beats):
        pos_b = int(round(beat_i * beat_s * sample_rate))
        bar_step = beat_i % 4
        if bar_step in (0, 2):
            _add_wrapped(synthesize_drum_hit("kick", volume=0.11, sample_rate=sample_rate).astype(np.float64), pos_b)
        if bar_step in (1, 3):
            _add_wrapped(synthesize_drum_hit("rim", volume=0.045, sample_rate=sample_rate).astype(np.float64), pos_b)
        _add_wrapped(synthesize_drum_hit("shaker", volume=0.032, sample_rate=sample_rate).astype(np.float64), pos_b)
        pos_half = int(round((beat_i + 0.5) * beat_s * sample_rate))
        _add_wrapped(synthesize_drum_hit("shaker", volume=0.022, sample_rate=sample_rate).astype(np.float64), pos_half)

    # Normalização suave e confortável para música de fundo
    peak = float(np.max(np.abs(mix)))
    if peak > 1e-9:
        mix = (mix / peak) * volume
    return mix.astype(np.float32)
