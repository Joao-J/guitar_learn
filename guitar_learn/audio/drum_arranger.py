"""Arranjador de bateria adaptativo: monta o acompanhamento a partir do próprio chart da música.

Por que isto existe
-------------------
Antes, a bateria era UM compasso fixo por gênero repetido do início ao fim. Em músicas importadas
(sem nomes de seção) a energia era sempre "verso", então toda música soava igual.

Agora cada música ganha um plano próprio, calculado uma única vez ao iniciar a partida:

* **Dinâmica por compasso** - usa os nomes de seção quando existem (INTRO/VERSO/REFRÃO...) e, quando
  não existem, deduz a forma pela repetição das frases (frase que volta = energia sobe) e pela
  densidade de notas/acordes.
* **Segue o chart** - bumbo nas trocas de acorde e nas notas graves; sem eventos (pausas) a bateria
  abre espaço; o último compasso fecha com prato.
* **Variações** - compassos A/B, viradas pequenas a cada 4 compassos e grandes a cada 8 (sorteadas
  de forma determinística por música), rufo de caixa antes de entrar o refrão, prato na entrada de seção.
* **Humanização** - volume levemente diferente a cada batida (determinístico: a mesma música soa
  igual toda vez que você tocar, o que ajuda a decorar).

O "feeling" de cada gênero continua vindo de `grooves.py`; o arranjador só decide *o que muda*.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

from guitar_learn.audio.grooves import (
    _GROOVES_44,
    _GROOVES_68,
    DrumHit,
    classify_section_energy,
    get_groove_hits,
)

ENERGY_BASE = {"intro": 0.22, "verse": 0.50, "bridge": 0.66, "chorus": 0.88, "outro": 0.26}
MAX_DRUM_VOLUME = 0.30

# Viradas de 4/4 (grade de 16 semicolcheias). Cada modelo é um dict {passo: (instrumento, volume)}
_FILLS_44: List[Dict[int, DrumHit]] = [
    {8: ("snare", 0.10), 10: ("tom", 0.12), 12: ("tom", 0.13), 14: ("snare", 0.15), 15: ("snare", 0.17)},
    {12: ("snare", 0.12), 13: ("snare", 0.13), 14: ("snare", 0.15), 15: ("tom", 0.17)},
    {10: ("tom", 0.12), 11: ("tom", 0.12), 12: ("snare", 0.14), 13: ("tom", 0.14), 14: ("tom", 0.15), 15: ("snare", 0.17)},
    {s: ("snare", 0.07 + 0.015 * (s - 8)) for s in range(8, 16)},   # rufo de caixa crescente
]
_FILLS_68: List[Dict[int, DrumHit]] = [
    {12: ("snare", 0.11), 16: ("tom", 0.13), 20: ("tom", 0.14), 22: ("snare", 0.16), 23: ("snare", 0.17)},
    {16: ("snare", 0.12), 18: ("snare", 0.13), 20: ("snare", 0.15), 22: ("tom", 0.16), 23: ("tom", 0.17)},
]
_SMALL_FILL_44: Dict[int, DrumHit] = {14: ("tom", 0.13), 15: ("snare", 0.11)}
_SMALL_FILL_68: Dict[int, DrumHit] = {20: ("tom", 0.12), 22: ("snare", 0.11), 23: ("snare", 0.11)}

# Pequenas variações que entram nos compassos "B" (ímpares), sorteadas por música/compasso
_PICKUPS_44: List[Dict[int, DrumHit]] = [
    {10: ("kick", 0.14)},
    {11: ("kick", 0.12)},
    {6: ("kick", 0.13)},
    {14: ("kick", 0.12), 7: ("snare", 0.04)},
    {7: ("snare", 0.045), 15: ("snare", 0.045)},   # notas fantasma
    {},
]


@dataclass
class BarInfo:
    index: int
    has_events: bool = False
    density: int = 0
    chord_change_steps: List[int] = field(default_factory=list)
    bass_steps: List[int] = field(default_factory=list)
    high_offbeat_steps: List[int] = field(default_factory=list)
    section_start_steps: List[int] = field(default_factory=list)
    signature: Tuple = ()
    intensity: float = 0.5
    energy: str = "verse"
    next_jump: bool = False       # o próximo compasso é bem mais forte (pede rufo/virada)
    is_last_event_bar: bool = False
    after_gap: bool = False       # voltou de uma pausa
    section_end: bool = False     # último compasso de uma seção


def _seed_int(text: str) -> int:
    h = 2166136261
    for ch in text:
        h = ((h ^ ord(ch)) * 16777619) & 0xFFFFFFFF
    return h


class DrumPlan:
    """Plano de bateria de uma música. `hits(step)` devolve as batidas da semicolcheia `step`."""

    def __init__(self, lesson, style: Optional[str] = None) -> None:
        self.lesson = lesson
        self.style = style or getattr(lesson, "drum_style", "auto") or "auto"
        self.groove: str = getattr(lesson, "groove", "acoustic_pop")
        self.tsig: int = max(3, int(getattr(lesson, "time_sig", 4)))
        self.is_68 = self.tsig == 6
        self.steps_per_bar = self.tsig * 4
        self._seed = _seed_int(str(getattr(lesson, "id", "x")) + self.groove)
        self.bars: List[BarInfo] = []
        self.explicit_sections: bool = False
        if self.style == "auto":
            self._build()

    # ------------------------------------------------------------------ construção do plano
    def _build(self) -> None:
        events = list(getattr(self.lesson, "events", []))
        if not events:
            return
        tsig = self.tsig
        last_beat = max(e.beat + e.duration_beats for e in events)
        n_bars = int(math.ceil(last_beat / tsig)) + 1
        self.bars = [BarInfo(index=i) for i in range(n_bars)]

        # --- conteúdo de cada compasso
        prev_chord: Optional[str] = None
        sig_parts: List[List[Tuple]] = [[] for _ in range(n_bars)]
        for ev in sorted(events, key=lambda e: e.beat):
            b = min(n_bars - 1, max(0, int(ev.beat // tsig)))
            step = int(round((ev.beat - b * tsig) * 4))
            step = min(self.steps_per_bar - 1, max(0, step))
            bar = self.bars[b]
            bar.has_events = True
            bar.density += 1
            if ev.kind == "chord":
                if ev.chord_id != prev_chord:
                    bar.chord_change_steps.append(step)
                prev_chord = ev.chord_id
                sig_parts[b].append((step, "c", ev.chord_id))
            else:
                if ev.string_idx <= 2:
                    bar.bass_steps.append(step)
                elif step % 4 == 2:
                    bar.high_offbeat_steps.append(step)
                sig_parts[b].append((step, "n", ev.string_idx, ev.fret))
            if ev.section:
                bar.section_start_steps.append(step)
        for b, bar in enumerate(self.bars):
            bar.signature = tuple(sig_parts[b])
            # Evita bumbo "nervoso": só semicolcheias pares, no máximo 2 extras por compasso
            bar.bass_steps = sorted({s for s in bar.bass_steps if s % 2 == 0 and s != 0})[:2]
            bar.chord_change_steps = sorted(set(bar.chord_change_steps))[:3]

        # --- forma da música: seções explícitas ou deduzidas
        sec_timeline = [(e.beat, e.section) for e in sorted(events, key=lambda e: e.beat) if e.section]
        self.explicit_sections = len(sec_timeline) >= 2
        if self.explicit_sections:
            self._intensity_from_sections(sec_timeline)
        else:
            self._intensity_from_structure()

        # --- tiers, saltos de energia, pausas e fim
        for b, bar in enumerate(self.bars):
            bar.energy = "intro" if bar.intensity < 0.34 else ("verse" if bar.intensity < 0.64 else "chorus")
        for b in range(len(self.bars) - 1):
            cur, nxt = self.bars[b], self.bars[b + 1]
            cur.next_jump = (nxt.intensity - cur.intensity) >= 0.2 and nxt.has_events
            if self.explicit_sections and nxt.section_start_steps and 0 in nxt.section_start_steps:
                cur.section_end = True
        gap = False
        for bar in self.bars:
            if not bar.has_events:
                gap = True
            else:
                bar.after_gap = gap and bar.index > 0
                gap = False
        last_with_events = max((b.index for b in self.bars if b.has_events), default=0)
        self.bars[last_with_events].is_last_event_bar = True

    def _bar_section_name(self, bar_idx: int, timeline: List[Tuple[float, str]]) -> str:
        beat = bar_idx * self.tsig
        name = ""
        for sec_beat, sec_name in timeline:
            if sec_beat <= beat + 1e-4:
                name = sec_name
            else:
                break
        return name

    def _intensity_from_sections(self, timeline: List[Tuple[float, str]]) -> None:
        mode = getattr(self.lesson, "mode", "mixed")
        run = 0
        prev_name = None
        for bar in self.bars:
            name = self._bar_section_name(bar.index, timeline)
            if name != prev_name:
                run = 0
                prev_name = name
            energy = classify_section_energy(name, mode=mode)
            base = ENERGY_BASE.get(energy, 0.5)
            # Dentro da mesma seção a energia cresce um pouco a cada compasso (sensação de "build")
            bar.intensity = min(0.97, base + min(run, 4) * 0.035)
            run += 1
        # Densidade relativa ajusta o quanto a seção "aperta"
        self._apply_density_bias()

    def _intensity_from_structure(self) -> None:
        """Sem nomes de seção: deduz a forma por repetição de frases e densidade."""
        n = len(self.bars)
        phrase_len = 4 if n >= 16 else 2
        phrase_sigs: List[Tuple] = []
        for p in range(int(math.ceil(n / phrase_len))):
            chunk = self.bars[p * phrase_len : (p + 1) * phrase_len]
            phrase_sigs.append(tuple(b.signature for b in chunk))
        seen: Dict[Tuple, int] = {}
        n_phrases = len(phrase_sigs)
        for p, sig in enumerate(phrase_sigs):
            rep = seen.get(sig, 0)
            seen[sig] = rep + 1
            if p == 0:
                base = 0.30
            elif p == 1:
                base = 0.46
            else:
                base = 0.48 + 0.11 * min(rep, 3)
            # A reta final sobe um pouco (último quarto da música)
            if p >= int(n_phrases * 0.75) and n_phrases >= 8:
                base += 0.10
            for bar in self.bars[p * phrase_len : (p + 1) * phrase_len]:
                bar.intensity = min(0.95, base)
        self._apply_density_bias()

    def _apply_density_bias(self) -> None:
        dens = sorted(b.density for b in self.bars if b.has_events)
        if not dens:
            return
        p75 = dens[int(len(dens) * 0.75)]
        p25 = dens[int(len(dens) * 0.25)]
        for bar in self.bars:
            if not bar.has_events:
                bar.intensity = max(0.15, bar.intensity - 0.25)
                continue
            if p75 > p25:
                if bar.density >= p75:
                    bar.intensity = min(0.97, bar.intensity + 0.07)
                elif bar.density <= p25:
                    bar.intensity = max(0.15, bar.intensity - 0.06)

    # ------------------------------------------------------------------ geração das batidas
    def _rng(self, *parts) -> random.Random:
        return random.Random(self._seed ^ _seed_int("|".join(str(p) for p in parts)))

    def _pattern(self, sib: int, tier: str) -> List[DrumHit]:
        g_map = _GROOVES_68.get(self.groove, _GROOVES_68["ballad_68"]) if self.is_68 else _GROOVES_44.get(
            self.groove, _GROOVES_44["acoustic_pop"]
        )
        pat = g_map.get(tier) or g_map.get("verse") or g_map.get("intro", {})
        return list(pat.get(sib, []))

    def hits(self, step: int) -> List[DrumHit]:
        if step < 0:
            return get_groove_hits(self.groove, self.tsig, step, "intro")
        if self.style == "off":
            return []
        if self.style == "classic" or not self.bars:
            return get_groove_hits(self.groove, self.tsig, step, "verse")

        bar_idx, sib = divmod(step, self.steps_per_bar)
        if bar_idx >= len(self.bars):
            return []
        bar = self.bars[bar_idx]
        out: List[DrumHit] = []
        scale = 0.78 + 0.5 * bar.intensity

        # Depois da última nota: nada (só o prato final marcado abaixo)
        if bar_idx > 0 and not bar.has_events and bar_idx > self._last_event_bar():
            return []

        # ---- compasso vazio no meio da música: só um sopro de percussão (abre espaço)
        if not bar.has_events:
            if sib == 0:
                out.append(("shaker", 0.06))
            elif sib == self.steps_per_bar // 2:
                out.append(("rim", 0.06))
            return self._finish(out, step, 0.9)

        tier = bar.energy
        out = self._pattern(sib, tier)

        # ---- partes dedilhadas muito densas: tira peso para não brigar com as notas
        if bar.density >= (6 if not self.is_68 else 8) and getattr(self.lesson, "mode", "") == "notes":
            out = [h for h in out if h[0] in ("kick", "rim", "shaker", "hat")]

        # ---- compassos "B" (ímpares): pequenas variações determinísticas
        if bar_idx % 2 == 1 and tier != "intro" and not self.is_68:
            rng = self._rng("pickup", bar_idx // 2)
            pick = _PICKUPS_44[rng.randrange(len(_PICKUPS_44))]
            if sib in pick and not any(h[0] == pick[sib][0] for h in out):
                out.append(pick[sib])
            if tier == "chorus" and sib == 14 and any(h[0] == "hat" for h in out) and rng.random() < 0.6:
                out = [h for h in out if h[0] != "hat"] + [("open_hat", 0.10)]
        elif bar_idx % 2 == 1 and tier != "intro" and self.is_68 and sib == 20:
            out.append(("kick", 0.12))

        # ---- segue o chart: bumbo nas trocas de acorde e nas notas graves
        if tier != "intro" or bar.intensity > 0.28:
            if sib in bar.chord_change_steps and sib != 0 and not any(h[0] == "kick" for h in out):
                out.append(("kick", 0.14))
            if sib in bar.bass_steps and tier != "intro" and not any(h[0] == "kick" for h in out):
                out.append(("kick", 0.11))
        if sib in bar.high_offbeat_steps and tier != "chorus" and not any(h[0] in ("shaker", "hat") for h in out):
            out.append(("shaker", 0.05))

        # ---- prato: início de seção/frase forte e volta de pausa
        if sib == 0 or sib in bar.section_start_steps:
            strong_start = (
                (sib in bar.section_start_steps and bar.energy == "chorus")
                or bar.after_gap
                or (bar_idx > 0 and bar_idx % 8 == 0 and bar.intensity >= 0.5)
                or (bar_idx > 0 and self.bars[bar_idx - 1].next_jump)
            )
            if strong_start and not any(h[0] == "crash" for h in out):
                out.append(("crash", 0.14))

        # ---- viradas e rufos
        fill = self._fill_for(bar, sib)
        if fill is not None:
            kinds_to_keep = {"kick", "hat", "shaker"}
            out = [h for h in out if h[0] in kinds_to_keep or h[0] == "crash"]
            out.append(fill)

        # ---- final da música: bumbo + prato no último compasso com eventos
        if bar.is_last_event_bar:
            if sib == 0:
                out = [("kick", 0.20), ("crash", 0.16)]
            elif sib == self.steps_per_bar // 2:
                out = [("kick", 0.12)]
            else:
                out = []
        return self._finish(out, step, scale)

    def _last_event_bar(self) -> int:
        for b in reversed(self.bars):
            if b.has_events:
                return b.index
        return 0

    def _fill_for(self, bar: BarInfo, sib: int) -> Optional[DrumHit]:
        if bar.is_last_event_bar or bar.energy == "intro" and not bar.next_jump:
            return None
        big = bar.next_jump or (bar.index % 8 == 7 and bar.intensity >= 0.5) or bar.section_end
        small = bar.index % 4 == 3 and bar.intensity >= 0.42
        if not (big or small):
            return None
        if big:
            rng = self._rng("fill", bar.index)
            table = _FILLS_68 if self.is_68 else _FILLS_44
            return table[rng.randrange(len(table))].get(sib)
        return (_SMALL_FILL_68 if self.is_68 else _SMALL_FILL_44).get(sib)

    def _finish(self, hits: List[DrumHit], step: int, scale: float) -> List[DrumHit]:
        """Humaniza o volume (determinístico) e limita para não saturar nem vazar no microfone."""
        if not hits:
            return hits
        rng = self._rng("vel", step)
        result: List[DrumHit] = []
        for kind, vol in hits:
            jitter = 0.90 + 0.20 * rng.random()
            result.append((kind, float(min(MAX_DRUM_VOLUME, max(0.02, vol * scale * jitter)))))
        return result

    # ------------------------------------------------------------------ diagnóstico / testes
    def describe(self) -> List[str]:
        """Resumo textual (compasso -> energia/intensidade), útil no editor e nos testes."""
        return [
            f"c{b.index + 1}: {b.energy:<6} {b.intensity:.2f}{' fill' if b.next_jump else ''}"
            for b in self.bars
        ]


def build_drum_plan(lesson, style: Optional[str] = None) -> DrumPlan:
    return DrumPlan(lesson, style=style)
