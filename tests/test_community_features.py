"""Testes: captação robusta, bateria adaptativa, tecla R, pacotes .vfchart/.vfskin, skins e editor."""
import json
import os
import time
import zipfile

import numpy as np
import pygame
import pytest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import guitar_learn.music.chart_editor as chart_editor
import guitar_learn.music.cifra_importer as cifra_importer
import guitar_learn.music.lessons as lessons_mod
import guitar_learn.packs as packs
import guitar_learn.skins as skins
from guitar_learn.audio.drum_arranger import build_drum_plan
from guitar_learn.audio.dsp import GuitarDSP
from guitar_learn.audio.engine import AudioEngine
from guitar_learn.config import SAMPLE_RATE, STRING_COLORS, UserSettings
from guitar_learn.music.lessons import ChartEvent, Lesson, load_all_lessons


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    for mod, name, val in [
        (packs, "SONGS_DIR", tmp_path / "songs"), (packs, "SKINS_DIR", tmp_path / "skins"),
        (packs, "EXPORT_DIR", tmp_path / "export"), (chart_editor, "SONGS_DIR", tmp_path / "songs"),
        (lessons_mod, "SONGS_DIR", tmp_path / "songs"), (cifra_importer, "SONGS_DIR", tmp_path / "songs"),
        (skins, "SKINS_DIR", tmp_path / "skins"),
    ]:
        monkeypatch.setattr(mod, name, val)
    saved = list(STRING_COLORS)
    yield tmp_path
    STRING_COLORS[:] = saved
    skins.apply_skin(skins.Skin()) if pygame.get_init() else None


def _draft():
    d = chart_editor.ChartDraft(title="Teste", artist="X", bpm=100)
    for i, c in enumerate(["C", "G", "Am", "F"] * 2):
        d.add_chord(i * 4, c, 4)
    d.add_note(32, 1, 3, 1)
    d.set_section(0, "INTRO")
    d.set_section(16, "REFRÃO")
    return d


# ------------------------------------------------------------------ captação
def test_resampler_48k_to_44k_keeps_pitch_and_continuity():
    eng = AudioEngine(UserSettings())
    eng.in_rate = 48000
    from guitar_learn.audio.synth import synthesize_guitar_note
    note = synthesize_guitar_note(57, duration=1.0, volume=0.5)       # A3 = 220 Hz, timbre de violão
    sig = np.interp(np.arange(48000) * (SAMPLE_RATE / 48000.0), np.arange(len(note)), note).astype(np.float32)
    out = np.concatenate([eng._resample_to_engine_rate(sig[i:i + 512]) for i in range(0, len(sig), 512)])
    assert abs(len(out) - SAMPLE_RATE) <= 4
    dsp = GuitarDSP()
    f_ref, _ = dsp.detect_pitch_yin(note[6000:6000 + 4096])
    f, conf = dsp.detect_pitch_yin(out[6000:6000 + 4096])
    assert abs(f - f_ref) < 1.0 and conf > 0.8      # mesma nota detectada antes e depois de reamostrar
    eng2 = AudioEngine(UserSettings())
    eng2.in_rate = 48000
    whole = eng2._resample_to_engine_rate(sig)
    n = min(len(whole), len(out))
    assert np.max(np.abs(whole[:n] - out[:n])) < 1e-5     # blocos pequenos == um bloco só (sem cliques nas emendas)


def test_analysis_thread_survives_exceptions(monkeypatch):
    eng = AudioEngine(UserSettings())
    eng.mic_ok = True
    calls = {"n": 0}

    def boom():
        calls["n"] += 1
        raise RuntimeError("falha simulada")

    monkeypatch.setattr(eng, "_analysis_step", boom)
    monkeypatch.setattr(eng, "_watchdog", lambda now: None)
    eng._running = True
    eng._total_written = 10_000
    import threading
    th = threading.Thread(target=eng._analysis_loop, daemon=True)
    th.start()
    for _ in range(25):
        eng._total_written += 512      # chega áudio novo continuamente
        time.sleep(0.01)
    eng._running = False
    th.join(1.0)
    assert calls["n"] >= 2 and eng.analysis_errors >= 2 and "falha simulada" in eng.last_analysis_error


def test_adaptive_floor_cannot_lock_the_gate():
    dsp = GuitarDSP()
    dsp._ambient_floor = 0.09   # piso "trancado" no máximo
    sr = SAMPLE_RATE
    t = np.arange(4096) / sr
    tone = 0.2 * np.sin(2 * np.pi * 196.0 * t) * (1 + 0.2 * np.sin(2 * np.pi * 392.0 * t))
    res = dsp.analyze(tone, noise_gate=0.03, calibrated_floor=0.01)
    assert res.effective_gate <= 0.03 * 1.6 + 1e-9
    assert res.is_active


def test_bleed_gate_rises_only_while_speakers_play():
    eng = AudioEngine(UserSettings())
    assert eng.current_bleed_gate() == 0.0
    eng._out_hist.append((time.monotonic(), 0.08))
    assert eng.current_bleed_gate() > 0.0
    eng.clear_output()
    assert eng.current_bleed_gate() == 0.0


# ------------------------------------------------------------------ bateria
def test_drum_plan_is_varied_and_follows_the_chart(sandbox):
    lessons = load_all_lessons()
    for ls in lessons[:12]:
        plan = build_drum_plan(ls)
        spb = plan.steps_per_bar
        bars = {tuple(tuple(sorted(k for k, _ in plan.hits(b * spb + s))) for s in range(spb)) for b in range(len(plan.bars))}
        assert len(bars) >= 6, ls.title
        assert all(v <= 0.30 for b in range(len(plan.bars)) for s in range(spb) for _, v in plan.hits(b * spb + s))
    # determinístico: mesma música, mesma bateria
    a, b = build_drum_plan(lessons[3]), build_drum_plan(lessons[3])
    assert [a.hits(i) for i in range(200)] == [b.hits(i) for i in range(200)]


def test_drum_plan_without_section_names_still_builds_dynamics():
    evs = []
    for i in range(24):
        evs.append(ChartEvent(beat=i * 4.0, kind="chord", chord_id=["C", "G", "Am", "F"][i % 4], duration_beats=4.0))
    ls = Lesson(id="x", title="x", subtitle="", category="", difficulty=1, mode="chords", bpm=90, description="", events=evs, groove="rock_nacional")
    plan = build_drum_plan(ls)
    assert len({round(b.intensity, 2) for b in plan.bars}) >= 3
    crash = sum(1 for s in range(24 * 16) for k, _ in plan.hits(s) if k == "crash")
    assert crash >= 2
    assert plan.hits(24 * 16 + 40) == []   # depois do fim: silêncio
    assert build_drum_plan(ls, style="off").hits(5) == []


# ------------------------------------------------------------------ R reinicia
def test_r_key_restarts_and_flushes_audio():
    from guitar_learn.ui.app import GuitarLearnApp
    app = GuitarLearnApp(start_audio=False)
    try:
        ls = next(l for l in app.lessons if l.mode == "chords")
        app.start_lesson(ls, wait_mode=False, speed=0.75)
        play = app.screens["play"]
        for _ in range(60):
            play.update(0.016)
        assert play.session.current_beat > -4.0
        app.audio._active_sounds.append((np.zeros(100, np.float32), 0))
        play.session.paused = True
        play.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_r))
        assert play.session.current_beat == -4.0 and not play.session.paused
        assert play.session.speed == 0.75 and app.audio._active_sounds == []
        assert play._toast_timer > 0
    finally:
        app.shutdown()


# ------------------------------------------------------------------ pacotes
def test_vfchart_roundtrip(sandbox):
    lesson = _draft().to_lesson()
    out = packs.export_chart(lesson, author="Fulano")
    assert out.suffix == ".vfchart" and zipfile.is_zipfile(out)
    assert set(zipfile.ZipFile(out).namelist()) == {"manifest.json", "chart.json"}
    res = packs.import_any(out)
    assert res.kind == "chart" and not res.updated
    assert packs.import_any(out).updated
    loaded = [l for l in load_all_lessons() if l.id == res.id][0]
    assert len(loaded.events) == len(lesson.events) and loaded.credits == "Fulano"
    assert any(e.section == "REFRÃO" for e in loaded.events)


@pytest.mark.parametrize("name,payload", [
    ("../evil.json", b"{}"), ("sub/chart.json", b"{}"), ("run.exe", b"MZ"), ("C:evil.json", b"{}"),
])
def test_pack_rejects_unsafe_names(sandbox, name, payload):
    bad = sandbox / "bad.vfchart"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("manifest.json", json.dumps({"format": "vfchart"}))
        z.writestr(name, payload)
    with pytest.raises(packs.PackError):
        packs.import_any(bad)


def test_pack_rejects_bad_charts_and_wrong_type(sandbox):
    def make(chart, fmt="vfchart", path="c.vfchart"):
        p = sandbox / path
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("manifest.json", json.dumps({"format": fmt, "format_version": 1}))
            z.writestr("chart.json", json.dumps(chart))
        return p
    ok = {"id": "a", "title": "t", "bpm": 90, "events": [{"beat": 0, "kind": "note", "string_idx": 1, "fret": 2}]}
    packs.import_any(make(ok))
    for broken in (
        {**ok, "events": [{"beat": 0, "kind": "note", "string_idx": 9, "fret": 2}]},
        {**ok, "events": [{"beat": 0, "kind": "chord", "chord_id": "Zz"}]},
        {**ok, "events": []},
        {**ok, "title": ""},
        {**ok, "schema": 99},
        {**ok, "bpm": "rápido"},
    ):
        with pytest.raises(packs.PackError):
            packs.import_any(make(broken, path="b.vfchart"))
    with pytest.raises(packs.PackError):
        packs.import_any(make(ok, fmt="vfskin", path="w.vfchart"))
    with pytest.raises(packs.PackError):
        packs.import_any(sandbox / "x.txt")


def test_pack_cannot_overwrite_builtin_lessons(sandbox):
    builtin_id = lessons_mod.build_builtin_lessons()[0].id
    chart = {"id": builtin_id, "title": "Falsa", "bpm": 90, "events": [{"beat": 0, "kind": "note", "string_idx": 0, "fret": 0}]}
    p = sandbox / "f.vfchart"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("manifest.json", json.dumps({"format": "vfchart"}))
        z.writestr("chart.json", json.dumps(chart))
    res = packs.import_any(p)
    assert res.id == f"pack_{builtin_id}"
    ids = [l.id for l in load_all_lessons()]
    assert ids.count(builtin_id) == 1


def test_legacy_cifra_json_still_loads(sandbox):
    (sandbox / "songs").mkdir()
    legacy = {"id": "custom_old", "title": "Antiga", "bpm": 88, "events": [
        {"beat": 0.0, "kind": "chord", "duration_beats": 4.0, "string_idx": 0, "fret": 0, "chord_id": "C", "strum": "down", "hint": "", "section": ""}]}
    (sandbox / "songs" / "custom_old.json").write_text(json.dumps(legacy), encoding="utf-8")
    ls = [l for l in load_all_lessons() if l.id == "custom_old"][0]
    assert ls.source == "imported" and ls.tier == 5


# ------------------------------------------------------------------ skins
def test_skin_roundtrip_and_apply(sandbox):
    base = skins.Skin()
    new = skins.duplicate_skin(base, "Neon Rosa")
    new.string_colors[0] = (255, 0, 200)
    new.play_bg = (1, 2, 3)
    skins.save_skin(new)
    custom_png = new.directory / "fretboard_neck.png"
    surf = pygame.Surface((8, 8), pygame.SRCALPHA)
    surf.fill((10, 200, 30, 255))
    pygame.image.save(surf, str(custom_png))
    out = packs.export_skin(skins.get_skin(new.id))
    names = set(zipfile.ZipFile(out).namelist())
    assert names == {"manifest.json", "skin.json", "fretboard_neck.png"}   # só o que difere do padrão
    import shutil
    shutil.rmtree(new.directory)
    res = packs.import_any(out)
    assert res.kind == "skin"
    sk = skins.get_skin(res.id)
    assert sk.string_colors[0] == (255, 0, 200) and "fretboard_neck" in sk.custom_sprites()
    skins.apply_skin(sk)
    assert STRING_COLORS[0] == (255, 0, 200) and skins.active().play_bg == (1, 2, 3)


def test_skin_rejects_unknown_files_and_bad_colors(sandbox):
    def make(extra_name, skin):
        p = sandbox / "s.vfskin"
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("manifest.json", json.dumps({"format": "vfskin"}))
            z.writestr("skin.json", json.dumps(skin))
            if extra_name:
                z.writestr(extra_name, b"\x89PNG\r\n\x1a\nxxxx")
        return p
    with pytest.raises(packs.PackError):
        packs.import_any(make("virus.png", {"name": "a"}))
    with pytest.raises(packs.PackError):
        packs.import_any(make(None, {"name": "a", "string_colors": [[1, 2, 3]] * 5}))
    with pytest.raises(packs.PackError):
        packs.import_any(make(None, {"name": "a", "play_bg": [999, 0, 0]}))
    with pytest.raises(packs.PackError):
        packs.import_any(make("gem_red.png", {"name": "a"}))   # PNG corrompido


# ------------------------------------------------------------------ editor (modelo)
def test_editor_model_undo_move_duplicate(sandbox):
    d = _draft()
    n = len(d.events)
    ev = d.add_note(33, 2, 2, 1)
    assert d.add_note(33, 2, 5, 1) is not ev and len(d.events) == n + 1   # substitui, não duplica
    assert d.undo() and d.undo() and len(d.events) == n
    note = d.find_note(32, 1)
    assert not d.move(note, 32, 1)                                          # nada mudou
    d.add_note(34, 1, 0, 1)
    assert not d.move(note, 34, 1)                                          # destino ocupado
    before = d.last_beat
    d.duplicate_bars(0, 2, 1)
    assert d.last_beat == before + 8
    assert any(b == 24 and n == "REFRÃO" for b, n in d.sections)            # seção deslocada
    d.undo()
    assert d.last_beat == before
    d.delete_bars(0, 1)
    assert d.last_beat == before - 4
    les = d.to_lesson()
    assert les.source == "created" and les.mode == "mixed" and any(e.section == "REFRÃO" for e in les.events)


def test_editor_save_creates_unique_ids(sandbox):
    a, b = _draft(), _draft()
    a.save(); b.save()
    assert a.id != b.id and (sandbox / "songs" / f"{b.id}.json").exists()
    assert len([l for l in load_all_lessons() if l.source == "created"]) == 2


# ------------------------------------------------------------------ editor (tela) + fluxo completo
def test_editor_screen_mouse_keyboard_playback_and_test_in_game(sandbox):
    from guitar_learn.ui.app import GuitarLearnApp
    app = GuitarLearnApp(start_audio=False)
    try:
        ed = app.screens["editor"]
        ed.open_new()
        app.active.draw(app.screen)
        g = ed._geom

        def click(x, y, button=1):
            ed.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(int(x), int(y)), button=button))
            ed.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, pos=(int(x), int(y)), button=button))
        # nota na corda 2 (B), tempo 2
        click(ed._x_of(2.0) + 3, ed._lane_y(4) + 8)
        assert len(ed.draft.events) == 1 and ed.draft.events[0].string_idx == 4 and ed.draft.events[0].beat == 2.0
        # tecla 5 muda a casa da nota selecionada
        ed.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_5))
        assert ed.draft.events[0].fret == 5
        # arrastar para outra corda/tempo
        ev = ed.draft.events[0]
        ed.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(int(ed._x_of(2.0) + 3), int(ed._lane_y(4) + 8)), button=1))
        ed.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(int(ed._x_of(4.0) + 3), int(ed._lane_y(2) + 8)), rel=(0, 0), buttons=(1, 0, 0)))
        ed.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, pos=(0, 0), button=1))
        assert (ev.beat, ev.string_idx) == (4.0, 2)
        ed.draft.undo()   # um único desfazer volta o arrasto inteiro
        assert (ev.beat, ev.string_idx) == (2.0, 4) or ed.draft.events[0].beat == 2.0
        # acorde
        ed.tool = "chord"; ed.chord_id = "Am"
        click(ed._x_of(8.0) + 3, g["chord_y"] + 20)
        assert any(e.chord_id == "Am" for e in ed.draft.events)
        # clique direito apaga
        click(ed._x_of(8.0) + 3, g["chord_y"] + 20, button=3)
        assert not any(e.kind == "chord" for e in ed.draft.events)
        # pré-escuta avança sem erros
        ed.draft.add_chord(0, "C", 4); ed.draft.add_note(4, 1, 2, 1)
        ed._on_button("play"); assert ed.playing
        for _ in range(120):
            ed.update(0.05)
            app.active.draw(app.screen)
        # salvar e testar no jogo, voltando ao editor
        ed._save()
        assert any(l.id == ed.draft.id for l in app.lessons)
        ed._on_button("test")
        assert app.active_name == "play" and app.play_return == "editor"
        play = app.screens["play"]
        play.update(0.016); play.draw(app.screen)
        play._on_button("menu")
        assert app.active_name == "editor"
        # drag & drop de um .vfchart
        out = packs.export_chart(ed.draft.to_lesson())
        app.import_files([str(out)])
        assert any("Música" in t["text"] for t in app.toasts)
        # skins
        app.goto("skins"); app.active.draw(app.screen)
        app.screens["skins"]._on_button("new")
        app.screens["skins"].prompt["cb"]("Skin do Teste")
        assert any(s.name == "Skin do Teste" for s in skins.list_skins())
        app.screens["skins"]._on_button("apply")
        assert app.settings.skin_id.startswith("skin_do_teste")
        app.goto("play") if False else None
    finally:
        app.settings.skin_id = "default"
        app.shutdown()
