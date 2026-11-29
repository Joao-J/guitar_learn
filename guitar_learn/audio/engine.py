"""Motor de áudio em tempo real: captura do microfone + análise DSP em thread + calibração + mixer."""
from __future__ import annotations

import threading
import time
from collections import deque
from typing import Deque, List, Optional, Tuple
import numpy as np
import sounddevice as sd

from guitar_learn.audio.dsp import AudioAnalysis, GuitarDSP
from guitar_learn.audio.synth import (
    synthesize_chord,
    synthesize_drum_hit,
    synthesize_feedback_chime,
    synthesize_guitar_note,
    synthesize_menu_bgm,
    synthesize_metronome_click,
    synthesize_ui_sfx,
)
from guitar_learn.config import ANALYSIS_WINDOW, BLOCK_SIZE, SAMPLE_RATE, STRING_NAMES, UserSettings
from guitar_learn.music.theory import STANDARD_TUNING, cents_between_freqs


class AudioEngine:
    """Gerencia microfone, análise DSP contínua, calibração de ruído e saída sonora."""

    def __init__(self, settings: UserSettings) -> None:
        self.settings = settings
        self.dsp = GuitarDSP(sample_rate=SAMPLE_RATE, window_size=ANALYSIS_WINDOW)

        # Ring buffer circular de áudio de entrada
        self._buf_lock = threading.Lock()
        self._ring = np.zeros(ANALYSIS_WINDOW * 2, dtype=np.float32)
        self._ring_pos = 0

        # Último resultado de análise DSP (lido pela UI a 60 FPS) + contador monotônico de toques
        self._analysis_lock = threading.Lock()
        self._latest = AudioAnalysis()
        self._onset_seq: int = 0

        # Calibração automática de ruído/voz, nível do violão e Hz exato de cada corda solta
        self._cal_lock = threading.Lock()
        self._calibrating: bool = False
        self._cal_mode: str = "noise"   # "noise", "guitar", ou "string"
        self._cal_start: float = 0.0
        self._cal_duration: float = 2.5
        self._cal_samples: List[float] = []
        self._cal_string_idx: Optional[int] = None
        self._cal_auto_advance: bool = False
        self._cal_freq_samples: List[float] = []
        self._cal_wait_until: float = 0.0
        self._cal_live_hz: float = 0.0
        self.calibration_message: str = ""

        # Fila leve de sons ativos para saída (metrônomo + bateria + violão de referência)
        self._play_lock = threading.Lock()
        self._active_sounds: List[Tuple[np.ndarray, int]] = []

        # Música de fundo da tela inicial (loop contínuo com fade suave, silenciado no gameplay/afinador!)
        self._bgm_buf: Optional[np.ndarray] = None
        self._bgm_pos: int = 0
        self._bgm_enabled: bool = False
        self._bgm_gain: float = 0.0
        self._bgm_loading: bool = False

        self._in_stream: Optional[sd.InputStream] = None
        self._out_stream: Optional[sd.OutputStream] = None
        self._running = False
        self._analysis_thread: Optional[threading.Thread] = None

        self.mic_ok = False
        self.mic_error: str = ""
        self.mic_name: str = "Nenhum microfone"

        # --- Robustez da captação ---------------------------------------------------------------
        # Taxa real aberta no dispositivo (pode ser 48000 em muitos mics USB/WASAPI) e reamostragem
        self.in_rate: int = SAMPLE_RATE
        self._rs_phase: float = 0.0
        self._rs_tail = np.zeros(1, dtype=np.float32)
        # Watchdog: instante do último callback do mic e tentativas de reconexão
        self._last_cb_time: float = 0.0
        self._total_written: int = 0
        self._last_analyzed_total: int = 0
        self._last_reconnect_try: float = 0.0
        self.reconnect_count: int = 0
        self.overflow_count: int = 0
        self.analysis_errors: int = 0
        self.last_analysis_error: str = ""
        self._restarting_input = False

        # --- Vazamento do alto-falante (bateria/guia) para o microfone -------------------------
        self._out_hist: Deque[Tuple[float, float]] = deque(maxlen=64)   # (t, rms de saída)
        self.bleed_ratio: float = 0.35   # quanto da saída volta pelo mic (aprendido na contagem inicial)
        self._bleed_learning = False
        self._bleed_obs: List[float] = []

    @property
    def is_calibrating(self) -> bool:
        with self._cal_lock:
            return self._calibrating

    @property
    def calibration_progress(self) -> float:
        with self._cal_lock:
            if not self._calibrating:
                return 0.0
            elapsed = time.monotonic() - self._cal_start
            return float(np.clip(elapsed / max(0.2, self._cal_duration), 0.0, 1.0))

    @property
    def calibration_mode(self) -> str:
        with self._cal_lock:
            return self._cal_mode

    @property
    def calibrating_string_idx(self) -> Optional[int]:
        with self._cal_lock:
            return self._cal_string_idx if (self._calibrating and self._cal_mode == "string") else None

    @property
    def calibrating_live_hz(self) -> float:
        with self._cal_lock:
            return self._cal_live_hz

    def cancel_calibration(self) -> None:
        with self._cal_lock:
            self._calibrating = False
            self._cal_string_idx = None
            self._cal_auto_advance = False
            self._cal_freq_samples = []
            self._cal_live_hz = 0.0

    @staticmethod
    def normalize_calibrated_string_hz(string_idx: int, detected_freq: float) -> Optional[float]:
        """Valida se `detected_freq` pertence à corda `string_idx` (±3.5 semitons da fundamental ou 2º harmônico)."""
        if detected_freq <= 0 or not (0 <= string_idx <= 5):
            return None
        std_hz = STANDARD_TUNING[string_idx]["freq"]
        if abs(cents_between_freqs(detected_freq, std_hz)) <= 350.0:
            return detected_freq
        # Nas 3 cordas mais grossas, se o mic captou o 2º harmônico, normaliza para a fundamental real!
        if string_idx <= 2 and abs(cents_between_freqs(detected_freq, std_hz * 2.0)) <= 350.0:
            return detected_freq / 2.0
        return None

    def commit_string_calibration(self, string_idx: int, freq_samples: List[float]) -> Optional[float]:
        """Calcula a mediana estável em Hz a partir das amostras medidas e salva na configuração."""
        valid = []
        for f in freq_samples:
            norm = self.normalize_calibrated_string_hz(string_idx, f)
            if norm is not None:
                valid.append(norm)
        if len(valid) < 4:
            return None
        arr = np.asarray(valid, dtype=np.float64)
        med = float(np.median(arr))
        # Filtra outliers (>35 cents da mediana) para máxima precisão!
        inliers = [float(f) for f in arr if abs(cents_between_freqs(float(f), med)) <= 35.0]
        if len(inliers) < 4:
            return None
        exact_hz = round(float(np.median(inliers)), 2)
        while len(self.settings.calibrated_string_hz) < 6:
            self.settings.calibrated_string_hz.append(0.0)
        self.settings.calibrated_string_hz[string_idx] = exact_hz
        self.settings.save()
        return exact_hz

    def start_string_calibration(
        self,
        string_idx: int,
        duration: float = 4.0,
        auto_advance: bool = False,
    ) -> bool:
        """Inicia a captura do Hz exato de uma corda solta (0=6ª E .. 5=1ª e)."""
        if not self.mic_ok:
            self.calibration_message = "Conecte um microfone para calibrar o tom das cordas."
            return False
        s_idx = max(0, min(5, int(string_idx)))
        with self._cal_lock:
            self._calibrating = True
            self._cal_mode = "string"
            self._cal_string_idx = s_idx
            self._cal_auto_advance = auto_advance
            self._cal_start = time.monotonic()
            self._cal_duration = duration
            self._cal_freq_samples = []
            self._cal_wait_until = 0.0
            self._cal_live_hz = 0.0
            self.calibration_message = f"Toque a {STRING_NAMES[s_idx]} solta (deixe soar)..."
        return True

    def start_all_strings_calibration(self) -> bool:
        """Inicia o assistente guiado de calibração das 6 cordas (da 6ª E até a 1ª e)."""
        return self.start_string_calibration(0, duration=5.0, auto_advance=True)

    def start_noise_calibration(self, duration: float = 2.5) -> bool:
        """Mede o ruído/conversa de fundo por `duration` segundos e sobe o gate acima dele."""
        if not self.mic_ok:
            self.calibration_message = "Conecte um microfone para calibrar."
            return False
        with self._cal_lock:
            self._calibrating = True
            self._cal_mode = "noise"
            self._cal_start = time.monotonic()
            self._cal_duration = duration
            self._cal_samples = []
            self.calibration_message = "Fale normalmente ou deixe o som ambiente (2.5s)..."
        return True

    def start_guitar_calibration(self, duration: float = 3.0) -> bool:
        """Mede o volume real do seu violão (toque 2-3 cordas) e posiciona o gate no ponto ideal."""
        if not self.mic_ok:
            self.calibration_message = "Conecte um microfone para calibrar."
            return False
        with self._cal_lock:
            self._calibrating = True
            self._cal_mode = "guitar"
            self._cal_start = time.monotonic()
            self._cal_duration = duration
            self._cal_samples = []
            self.calibration_message = "Toque 2 ou 3 cordas do violão agora (3s)..."
        return True

    @staticmethod
    def list_input_devices() -> List[Tuple[int, str]]:
        """Retorna lista de (device_index, nome) dos microfones disponíveis, priorizando WASAPI."""
        devices: List[Tuple[int, int, str]] = []
        try:
            all_devs = sd.query_devices()
            hostapis = sd.query_hostapis()
            seen_names = set()
            for idx, dev in enumerate(all_devs):
                if dev.get("max_input_channels", 0) > 0:
                    api_name = hostapis[dev["hostapi"]]["name"]
                    if "WASAPI" in api_name:
                        prio = 0
                    elif "DirectSound" in api_name:
                        prio = 1
                    elif "MME" in api_name:
                        prio = 2
                    else:
                        prio = 3
                    label = f"{dev['name']} ({api_name})"
                    if label not in seen_names:
                        seen_names.add(label)
                        devices.append((prio, idx, label))
            devices.sort(key=lambda item: (item[0], item[1]))
        except Exception:
            pass
        return [(idx, label) for _, idx, label in devices]

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._start_output()
        self._start_input(self.settings.input_device)
        self._analysis_thread = threading.Thread(target=self._analysis_loop, daemon=True)
        self._analysis_thread.start()

    def stop(self) -> None:
        self._running = False
        if self._analysis_thread and self._analysis_thread.is_alive():
            self._analysis_thread.join(timeout=0.5)
        self._stop_input()
        self._stop_output()

    def set_input_device(self, device_index: Optional[int]) -> None:
        self.settings.input_device = device_index
        self.settings.save()
        self.dsp.reset_state()
        self._stop_input()
        self._start_input(device_index)

    def _start_input(self, device_index: Optional[int]) -> None:
        """Abre o microfone tentando várias combinações (taxa/latência) antes de desistir.

        Causa clássica de "funciona mas nem sempre": WASAPI/DirectSound recusam 44100 Hz quando o
        dispositivo trabalha em 48000 Hz. Antes o jogo só tentava 44100 e ficava sem microfone.
        """
        self.mic_ok = False
        self.mic_error = ""
        self._rs_phase = 0.0
        self._rs_tail = np.zeros(1, dtype=np.float32)
        info = None
        try:
            if device_index is None:
                default_in = sd.default.device[0]
                if default_in is not None and default_in >= 0:
                    info = sd.query_devices(default_in)
                    self.mic_name = str(info["name"])
                else:
                    info = sd.query_devices(kind="input")
                    self.mic_name = str(info["name"])
            else:
                info = sd.query_devices(device_index)
                self.mic_name = str(info["name"])
        except Exception as exc:
            self.mic_error = str(exc)
            self.mic_name = "Microfone indisponível (use Modo Teclado)"
            return

        native = int(round(float(info.get("default_samplerate", SAMPLE_RATE) or SAMPLE_RATE)))
        rates: List[int] = []
        for r in (SAMPLE_RATE, native, 48000, 44100, 16000):
            if r not in rates and r >= 16000:
                rates.append(r)
        # Prioriza taxas que sejam compatíveis para reamostragem simples
        last_exc: Optional[Exception] = None
        for rate in rates:
            for latency in ("low", None):
                try:
                    self.in_rate = int(rate)
                    block = BLOCK_SIZE if rate == SAMPLE_RATE else max(256, int(round(BLOCK_SIZE * rate / SAMPLE_RATE)))
                    kwargs = dict(
                        device=device_index,
                        channels=1,
                        samplerate=rate,
                        blocksize=block,
                        dtype="float32",
                        callback=self._input_callback,
                    )
                    if latency is not None:
                        kwargs["latency"] = latency
                    stream = sd.InputStream(**kwargs)
                    stream.start()
                    self._in_stream = stream
                    self.mic_ok = True
                    self._last_cb_time = time.monotonic()
                    return
                except Exception as exc:  # tenta a próxima combinação
                    last_exc = exc
        self.mic_error = str(last_exc) if last_exc else "falha desconhecida"
        self.mic_name = "Microfone indisponível (use Modo Teclado)"

    def restart_input(self) -> None:
        """Reabre o microfone atual (usado pelo watchdog e pelo botão Reconectar)."""
        if self._restarting_input:
            return
        self._restarting_input = True
        try:
            self._stop_input()
            self.dsp.reset_state()
            self._start_input(self.settings.input_device)
            self.reconnect_count += 1
        finally:
            self._restarting_input = False
            self._last_reconnect_try = time.monotonic()

    @property
    def input_health(self) -> str:
        """Texto curto para a interface: estado da captação."""
        if not self.mic_ok:
            return "sem microfone — reconectando..." if self._running else "sem microfone"
        age = time.monotonic() - self._last_cb_time
        if age > 1.5:
            return "mic travou — reabrindo"
        extra = "" if self.in_rate == SAMPLE_RATE else f" (reamostrando {self.in_rate}→{SAMPLE_RATE})"
        return f"mic ok {self.in_rate} Hz{extra}"

    def _stop_input(self) -> None:
        if self._in_stream is not None:
            try:
                self._in_stream.stop()
                self._in_stream.close()
            except Exception:
                pass
            self._in_stream = None

    def _start_output(self) -> None:
        try:
            self._out_stream = sd.OutputStream(
                channels=1,
                samplerate=SAMPLE_RATE,
                blocksize=BLOCK_SIZE,
                dtype="float32",
                callback=self._output_callback,
            )
            self._out_stream.start()
        except Exception:
            self._out_stream = None

    def _stop_output(self) -> None:
        if self._out_stream is not None:
            try:
                self._out_stream.stop()
                self._out_stream.close()
            except Exception:
                pass
            self._out_stream = None

    def _resample_to_engine_rate(self, mono: np.ndarray) -> np.ndarray:
        """Interpolação linear com fase contínua entre blocos (in_rate -> SAMPLE_RATE)."""
        ratio = self.in_rate / float(SAMPLE_RATE)
        x = np.concatenate((self._rs_tail, mono))
        last = len(x) - 1
        if last <= 0:
            return np.zeros(0, dtype=np.float32)
        n_out = int(np.floor((last - self._rs_phase) / ratio)) + 1
        if n_out <= 0:
            self._rs_tail = x[-1:].copy()
            self._rs_phase -= last
            return np.zeros(0, dtype=np.float32)
        pos = self._rs_phase + np.arange(n_out, dtype=np.float64) * ratio
        out = np.interp(pos, np.arange(len(x), dtype=np.float64), x).astype(np.float32)
        self._rs_phase = float(pos[-1] + ratio - last)
        self._rs_tail = x[-1:].copy()
        return out

    def _input_callback(self, indata, frames, time_info, status) -> None:
        try:
            if status:
                if getattr(status, "input_overflow", False):
                    self.overflow_count += 1
            mono = np.asarray(indata[:, 0], dtype=np.float32)
            if self.in_rate != SAMPLE_RATE:
                mono = self._resample_to_engine_rate(mono)
            n = len(mono)
            if n == 0:
                self._last_cb_time = time.monotonic()
                return
            with self._buf_lock:
                buf_len = len(self._ring)
                end = self._ring_pos + n
                if end <= buf_len:
                    self._ring[self._ring_pos : end] = mono
                else:
                    first = buf_len - self._ring_pos
                    self._ring[self._ring_pos :] = mono[:first]
                    self._ring[: n - first] = mono[first:]
                self._ring_pos = end % buf_len
                self._total_written += n
            self._last_cb_time = time.monotonic()
        except Exception:
            # Nunca deixa uma exceção derrubar o stream de áudio
            pass

    def _output_callback(self, outdata, frames, time_info, status) -> None:
        out = np.zeros(frames, dtype=np.float32)
        with self._play_lock:
            remaining: List[Tuple[np.ndarray, int]] = []
            for buf, pos in self._active_sounds:
                avail = len(buf) - pos
                take = min(frames, avail)
                if take > 0:
                    out[:take] += buf[pos : pos + take]
                if pos + take < len(buf):
                    remaining.append((buf, pos + take))
            self._active_sounds = remaining
            # Mistura música de fundo do menu com fade-in/fade-out suave (zero estalo!)
            if self._bgm_buf is not None and (self._bgm_enabled or self._bgm_gain > 1e-4):
                target_g = 1.0 if (self._bgm_enabled and getattr(self.settings, "menu_music_enabled", True)) else 0.0
                step = frames / (0.35 * SAMPLE_RATE)
                if self._bgm_gain < target_g:
                    new_g = min(target_g, self._bgm_gain + step)
                else:
                    new_g = max(target_g, self._bgm_gain - step)
                ramp = np.linspace(self._bgm_gain, new_g, frames, dtype=np.float32)
                self._bgm_gain = float(new_g)

                n_bgm = len(self._bgm_buf)
                p0 = self._bgm_pos % n_bgm
                if p0 + frames <= n_bgm:
                    chunk = self._bgm_buf[p0 : p0 + frames]
                else:
                    first = n_bgm - p0
                    chunk = np.concatenate((self._bgm_buf[p0:], self._bgm_buf[: frames - first]))
                self._bgm_pos = (p0 + frames) % n_bgm
                out += chunk * ramp
        np.clip(out, -0.95, 0.95, out=out)
        outdata[:, 0] = out
        # Guarda o nível do que está saindo pelo alto-falante (para compensar o vazamento no mic)
        self._out_hist.append((time.monotonic(), float(np.sqrt(np.mean(out * out))) if frames else 0.0))

    # ------------------------------------------------------------------ vazamento alto-falante -> mic
    def recent_output_level(self, window_s: float = 0.22) -> float:
        """Maior RMS enviado ao alto-falante nos últimos `window_s` segundos."""
        now = time.monotonic()
        peak = 0.0
        for t, v in list(self._out_hist):
            if now - t <= window_s and v > peak:
                peak = v
        return peak

    def current_bleed_gate(self) -> float:
        """Piso extra de detecção enquanto a bateria/guia soa (evita que o mic 'ouça' o próprio jogo)."""
        lvl = self.recent_output_level()
        if lvl <= 1e-4:
            return 0.0
        return float(min(0.20, lvl * self.bleed_ratio * 1.35))

    def begin_bleed_learning(self) -> None:
        """Mede, durante a contagem inicial (jogador ainda não tocou), quanto da saída volta pelo mic."""
        self._bleed_learning = True
        self._bleed_obs = []

    def end_bleed_learning(self) -> None:
        self._bleed_learning = False
        if len(self._bleed_obs) >= 6:
            ratio = float(np.percentile(np.asarray(self._bleed_obs), 85))
            self.bleed_ratio = float(np.clip(0.6 * self.bleed_ratio + 0.4 * ratio, 0.05, 0.8))
        self._bleed_obs = []

    def clear_output(self) -> None:
        """Descarta sons enfileirados (bateria/guia). Usado ao reiniciar/trocar de música."""
        with self._play_lock:
            self._active_sounds = []
        self._out_hist.clear()

    def _get_latest_window(self) -> np.ndarray:
        with self._buf_lock:
            pos = self._ring_pos
            ordered = np.concatenate((self._ring[pos:], self._ring[:pos]))
        return ordered[-ANALYSIS_WINDOW:].copy()

    def _analysis_step(self) -> None:
        """Uma iteração de análise (separada do loop para que uma exceção não mate a thread)."""
        if self.mic_ok:
            window = self._get_latest_window()
            # Durante a calibração de corda solta, usa gate levemente mais sensível para não perder cordas graves suaves
            with self._cal_lock:
                in_string_cal = self._calibrating and self._cal_mode == "string"
            eff_noise_gate = (
                min(self.settings.noise_gate, max(0.014, self.settings.calibrated_noise_floor * 1.6))
                if in_string_cal
                else self.settings.noise_gate
            )
            result = self.dsp.analyze(
                window,
                noise_gate=eff_noise_gate,
                gain=self.settings.mic_gain,
                calibrated_floor=self.settings.calibrated_noise_floor,
                calibrated_string_hz=self.settings.calibrated_string_hz,
            )
            if result.onset_detected and result.is_musical:
                self._onset_seq += 1
            result.onset_seq = self._onset_seq
            with self._analysis_lock:
                self._latest = result

            # Coleta amostras durante calibração de ruído/voz, nível do violão ou Hz exato das cordas
            chime_to_play: Optional[str] = None
            with self._cal_lock:
                if self._calibrating:
                    now = time.monotonic()
                    if self._cal_mode == "string" and self._cal_string_idx is not None:
                        s_idx = self._cal_string_idx
                        if now >= self._cal_wait_until:
                            if result.is_musical and result.freq > 0 and result.pitch_confidence >= 0.65:
                                norm_hz = self.normalize_calibrated_string_hz(s_idx, result.freq)
                                if norm_hz is not None:
                                    self._cal_live_hz = norm_hz
                                    self._cal_freq_samples.append(norm_hz)

                            # Trava rápido assim que captar 12 leituras limpas e estáveis (~0.25s)
                            ready_early = False
                            if len(self._cal_freq_samples) >= 12:
                                tail = self._cal_freq_samples[-10:]
                                med = float(np.median(tail))
                                spread = max(abs(cents_between_freqs(f, med)) for f in tail)
                                if spread <= 22.0:
                                    ready_early = True

                            timed_out = (now - self._cal_start) >= self._cal_duration
                            if ready_early or timed_out:
                                exact_hz = self.commit_string_calibration(s_idx, self._cal_freq_samples)
                                if exact_hz is not None:
                                    std_hz = STANDARD_TUNING[s_idx]["freq"]
                                    c_diff = cents_between_freqs(exact_hz, std_hz)
                                    if self._cal_auto_advance and s_idx < 5:
                                        nxt = s_idx + 1
                                        self._cal_string_idx = nxt
                                        self._cal_freq_samples = []
                                        self._cal_start = now + 0.70
                                        self._cal_wait_until = now + 0.70
                                        self._cal_live_hz = 0.0
                                        self.calibration_message = (
                                            f"✓ {STRING_NAMES[s_idx]}: {exact_hz:.1f} Hz ({c_diff:+.0f}c) — "
                                            f"Agora toque a {STRING_NAMES[nxt]} solta!"
                                        )
                                        chime_to_play = "hit"
                                    else:
                                        self._calibrating = False
                                        self._cal_string_idx = None
                                        self._cal_auto_advance = False
                                        if s_idx == 5:
                                            self.calibration_message = (
                                                f"✓ Todas as 6 cordas calibradas! ({STRING_NAMES[s_idx]}: {exact_hz:.1f} Hz)"
                                            )
                                            chime_to_play = "win"
                                        else:
                                            self.calibration_message = (
                                                f"✓ {STRING_NAMES[s_idx]} salva: {exact_hz:.1f} Hz ({c_diff:+.0f} cents do padrão)!"
                                            )
                                            chime_to_play = "hit"
                                else:
                                    self._calibrating = False
                                    self._cal_string_idx = None
                                    self._cal_auto_advance = False
                                    self.calibration_message = (
                                        f"Não captei a {STRING_NAMES[s_idx]} com clareza. Clique na corda e toque novamente!"
                                    )
                    elif self._cal_mode == "noise":
                        self._cal_samples.append(result.rms)
                        if (now - self._cal_start) >= self._cal_duration:
                            self._calibrating = False
                            if self._cal_samples:
                                arr = np.asarray(self._cal_samples, dtype=np.float64)
                                p95 = float(np.percentile(arr, 95))
                                new_gate = float(np.clip(max(0.028, p95 * 1.85), 0.022, 0.25))
                                self.settings.calibrated_noise_floor = round(p95, 4)
                                self.settings.noise_gate = round(new_gate, 4)
                                self.calibration_message = (
                                    f"Ambiente calibrado! Ruído {p95:.3f} → Gate {new_gate:.3f}"
                                )
                                self.settings.save()
                                self.dsp.reset_state()
                            else:
                                self.calibration_message = "Nenhum som captado — tente novamente."
                    else:
                        # Calibração do violão: registra picos musicais das cordas tocadas
                        if result.rms > 0.015:
                            self._cal_samples.append(result.rms)
                        if (now - self._cal_start) >= self._cal_duration:
                            self._calibrating = False
                            if self._cal_samples:
                                arr = np.asarray(self._cal_samples, dtype=np.float64)
                                guitar_peak = float(np.percentile(arr, 92))
                                floor_gate = self.settings.calibrated_noise_floor * 1.65
                                ideal_gate = max(0.024, floor_gate, guitar_peak * 0.32)
                                new_gate = float(np.clip(ideal_gate, 0.020, 0.24))
                                self.settings.noise_gate = round(new_gate, 4)
                                self.calibration_message = (
                                    f"Violão calibrado! Pico {guitar_peak:.3f} → Gate {new_gate:.3f}"
                                )
                                self.settings.save()
                                self.dsp.reset_state()
                            else:
                                self.calibration_message = "Nenhum som captado — tente tocar mais perto do mic."
            if chime_to_play is not None:
                self.play_chime(chime_to_play)
        else:
            with self._analysis_lock:
                self._latest = AudioAnalysis()

    def _analysis_loop(self) -> None:
        """Loop da thread de análise: nunca morre por exceção e só analisa quando há áudio novo."""
        last_run = 0.0
        while self._running:
            try:
                now = time.monotonic()
                self._watchdog(now)
                new_samples = self._total_written - self._last_analyzed_total
                if self.mic_ok and (new_samples < 256 or now - last_run < 0.012):
                    time.sleep(0.003)
                    continue
                self._last_analyzed_total = self._total_written
                last_run = now
                self._analysis_step()
            except Exception as exc:  # defensivo: registra e continua
                self.analysis_errors += 1
                self.last_analysis_error = f"{type(exc).__name__}: {exc}"
                time.sleep(0.02)
            if not self.mic_ok:
                time.sleep(0.015)

    def _watchdog(self, now: float) -> None:
        """Reabre o mic se ele travou (sem callbacks) ou nunca abriu (ex.: mic plugado depois)."""
        if self._restarting_input or not self._running:
            return
        with self._cal_lock:
            if self._calibrating:
                return
        if self.mic_ok:
            if now - self._last_cb_time > 1.5 and now - self._last_reconnect_try > 3.0:
                self.restart_input()
        elif now - self._last_reconnect_try > 4.0:
            self.restart_input()

    def get_analysis(self) -> AudioAnalysis:
        with self._analysis_lock:
            return self._latest

    def get_waveform_preview(self, points: int = 128) -> np.ndarray:
        """Retorna um recorte curto da forma de onda (filtrada) para visualização."""
        if not self.mic_ok:
            return np.zeros(points, dtype=np.float32)
        win = self._get_latest_window() * self.settings.mic_gain
        filtered = self.dsp.bandpass_guitar(win)[-1024:]
        idx = np.linspace(0, len(filtered) - 1, points).astype(int)
        return np.clip(filtered[idx], -1.0, 1.0).astype(np.float32)

    def _enqueue_audio(self, samples: np.ndarray) -> None:
        if self._out_stream is None:
            return
        with self._play_lock:
            if len(self._active_sounds) < 16:
                self._active_sounds.append((samples, 0))

    def play_note(self, midi: int, duration: float = 1.0, volume: float = 0.30) -> None:
        self._enqueue_audio(synthesize_guitar_note(midi, duration=duration, volume=volume))

    def play_chord(self, chord_id: str, duration: float = 1.4, volume: float = 0.34) -> None:
        self._enqueue_audio(synthesize_chord(chord_id, duration=duration, volume=volume))

    def play_metronome(self, accent: bool = False) -> None:
        self._enqueue_audio(synthesize_metronome_click(accent=accent))

    def play_drum(self, kind: str = "kick", volume: float = 0.20) -> None:
        self._enqueue_audio(synthesize_drum_hit(kind=kind, volume=volume))

    def play_chime(self, kind: str = "hit") -> None:
        self._enqueue_audio(synthesize_feedback_chime(kind=kind))

    def play_ui_sfx(self, kind: str = "click") -> None:
        if getattr(self.settings, "ui_sfx_enabled", True):
            self._enqueue_audio(synthesize_ui_sfx(kind=kind))

    def set_menu_bgm(self, active: bool) -> None:
        """Ativa/desativa o som ambiente de fundo da tela inicial com fade suave (sem interferir no gameplay!)."""
        want = bool(active and getattr(self.settings, "menu_music_enabled", True))
        with self._play_lock:
            self._bgm_enabled = want
            need_load = want and self._bgm_buf is None and not self._bgm_loading and self._out_stream is not None
            if need_load:
                self._bgm_loading = True
        if need_load:
            def _load_bgm() -> None:
                try:
                    buf = synthesize_menu_bgm()
                    with self._play_lock:
                        self._bgm_buf = buf
                        self._bgm_loading = False
                except Exception:
                    with self._play_lock:
                        self._bgm_loading = False

            threading.Thread(target=_load_bgm, daemon=True).start()
