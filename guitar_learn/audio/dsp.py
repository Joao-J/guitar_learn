"""Processamento Digital de Sinais (DSP) para violão em tempo real.

- Filtro passa-faixa específico para violão (75 Hz – 2600 Hz): elimina ruído grave (hum 50/60Hz,
  ventoinha, batidas na mesa) e chiados agudos (sibilância de voz, cliques de teclado/mouse).
- Detector de musicalidade / tonalidade (Spectral Flatness + Peakiness): rejeita ruído ambiente,
  respiração, palmas e batidas não-musicais.
- Detector de ataque/toque (Onset por energia + Fluxo Espectral positivo): dispara apenas quando
  o aluno realmente dedilha ou bate nas cordas, mesmo durante arpejos rápidos.
- Detecção de nota isolada (monofônica): Algoritmo YIN acelerado via FFT.
- Detecção de acordes (polifônica): Chromagrama (PCP) com matching de templates reais de violão.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple
import numpy as np

from guitar_learn.config import MAX_GUITAR_HZ, MIN_GUITAR_HZ, SAMPLE_RATE, STRING_OPEN_MIDI
from guitar_learn.music.chord_identifier import (
    ChordIdentificationResult,
    identify_chords_with_pychord,
)
from guitar_learn.music.chords import CHORDS, CHORD_TEMPLATES
from guitar_learn.music.theory import freq_to_note_info, midi_to_freq


@dataclass
class AudioAnalysis:
    rms: float = 0.0
    raw_rms: float = 0.0
    effective_gate: float = 0.030
    is_active: bool = False
    is_musical: bool = False
    tonality: float = 0.0
    onset_strength: float = 0.0
    spectral_flux: float = 0.0
    attack_sharpness: float = 0.0
    onset_detected: bool = False
    onset_seq: int = 0
    chroma_stability: float = 0.0
    frame_id: int = 0
    # Monofônico (YIN com correção de oitava p/ cordas graves)
    freq: float = 0.0
    midi: int = 0
    note_name: str = ""
    note_pt: str = ""
    cents: float = 0.0
    pitch_confidence: float = 0.0
    # Pente Harmônico (detecção precisa de notas graves mesmo com outra corda soando!)
    note_scores: Dict[int, float] = field(default_factory=dict)
    # Pente Harmônico exato para cada uma das 6 cordas soltas calibradas (6ª E -> 1ª e)
    open_string_scores: List[float] = field(default_factory=lambda: [0.0] * 6)
    open_string_neighbor_max: List[float] = field(default_factory=lambda: [0.0] * 6)
    # Polifônico (Chromagrama + pychord)
    chroma: np.ndarray = field(default_factory=lambda: np.zeros(12, dtype=np.float64))
    best_chord: Optional[str] = None
    best_chord_score: float = 0.0
    chord_scores: Dict[str, float] = field(default_factory=dict)
    pychord_best: Optional[str] = None
    pychord_chords: List[str] = field(default_factory=list)
    detected_notes: List[str] = field(default_factory=list)
    bass_note: str = ""


class GuitarDSP:
    """Analisador DSP pré-computado para baixíssimo uso de CPU e alta rejeição de ruído."""

    def __init__(
        self,
        sample_rate: int = SAMPLE_RATE,
        window_size: int = 4096,
    ) -> None:
        self.sr = sample_rate
        self.window_size = window_size
        self.half_w = window_size // 2
        self.fft_yin_size = 1 << int(np.ceil(np.log2(window_size * 2)))
        self.fft_chroma_size = max(8192, window_size * 2)

        self.tau_min = max(2, int(self.sr / MAX_GUITAR_HZ))
        self.tau_max = min(self.half_w - 2, int(self.sr / MIN_GUITAR_HZ))

        # Janela Hann para o chromagrama, análise espectral e RMS passa-faixa (Parseval)
        self.hann = np.hanning(self.window_size).astype(np.float64)
        self._hann_energy = float(np.sum(self.hann * self.hann))

        # Cache da máscara passa-faixa do violão (75 Hz - 2600 Hz)
        self._bp_fft_size: int = 0
        self._bp_mask: Optional[np.ndarray] = None

        # Pré-computa bins da banda do violão (76 Hz – 2600 Hz) para RMS via Parseval
        freqs = np.fft.rfftfreq(self.fft_chroma_size, d=1.0 / self.sr)
        self._guitar_band_bins = np.where((freqs >= 76.0) & (freqs <= 2600.0))[0]

        # Pré-computa matriz de projeção FFT -> 12 Pitch Classes (Chromagrama)
        valid_mask = (freqs >= 75.0) & (freqs <= 1650.0)
        self._valid_bins = np.where(valid_mask)[0]
        valid_freqs = freqs[self._valid_bins]
        # Bins dos harmônicos superiores (450-2400Hz): caem rápido na sustentação e dão pico nítido
        # em cada novo toque/dedilhado mesmo quando a corda grave anterior ainda está vibrando!
        self._upper_bins = np.where((freqs >= 450.0) & (freqs <= 2400.0))[0]
        self._prev_upper_mags: Optional[np.ndarray] = None

        # MIDI contínuo de cada bin válido
        midi_bins = 69.0 + 12.0 * np.log2(valid_freqs / 440.0)
        pc_float = np.mod(midi_bins, 12.0)

        # Matriz (12, num_valid_bins) com kernel gaussiano suave (sigma = 0.28 semitom)
        sigma = 0.28
        proj = np.zeros((12, len(self._valid_bins)), dtype=np.float64)
        # Peso suave por frequência: valoriza a região fundamental do violão (80Hz - 750Hz)
        freq_weight = np.where(
            valid_freqs <= 680.0,
            1.0,
            np.exp(-((valid_freqs - 680.0) / 550.0) ** 2),
        )
        for pc in range(12):
            diff = np.abs(pc_float - pc)
            diff = np.minimum(diff, 12.0 - diff)
            proj[pc] = np.exp(-0.5 * (diff / sigma) ** 2) * freq_weight

        self._chroma_proj = proj

        # Pré-computa máscaras de pertencimento para penalização de notas fora do acorde
        self._chord_in_mask: Dict[str, np.ndarray] = {}
        self._chord_out_mask: Dict[str, np.ndarray] = {}
        for cid, cdef in CHORDS.items():
            in_m = np.zeros(12, dtype=np.float64)
            for pc in cdef.pitch_classes:
                in_m[pc] = 1.0
            self._chord_in_mask[cid] = in_m
            self._chord_out_mask[cid] = 1.0 - in_m

        # Pré-computa tabelas de bins harmônicos (1º..5º harmônico) para as notas do violão (MIDI 40..79)
        self._fft_bin_hz = self.sr / float(self.fft_chroma_size)
        self._max_fft_bin = self.fft_chroma_size // 2
        self._note_harm_bins: Dict[int, list] = {}
        for midi in range(40, 80):
            f0 = midi_to_freq(midi)
            h_list = []
            for k in range(1, 6):
                fk = f0 * k
                if fk > 2400.0:
                    break
                b_idx = int(round(fk / self._fft_bin_hz))
                if 2 <= b_idx <= self._max_fft_bin - 3:
                    h_list.append((k, b_idx))
            self._note_harm_bins[midi] = h_list

        # Estado temporal para detecção de ataque (pluck), estabilidade de acorde e piso adaptativo
        self._prev_rms: float = 0.0
        self._prev_mags: Optional[np.ndarray] = None
        self._prev_chroma: Optional[np.ndarray] = None
        self._ambient_floor: float = 0.0
        self._was_active: bool = False
        self._frame_counter: int = 0

    def reset_state(self) -> None:
        """Reseta o histórico temporal (útil ao trocar microfone ou calibrar)."""
        self._prev_rms = 0.0
        self._prev_mags = None
        self._prev_upper_mags = None
        self._prev_chroma = None
        self._ambient_floor = 0.0
        self._was_active = False

    def bandpass_guitar(self, samples: np.ndarray) -> np.ndarray:
        """Filtro passa-faixa zero-phase (75 Hz – 2600 Hz) com compensação suave de graves (3 cordas grossas)."""
        x = np.asarray(samples, dtype=np.float64)
        n = len(x)
        if n < 64:
            return x - (float(np.mean(x)) if n > 0 else 0.0)
        x = x - float(np.mean(x))

        # Reflexão simétrica + taper suave nas pontas externas da extensão elimina wrap-around sem DC offset
        pad = min(1024, n // 2)
        padded = np.pad(x, (pad, pad), mode="reflect")
        taper_len = pad // 2
        if taper_len > 1:
            taper = 0.5 - 0.5 * np.cos(np.pi * np.linspace(0.0, 1.0, taper_len))
            padded[:taper_len] *= taper
            padded[-taper_len:] *= taper[::-1]

        n_fft = len(padded)
        if n_fft != self._bp_fft_size or self._bp_mask is None:
            freqs = np.fft.rfftfreq(n_fft, d=1.0 / self.sr)
            # Transição suave em cosseno: corta hum 50/60Hz (<=68Hz) e mantém E2 (82.4Hz) intacto
            hp = np.clip((freqs - 68.0) / (77.0 - 68.0), 0.0, 1.0)
            hp = 0.5 - 0.5 * np.cos(np.pi * hp)
            lp = np.clip((3000.0 - freqs) / (3000.0 - 2400.0), 0.0, 1.0)
            lp = 0.5 - 0.5 * np.cos(np.pi * lp)
            # Compensação de microfone USB/notebook nas 3 cordas grossas (77-210Hz): +5dB suave
            bass_t = np.clip((255.0 - freqs) / (255.0 - 165.0), 0.0, 1.0)
            bass_shelf = 1.0 + 0.85 * (0.5 - 0.5 * np.cos(np.pi * bass_t))
            self._bp_mask = hp * lp * bass_shelf
            self._bp_fft_size = n_fft

        spec = np.fft.rfft(padded, n=n_fft)
        filtered = np.fft.irfft(spec * self._bp_mask, n=n_fft)
        return filtered[pad : pad + n]

    def _spectral_energy_near(self, full_spectrum: np.ndarray, freq_hz: float) -> float:
        """Retorna o pico de magnitude FFT próximo a `freq_hz` (±1 bin)."""
        if freq_hz <= 0.0:
            return 0.0
        b = int(round(freq_hz / self._fft_bin_hz))
        lo = max(1, b - 1)
        hi = min(len(full_spectrum), b + 2)
        if lo >= hi:
            return 0.0
        return float(np.max(full_spectrum[lo:hi]))

    def detect_pitch_yin(
        self,
        samples: np.ndarray,
        threshold: float = 0.16,
        full_spectrum: Optional[np.ndarray] = None,
    ) -> Tuple[float, float]:
        """Executa o algoritmo YIN acelerado via FFT com correção de oitava para as 3 cordas graves."""
        x = np.asarray(samples, dtype=np.float64)
        if len(x) < self.window_size:
            return 0.0, 0.0
        x = x[-self.window_size :]
        x = x - np.mean(x)

        W = self.half_w
        a = x[:W]
        fft_a = np.fft.rfft(a, n=self.fft_yin_size)
        fft_x = np.fft.rfft(x, n=self.fft_yin_size)
        corr = np.fft.irfft(np.conj(fft_a) * fft_x, n=self.fft_yin_size)[:W]

        sq = x * x
        cs = np.concatenate(([0.0], np.cumsum(sq)))
        energy_0 = cs[W]
        energy_tau = cs[W : 2 * W] - cs[:W]

        diff = np.maximum(0.0, energy_0 + energy_tau - 2.0 * corr)
        diff[0] = 0.0

        cumsum_diff = np.cumsum(diff)
        taus = np.arange(1, W, dtype=np.float64)
        cmndf = np.ones(W, dtype=np.float64)
        denom = cumsum_diff[1:]
        safe = denom > 1e-12
        cmndf[1:][safe] = diff[1:][safe] * taus[safe] / denom[safe]

        search = cmndf[self.tau_min : self.tau_max]
        if len(search) < 3:
            return 0.0, 0.0

        tau_idx = -1
        below = np.where(search < threshold)[0]
        if len(below) > 0:
            idx = int(below[0])
            while idx + 1 < len(search) and search[idx + 1] < search[idx]:
                idx += 1
            tau_idx = self.tau_min + idx
        else:
            idx = int(np.argmin(search))
            if search[idx] < 0.32:
                tau_idx = self.tau_min + idx

        if tau_idx <= 0:
            return 0.0, 0.0

        # Correção de oitava (Sub-harmônico) para as 3 cordas mais grossas (6ª E2, 5ª A2, 4ª D3):
        # Quando o microfone atenua a fundamental e destaca o 2º harmônico (2*f0), o YIN cai em tau/2!
        # Verificamos se 2*tau também possui vale forte na CMNDF E energia real em f0 ou 3*f0 (harmônico ímpar!).
        best_cmndf = float(cmndf[tau_idx])
        cand_double = tau_idx * 2
        if cand_double <= self.tau_max - 3:
            lo = max(self.tau_min, cand_double - 6)
            hi = min(self.tau_max, cand_double + 7)
            sub_idx = lo + int(np.argmin(cmndf[lo:hi]))
            sub_val = float(cmndf[sub_idx])
            if sub_val <= max(0.26, best_cmndf + 0.14):
                sub_freq = self.sr / float(sub_idx)
                if MIN_GUITAR_HZ <= sub_freq <= 220.0:
                    should_snap = sub_val <= best_cmndf * 1.25 + 0.03
                    if not should_snap and full_spectrum is not None:
                        e1 = self._spectral_energy_near(full_spectrum, sub_freq)
                        e2 = self._spectral_energy_near(full_spectrum, sub_freq * 2.0) + 1e-9
                        e3 = self._spectral_energy_near(full_spectrum, sub_freq * 3.0)
                        # Uma nota uma oitava acima (2*f0) NÃO tem energia em f0 nem em 3*f0!
                        if (e1 / e2) >= 0.07 or (e3 / e2) >= 0.12:
                            should_snap = True
                    elif should_snap and full_spectrum is not None:
                        # Só confirma o snap se existir pelo menos traço de f0 ou 3*f0 (evita derrubar E3 puro p/ E2!)
                        e1 = self._spectral_energy_near(full_spectrum, sub_freq)
                        e2 = self._spectral_energy_near(full_spectrum, sub_freq * 2.0) + 1e-9
                        e3 = self._spectral_energy_near(full_spectrum, sub_freq * 3.0)
                        if (e1 / e2) < 0.04 and (e3 / e2) < 0.07:
                            should_snap = False
                    if should_snap:
                        tau_idx = sub_idx
                        best_cmndf = min(best_cmndf, sub_val)

        better_tau = float(tau_idx)
        if 1 <= tau_idx < W - 1:
            y0, y1, y2 = cmndf[tau_idx - 1], cmndf[tau_idx], cmndf[tau_idx + 1]
            denom_p = 2.0 * (2.0 * y1 - y2 - y0)
            if abs(denom_p) > 1e-12:
                delta = (y2 - y0) / denom_p
                if abs(delta) <= 1.0:
                    better_tau = tau_idx + delta

        freq = self.sr / better_tau
        confidence = float(np.clip(1.0 - min(float(cmndf[tau_idx]), best_cmndf), 0.0, 1.0))
        if not (MIN_GUITAR_HZ <= freq <= MAX_GUITAR_HZ):
            return 0.0, 0.0
        return freq, confidence

    def _harmonic_comb_score_for_freq(
        self,
        full_spectrum: np.ndarray,
        freq_hz: float,
        global_peak: float,
        is_bass: bool,
    ) -> float:
        """Mede a presença harmônica nítida (0..1) na FFT para uma frequência alvo exata em Hz."""
        n_spec = len(full_spectrum)
        if freq_hz <= 0.0 or global_peak < 1e-9 or n_spec < 64:
            return 0.0

        weights = {1: 0.90, 2: 1.20, 3: 1.10, 4: 0.85, 5: 0.65} if is_bass else {1: 1.35, 2: 1.00, 3: 0.70, 4: 0.50, 5: 0.35}
        w_sum = 0.0
        acc = 0.0
        active_harmonics = 0
        odd_ok = False

        for k in range(1, 6):
            fk = freq_hz * k
            if fk > 2400.0:
                break
            b = int(round(fk / self._fft_bin_hz))
            if not (2 <= b <= self._max_fft_bin - 3):
                continue
            w = weights.get(k, 0.5)
            w_sum += w
            peak = float(np.max(full_spectrum[b - 1 : b + 2]))
            left_bg = full_spectrum[max(1, b - 4) : max(2, b - 1)]
            right_bg = full_spectrum[min(n_spec - 2, b + 2) : min(n_spec, b + 5)]
            local_bg = 0.5 * (float(np.mean(left_bg)) + float(np.mean(right_bg))) + 1e-9

            rel_peak = peak / global_peak
            prom = peak / local_bg
            if prom >= 2.1 and rel_peak >= 0.065:
                h_score = min(1.0, (prom - 1.5) / 5.5) * min(1.0, rel_peak / 0.28)
                acc += w * h_score
                active_harmonics += 1
                if k in (1, 3):
                    odd_ok = True

        if w_sum <= 0.0:
            return 0.0
        raw_score = acc / w_sum
        if is_bass:
            if active_harmonics >= 2 and odd_ok:
                return float(np.clip(raw_score * 1.25, 0.0, 1.0))
            return 0.0
        if active_harmonics >= 2 or (active_harmonics == 1 and odd_ok and raw_score >= 0.45):
            return float(np.clip(raw_score * 1.15, 0.0, 1.0))
        return 0.0

    def compute_open_string_harmonic_scores(
        self,
        full_spectrum: np.ndarray,
        calibrated_string_hz: Optional[Sequence[float]] = None,
    ) -> Tuple[List[float], List[float]]:
        """Calcula o score harmônico exato das 6 cordas soltas (usando o Hz calibrado do usuário!)."""
        n_spec = len(full_spectrum)
        if n_spec < 64:
            return [0.0] * 6, [0.0] * 6
        band = full_spectrum[self._guitar_band_bins]
        global_peak = float(np.max(band)) if len(band) > 0 else 0.0
        if global_peak < 1e-9:
            return [0.0] * 6, [0.0] * 6

        scores = [0.0] * 6
        nbr_max = [0.0] * 6
        semi = 2.0 ** (1.0 / 12.0)
        for s_idx in range(6):
            cal_hz = 0.0
            if calibrated_string_hz is not None and s_idx < len(calibrated_string_hz):
                cand = float(calibrated_string_hz[s_idx])
                if 55.0 <= cand <= 500.0:
                    cal_hz = cand
            hz = cal_hz if cal_hz > 0.0 else midi_to_freq(STRING_OPEN_MIDI[s_idx])
            is_bass = s_idx <= 2
            scores[s_idx] = self._harmonic_comb_score_for_freq(full_spectrum, hz, global_peak, is_bass)
            lo_s = self._harmonic_comb_score_for_freq(full_spectrum, hz / semi, global_peak, is_bass)
            hi_s = self._harmonic_comb_score_for_freq(full_spectrum, hz * semi, global_peak, is_bass)
            nbr_max[s_idx] = max(lo_s, hi_s)
        return scores, nbr_max

    def compute_note_harmonic_scores(
        self,
        full_spectrum: np.ndarray,
        tuning_ratio: float = 1.0,
    ) -> Dict[int, float]:
        """Calcula a presença harmônica nítida (0..1) de cada nota MIDI (40..79) na FFT de 8192 pts.

        Resolve dois desafios clássicos nas 3 cordas grossas (6ª E2, 5ª A2, 4ª D3):
        1. Fundamental atenuada por microfone USB/notebook (usa 2º, 3º, 4º e 5º harmônicos juntos).
        2. Outra corda grave ainda soando ao fundo enquanto o aluno dedilha a próxima nota!
        """
        n_spec = len(full_spectrum)
        if n_spec < 64:
            return {}
        band = full_spectrum[self._guitar_band_bins]
        global_peak = float(np.max(band)) if len(band) > 0 else 0.0
        if global_peak < 1e-9:
            return {}

        scores: Dict[int, float] = {}
        use_shift = abs(tuning_ratio - 1.0) > 0.004
        for midi in range(40, 80):
            f0 = midi_to_freq(midi) * (tuning_ratio if use_shift else 1.0)
            scores[midi] = self._harmonic_comb_score_for_freq(full_spectrum, f0, global_peak, is_bass=(midi <= 54))
        return scores

    def _compute_spectrum_features(self, samples: np.ndarray) -> Tuple[np.ndarray, np.ndarray, float, float, float]:
        """Calcula (full_spectrum, mags_valid, tonality, spectral_flux, band_rms) em uma única FFT."""
        x = np.asarray(samples, dtype=np.float64)
        if len(x) < self.window_size:
            return (
                np.zeros(self.fft_chroma_size // 2 + 1, dtype=np.float64),
                np.zeros(len(self._valid_bins), dtype=np.float64),
                0.0,
                0.0,
                0.0,
            )
        x = x[-self.window_size :]
        xw = (x - np.mean(x)) * self.hann

        spectrum = np.abs(np.fft.rfft(xw, n=self.fft_chroma_size))
        band_spec = spectrum[self._guitar_band_bins]
        # Teorema de Parseval: RMS exato estritamente dentro da faixa 76 Hz – 2600 Hz (rejeita 60Hz e >3kHz!)
        band_rms = float(
            np.sqrt(2.0 * float(np.sum(band_spec * band_spec)) / (self.fft_chroma_size * self._hann_energy))
        )

        mags = spectrum[self._valid_bins]

        max_mag = float(np.max(mags))
        if max_mag < 1e-9:
            return spectrum, mags, 0.0, 0.0, band_rms

        # 1. Tonalidade / Musicalidade (rejeita ruído de banda larga, vento, batida seca, cliques)
        power = mags * mags + 1e-18
        geo_mean = float(np.exp(np.mean(np.log(power))))
        arith_mean = float(np.mean(power))
        sfm = geo_mean / (arith_mean + 1e-18)
        peak_ratio = max_mag / (float(np.mean(mags)) + 1e-9)

        sfm_score = float(np.clip(1.0 - (sfm / 0.34), 0.0, 1.0))
        crest_score = float(np.clip((peak_ratio - 4.5) / 7.5, 0.0, 1.0))
        tonality = float(np.clip(0.55 * sfm_score + 0.45 * crest_score, 0.0, 1.0))

        # 2. Fluxo Espectral positivo (detecta novo toque mesmo sobre cordas ainda soando)
        if self._prev_mags is not None and len(self._prev_mags) == len(mags):
            pos_diff = np.maximum(0.0, mags - self._prev_mags)
            flux = float(np.sum(pos_diff) / (float(np.sum(mags)) + 1e-9))
        else:
            flux = 1.0  # Primeiro frame ativo conta como novo ataque

        return spectrum, mags, tonality, flux, band_rms

    def compute_chroma_from_mags(self, mags: np.ndarray) -> np.ndarray:
        """Projeta magnitudes válidas no Chromagrama (12 pitch classes C..B)."""
        max_mag = float(np.max(mags)) if len(mags) > 0 else 0.0
        if max_mag < 1e-9:
            return np.zeros(12, dtype=np.float64)

        mags_norm = mags / max_mag
        mags_clean = np.where(mags_norm > 0.06, mags_norm ** 1.15, 0.0)

        chroma = self._chroma_proj @ mags_clean
        norm = float(np.linalg.norm(chroma))
        if norm > 1e-9:
            chroma /= norm
        return chroma

    def compute_chroma(self, samples: np.ndarray) -> np.ndarray:
        """Calcula o vetor Chromagrama (12 pitch classes C..B) normalizado."""
        _, mags, _, _, _ = self._compute_spectrum_features(samples)
        return self.compute_chroma_from_mags(mags)

    def identify_chords(
        self,
        chroma: np.ndarray,
        note_scores: Optional[Dict[int, float]] = None,
    ) -> ChordIdentificationResult:
        """Identifica o acorde com alta precisão combinando Chromagrama, Pente Harmônico e `pychord`."""
        return identify_chords_with_pychord(
            chroma=chroma,
            chord_defs=CHORDS,
            chord_templates=CHORD_TEMPLATES,
            chord_out_masks=self._chord_out_mask,
            note_scores=note_scores,
        )

    def match_chords(
        self,
        chroma: np.ndarray,
        note_scores: Optional[Dict[int, float]] = None,
    ) -> Tuple[Optional[str], float, Dict[str, float]]:
        """Compara o chromagrama (+ pente harmônico e `pychord`) contra os acordes da biblioteca."""
        ident = self.identify_chords(chroma, note_scores=note_scores)
        return ident.best_chord, ident.best_chord_score, ident.chord_scores

    def analyze(
        self,
        samples: np.ndarray,
        noise_gate: float = 0.025,
        gain: float = 1.0,
        calibrated_floor: float = 0.0,
        calibrated_string_hz: Optional[Sequence[float]] = None,
        extra_gate: float = 0.0,
    ) -> AudioAnalysis:
        """Executa análise completa com filtragem de banda do violão, tonalidade e detector de toque."""
        self._frame_counter += 1
        x_raw = np.asarray(samples, dtype=np.float64) * gain
        if len(x_raw) == 0:
            return AudioAnalysis(frame_id=self._frame_counter)

        raw_recent = x_raw[-1024:] if len(x_raw) >= 1024 else x_raw
        raw_rms = float(np.sqrt(np.mean(raw_recent * raw_recent)))

        # 1. Análise espectral na janela Hann: RMS exato na banda do violão (76-2600Hz) + tonalidade + fluxo
        full_spectrum, mags, tonality, flux, band_rms = self._compute_spectrum_features(x_raw)

        # Se a janela for menor que ANALYSIS_WINDOW, cai para RMS temporal filtrado
        if len(x_raw) < self.window_size:
            x_filt = self.bandpass_guitar(x_raw)
            band_rms = float(np.sqrt(np.mean(x_filt * x_filt)))

        # Gate efetivo considera o controle manual + calibração + piso adaptativo de ruído
        # O piso adaptativo (ruído ambiente aprendido) NUNCA pode passar de 1.6x o gate do usuário:
        # antes ele subia com batidas/ruído e "trancava" o gate, e o violão parava de ser ouvido
        # até haver um silêncio longo (principal causa de "funciona, mas nem sempre").
        adaptive_floor = min(
            self._ambient_floor * 1.80,
            max(noise_gate * 1.6, calibrated_floor * 2.2),
        )
        effective_gate = max(
            noise_gate,
            calibrated_floor * 2.2,
            adaptive_floor,
            extra_gate,   # vazamento da bateria/guia pelo alto-falante (medido pelo AudioEngine)
        )

        onset = max(0.0, band_rms - self._prev_rms)
        is_active = band_rms >= effective_gate

        result = AudioAnalysis(
            rms=band_rms,
            raw_rms=raw_rms,
            effective_gate=effective_gate,
            is_active=is_active,
            tonality=tonality,
            spectral_flux=flux,
            onset_strength=onset,
            frame_id=self._frame_counter,
        )

        if not is_active:
            if self._ambient_floor <= 0.0:
                self._ambient_floor = band_rms
            elif band_rms < self._ambient_floor:
                self._ambient_floor = 0.88 * self._ambient_floor + 0.12 * band_rms
            else:
                self._ambient_floor = min(0.08, 0.985 * self._ambient_floor + 0.015 * band_rms)
            self._prev_rms = 0.55 * self._prev_rms + 0.45 * band_rms
            self._prev_mags = None
            self._prev_upper_mags = None
            self._prev_chroma = None
            self._was_active = False
            return result

        # 2. Filtro de musicalidade (rejeita ruído branco, ventilador, respiração, batida seca)
        is_musical = tonality >= 0.30
        result.is_musical = is_musical

        if not is_musical:
            if tonality < 0.20:
                self._ambient_floor = min(0.09, 0.97 * self._ambient_floor + 0.03 * band_rms)
            self._prev_rms = 0.60 * self._prev_rms + 0.40 * band_rms
            self._prev_mags = mags
            self._prev_upper_mags = full_spectrum[self._upper_bins] if len(full_spectrum) > 0 else None
            self._prev_chroma = None
            self._was_active = False
            return result

        # 3. Sinal filtrado no tempo (com leve reforço de graves nas 3 cordas grossas)
        x = self.bandpass_guitar(x_raw)
        # Mede rapidez do ataque em blocos de 11.6ms (agudas) E 23.2ms (ideais para E2=82Hz, A2=110Hz, D3=147Hz!)
        max_step_ratio = 1.0
        short_ratio = 1.0
        if len(x) >= 2048:
            blocks = x[-2048:].reshape(4, 512)
            b_rms = np.sqrt(np.mean(blocks * blocks, axis=1))
            ratios = b_rms[1:] / (b_rms[:-1] + max(0.004, effective_gate * 0.22))
            max_step_ratio = float(np.max(ratios))
            r_prev = float(np.sqrt(np.mean(x[-2048:-1024] ** 2)))
            r_now = float(np.sqrt(np.mean(x[-1024:] ** 2)))
            short_ratio = r_now / (r_prev + max(0.004, effective_gate * 0.22))
        result.attack_sharpness = max(max_step_ratio, short_ratio)

        # Fluxo dos harmônicos superiores (450-2400Hz): detecta re-toque na MESMA corda já vibrando!
        upper_mags = full_spectrum[self._upper_bins] if len(full_spectrum) > 0 else np.zeros(0)
        upper_flux = 0.0
        upper_energy_ratio = 1.0
        if len(upper_mags) > 0 and self._prev_upper_mags is not None and len(self._prev_upper_mags) == len(upper_mags):
            u_pos = np.maximum(0.0, upper_mags - self._prev_upper_mags)
            u_sum = float(np.sum(upper_mags)) + 1e-9
            u_prev_sum = float(np.sum(self._prev_upper_mags)) + 1e-9
            upper_flux = float(np.sum(u_pos) / u_sum)
            upper_energy_ratio = u_sum / u_prev_sum

        # Detector de ataque / toque (pluck de corda grave/aguda, re-toque repetido ou batida de acorde)
        silence_to_active = not self._was_active
        amp_attack = (
            silence_to_active
            or band_rms > max(self._prev_rms * 1.36, self._prev_rms + max(0.008, effective_gate * 0.30))
            or (short_ratio >= 1.52 and band_rms >= effective_gate * 1.02)
            or (max_step_ratio >= 1.80 and band_rms >= effective_gate * 1.05)
        )
        flux_attack = (
            (flux >= 0.22 or upper_flux >= 0.28 or upper_energy_ratio >= 1.38)
            and band_rms >= effective_gate * 1.02
        )
        result.onset_detected = bool(amp_attack or flux_attack)

        # Atualiza estado temporal
        self._prev_rms = 0.62 * self._prev_rms + 0.38 * band_rms
        self._prev_mags = mags
        self._prev_upper_mags = upper_mags if len(upper_mags) > 0 else None
        self._was_active = True

        # 4. Pitch monofônico (YIN com correção de oitava nas cordas graves)
        freq, conf = self.detect_pitch_yin(x, full_spectrum=full_spectrum)
        if freq > 0 and conf >= 0.62:
            midi, name_en, name_pt, cents = freq_to_note_info(freq)
            result.freq = freq
            result.midi = midi
            result.note_name = name_en
            result.note_pt = name_pt
            result.cents = cents
            result.pitch_confidence = conf

        # 5. Pente harmônico por nota MIDI + exato para as 6 cordas soltas calibradas!
        tuning_ratio = 1.0
        if calibrated_string_hz is not None:
            ratios = []
            for s_idx, hz in enumerate(calibrated_string_hz[:6]):
                if 55.0 <= float(hz) <= 500.0:
                    ratios.append(float(hz) / midi_to_freq(STRING_OPEN_MIDI[s_idx]))
            if ratios:
                tuning_ratio = float(np.median(ratios))
        result.note_scores = self.compute_note_harmonic_scores(full_spectrum, tuning_ratio=tuning_ratio)
        os_scores, os_nbrs = self.compute_open_string_harmonic_scores(
            full_spectrum, calibrated_string_hz=calibrated_string_hz
        )
        result.open_string_scores = os_scores
        result.open_string_neighbor_max = os_nbrs

        # 6. Chromagrama, estabilidade de acorde e matching polifônico
        chroma = self.compute_chroma_from_mags(mags)
        if self._prev_chroma is not None:
            result.chroma_stability = float(np.clip(np.dot(chroma, self._prev_chroma), 0.0, 1.0))
        else:
            result.chroma_stability = 0.0
        self._prev_chroma = chroma

        ident = self.identify_chords(chroma, note_scores=result.note_scores)
        result.chroma = chroma
        result.best_chord = ident.best_chord
        result.best_chord_score = ident.best_chord_score
        result.chord_scores = ident.chord_scores
        result.pychord_best = ident.pychord_best
        result.pychord_chords = ident.pychord_chords
        result.detected_notes = ident.detected_notes
        result.bass_note = ident.bass_note
        return result
