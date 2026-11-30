"""Testes automatizados do motor DSP (filtro violão, anti-ruído, toques, YIN, Chromagrama), gameplay e UI."""
from __future__ import annotations

import os
import numpy as np

from guitar_learn.audio.dsp import AudioAnalysis, GuitarDSP
from guitar_learn.audio.synth import synthesize_chord, synthesize_drum_hit, synthesize_guitar_note
from guitar_learn.config import ANALYSIS_WINDOW, SAMPLE_RATE, UserSettings
from guitar_learn.game.session import GameSession
from guitar_learn.music.chords import CHORDS, CHORD_ORDER
from guitar_learn.music.cifra_importer import extract_cifra_from_html, normalize_chord_symbol, parse_cifra_text
from guitar_learn.music.lessons import build_builtin_lessons
from guitar_learn.music.theory import STANDARD_TUNING, cents_between, is_pitch_match, midi_to_freq


def test_yin_detects_all_open_strings_karplus_strong():
    for s in STANDARD_TUNING:
        dsp = GuitarDSP(sample_rate=SAMPLE_RATE, window_size=ANALYSIS_WINDOW)
        audio = synthesize_guitar_note(s["midi"], duration=0.8, volume=0.7)
        segment = audio[2048 : 2048 + ANALYSIS_WINDOW]
        analysis = dsp.analyze(segment, noise_gate=0.010, gain=1.0)
        assert analysis.is_active
        assert analysis.is_musical
        assert analysis.onset_detected
        assert analysis.freq > 0
        diff_cents = abs(cents_between(analysis.freq, s["midi"]))
        assert diff_cents < 20.0, f"Corda {s['name']}: detectou {analysis.freq:.2f}Hz (erro {diff_cents:.1f} cents)"
        assert is_pitch_match(analysis.freq, s["midi"], tolerance_cents=48.0)


def test_yin_detects_fretted_notes():
    for midi in [41, 43, 48, 52, 57, 60, 67, 71, 72]:
        dsp = GuitarDSP(sample_rate=SAMPLE_RATE, window_size=ANALYSIS_WINDOW)
        audio = synthesize_guitar_note(midi, duration=0.7, volume=0.65)
        segment = audio[1800 : 1800 + ANALYSIS_WINDOW]
        analysis = dsp.analyze(segment, noise_gate=0.010, gain=1.0)
        assert analysis.is_musical
        assert is_pitch_match(analysis.freq, midi, tolerance_cents=45.0), (
            f"MIDI {midi} ({midi_to_freq(midi):.1f}Hz) detectado como {analysis.freq:.1f}Hz"
        )


def test_chroma_recognizes_all_guitar_chords():
    for cid in CHORD_ORDER:
        dsp = GuitarDSP(sample_rate=SAMPLE_RATE, window_size=ANALYSIS_WINDOW)
        audio = synthesize_chord(cid, duration=1.0, strum_delay=0.022, volume=0.75)
        start = int(0.22 * SAMPLE_RATE)
        segment = audio[start : start + ANALYSIS_WINDOW]
        analysis = dsp.analyze(segment, noise_gate=0.010, gain=1.0)
        assert analysis.is_active
        assert analysis.is_musical
        target_score = analysis.chord_scores[cid]
        assert target_score >= 0.75, (
            f"Acorde {cid}: score={target_score:.3f}, best={analysis.best_chord} ({analysis.best_chord_score:.3f})"
        )
        # Com pychord + pente harmônico + detecção de baixo, TODOS os 24 acordes vencem em 1º lugar com folga!
        assert analysis.best_chord == cid, (
            f"Acorde {cid} confundido com {analysis.best_chord}: "
            f"{cid}={target_score:.3f} vs {analysis.best_chord}={analysis.best_chord_score:.3f}"
        )
        second_best = sorted(analysis.chord_scores.values(), reverse=True)[1]
        assert (target_score - second_best) >= 0.08, (
            f"Acorde {cid} teve margem pequena ({target_score - second_best:.3f}) contra 2º colocado"
        )
        assert analysis.pychord_best is not None
        assert len(analysis.detected_notes) >= 3


def test_pychord_extended_chords_and_cifra_validation():
    """Garante que o identificador com `pychord` reconhece acordes com 7ª/extensões e valida cifras."""
    from guitar_learn.music.chord_identifier import (
        chord_to_canonical_id,
        get_chord_pitch_classes,
        parse_chord_symbol,
    )

    # 1. Validação simbólica de cifras brasileiras e internacionais via pychord.Chord
    assert str(parse_chord_symbol("C7M")) == "CM7"
    assert str(parse_chord_symbol("Bm7(5-)")) == "Bm7b5"
    assert str(parse_chord_symbol("E7(9)")) == "E9"
    assert str(parse_chord_symbol("D4")) == "Dsus4"
    assert str(parse_chord_symbol("A°")) == "Adim"
    assert str(parse_chord_symbol("G/B")) == "G/B"
    assert str(parse_chord_symbol("F#m7(11)")) == "F#m7add11"
    assert str(parse_chord_symbol("(Am7)")) == "Am7"

    assert normalize_chord_symbol("Bm7(5-)") == "Bm"
    assert normalize_chord_symbol("E7(9)") == "E"
    assert normalize_chord_symbol("D4") == "D"
    assert normalize_chord_symbol("A°") == "Am"
    assert normalize_chord_symbol("Cm7M") == "Cm"

    # Rejeita tokens inválidos que regex ingênua aceitaria
    for bogus in ("violao", "Em99", "A1234", "C0", "G8", "B333"):
        assert parse_chord_symbol(bogus) is None, f"Token inválido '{bogus}' foi aceito!"
        assert normalize_chord_symbol(bogus) is None

    # Confirma alinhamento teórico de todos os 24 acordes da biblioteca com pychord
    for cid, cdef in CHORDS.items():
        py_ch = cdef.to_pychord()
        assert chord_to_canonical_id(py_ch, valid_ids=CHORDS) == cid
        assert list(get_chord_pitch_classes(cid)) == cdef.pitch_classes

    # 2. Reconhecimento polifônico ao vivo de acordes com 7ª (Am7, Em7, D7, G7, CM7, Dm7) via pychord
    open_midi = [40, 45, 50, 55, 59, 64]

    def synth_voicing(frets):
        midis = [open_midi[i] + f for i, f in enumerate(frets) if f >= 0]
        n = int(1.0 * SAMPLE_RATE)
        out = np.zeros(n, dtype=np.float64)
        for idx, m in enumerate(midis):
            note = synthesize_guitar_note(m, duration=1.0, volume=0.45).astype(np.float64)
            off = int(idx * 0.020 * SAMPLE_RATE)
            rem = min(len(note), n - off)
            out[off : off + rem] += note[:rem]
        mx = float(np.max(np.abs(out)))
        return (out / mx * 0.75) if mx > 0 else out

    extended_cases = [
        ("Am7", "Am", (-1, 0, 2, 0, 1, 0)),
        ("Em7", "Em", (0, 2, 0, 0, 0, 0)),
        ("D7", "D", (-1, -1, 0, 2, 1, 2)),
        ("G7", "G", (3, 2, 0, 0, 0, 1)),
        ("CM7", "C", (-1, 3, 2, 0, 0, 0)),
        ("Dm7", "Dm", (-1, -1, 0, 2, 1, 1)),
    ]
    for expected_pychord, expected_base, frets in extended_cases:
        dsp = GuitarDSP(sample_rate=SAMPLE_RATE, window_size=ANALYSIS_WINDOW)
        audio = synth_voicing(frets)
        start = int(0.22 * SAMPLE_RATE)
        res = dsp.analyze(audio[start : start + ANALYSIS_WINDOW], noise_gate=0.010, gain=1.0)
        assert res.best_chord == expected_base, (
            f"{expected_pychord}: base esperada {expected_base}, detectou {res.best_chord}"
        )
        assert expected_pychord in res.pychord_chords, (
            f"{expected_pychord} não apareceu em pychord_chords={res.pychord_chords}"
        )


def test_dsp_rejects_ambient_noise_hum_hiss_and_drums():
    dsp = GuitarDSP(sample_rate=SAMPLE_RATE, window_size=ANALYSIS_WINDOW)
    t = np.arange(ANALYSIS_WINDOW, dtype=np.float64) / SAMPLE_RATE

    # 1. Ruído branco (ventilador, chiado de microfone, respiração) -> deve ser rejeitado como não-musical
    rng = np.random.default_rng(42)
    white = rng.uniform(-0.25, 0.25, ANALYSIS_WINDOW)
    res_white = dsp.analyze(white, noise_gate=0.015, gain=1.0)
    assert res_white.is_musical is False
    assert res_white.freq == 0.0
    assert res_white.best_chord is None

    # 2. Hum elétrico 60 Hz forte -> cortado pelo passa-faixa do violão (75-2600Hz)
    hum_60 = 0.25 * np.sin(2.0 * np.pi * 60.0 * t)
    dsp2 = GuitarDSP(sample_rate=SAMPLE_RATE, window_size=ANALYSIS_WINDOW)
    res_hum = dsp2.analyze(hum_60, noise_gate=0.020, gain=1.0)
    assert res_hum.rms < 0.020
    assert res_hum.is_active is False

    # 3. Chiado agudo 5 kHz -> cortado pelo passa-faixa do violão
    hiss = 0.25 * np.sin(2.0 * np.pi * 5000.0 * t)
    dsp3 = GuitarDSP(sample_rate=SAMPLE_RATE, window_size=ANALYSIS_WINDOW)
    res_hiss = dsp3.analyze(hiss, noise_gate=0.020, gain=1.0)
    assert res_hiss.rms < 0.020
    assert res_hiss.is_active is False

    # 4. Bateria/percussão de fundo (todos os 8 timbres) não deve gerar nota/acorde musical falso
    for kind in ("kick", "snare", "hat", "open_hat", "rim", "shaker", "crash", "tom"):
        drum = synthesize_drum_hit(kind, volume=0.22)
        if len(drum) >= ANALYSIS_WINDOW:
            buf = drum[:ANALYSIS_WINDOW].astype(np.float64)
        else:
            buf = np.zeros(ANALYSIS_WINDOW, dtype=np.float64)
            buf[: len(drum)] = drum
        dsp_d = GuitarDSP(sample_rate=SAMPLE_RATE, window_size=ANALYSIS_WINDOW)
        res_d = dsp_d.analyze(buf, noise_gate=0.025, gain=1.0)
        assert not (res_d.is_musical and res_d.freq > 0), f"Bateria '{kind}' gerou falso pitch {res_d.freq:.1f}Hz"


def test_pluck_only_mode_requires_attack_and_consumes_pluck():
    lessons = build_builtin_lessons()
    lesson = lessons[0]
    settings = UserSettings(
        metronome_enabled=False,
        backing_drums_enabled=False,
        guide_audio_enabled=False,
        pluck_only_mode=True,
    )
    session = GameSession(lesson, settings, wait_mode=True, speed=1.0)

    silent = AudioAnalysis(rms=0.0, is_active=False, frame_id=1)
    for i in range(260):
        silent.frame_id = i + 1
        session.update(0.02, silent)
    assert session.waiting_for_hit is True

    first_midi = lesson.events[0].target_midi
    freq = midi_to_freq(first_midi)

    # Sinal sustentado SEM ataque (onset_detected=False) -> NÃO deve acertar!
    sustained_no_attack = AudioAnalysis(
        rms=0.14,
        is_active=True,
        is_musical=True,
        tonality=0.85,
        onset_detected=False,
        frame_id=500,
        freq=freq,
        midi=first_midi,
        pitch_confidence=0.95,
    )
    fb = session.update(0.02, sustained_no_attack)
    assert fb["hit"] is False
    assert session.hit_count == 0

    # Agora chega um TOQUE real (onset_detected=True, is_musical=True) estável por 4 frames DSP (~60ms) -> DEVE acertar!
    hit_fired = False
    for f_idx in range(4):
        real_pluck = AudioAnalysis(
            rms=0.18,
            is_active=True,
            is_musical=True,
            tonality=0.90,
            onset_detected=(f_idx == 0),
            frame_id=501 + f_idx,
            freq=freq,
            midi=first_midi,
            pitch_confidence=0.95,
        )
        fb = session.update(0.015, real_pluck)
        if fb["hit"]:
            hit_fired = True
            break
    assert hit_fired is True
    assert session.hit_count == 1
    # O toque foi consumido: não deve ficar armado para a próxima nota!
    assert session.pluck_is_armed is False


def test_human_conversation_scores_zero_on_notes_and_chords():
    """Simula uma conversa real (sílabas masculinas e femininas na faixa do violão) e garante 0% de acerto."""
    lessons = build_builtin_lessons()
    rng = np.random.default_rng(123)

    def make_speech_stream(seconds: float) -> np.ndarray:
        total = int(seconds * SAMPLE_RATE)
        out = np.zeros(total, dtype=np.float64)
        cursor = int(0.4 * SAMPLE_RATE)
        # Alterna sílabas faladas com variação natural de entonação (glides de 1 a 4 semitons)
        syllables = [
            (130.0, 102.0, 0.28), (112.0, 148.0, 0.24), (165.0, 132.0, 0.30),
            (225.0, 185.0, 0.26), (190.0, 245.0, 0.28), (145.0, 118.0, 0.32),
            (255.0, 205.0, 0.25), (108.0, 138.0, 0.26), (196.0, 160.0, 0.30),
        ]
        idx = 0
        while cursor < total - int(0.4 * SAMPLE_RATE):
            f1, f2, dur = syllables[idx % len(syllables)]
            idx += 1
            n = int(dur * SAMPLE_RATE)
            t = np.arange(n) / SAMPLE_RATE
            f0 = np.linspace(f1, f2, n) + 3.5 * np.sin(2 * np.pi * 5.5 * t)
            jitter = rng.normal(0, 0.014, n)
            phase = 2 * np.pi * np.cumsum(f0 * (1.0 + jitter)) / SAMPLE_RATE
            sig = np.zeros(n)
            for k in range(1, 12):
                fk = k * np.mean(f0)
                g1 = 1.0 / (1.0 + ((fk - 520.0) / 140.0) ** 2)
                g2 = 0.7 / (1.0 + ((fk - 1450.0) / 220.0) ** 2)
                sig += (g1 + g2 + 0.06) * np.sin(k * phase) / (k ** 0.6)
            sig += rng.normal(0, 0.14, n)
            env = np.minimum(1.0, t / 0.055) * np.minimum(1.0, (dur - t) / 0.05)
            sig = sig * env
            sig = sig / (np.max(np.abs(sig)) + 1e-9) * 0.28
            end = min(cursor + n, total)
            out[cursor:end] += sig[: end - cursor]
            cursor += n + int(rng.uniform(0.06, 0.18) * SAMPLE_RATE)
        return out

    speech = make_speech_stream(18.0)
    hop = int(0.015 * SAMPLE_RATE)  # 15ms (~66 Hz igual ao AudioEngine)

    # Testa na lição 01 (Cordas Soltas — onde conversa antes dava ~14%) e na lição 08 (Acordes)
    for lesson in (lessons[0], lessons[7]):
        dsp = GuitarDSP(sample_rate=SAMPLE_RATE, window_size=ANALYSIS_WINDOW)
        settings = UserSettings(
            metronome_enabled=False,
            backing_drums_enabled=False,
            guide_audio_enabled=False,
            pluck_only_mode=True,
        )
        session = GameSession(lesson, settings, wait_mode=False, speed=1.0)
        for pos in range(0, len(speech) - ANALYSIS_WINDOW, hop):
            seg = speech[pos : pos + ANALYSIS_WINDOW]
            analysis = dsp.analyze(seg, noise_gate=settings.noise_gate, gain=settings.mic_gain)
            session.update(0.015, analysis)
        assert session.hit_count == 0, (
            f"Conversa gerou {session.hit_count} falsos acertos ({session.accuracy:.1f}%) em {lesson.id}!"
        )


def test_real_guitar_plucks_still_hit_100_percent_with_anti_voice():
    """Garante que toques reais de violão continuam acertando 100% com a trava anti-voz ligada."""
    lessons = build_builtin_lessons()
    lesson = lessons[0]  # Cordas Soltas
    dsp = GuitarDSP(sample_rate=SAMPLE_RATE, window_size=ANALYSIS_WINDOW)
    settings = UserSettings(
        metronome_enabled=False,
        backing_drums_enabled=False,
        guide_audio_enabled=False,
        pluck_only_mode=True,
    )
    session = GameSession(lesson, settings, wait_mode=True, speed=1.0)
    hop = int(0.015 * SAMPLE_RATE)
    silence = np.zeros(ANALYSIS_WINDOW, dtype=np.float64)

    # Testa acertar as primeiras 6 notas (todas as 6 cordas do violão: E2, A2, D3, G3, B3, E4)
    for target_idx in range(6):
        # Avança em silêncio até o Wait Mode parar na nota alvo
        for _ in range(300):
            res = dsp.analyze(silence, noise_gate=settings.noise_gate, gain=1.0)
            session.update(0.015, res)
            if session.waiting_for_hit:
                break
        assert session.waiting_for_hit is True
        midi = lesson.events[target_idx].target_midi
        note_audio = synthesize_guitar_note(midi, duration=0.5, volume=0.55)
        padded = np.concatenate([np.zeros(ANALYSIS_WINDOW, dtype=np.float64), note_audio.astype(np.float64)])
        hit = False
        for pos in range(0, len(padded) - ANALYSIS_WINDOW, hop):
            res = dsp.analyze(padded[pos : pos + ANALYSIS_WINDOW], noise_gate=settings.noise_gate, gain=1.0)
            fb = session.update(0.015, res)
            if fb["hit"]:
                hit = True
                break
        assert hit is True, f"Toque real na corda {target_idx} (MIDI {midi}) não foi reconhecido!"
    assert session.hit_count == 6


def test_session_wait_mode_pauses_and_advances_on_hit():
    lessons = build_builtin_lessons()
    lesson = lessons[0]
    settings = UserSettings(metronome_enabled=False, backing_drums_enabled=False, guide_audio_enabled=False)
    session = GameSession(lesson, settings, wait_mode=True, speed=1.0)

    silent = AudioAnalysis(rms=0.0, is_active=False)
    for _ in range(260):
        session.update(0.02, silent)
    assert session.waiting_for_hit is True
    assert session.hit_count == 0
    assert session.miss_count == 0

    first_midi = lesson.events[0].target_midi
    hit_analysis = AudioAnalysis(
        rms=0.15,
        is_active=True,
        is_musical=True,
        onset_strength=0.12,
        onset_detected=True,
        freq=midi_to_freq(first_midi),
        midi=first_midi,
        pitch_confidence=0.95,
    )
    fb = session.update(0.02, hit_analysis)
    assert fb["hit"] is True
    assert session.hit_count == 1
    assert session.combo == 1
    assert session.waiting_for_hit is False


def test_session_arcade_mode_registers_misses_and_rock_meter():
    lessons = build_builtin_lessons()
    lesson = lessons[0]
    settings = UserSettings(metronome_enabled=False, backing_drums_enabled=False, guide_audio_enabled=False)
    session = GameSession(lesson, settings, wait_mode=False, speed=1.0)
    initial_rock = session.rock_meter

    silent = AudioAnalysis(rms=0.0, is_active=False)
    for _ in range(300):
        session.update(0.02, silent)
    assert session.miss_count >= 1
    assert session.combo == 0
    assert session.rock_meter < initial_rock


def test_progressive_real_songs_and_hybrid_charts():
    lessons = build_builtin_lessons()
    assert len(lessons) >= 12
    tiers = {ls.tier for ls in lessons}
    assert tiers == {1, 2, 3, 4}

    mixed_songs = [ls for ls in lessons if ls.mode == "mixed"]
    assert len(mixed_songs) >= 4
    for ls in lessons:
        assert len(ls.events) >= 10, f"Música {ls.id} tem poucos eventos"
        for ev in ls.events:
            if ev.kind == "note":
                assert 0 <= ev.string_idx <= 5
                assert 0 <= ev.fret <= 15
            elif ev.kind == "chord":
                assert ev.chord_id in CHORDS, f"Acorde inválido {ev.chord_id} em {ls.id}"
            else:
                raise AssertionError(f"Tipo de evento inválido: {ev.kind}")

    for ls in mixed_songs:
        kinds = {ev.kind for ev in ls.events}
        assert kinds == {"note", "chord"}, f"Música híbrida {ls.id} deve ter notas e acordes!"


def test_thick_bass_strings_detect_under_weak_f0_and_overlapping_ringing():
    """Garante precisão nas 3 cordas mais grossas (6ª E2, 5ª A2, 4ª D3) mesmo com fundamental fraca
    (microfone de notebook/USB) e com a corda grave anterior ainda soando ao fundo."""
    def acoustic_bass(midi: int, dur: float = 1.1, vol: float = 0.25) -> np.ndarray:
        n = int(dur * SAMPLE_RATE)
        t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
        # Simula ataque real da corda grave (+18 cents caindo p/ 0) + fundamental fraca no mic USB
        f0 = midi_to_freq(midi) * (2.0 ** ((18.0 * np.exp(-t * 12.0)) / 1200.0))
        ph = 2.0 * np.pi * np.cumsum(f0) / SAMPLE_RATE
        weights = [0.08, 1.0, 0.22, 0.65, 0.20] if midi <= 54 else [0.80, 1.0, 0.50, 0.25]
        sig = np.zeros(n, dtype=np.float64)
        for k, amp in enumerate(weights, start=1):
            sig += amp * np.sin(k * ph) * np.exp(-t * (1.2 + 0.35 * k))
        sig *= np.minimum(1.0, t / 0.006)
        return sig / (np.max(np.abs(sig)) + 1e-9) * vol

    # 1. YIN com correção de oitava deve achar a fundamental exata (E2, A2, D3) e não subir 1 oitava
    for s in STANDARD_TUNING[:3]:
        dsp = GuitarDSP(sample_rate=SAMPLE_RATE, window_size=ANALYSIS_WINDOW)
        audio = acoustic_bass(s["midi"], dur=0.8, vol=0.26)
        res = dsp.analyze(audio[2048 : 2048 + ANALYSIS_WINDOW], noise_gate=0.030, gain=1.0)
        assert res.is_active and res.is_musical and res.onset_detected
        assert is_pitch_match(res.freq, s["midi"], tolerance_cents=44.0, allow_octave_harmonic=True), (
            f"Corda grossa {s['name']}: detectou {res.freq:.1f}Hz ({res.note_name})"
        )
        assert abs(cents_between(res.freq, s["midi"])) < 45.0, (
            f"Corda grossa {s['name']} subiu oitava para {res.freq:.1f}Hz!"
        )

    # 2. Todas as 6 cordas (começando pelas 3 mais grossas) devem acertar mesmo com a corda anterior ainda soando!
    lesson = build_builtin_lessons()[0]
    dsp = GuitarDSP(sample_rate=SAMPLE_RATE, window_size=ANALYSIS_WINDOW)
    settings = UserSettings(
        metronome_enabled=False,
        backing_drums_enabled=False,
        guide_audio_enabled=False,
        pluck_only_mode=True,
    )
    session = GameSession(lesson, settings, wait_mode=True, speed=1.0)
    hop = int(0.015 * SAMPLE_RATE)
    silence = np.zeros(ANALYSIS_WINDOW, dtype=np.float64)

    for idx in range(6):
        for _ in range(300):
            r = dsp.analyze(silence, noise_gate=settings.noise_gate, gain=1.0)
            session.update(0.015, r)
            if session.waiting_for_hit:
                break
        assert session.waiting_for_hit is True
        midi = lesson.events[idx].target_midi
        note = acoustic_bass(midi, dur=0.85, vol=0.25)
        mix = np.zeros(ANALYSIS_WINDOW + len(note), dtype=np.float64)
        if idx > 0:
            prev = acoustic_bass(lesson.events[idx - 1].target_midi, dur=1.4, vol=0.25 * 0.65)
            mix[: min(len(prev), len(mix))] += prev[: min(len(prev), len(mix))]
        mix[ANALYSIS_WINDOW:] += note
        hit = False
        for pos in range(0, len(mix) - ANALYSIS_WINDOW, hop):
            r = dsp.analyze(mix[pos : pos + ANALYSIS_WINDOW], noise_gate=settings.noise_gate, gain=1.0)
            fb = session.update(0.015, r)
            if fb["hit"]:
                hit = True
                break
        assert hit is True, f"Corda {6 - idx} ({STANDARD_TUNING[idx]['name']}) falhou com corda anterior ainda soando!"


def test_mic_response_latency_and_grace_window_for_late_plucks():
    """Garante que o tempo de resposta do mic + janela tolerante aceitam toques com pequeno atraso."""
    lessons = build_builtin_lessons()
    lesson = lessons[0]  # 78 BPM, primeira nota em beat 0.0
    settings = UserSettings(
        metronome_enabled=False,
        backing_drums_enabled=False,
        guide_audio_enabled=False,
        pluck_only_mode=True,
        audio_latency_ms=140.0,
    )
    session = GameSession(lesson, settings, wait_mode=False, speed=1.0)
    silent = AudioAnalysis(rms=0.0, is_active=False, frame_id=1)

    # Avança até 0.50s APÓS a nota visual ter passado pela linha (sem ainda ter dado miss!)
    target_beat = 0.50 * session.beats_per_second
    fid = 1
    while session.current_beat < target_beat:
        fid += 1
        silent.frame_id = fid
        session.update(0.015, silent)

    assert session.miss_count == 0, "Nota foi marcada como ERROU cedo demais durante o tempo de resposta do mic!"

    # Agora o som do violão chega pelo microfone (3 frames estáveis) e deve acertar!
    first_midi = lesson.events[0].target_midi
    freq = midi_to_freq(first_midi)
    hit = False
    for k in range(4):
        fid += 1
        pluck = AudioAnalysis(
            rms=0.18,
            is_active=True,
            is_musical=True,
            tonality=0.90,
            onset_detected=(k == 0),
            frame_id=fid,
            freq=freq,
            midi=first_midi,
            pitch_confidence=0.92,
        )
        fb = session.update(0.015, pluck)
        if fb["hit"]:
            hit = True
            break
    assert hit is True
    assert session.hit_count == 1
    assert session.miss_count == 0


def test_cifra_club_html_and_hybrid_tab_parser():
    """Testa extração de HTML do Cifra Club, normalização de cifras brasileiras e tablatura híbrida."""
    assert normalize_chord_symbol("C7M") == "C"
    assert normalize_chord_symbol("G/B") == "G"
    assert normalize_chord_symbol("F#m7") == "F#m"
    assert normalize_chord_symbol("Dbm") == "C#m"
    assert normalize_chord_symbol("Bb9") == "Bb"
    assert normalize_chord_symbol("violao") is None

    sample_html = """
    <html>
      <head><title>Tempo Perdido - Legião Urbana - Cifra Club</title></head>
      <body>
        <h1 class="t1">Tempo Perdido</h1>
        <h2 class="t3"><a href="/legiao-urbana/">Legião Urbana</a></h2>
        <span>Tom: <a>Em</a></span>
        <script>var meta = {"bpm": 98};</script>
        <pre>
[Intro]
e|---0---2---3---2---|
B|-----0-------0-----|
G|---0---------------|
D|-------------------|
A|-------------------|
E|-0-----------------|

[Primeira Parte]
<b>C7M</b>            <b>Am7</b>
Todos os dias quando acordo
<b>Bm7</b>            <b>Em</b>
Não tenho mais o tempo que passou (2x)

[Refrão]
<b>C</b>       <b>D/F#</b>    <b>G/B</b>     <b>Em</b>
Temos todo o tempo do mundo
        </pre>
      </body>
    </html>
    """
    fetched = extract_cifra_from_html(sample_html, source_url="https://www.cifraclub.com.br/legiao-urbana/tempo-perdido/")
    assert fetched.title == "Tempo Perdido"
    assert fetched.artist == "Legião Urbana"
    assert fetched.key == "Em"
    assert fetched.bpm == 98.0

    summary = parse_cifra_text(
        fetched.raw_text,
        title=fetched.title,
        artist=fetched.artist,
        bpm=fetched.bpm,
        source_url=fetched.source_url,
    )
    assert summary.note_count >= 6
    assert summary.chord_count >= 10  # 2 + (2*2 repetido) + 4 = 10 acordes!
    assert summary.lesson.mode == "mixed"
    assert summary.lesson.tier == 5
    assert "C" in summary.unique_chords
    assert "Bm" in summary.unique_chords
    assert "Em" in summary.unique_chords
    for ev in summary.lesson.events:
        if ev.kind == "chord":
            assert ev.chord_id in CHORDS
        else:
            assert 0 <= ev.string_idx <= 5
            assert 0 <= ev.fret <= 15


def test_rapid_repeated_plucks_and_onset_seq_latching():
    """Garante que nenhum toque é perdido entre threads (onset_seq) e que toques repetidos na mesma corda são captados."""
    lessons = build_builtin_lessons()
    lesson = lessons[0]
    settings = UserSettings(
        metronome_enabled=False,
        backing_drums_enabled=False,
        guide_audio_enabled=False,
        pluck_only_mode=True,
    )
    session = GameSession(lesson, settings, wait_mode=True, speed=1.0)
    silent = AudioAnalysis(rms=0.0, is_active=False, frame_id=1, onset_seq=1)
    for i in range(260):
        silent.frame_id = i + 1
        session.update(0.02, silent)
    assert session.waiting_for_hit is True

    # 1. Simula frame de onset (onset_seq=2) que foi sobrescrito antes do loop 60 FPS ler
    # (ou seja, UI recebe onset_detected=False, mas onset_seq subiu de 1 para 2!)
    first_midi = lesson.events[0].target_midi
    freq = midi_to_freq(first_midi)
    hit = False
    for k in range(5):
        frame = AudioAnalysis(
            rms=0.16,
            is_active=True,
            is_musical=True,
            tonality=0.88,
            onset_detected=False,  # Frame de ataque de 15ms já passou!
            onset_seq=2,           # Contador monotônico preservou o toque!
            frame_id=500 + k,
            freq=freq,
            midi=first_midi,
            pitch_confidence=0.92,
        )
        fb = session.update(0.016, frame)
        if fb["hit"]:
            hit = True
            break
    assert hit is True, "Toque perdido quando onset_detected foi sobrescrito antes da leitura 60 FPS!"

    # 2. Testa re-toque na MESMA corda grave (E2) enquanto ela ainda está soando forte (harmônicos superiores!)
    dsp = GuitarDSP(sample_rate=SAMPLE_RATE, window_size=ANALYSIS_WINDOW)
    n1 = synthesize_guitar_note(40, duration=1.0, volume=0.55).astype(np.float64)
    n2 = synthesize_guitar_note(40, duration=0.8, volume=0.55).astype(np.float64)
    # Segundo toque acontece apenas 0.35s após o primeiro (com o primeiro ainda vibrando alto!)
    offset2 = int(0.35 * SAMPLE_RATE)
    stream = np.zeros(ANALYSIS_WINDOW + offset2 + len(n2), dtype=np.float64)
    stream[ANALYSIS_WINDOW : ANALYSIS_WINDOW + len(n1)] += n1
    stream[ANALYSIS_WINDOW + offset2 : ANALYSIS_WINDOW + offset2 + len(n2)] += n2

    hop = int(0.015 * SAMPLE_RATE)
    onset_after_repluck = False
    for pos in range(0, len(stream) - ANALYSIS_WINDOW, hop):
        r = dsp.analyze(stream[pos : pos + ANALYSIS_WINDOW], noise_gate=0.030, gain=1.0)
        # Janela do 2º toque (entre offset2 e offset2 + 0.14s)
        if offset2 <= pos <= offset2 + int(0.14 * SAMPLE_RATE) and r.onset_detected and r.is_musical:
            onset_after_repluck = True
    assert onset_after_repluck is True, "Re-toque rápido na mesma corda grave (E2) já soando não disparou onset!"


def test_per_string_hz_calibration_enables_detuned_guitar_100_percent():
    """Simula um violão afinado 65 cents abaixo do padrão A=440Hz (que falharia sem calibração)
    e garante que após calibrar o Hz exato de cada corda solta, o jogo acerta 100% nas 6 cordas!"""
    from guitar_learn.audio.engine import AudioEngine

    # Violão 65 cents abaixo (ex: afinação relativa / A=424Hz -> fora da tolerância de ±44c!)
    shift_ratio = 2.0 ** (-65.0 / 1200.0)
    custom_hz = [round(s["freq"] * shift_ratio, 2) for s in STANDARD_TUNING]

    # 1. Testa normalização do 2º harmônico na calibração (se mic enviar 2*f0 nas cordas grossas)
    norm_e2 = AudioEngine.normalize_calibrated_string_hz(0, custom_hz[0] * 2.0)
    assert norm_e2 is not None and abs(norm_e2 - custom_hz[0]) < 0.2

    # 2. Testa commit_string_calibration com outliers e verifica cálculo exato para casas presas
    settings = UserSettings(
        metronome_enabled=False,
        backing_drums_enabled=False,
        guide_audio_enabled=False,
        pluck_only_mode=True,
        calibrated_string_hz=list(custom_hz),
    )
    assert settings.calibrated_strings_count == 6
    # Casa 3 da 6ª corda deve escalar exatamente a partir do Hz calibrado!
    assert abs(settings.get_target_freq(0, 3) - custom_hz[0] * (2.0 ** (3.0 / 12.0))) < 0.05

    # 3. Toca as 6 cordas soltas nesse violão -65 cents e verifica 6/6 acertos no GameSession!
    lesson = build_builtin_lessons()[0]
    dsp = GuitarDSP(sample_rate=SAMPLE_RATE, window_size=ANALYSIS_WINDOW)
    session = GameSession(lesson, settings, wait_mode=True, speed=1.0)
    hop = int(0.015 * SAMPLE_RATE)
    silence = np.zeros(ANALYSIS_WINDOW, dtype=np.float64)

    for s_idx in range(6):
        for _ in range(300):
            r = dsp.analyze(
                silence,
                noise_gate=settings.noise_gate,
                gain=1.0,
                calibrated_string_hz=settings.calibrated_string_hz,
            )
            session.update(0.015, r)
            if session.waiting_for_hit:
                break
        assert session.waiting_for_hit is True
        # Sintetiza a corda no Hz exato desse violão (-65 cents)
        dur = 0.65
        n = int(dur * SAMPLE_RATE)
        t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
        f0 = custom_hz[s_idx]
        sig = (
            0.5 * np.sin(2 * np.pi * f0 * t)
            + 0.9 * np.sin(2 * np.pi * 2 * f0 * t)
            + 0.45 * np.sin(2 * np.pi * 3 * f0 * t)
            + 0.25 * np.sin(2 * np.pi * 4 * f0 * t)
        ) * np.exp(-t * 2.2) * np.minimum(1.0, t / 0.006)
        sig = sig / (np.max(np.abs(sig)) + 1e-9) * 0.30
        stream = np.concatenate([silence, sig])

        hit = False
        for pos in range(0, len(stream) - ANALYSIS_WINDOW, hop):
            r = dsp.analyze(
                stream[pos : pos + ANALYSIS_WINDOW],
                noise_gate=settings.noise_gate,
                gain=1.0,
                calibrated_string_hz=settings.calibrated_string_hz,
            )
            fb = session.update(0.015, r)
            if fb["hit"]:
                hit = True
                break
        assert hit is True, f"Corda {6 - s_idx} calibrada em {f0:.1f}Hz não foi reconhecida!"
    assert session.hit_count == 6


def test_grooves_match_song_bars_and_dynamics():
    """Garante que cada música tem um groove próprio, dinâmico por seção e alinhado ao compasso."""
    from guitar_learn.audio.grooves import get_groove_hits

    lessons = build_builtin_lessons()
    # Verifica alinhamento de TODAS as seções das 15 músicas embutidas no compasso exato!
    for ls in lessons:
        tsig = ls.time_sig
        for ev in ls.events:
            if ev.section:
                rem = ev.beat % tsig
                assert rem < 1e-4 or abs(rem - tsig) < 1e-4, (
                    f"Seção '{ev.section}' em {ls.id} está fora do tempo 1 do compasso (beat={ev.beat}, time_sig={tsig})!"
                )

    # Verifica que estilos diferentes realmente produzem ritmos diferentes (não um metrônomo igual!)
    def bar_signature(groove: str, energy: str = "verse") -> list:
        return [
            (s, [k for k, _ in get_groove_hits(groove, 4, s, energy)])
            for s in range(16)
            if get_groove_hits(groove, 4, s, energy)
        ]

    sigs = {
        g: bar_signature(g, "verse")
        for g in ("baiao", "grunge", "stomp_rock", "soul_groove", "soft_acoustic", "folk_rock")
    }
    assert len({str(v) for v in sigs.values()}) == len(sigs), "Os grooves devem ter padrões rítmicos distintos!"

    # Verifica dinâmica entre intro (leve) e refrão (forte + crash na entrada!)
    intro_hits = bar_signature("rock_nacional", "intro")
    chorus_hits = bar_signature("rock_nacional", "chorus")
    assert intro_hits != chorus_hits
    entry_crash = [k for k, _ in get_groove_hits("rock_nacional", 4, 0, "chorus", is_section_start=True)]
    assert "crash" in entry_crash


def test_all_builtin_songs_are_full_length():
    lessons = build_builtin_lessons()
    ids = [ls.id for ls in lessons]
    assert len(ids) == len(set(ids)), "IDs de músicas embutidas devem ser únicos!"

    dedilhados = [ls for ls in lessons if ls.tier == 1 and ls.category == "Dedilhado"]
    riffs = [ls for ls in lessons if ls.tier == 2 and ls.category == "Riffs"]
    assert len(dedilhados) >= 53, f"Esperado >= 53 dedilhados, encontrado {len(dedilhados)}"
    assert len(riffs) >= 53, f"Esperado >= 53 riffs, encontrado {len(riffs)}"
    assert any("Titanic" in ls.title for ls in dedilhados)
    assert sum(1 for ls in lessons if "Michael Jackson" in ls.artist) >= 8

    for ls in lessons:
        dur = ls.duration_seconds(1.0)
        assert dur >= 80.0, f"Música {ls.id} ainda está curta demais ({dur:.1f}s)"
        if ls.tier >= 3:
            assert dur >= 110.0, f"Música de Fase {ls.tier} ({ls.id}) deve ser longa ({dur:.1f}s)"
        for ev in ls.events:
            if ev.kind == "note":
                assert 0 <= ev.string_idx <= 5
                assert 0 <= ev.fret <= 15


def test_menu_bgm_synthesizes_clean_loop():
    from guitar_learn.audio.synth import synthesize_menu_bgm

    bgm = synthesize_menu_bgm()
    assert bgm.dtype == np.float32
    assert len(bgm) >= SAMPLE_RATE * 18
    assert np.all(np.isfinite(bgm))
    peak = float(np.max(np.abs(bgm)))
    assert 0.08 <= peak <= 0.35


def test_all_ui_screens_render_headless():
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    from guitar_learn.ui.app import GuitarLearnApp

    app = GuitarLearnApp(start_audio=False)
    try:
        for name in ("menu", "songs", "records", "skins", "tuner", "chords_lab", "settings", "cifra_import"):
            app.goto(name)
            if name == "cifra_import":
                app.active._on_button("load_sample")
            app.backdrop.update(0.016)
            app.transition.update(0.016)
            app.active.update(0.016)
            app.active.draw(app.screen)
            app.transition.draw(app.screen)
            if name == "settings":
                app.active.show_string_cal = True
                app.active.draw(app.screen)
                app.active.show_string_cal = False

        # Testa tela de jogo em modo dedilhado, acordes, híbrido E tela de resultados arcade!
        notes_ls = next(ls for ls in app.lessons if ls.mode == "notes")
        chords_ls = next(ls for ls in app.lessons if ls.mode == "chords")
        mixed_ls = next(ls for ls in app.lessons if ls.mode == "mixed")

        for lesson in (notes_ls, chords_ls, mixed_ls):
            app.start_lesson(lesson, wait_mode=False, speed=1.0)
            app.active.update(0.016)
            app.active.draw(app.screen)

        # Testa overlay de resultados S/A/B/C/D + celebração
        app.active.session.score = 14850
        app.active.session.perfect_count = 38
        app.active.session.good_count = 2
        app.active.session.miss_count = 1
        app.active.session.max_combo = 24
        app.active.session.finished = True
        app.active._is_new_record = True
        app.active._results_t = 0.65
        app.active._spawn_celebration_confetti()
        app.active.draw(app.screen)
    finally:
        app.shutdown()
