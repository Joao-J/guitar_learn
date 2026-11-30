"""Testes do motor 3D da pista de violão (perspectiva, relevo 3D, balanço rítmico e pouso exato)."""
from __future__ import annotations

import os

import pygame

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from guitar_learn.config import UserSettings
from guitar_learn.game.session import GameSession
from guitar_learn.music.lessons import build_builtin_lessons
from guitar_learn.ui.highway3d import Highway3DRenderer


def test_3d_camera_perspective_and_relief_projection():
    renderer = Highway3DRenderer()
    cam = renderer.build_camera(1280, 720, session=None)

    # Perspectiva real: quanto mais longe (maior z), menor a escala e mais alto na tela (menor sy)
    _, sy_hit, sc_hit, _ = cam.project(0.0, 0.0, 0.0)
    _, sy_mid, sc_mid, _ = cam.project(0.0, 0.0, cam.beats_to_z(2.5))
    _, sy_far, sc_far, _ = cam.project(0.0, 0.0, cam.beats_to_z(5.5))

    assert sy_far < sy_mid < sy_hit
    assert sc_far < sc_mid < sc_hit
    assert cam.top_half_w < cam.hit_half_w

    # Relevo 3D: elevar y > 0 sobe o ponto na tela acima da superfície da madeira (y = 0)
    _, sy_ground, _, _ = cam.project(0.0, 0.0, 0.0)
    _, sy_top, _, _ = cam.project(0.0, 0.08, 0.0)
    assert sy_top < sy_ground - 8.0


def test_rhythm_sway_bobs_in_flight_and_lands_exact_at_hit_line():
    lessons = build_builtin_lessons()
    settings = UserSettings(metronome_enabled=False, backing_drums_enabled=False, guide_audio_enabled=False)
    session = GameSession(lessons[0], settings, wait_mode=False, speed=1.0)
    session.current_beat = 1.25
    session.beat_pulse = 0.8

    renderer = Highway3DRenderer()
    for _ in range(40):
        renderer.update(0.025, session, sway_enabled=True)

    cam_a = renderer.build_camera(1280, 720, session=session)
    assert cam_a.sway_env > 0.9

    # Longe da linha de impacto a nota flutua em 3D no ritmo, sem desvio lateral na corda
    dx_far, dy_far, _ = renderer.note_rhythm_motion(cam_a, ahead=2.2, lane_idx=2)
    assert dx_far == 0.0
    assert dy_far > 0.01

    # No exato momento de tocar (ahead == 0.0) o balanço zera para encaixe perfeito no receptor!
    dx_hit, dy_hit, _ = renderer.note_rhythm_motion(cam_a, ahead=0.0, lane_idx=2)
    assert dx_hit == 0.0
    assert dy_hit == 0.0

    # A pista em si permanece 100% firme (sem balanço/inclinação lateral da câmera!)
    session.current_beat = 3.25
    cam_b = renderer.build_camera(1280, 720, session=session)
    assert cam_a.cam_x == 0.0 and cam_b.cam_x == 0.0
    assert cam_a.roll_rad == 0.0 and cam_b.roll_rad == 0.0

    # Ao pausar ou desativar balanço, o envelope amortecedor volta suavemente a zero
    for _ in range(60):
        renderer.update(0.025, session, sway_enabled=False)
    cam_off = renderer.build_camera(1280, 720, session=session)
    assert cam_off.sway_env < 0.01
    assert abs(cam_off.roll_rad) < 1e-4


def test_expanded_note_hit_window_accepts_comfortable_early_and_late_hits():
    from guitar_learn.audio.dsp import AudioAnalysis
    from guitar_learn.music.theory import midi_to_freq

    lesson = build_builtin_lessons()[0]
    ev0 = lesson.events[0]
    freq = midi_to_freq(ev0.target_midi)

    for dt_sec in (-0.45, 0.78):
        settings = UserSettings(
            metronome_enabled=False,
            backing_drums_enabled=False,
            guide_audio_enabled=False,
            pluck_only_mode=False,
            audio_latency_ms=0.0,
        )
        session = GameSession(lesson, settings, wait_mode=False, speed=1.0)
        session.current_beat = ev0.beat + dt_sec * session.beats_per_second
        analysis = AudioAnalysis(
            rms=0.18,
            is_active=True,
            is_musical=True,
            tonality=0.9,
            onset_detected=True,
            frame_id=0,
            freq=freq,
            midi=ev0.target_midi,
            pitch_confidence=0.95,
        )
        fb = session.update(0.01, analysis)
        assert fb["hit"] is True, f"Acerto deveria ser aceito na janela ampliada em dt={dt_sec:+.2f}s"


def test_live_string_pluck_and_chord_lift_corresponding_bases():
    from guitar_learn.audio.dsp import AudioAnalysis
    from guitar_learn.music.theory import STANDARD_TUNING

    lesson = build_builtin_lessons()[0]
    settings = UserSettings(
        metronome_enabled=False,
        backing_drums_enabled=False,
        guide_audio_enabled=False,
        pluck_only_mode=True,
    )
    session = GameSession(lesson, settings, wait_mode=False, speed=1.0)
    # Longe de qualquer nota (contagem inicial): tocar cada corda solta deve subir a base correspondente!
    for s_idx, info in enumerate(STANDARD_TUNING):
        session.lane_lift = [0.0] * 6
        scores = [0.0] * 6
        scores[s_idx] = 0.72
        analysis = AudioAnalysis(
            rms=0.18,
            is_active=True,
            is_musical=True,
            tonality=0.88,
            onset_detected=True,
            onset_seq=s_idx + 1,
            frame_id=s_idx + 1,
            freq=info["freq"],
            midi=info["midi"],
            pitch_confidence=0.94,
            open_string_scores=scores,
            open_string_neighbor_max=[0.05] * 6,
        )
        session.update(0.016, analysis)
        assert session.lane_lift[s_idx] >= 0.85, f"Base da corda {s_idx} não subiu ao tocar!"
        assert all(session.lane_lift[j] == 0.0 for j in range(6) if j != s_idx)

    # Acorde D usa apenas cordas 4, 3, 2, 1 (índices 2..5) -> sobe só essas 4 bases!
    session.lane_lift = [0.0] * 6
    session.trigger_chord_lift("D", strength=1.0)
    assert session.lane_lift[0] == 0.0 and session.lane_lift[1] == 0.0
    assert all(session.lane_lift[s] == 1.0 for s in (2, 3, 4, 5))

    # Decai suavemente de volta para a posição de repouso
    silent = AudioAnalysis(rms=0.0, is_active=False, frame_id=99)
    for _ in range(30):
        session.update(0.02, silent)
    assert all(v == 0.0 for v in session.lane_lift)


def test_play_screen_v_key_toggles_sway_and_renders_multiple_sizes():
    from guitar_learn.ui.app import GuitarLearnApp

    app = GuitarLearnApp(start_audio=False)
    prev_sway = app.settings.highway_sway_enabled
    try:
        notes_ls = next(ls for ls in app.lessons if ls.mode == "notes")
        chords_ls = next(ls for ls in app.lessons if ls.mode == "chords")

        app.start_lesson(notes_ls, wait_mode=False, speed=1.0)
        play = app.screens["play"]
        assert app.settings.highway_sway_enabled == prev_sway

        play.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_v))
        assert app.settings.highway_sway_enabled is (not prev_sway)
        assert "BALANÇO 3D" in play._toast_text

        # Restaura e renderiza em resolução padrão e mínima (980x620)
        app.settings.highway_sway_enabled = prev_sway
        app.settings.save()

        for lesson in (notes_ls, chords_ls):
            app.start_lesson(lesson, wait_mode=False, speed=1.0)
            play.session.current_beat = lesson.events[0].beat - 0.15
            play.session.lane_flash[1] = 0.8
            for _ in range(10):
                play.update(0.016)
            for size in ((1280, 720), (980, 620)):
                surf = pygame.Surface(size)
                play.draw(surf)
    finally:
        app.settings.highway_sway_enabled = prev_sway
        app.settings.save()
        app.shutdown()
