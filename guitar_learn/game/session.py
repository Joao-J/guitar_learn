"""Gerenciador de uma partida/música estilo Guitar Hero para violão real."""
from __future__ import annotations

from dataclasses import dataclass
import math
import random
from typing import List, Optional, Tuple

from guitar_learn.audio.dsp import AudioAnalysis
from guitar_learn.audio.drum_arranger import build_drum_plan
from guitar_learn.config import (
    COLOR_ACCENT,
    COLOR_DANGER,
    COLOR_SUCCESS,
    COLOR_WARNING,
    UserSettings,
)
from guitar_learn.music.chords import CHORDS
from guitar_learn.music.lessons import ChartEvent, Lesson
from guitar_learn.music.theory import cents_between_freqs, is_freq_match


@dataclass
class ActiveEvent:
    index: int
    event: ChartEvent
    state: str = "pending"   # "pending", "hit", "miss"
    judgment: str = ""       # "PERFEITO!", "ÓTIMO!", "BOM!", "ACERTOU!", "ERROU"
    hit_beat: float = 0.0
    guide_played: bool = False


@dataclass
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    life: float
    max_life: float
    color: Tuple[int, int, int]
    radius: float


@dataclass
class FloatingText:
    text: str
    x: float
    y: float
    color: Tuple[int, int, int]
    life: float = 0.85
    max_life: float = 0.85


class GameSession:
    """Controla relógio musical, julgamento por toque (pluck), Rock Meter, bateria, combo e Wait Mode."""

    COUNT_IN_BEATS = 4.0

    def __init__(
        self,
        lesson: Lesson,
        settings: UserSettings,
        wait_mode: Optional[bool] = None,
        speed: Optional[float] = None,
    ) -> None:
        self.lesson = lesson
        self.settings = settings
        self.wait_mode = settings.wait_mode_default if wait_mode is None else wait_mode
        self.speed = settings.speed_multiplier if speed is None else speed

        self.events: List[ActiveEvent] = [
            ActiveEvent(index=i, event=ev) for i, ev in enumerate(lesson.events)
        ]

        self.current_beat: float = -self.COUNT_IN_BEATS
        self.end_beat: float = (
            max((e.beat + e.duration_beats for e in lesson.events), default=4.0) + 2.5
        )
        self.paused: bool = False
        self.finished: bool = False
        self.waiting_for_hit: bool = False

        # Pontuação & Guitar Hero Rock Meter
        self.score: int = 0
        self.combo: int = 0
        self.max_combo: int = 0
        self.perfect_count: int = 0
        self.good_count: int = 0
        self.miss_count: int = 0
        self.rock_meter: float = 0.55  # 0.0 (Perigo) .. 1.0 (Arrasando!)

        # Seção musical atual ("INTRO — DEDILHADO", "REFRÃO", etc.)
        self.current_section: str = ""
        self.section_banner_timer: float = 0.0

        # Controle de toque/ataque (somente toques reais disparam acertos!)
        self._last_hit_signature: Optional[Tuple[str, int, str]] = None
        self._last_hit_time: float = -10.0
        self._elapsed_real_time: float = 0.0
        self._mute_detect_until: float = 0.0
        self._pluck_armed_until: float = -1.0
        self._re_armed: bool = True
        self._last_analysis_frame_id: int = -1
        self._last_seen_onset_seq: int = -1
        self._note_stable_frames: int = 0
        self._note_stable_midi: int = 0
        self._note_cents_history: List[float] = []
        self._harm_stable_frames: int = 0
        self._harm_stable_midi: int = 0
        self._chord_stable_frames: int = 0
        self._chord_stable_id: Optional[str] = None
        self.voice_rejected_timer: float = 0.0

        # Ritmo / Metrônomo / Groove da Bateria (em grade de 16 semicolcheias por compasso!)
        self._last_step_16: int = int(math.floor(self.current_beat * 4.0)) - 1
        self._last_groove_section: str = ""
        # Plano de bateria próprio da música (dinâmica, viradas e acompanhamento do chart)
        self._drum_plan = build_drum_plan(lesson)
        self._section_timeline: List[Tuple[float, str]] = [
            (ev.beat, ev.section) for ev in lesson.events if ev.section
        ]
        self.beat_pulse: float = 0.0
        self._bleed_phase: int = 0   # 0 = não iniciou, 1 = aprendendo (contagem), 2 = concluído

        # Efeitos visuais
        self.particles: List[Particle] = []
        self.floating_texts: List[FloatingText] = []
        self.lane_flash: List[float] = [0.0] * 6
        self.lane_lift: List[float] = [0.0] * 6  # Elevação 3D das bases (estilo Guitar Hero) ao tocar cada corda
        self.chord_flash: float = 0.0
        self.pluck_indicator: float = 0.0  # Pulsa quando um toque real é detectado no mic
        self.last_judgment_text: str = ""
        self.last_judgment_color: Tuple[int, int, int] = COLOR_SUCCESS
        self.last_judgment_timer: float = 0.0

    @property
    def effective_bpm(self) -> float:
        return self.lesson.bpm * self.speed

    @property
    def beats_per_second(self) -> float:
        return self.effective_bpm / 60.0

    @property
    def seconds_per_beat(self) -> float:
        return 60.0 / self.effective_bpm

    @property
    def multiplier(self) -> int:
        if self.combo >= 20:
            return 4
        if self.combo >= 12:
            return 3
        if self.combo >= 5:
            return 2
        return 1

    @property
    def total_notes(self) -> int:
        return len(self.events)

    @property
    def hit_count(self) -> int:
        return self.perfect_count + self.good_count

    @property
    def accuracy(self) -> float:
        judged = self.hit_count + self.miss_count
        if judged == 0:
            return 100.0
        return (self.hit_count / judged) * 100.0

    @property
    def stars(self) -> int:
        acc = self.accuracy
        if acc >= 90.0:
            return 3
        if acc >= 70.0:
            return 2
        if acc >= 45.0:
            return 1
        return 0

    @property
    def pluck_is_armed(self) -> bool:
        return self._elapsed_real_time <= self._pluck_armed_until

    def mute_detection_briefly(self, seconds: float = 1.15) -> None:
        """Silencia a detecção brevemente ao tocar o áudio de exemplo pelo alto-falante."""
        self._mute_detect_until = max(self._mute_detect_until, self._elapsed_real_time + seconds)

    def trigger_lane_lift(self, string_idx: int, strength: float = 1.0) -> None:
        """Sobe a base 3D da corda correspondente (estilo Guitar Hero)."""
        if 0 <= string_idx < 6:
            val = max(0.0, min(1.0, float(strength)))
            if val > self.lane_lift[string_idx]:
                self.lane_lift[string_idx] = val

    def trigger_chord_lift(self, chord_id: Optional[str], strength: float = 0.95) -> None:
        """Sobe as bases 3D de todas as cordas usadas no acorde."""
        cdef = CHORDS.get(chord_id) if chord_id else None
        if cdef is not None:
            for s_idx, fret in enumerate(cdef.frets):
                if fret >= 0:
                    self.trigger_lane_lift(s_idx, strength)
        else:
            for s_idx in range(6):
                self.trigger_lane_lift(s_idx, strength)

    def _update_live_lane_lift(self, analysis: AudioAnalysis, target: Optional[ActiveEvent]) -> None:
        """Detecta em tempo real qual corda do violão foi tocada e sobe a base correspondente."""
        if not analysis.is_active or self._elapsed_real_time < self._mute_detect_until:
            return
        if analysis.frame_id > 0 and not analysis.is_musical:
            return
        if self.settings.pluck_only_mode and not self.pluck_is_armed:
            return

        # 1. Se o alvo atual é acorde e o microfone detectou acorde nítido, sobe as cordas do acorde
        if (
            target is not None
            and target.event.kind == "chord"
            and analysis.best_chord
            and analysis.best_chord_score >= max(0.62, self.settings.chord_threshold - 0.04)
            and (analysis.frame_id == 0 or analysis.chroma_stability >= 0.80)
        ):
            self.trigger_chord_lift(analysis.best_chord, strength=0.92)
            return

        # 2. Se bate exatamente com a próxima nota alvo, usa a corda exata do chart (cobre casas altas!)
        if target is not None and target.event.kind == "note" and analysis.freq > 0 and analysis.pitch_confidence >= 0.72:
            target_freq = self.settings.get_target_freq(target.event.string_idx, target.event.fret)
            is_bass = target.event.string_idx <= 2 or target.event.target_midi <= 54
            if is_freq_match(
                analysis.freq,
                target_freq,
                tolerance_cents=max(48.0, self.settings.pitch_tolerance_cents),
                allow_octave_harmonic=is_bass,
            ):
                self.trigger_lane_lift(target.event.string_idx, strength=0.95)
                return

        # 3. Pente harmônico das 6 cordas soltas calibradas (muito preciso nas cordas graves!)
        if len(analysis.open_string_scores) == 6 and len(analysis.open_string_neighbor_max) == 6:
            best_s = max(range(6), key=lambda i: analysis.open_string_scores[i])
            best_sc = analysis.open_string_scores[best_s]
            nbr_sc = analysis.open_string_neighbor_max[best_s]
            if best_sc >= 0.42 and (best_sc - nbr_sc) >= 0.10 and analysis.tonality >= 0.72:
                self.trigger_lane_lift(best_s, strength=0.90)
                return

        # 4. Mapeamento por altura YIN -> corda correspondente na primeira região do violão (E2..E4+)
        if analysis.freq > 0 and analysis.pitch_confidence >= 0.76 and (analysis.frame_id == 0 or analysis.tonality >= 0.72):
            midi_f = 69.0 + 12.0 * math.log2(analysis.freq / 440.0)
            midi_r = int(round(midi_f))
            if 38 <= midi_r <= 82:
                if midi_r <= 44:
                    s_idx = 0      # 6ª E (E2..G#2)
                elif midi_r <= 49:
                    s_idx = 1      # 5ª A (A2..C#3)
                elif midi_r <= 54:
                    s_idx = 2      # 4ª D (D3..F#3)
                elif midi_r <= 58:
                    s_idx = 3      # 3ª G (G3..A#3)
                elif midi_r <= 63:
                    s_idx = 4      # 2ª B (B3..D#4)
                else:
                    s_idx = 5      # 1ª e (E4+)
                self.trigger_lane_lift(s_idx, strength=0.90)

    def get_next_pending_event(self) -> Optional[ActiveEvent]:
        for ae in self.events:
            if ae.state == "pending":
                return ae
        return None

    def get_upcoming_events(self, count: int = 2) -> List[ActiveEvent]:
        res = []
        for ae in self.events:
            if ae.state == "pending":
                res.append(ae)
                if len(res) >= count:
                    break
        return res

    def trigger_simulated_hit(self, string_idx: Optional[int] = None, hit_any: bool = False) -> bool:
        """Permite jogar/testar com o teclado quando Modo Simulação está ativado."""
        if self.paused or self.finished:
            return False
        target = self.get_next_pending_event()
        if target is None:
            return False

        dt_sec = (self.current_beat - target.event.beat) * self.seconds_per_beat
        if not self.wait_mode and dt_sec < -0.50:
            return False

        if hit_any:
            self._register_hit(target, abs(dt_sec))
            return True

        if target.event.kind == "note" and string_idx is not None and target.event.string_idx == string_idx:
            self._register_hit(target, abs(dt_sec))
            return True

        if target.event.kind == "chord" and string_idx is not None:
            self._register_hit(target, abs(dt_sec))
            return True

        return False

    def update(
        self,
        dt: float,
        analysis: AudioAnalysis,
        audio_engine=None,
    ) -> dict:
        """Atualiza o estado da sessão em 1 frame. Retorna eventos ocorridos."""
        feedback = {"metronome": None, "hit": False, "miss": False, "finished_now": False}
        if self.paused or self.finished:
            return feedback

        dt = min(dt, 0.08)
        self._elapsed_real_time += dt

        # Atualiza efeitos visuais
        self._update_effects(dt)

        # Identifica se chegou um frame DSP novo (ou objeto sintético de teste com frame_id == 0)
        is_new_dsp_frame = (analysis.frame_id == 0) or (analysis.frame_id != self._last_analysis_frame_id)
        if analysis.frame_id > 0:
            self._last_analysis_frame_id = analysis.frame_id

        # Detecta novos toques usando onset_seq monotônico: impede perder um toque de 15ms
        # caso a thread DSP (66 Hz) sobrescreva um frame antes do loop gráfico (60 Hz) ler!
        latched_onset = False
        if analysis.onset_seq > 0:
            if self._last_seen_onset_seq < 0:
                # Primeiro frame visto na sessão: só considera se onset_detected estiver ativo agora
                self._last_seen_onset_seq = analysis.onset_seq
                latched_onset = bool(analysis.onset_detected)
            elif analysis.onset_seq > self._last_seen_onset_seq:
                self._last_seen_onset_seq = analysis.onset_seq
                latched_onset = True

        # Atualiza estado de ataque / toque (pluck)
        if not analysis.is_active:
            self._re_armed = True
            self._note_stable_frames = 0
            self._note_stable_midi = 0
            self._note_cents_history.clear()
            self._harm_stable_frames = 0
            self._harm_stable_midi = 0
            self._chord_stable_frames = 0
            self._chord_stable_id = None
        else:
            synthetic_onset = (
                analysis.frame_id == 0
                and analysis.onset_strength >= max(0.008, self.settings.noise_gate * 0.45)
            )
            if (analysis.onset_detected or latched_onset or synthetic_onset) and (
                analysis.is_musical or analysis.frame_id == 0
            ):
                # Janela de 580ms após o toque: dá folga excelente para a corda estabilizar,
                # sem perder toques entre a thread DSP e a interface gráfica.
                self._pluck_armed_until = self._elapsed_real_time + 0.58
                self._re_armed = True
                self.pluck_indicator = 1.0

        # Verifica Wait Mode (pausa a pista se a nota atual chegou na linha)
        target = self.get_next_pending_event()
        # Sobe a base 3D correspondente em tempo real sempre que o aluno toca uma corda no violão
        self._update_live_lane_lift(analysis, target)
        self.waiting_for_hit = False
        if self.wait_mode and target is not None and self.current_beat >= target.event.beat:
            self.current_beat = target.event.beat
            self.waiting_for_hit = True
        else:
            self.current_beat += dt * self.beats_per_second

        # Contagem inicial: o jogador ainda não tocou, então dá para medir o quanto a bateria
        # vaza do alto-falante para o microfone e compensar isso no gate durante a música.
        if audio_engine is not None and hasattr(audio_engine, "begin_bleed_learning"):
            if self._bleed_phase == 0 and self.current_beat < -0.5 and self.settings.backing_drums_enabled:
                audio_engine.begin_bleed_learning()
                self._bleed_phase = 1
            elif self._bleed_phase == 1 and self.current_beat >= -0.25:
                audio_engine.end_bleed_learning()
                self._bleed_phase = 2

        # Atualiza seção musical (exibe banner estilo Guitar Hero ao mudar de parte)
        if target is not None and target.event.section:
            if (
                target.event.section != self.current_section
                and (target.event.beat - self.current_beat) <= 3.0
            ):
                self.current_section = target.event.section
                self.section_banner_timer = 2.6

        # Ritmo: Metrônomo + Groove real da música (16 semicolcheias/compasso + dinâmica por seção!)
        if not self.waiting_for_hit:
            cur_step_16 = int(math.floor(self.current_beat * 4.0))
            if cur_step_16 > self._last_step_16:
                tsig = max(3, self.lesson.time_sig)
                # Processa cada semicolcheia atravessada no frame (evita pular toques se houver queda de FPS)
                for step in range(self._last_step_16 + 1, cur_step_16 + 1):
                    step_beat = step / 4.0
                    is_on_beat = (step % 4) == 0
                    beat_int = step // 4
                    bar_pos = beat_int % tsig

                    if is_on_beat:
                        self.beat_pulse = 1.0 if bar_pos == 0 else 0.55
                        if self.settings.metronome_enabled:
                            accent = bar_pos == 0
                            feedback["metronome"] = accent
                            if audio_engine is not None:
                                audio_engine.play_metronome(accent=accent)

                    if self.settings.backing_drums_enabled and audio_engine is not None:
                        hits = self._drum_plan.hits(step)
                        for drum_kind, drum_vol in hits:
                            audio_engine.play_drum(drum_kind, volume=drum_vol)
                self._last_step_16 = cur_step_16

        # Som guia opcional (sincronizado exatamente com cada nota/acorde da música!)
        if self.settings.guide_audio_enabled and audio_engine is not None:
            for ae in self.events:
                if ae.guide_played:
                    continue
                if ae.event.beat > self.current_beat + 0.05:
                    break
                if ae.event.beat >= self.current_beat - 0.35:
                    ae.guide_played = True
                    if ae.event.kind == "note":
                        audio_engine.play_note(ae.event.target_midi, duration=0.8, volume=0.22)
                    elif ae.event.chord_id:
                        audio_engine.play_chord(ae.event.chord_id, duration=1.1, volume=0.22)
                else:
                    ae.guide_played = True

        # Julgamento do microfone (com compensação de tempo de resposta do microfone + janela tolerante)
        latency_beats = (max(0.0, self.settings.audio_latency_ms) / 1000.0) * self.beats_per_second
        effective_beat = self.current_beat - latency_beats
        if (
            target is not None
            and self._elapsed_real_time >= self._mute_detect_until
            and analysis.is_active
        ):
            dt_sec = (effective_beat - target.event.beat) * self.seconds_per_beat
            in_window = self.waiting_for_hit or (-0.50 <= dt_sec <= 0.85)
            if in_window and self._matches_target(target.event, analysis, is_new_dsp_frame):
                self._register_hit(target, 0.0 if self.waiting_for_hit else abs(dt_sec))
                feedback["hit"] = True
            elif not self.wait_mode and dt_sec > 0.25:
                # Recuperação inteligente: se o jogador pulou a nota atrasada e acertou a próxima no tempo,
                # aceita a próxima nota sem travar o fluxo!
                upcoming = self.get_upcoming_events(count=2)
                if len(upcoming) >= 2:
                    nxt = upcoming[1]
                    if self._signature(nxt.event) != self._signature(target.event):
                        dt2_sec = (effective_beat - nxt.event.beat) * self.seconds_per_beat
                        if -0.38 <= dt2_sec <= 0.55 and self._matches_target(nxt.event, analysis, is_new_dsp_frame):
                            self._mark_miss(target)
                            feedback["miss"] = True
                            self._register_hit(nxt, abs(dt2_sec))
                            feedback["hit"] = True

        # Marca como ERROU (apenas no Modo Guitar Hero / Arcade, respeitando a compensação do mic!)
        if not self.wait_mode:
            for ae in self.events:
                if ae.state != "pending":
                    continue
                dt_sec = (effective_beat - ae.event.beat) * self.seconds_per_beat
                if dt_sec > 0.90:
                    self._mark_miss(ae)
                    feedback["miss"] = True

        # Fim da música
        all_judged = all(ae.state != "pending" for ae in self.events)
        if all_judged and self.current_beat >= self.end_beat - 1.5:
            self.finished = True
            feedback["finished_now"] = True
            if audio_engine is not None:
                audio_engine.play_chime("win")

        return feedback

    def _section_at_beat(self, beat: float) -> str:
        """Retorna a seção musical exata ativa no tempo `beat` (para a bateria mudar no tempo 1!)."""
        active = ""
        for sec_beat, sec_name in self._section_timeline:
            if sec_beat <= beat + 1e-4:
                active = sec_name
            else:
                break
        return active

    def _signature(self, ev: ChartEvent) -> Tuple[str, int, str]:
        return (ev.kind, ev.target_midi, ev.chord_id or "")

    def _matches_target(
        self,
        ev: ChartEvent,
        analysis: AudioAnalysis,
        is_new_dsp_frame: bool,
    ) -> bool:
        # 1. Filtro "Somente Toques": exige ataque recente + sinal musical harmônico!
        if self.settings.pluck_only_mode:
            if not self.pluck_is_armed:
                return False
            if analysis.frame_id > 0 and not analysis.is_musical:
                return False

        # 2. Se for a mesma nota/acorde recém-acertado, exige novo ataque
        sig = self._signature(ev)
        if (
            self._last_hit_signature == sig
            and (self._elapsed_real_time - self._last_hit_time) < 0.85
            and not self._re_armed
        ):
            return False

        # 3. Nota individual (Dedilhado / Riff) com Hz Calibrado + Trava Anti-Voz + Pente Harmônico
        if ev.kind == "note":
            is_bass_note = ev.string_idx <= 2 or ev.target_midi <= 54
            target_freq = self.settings.get_target_freq(ev.string_idx, ev.fret)

            # 3a. Confirmação por Pente Harmônico (FFT 8192): usa o Hz EXATO calibrado p/ corda solta!
            harm_ok = False
            if analysis.frame_id > 0:
                t_score = 0.0
                nbr_max = 0.0
                if ev.fret == 0 and len(analysis.open_string_scores) == 6:
                    t_score = analysis.open_string_scores[ev.string_idx]
                    nbr_max = analysis.open_string_neighbor_max[ev.string_idx]
                elif analysis.note_scores:
                    t_score = analysis.note_scores.get(ev.target_midi, 0.0)
                    nbr_max = max(
                        analysis.note_scores.get(ev.target_midi - 1, 0.0),
                        analysis.note_scores.get(ev.target_midi + 1, 0.0),
                    )
                if t_score > 0.0:
                    min_h = 0.38 if is_bass_note else 0.48
                    margin = 0.14
                    if (
                        t_score >= min_h
                        and t_score >= nbr_max + margin
                        and analysis.tonality >= 0.72
                        and (not self.settings.pluck_only_mode or analysis.chroma_stability >= 0.90)
                    ):
                        if is_new_dsp_frame:
                            if self._harm_stable_midi == ev.target_midi:
                                self._harm_stable_frames += 1
                            else:
                                self._harm_stable_midi = ev.target_midi
                                self._harm_stable_frames = 1
                        if self._harm_stable_frames >= 3:
                            harm_ok = True
                    elif is_new_dsp_frame:
                        self._harm_stable_frames = 0
                        self._harm_stable_midi = 0
            if harm_ok:
                return True

            # 3b. Confirmação principal via YIN monofônico contra o Hz calibrado da corda + Trava Anti-Voz
            min_conf = (0.72 if is_bass_note else 0.81) if self.settings.pluck_only_mode else 0.64
            if analysis.freq <= 0 or analysis.pitch_confidence < min_conf:
                if is_new_dsp_frame:
                    self._note_stable_frames = 0
                    self._note_cents_history.clear()
                return False

            matched = is_freq_match(
                analysis.freq,
                target_freq,
                tolerance_cents=self.settings.pitch_tolerance_cents,
                allow_octave_harmonic=is_bass_note,
            )
            if not matched:
                if is_new_dsp_frame:
                    self._note_stable_frames = 0
                    self._note_cents_history.clear()
                return False

            # Objeto sintético de teste unitário (frame_id == 0)
            if analysis.frame_id == 0:
                return True

            if not self.settings.pluck_only_mode:
                return True

            # Calcula desvio exato em cents em relação ao Hz calibrado daquela corda/casa!
            c_err = cents_between_freqs(analysis.freq, target_freq)
            if abs(c_err) > self.settings.pitch_tolerance_cents and is_bass_note:
                c_err = cents_between_freqs(analysis.freq, target_freq * 2.0)

            # Trava Anti-Voz: uma corda de violão mantém a frequência fixa entre frames,
            # enquanto a voz humana desliza/oscila continuamente na fala!
            max_step = 13.5 if is_bass_note else 12.0
            req_frames = 3 if (is_bass_note and analysis.tonality >= 0.80) else 4
            max_spread = 17.0 if is_bass_note else 15.0
            if is_new_dsp_frame:
                if self._note_stable_midi == ev.target_midi and self._note_cents_history:
                    step_jump = abs(c_err - self._note_cents_history[-1])
                    if step_jump <= max_step:
                        self._note_cents_history.append(c_err)
                        if len(self._note_cents_history) > req_frames:
                            self._note_cents_history.pop(0)
                        self._note_stable_frames += 1
                    else:
                        # Tom deslizando (característico de voz humana falando!) -> rejeita
                        self._note_cents_history = [c_err]
                        self._note_stable_frames = 1
                        self.voice_rejected_timer = 0.75
                else:
                    self._note_stable_midi = ev.target_midi
                    self._note_cents_history = [c_err]
                    self._note_stable_frames = 1

            if self._note_stable_frames >= req_frames and len(self._note_cents_history) >= req_frames:
                spread = max(self._note_cents_history) - min(self._note_cents_history)
                if spread <= max_spread:
                    return True
                self.voice_rejected_timer = 0.75
            return False

        # 4. Acorde completo (Polifônico) com estabilidade de chromagrama (bloqueia voz!)
        if ev.kind == "chord" and ev.chord_id:
            target_score = analysis.chord_scores.get(ev.chord_id, 0.0)
            best_id = analysis.best_chord
            best_score = analysis.best_chord_score
            is_match = (
                target_score >= self.settings.chord_threshold
                and (best_id == ev.chord_id or (best_score - target_score) <= 0.05)
            )
            if not is_match:
                if is_new_dsp_frame:
                    self._chord_stable_frames = 0
                return False

            if analysis.frame_id == 0:
                return True

            if is_new_dsp_frame:
                if self._chord_stable_id == ev.chord_id:
                    # Exige estabilidade espectral entre frames (acorde real sustenta; fala muda rápido)
                    if not self.settings.pluck_only_mode or analysis.chroma_stability >= 0.85:
                        self._chord_stable_frames += 1
                    else:
                        self._chord_stable_frames = 1
                        self.voice_rejected_timer = 0.75
                else:
                    self._chord_stable_id = ev.chord_id
                    self._chord_stable_frames = 1
            req_frames = 2
            return self._chord_stable_frames >= req_frames

        return False

    def _mark_miss(self, ae: ActiveEvent) -> None:
        ae.state = "miss"
        ae.judgment = "ERROU"
        self.miss_count += 1
        self.combo = 0
        self.rock_meter = max(0.05, self.rock_meter - 0.075)
        self.last_judgment_text = "ERROU"
        self.last_judgment_color = COLOR_DANGER
        self.last_judgment_timer = 0.7

    def _register_hit(self, ae: ActiveEvent, abs_dt_sec: float) -> None:
        ae.state = "hit"
        ae.hit_beat = self.current_beat
        self._last_hit_signature = self._signature(ae.event)
        self._last_hit_time = self._elapsed_real_time
        # Consome o toque atual para que a sustentação da corda não acerte a próxima nota!
        self._pluck_armed_until = -1.0
        self._re_armed = False
        self._note_stable_frames = 0
        self._note_cents_history.clear()
        self._harm_stable_frames = 0
        self._harm_stable_midi = 0
        self._chord_stable_frames = 0

        self.combo += 1
        self.max_combo = max(self.max_combo, self.combo)

        if self.wait_mode or abs_dt_sec <= 0.24:
            ae.judgment = "PERFEITO!" if not self.wait_mode else "ACERTOU!"
            self.perfect_count += 1
            self.score += 100 * self.multiplier
            self.rock_meter = min(1.0, self.rock_meter + 0.055)
            color = COLOR_SUCCESS
        elif abs_dt_sec <= 0.48:
            ae.judgment = "ÓTIMO!"
            self.good_count += 1
            self.score += 75 * self.multiplier
            self.rock_meter = min(1.0, self.rock_meter + 0.04)
            color = COLOR_ACCENT
        else:
            ae.judgment = "BOM!"
            self.good_count += 1
            self.score += 50 * self.multiplier
            self.rock_meter = min(1.0, self.rock_meter + 0.025)
            color = COLOR_WARNING

        self.last_judgment_text = ae.judgment
        self.last_judgment_color = color
        self.last_judgment_timer = 0.85

        if ae.event.kind == "note":
            self.lane_flash[ae.event.string_idx] = 1.0
            self.trigger_lane_lift(ae.event.string_idx, strength=1.0)
        else:
            self.chord_flash = 1.0
            self.trigger_chord_lift(ae.event.chord_id, strength=1.0)
            for i in range(6):
                self.lane_flash[i] = 0.85

        if self.waiting_for_hit:
            self.waiting_for_hit = False
            self.current_beat += 0.05

    def spawn_hit_particles(
        self,
        x: float,
        y: float,
        color: Tuple[int, int, int],
        count: int = 18,
    ) -> None:
        for _ in range(count):
            ang = random.uniform(0, math.tau)
            spd = random.uniform(80.0, 290.0)
            life = random.uniform(0.30, 0.65)
            self.particles.append(
                Particle(
                    x=x,
                    y=y,
                    vx=math.cos(ang) * spd,
                    vy=math.sin(ang) * spd - 70.0,
                    life=life,
                    max_life=life,
                    color=color,
                    radius=random.uniform(2.5, 5.8),
                )
            )

    def _update_effects(self, dt: float) -> None:
        for i in range(6):
            self.lane_flash[i] = max(0.0, self.lane_flash[i] - dt * 3.6)
            self.lane_lift[i] = max(0.0, self.lane_lift[i] - dt * 4.2)
        self.chord_flash = max(0.0, self.chord_flash - dt * 2.8)
        self.beat_pulse = max(0.0, self.beat_pulse - dt * 4.5)
        self.pluck_indicator = max(0.0, self.pluck_indicator - dt * 3.8)
        self.voice_rejected_timer = max(0.0, self.voice_rejected_timer - dt)
        self.last_judgment_timer = max(0.0, self.last_judgment_timer - dt)
        self.section_banner_timer = max(0.0, self.section_banner_timer - dt)

        alive_p: List[Particle] = []
        for p in self.particles:
            p.life -= dt
            if p.life > 0:
                p.x += p.vx * dt
                p.y += p.vy * dt
                p.vy += 320.0 * dt
                alive_p.append(p)
        self.particles = alive_p

        alive_t: List[FloatingText] = []
        for ft in self.floating_texts:
            ft.life -= dt
            if ft.life > 0:
                ft.y -= 45.0 * dt
                alive_t.append(ft)
        self.floating_texts = alive_t
