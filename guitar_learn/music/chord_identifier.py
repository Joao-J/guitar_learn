"""Identificação precisa de acordes usando a biblioteca `pychord` (teoria musical + fusão acústica).

Combina:
1. Análise simbólica via `pychord.Chord` e `pychord.find_chords_from_notes`:
   - Identifica tríades, tétrades (7, M7, m7, dim7), suspensos (sus2, sus4),
     adicionados (add9, 6), power chords (5) e inversões/baixos alternativos (G/B, D/F#).
   - Normaliza cifras brasileiras (Cifra Club: C7M, Bm7(5-), D4, E7(9), A°, etc.)
     validando a qualidade real do acorde pelo `QualityManager` do `pychord`.
2. Fusão acústica (Chromagrama + Pente Harmônico + Detecção de Baixo):
   - Extrai notas polifônicas reais ordenadas do grave para o agudo, eliminando
     fantasmas de 3º/5º harmônicos que confundem acordes maiores/menores e relativos.
   - Consulta `pychord.find_chords_from_notes` com cache LRU (altíssima velocidade a 66+ Hz)
     e combina a evidência simbólica com os templates acústicos dos 24 acordes do violão.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
import re
from typing import Dict, List, Optional, Sequence, Tuple
import numpy as np

from pychord import Chord, find_chords_from_notes
from pychord.utils import note_to_val

from guitar_learn.music.theory import NOTE_NAMES_SHARP

# Nomes canônicos das 12 classes de altura compatíveis com CHORDS (chords.py)
_CANONICAL_MAJOR_BY_PC: Tuple[str, ...] = (
    "C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B",
)
_CANONICAL_MINOR_BY_PC: Tuple[str, ...] = (
    "Cm", "C#m", "Dm", "Ebm", "Em", "Fm", "F#m", "Gm", "G#m", "Am", "Bbm", "Bm",
)

# Qualidades de pychord preferidas para exibição musical natural no violão
_PREFERRED_QUALITY_PRIORITY: Dict[str, int] = {
    "": 0,
    "m": 0,
    "7": 1,
    "m7": 1,
    "M7": 1,
    "maj7": 1,
    "sus4": 2,
    "sus2": 2,
    "add9": 2,
    "madd9": 2,
    "6": 2,
    "m6": 2,
    "dim": 2,
    "aug": 2,
    "5": 3,
    "9": 3,
    "m9": 3,
    "M9": 3,
    "7sus4": 3,
    "dim7": 3,
    "m7b5": 3,
    "mM7": 3,
    "add4": 4,
    "madd4": 4,
    "add11": 4,
}

# Padrão estrutural inicial para pré-normalização de cifras brasileiras/internacionais
_RAW_CHORD_TOKEN_RE = re.compile(
    r"^([A-G](?:[#b]{1,2})?)"
    r"([^/\s]*)"
    r"(?:/([A-G](?:[#b]{1,2})?|[0-9]+))?$"
)


@dataclass
class ChordIdentificationResult:
    """Resultado completo da identificação híbrida (acústica + pychord)."""

    best_chord: Optional[str] = None
    best_chord_score: float = 0.0
    chord_scores: Dict[str, float] = field(default_factory=dict)
    pychord_best: Optional[str] = None
    pychord_chords: List[str] = field(default_factory=list)
    detected_notes: List[str] = field(default_factory=list)
    bass_note: str = ""


# ---------------------------------------------------------------------------
# 1. Parsing simbólico de cifras com pychord
# ---------------------------------------------------------------------------

def _translate_quality_to_pychord(raw_quality: str) -> List[str]:
    """Converte notações brasileiras (Cifra Club) e internacionais para candidatos de qualidade `pychord`."""
    q = raw_quality.strip()
    if not q:
        return [""]

    # Normaliza símbolos Unicode comuns em cifras brasileiras
    q = q.replace("º", "dim").replace("°", "dim").replace("ø", "m7b5").replace("Δ", "M7")
    q = q.replace("−", "-")

    # Normalizações específicas do Cifra Club antes de remover parênteses
    # Ex: 7M -> M7, m7M -> mM7, 7+ -> M7, m7+ -> mM7
    q_br = q
    q_br = re.sub(r"m\(?7M\)?", "mM7", q_br)
    q_br = re.sub(r"m\(?7\+\)?", "mM7", q_br)
    q_br = re.sub(r"\(?7M\)?", "M7", q_br)
    q_br = re.sub(r"(?<!m)7\+(?!5)", "M7", q_br)

    # Notações com parênteses brasileiras: 7(9), 7(b9), 7(9-), 7(5-), m7(5-), (add9), (9), (4), (11), (13)
    q_br = q_br.replace("(5-)", "b5").replace("(-5)", "b5").replace("(b5)", "b5")
    q_br = q_br.replace("(5+)", "#5").replace("(+5)", "#5").replace("(#5)", "#5")
    q_br = q_br.replace("(9-)", "b9").replace("(-9)", "b9").replace("(b9)", "b9")
    q_br = q_br.replace("(9+)", "#9").replace("(+9)", "#9").replace("(#9)", "#9")
    q_br = q_br.replace("(11+)", "#11").replace("(+11)", "#11").replace("(#11)", "#11")
    q_br = q_br.replace("(13-)", "b13").replace("(-13)", "b13").replace("(b13)", "b13")
    q_br = re.sub(r"^m\(9\)$", "madd9", q_br)
    q_br = re.sub(r"^\(9\)$", "add9", q_br)
    q_br = re.sub(r"^m\(11\)$", "madd4", q_br)
    q_br = re.sub(r"^\(4\)$", "sus4", q_br)
    q_br = re.sub(r"^7\(9\)$", "9", q_br)
    q_br = re.sub(r"^m7\(9\)$", "m9", q_br)
    q_br = re.sub(r"^M7\(9\)$", "M9", q_br)
    q_br = re.sub(r"^7\(4\)$", "7sus4", q_br)
    q_br = re.sub(r"^7\(13\)$", "13", q_br)
    q_br = re.sub(r"^M7\(13\)$", "M7add13", q_br)
    q_br = re.sub(r"^m7\(11\)$", "m7add11", q_br)
    q_br = re.sub(r"^M7\(11\)$", "M7add11", q_br)
    q_br = re.sub(r"^m\(add9\)$", "madd9", q_br)
    q_br = re.sub(r"^\(add9\)$", "add9", q_br)
    q_br = re.sub(r"^4\(9\)$", "sus4add9", q_br)
    q_br = re.sub(r"^4/7$|^7/4$", "7sus4", q_br)
    q_br = re.sub(r"^6\(9\)$|^6/9$", "69", q_br)
    q_br = re.sub(r"^m6\(9\)$|^m6/9$", "m69", q_br)

    # Notações simples de violão brasileiro: D4 -> Dsus4, C9 -> C9 ou Cadd9, A+ -> Aaug, Em- -> Em
    candidates: List[str] = []

    def _add(c: str) -> None:
        if c not in candidates:
            candidates.append(c)

    if q_br == "4":
        _add("sus4")
    if q_br == "+":
        _add("aug")
    if q_br == "5+":
        _add("aug")
    if q_br == "m5-":
        _add("dim")
    if q_br == "m7-5":
        _add("m7b5")
    if q_br == "M":
        _add("maj")

    _add(q_br)
    # Remove parênteses remanescentes (ex: "7(b9)" -> "7b9", "m(7)" -> "m7")
    stripped_parens = q_br.replace("(", "").replace(")", "")
    _add(stripped_parens)

    # Caso tenha alterações compostas brasileiras com parênteses múltiplos (ex: "7(9/13)", "m7(9/11)")
    # que pychord não lista literalmente, reduz para a qualidade base musical válida!
    if "(" in q and ")" in q:
        base_q = re.sub(r"\([^)]*\)", "", q_br).strip()
        if base_q == "4":
            base_q = "sus4"
        elif base_q == "+":
            base_q = "aug"
        elif base_q == "M":
            base_q = "maj"
        # Só aceita redução se o conteúdo dos parênteses for estritamente intervalos musicais válidos
        inside_parts = re.findall(r"\(([^)]*)\)", q)
        valid_inside = all(
            re.fullmatch(
                r"(?:add|sus|maj|min|dim|aug|no|omit|[#b+\-/]|2|4|5|6|7|9|11|13|M)+",
                part.strip(),
            )
            for part in inside_parts
            if part.strip()
        )
        if valid_inside:
            _add(base_q)

    # Também tenta o texto original sem alterações
    _add(q)
    return candidates


@lru_cache(maxsize=2048)
def parse_chord_symbol(token: str) -> Optional[Chord]:
    """Analisa e valida um símbolo de acorde usando `pychord.Chord`.

    Suporta notação internacional e cifras brasileiras (Cifra Club: C7M, G/B, D4,
    F#m7, Bm7(5-), E7(9), A°, Bb9, Cadd9, etc.) e rejeita palavras/tokens inválidos.
    """
    cleaned = token.strip().strip(".,;:!?\"'[]{}")
    # Remove apenas parênteses externos balanceados (ex: "(Am)"), preservando extensões como "Bm7(5-)" e "E7(9)"!
    while cleaned.startswith("(") and cleaned.endswith(")") and cleaned.count("(") == 1 and cleaned.count(")") == 1:
        cleaned = cleaned[1:-1].strip()
    if not cleaned or len(cleaned) > 16:
        return None

    m = _RAW_CHORD_TOKEN_RE.match(cleaned)
    if not m:
        return None

    root, raw_qual, raw_slash = m.groups()
    raw_qual = raw_qual or ""

    # Trata barras numéricas brasileiras como "D7/4", "C6/9", "Am7/11", "G7/9"
    bass_suffix = ""
    if raw_slash:
        if raw_slash[0].isdigit():
            raw_qual = f"{raw_qual}/{raw_slash}"
        else:
            bass_suffix = f"/{raw_slash}"

    # Trata caso especial "C7/9+" ou "E7/9-" já agrupado
    raw_qual = re.sub(r"/9$", "(9)", raw_qual)
    raw_qual = re.sub(r"/11$", "(11)", raw_qual)
    raw_qual = re.sub(r"/13$", "(13)", raw_qual)

    for cand_q in _translate_quality_to_pychord(raw_qual):
        symbol = f"{root}{cand_q}{bass_suffix}"
        try:
            return Chord(symbol)
        except ValueError:
            continue
    return None


def chord_to_canonical_id(chord: Chord, valid_ids: Optional[Sequence[str]] = None) -> Optional[str]:
    """Mapeia qualquer `pychord.Chord` para o ID canônico jogável (24 tríades maiores/menores).

    Usa `pychord.utils.note_to_val` (enarmonia exata) e os intervalos reais de
    `chord.quality.components` (3 semitons = menor; caso contrário = maior).
    """
    try:
        root_pc = note_to_val(chord.root) % 12
    except ValueError:
        return None

    # Intervalos módulo 12 em relação à fundamental (fornecidos pelo pychord!)
    intervals_mod12 = {c % 12 for c in chord.quality.components}
    is_minor = (3 in intervals_mod12) and (4 not in intervals_mod12)

    cid = _CANONICAL_MINOR_BY_PC[root_pc] if is_minor else _CANONICAL_MAJOR_BY_PC[root_pc]
    if valid_ids is not None and cid not in valid_ids:
        return None
    return cid


def normalize_chord_symbol(token: str, valid_ids: Optional[Sequence[str]] = None) -> Optional[str]:
    """Valida e converte um símbolo de cifra para um ID canônico usando `pychord`."""
    chord = parse_chord_symbol(token)
    if chord is None:
        return None
    return chord_to_canonical_id(chord, valid_ids=valid_ids)


@lru_cache(maxsize=512)
def get_chord_pitch_classes(symbol: str) -> Tuple[int, ...]:
    """Retorna as pitch classes (0..11) de qualquer acorde reconhecido pelo `pychord`."""
    chord = parse_chord_symbol(symbol)
    if chord is None:
        return ()
    pcs = sorted({note_to_val(n) % 12 for n in chord.components()})
    return tuple(pcs)


# ---------------------------------------------------------------------------
# 2. Identificação polifônica de acordes a partir de áudio com pychord
# ---------------------------------------------------------------------------

@lru_cache(maxsize=4096)
def _find_chords_from_notes_cached(notes_tuple: Tuple[str, ...]) -> Tuple[Chord, ...]:
    """Wrapper com cache LRU para `pychord.find_chords_from_notes` (zero overhead em 66 Hz)."""
    if len(notes_tuple) < 2:
        return ()
    try:
        found = find_chords_from_notes(list(notes_tuple))
        return tuple(found)
    except Exception:
        return ()


def _close_position_notes(pcs: Sequence[int], bass_pc: int) -> Tuple[str, ...]:
    """Ordena pitch classes em posição fechada a partir do baixo para `pychord.find_chords_from_notes`.

    O `pychord` calcula intervalos sequencialmente (`notes_to_positions`); ordenar em
    posição fechada com o baixo na posição 0 garante que voicings abertos do violão
    (ex: D3-A3-D4-F#4) sejam mapeados para [D, F#, A] -> [0, 4, 7] -> `Chord('D')`.
    """
    unique = []
    seen = set()
    if bass_pc not in seen:
        seen.add(bass_pc)
        unique.append(bass_pc)
    others = sorted(
        {pc % 12 for pc in pcs if (pc % 12) not in seen},
        key=lambda pc: (pc - bass_pc) % 12,
    )
    unique.extend(others)
    return tuple(NOTE_NAMES_SHARP[pc] for pc in unique)


def _format_chord_display(chord: Chord) -> str:
    """Formata o nome do acorde do `pychord` com grafia amigável de violão (ex: Bb, Eb, F#m, Am7)."""
    try:
        root_pc = note_to_val(chord.root) % 12
    except ValueError:
        return str(chord)

    q_name = chord.quality.quality
    intervals_mod12 = {c % 12 for c in chord.quality.components}
    is_minor = (3 in intervals_mod12) and (4 not in intervals_mod12)
    # Usa convenção padrão do violão (Bb, Eb, Ab, F#, C#, G#m, etc.)
    if is_minor:
        root_lbl = _CANONICAL_MINOR_BY_PC[root_pc][:-1]
    else:
        root_lbl = _CANONICAL_MAJOR_BY_PC[root_pc]

    on_str = ""
    if chord.on:
        try:
            on_pc = note_to_val(chord.on) % 12
            on_str = f"/{_CANONICAL_MAJOR_BY_PC[on_pc]}"
        except ValueError:
            on_str = f"/{chord.on}"
    return f"{root_lbl}{q_name}{on_str}"


def _extract_harmonic_features(
    chroma: np.ndarray,
    note_scores: Optional[Dict[int, float]],
) -> Tuple[np.ndarray, Optional[int], float, np.ndarray]:
    """Funde chromagrama e pente harmônico para obter perfil limpo de pitch classes e nota mais grave.

    Retorna:
        fused_pc: vetor normalizado (12,) combinando chromagrama e pente harmônico
        bass_pc: pitch class (0..11) da nota mais grave detectada (ou None)
        bass_conf: confiança (0..1) da nota grave detectada
        harm_pc: vetor (12,) de scores do pente harmônico por pitch class
    """
    harm_pc = np.zeros(12, dtype=np.float64)
    bass_pc: Optional[int] = None
    bass_conf: float = 0.0

    if note_scores:
        for midi, sc in note_scores.items():
            if sc > 0.0:
                pc = midi % 12
                # Acumula o pico principal + leve bônus se a nota aparece em múltiplas oitavas
                if sc > harm_pc[pc]:
                    harm_pc[pc] = sc + 0.12 * harm_pc[pc]
                else:
                    harm_pc[pc] += 0.12 * sc

        # Detecta o baixo real do acorde (região grave/média do violão: MIDI 40..60 = E2..C4)
        low_notes = [(m, float(s)) for m, s in note_scores.items() if 40 <= m <= 60 and s >= 0.18]
        if low_notes:
            low_notes.sort(key=lambda item: item[0])
            max_low = max(s for _, s in low_notes)
            thresh_low = max(0.20, max_low * 0.48)
            for m, s in low_notes:
                pc = m % 12
                # Confirma que a nota grave tem suporte no chromagrama (evita sub-harmônico espúrio!)
                if s >= thresh_low and chroma[pc] >= 0.14:
                    bass_pc = pc
                    bass_conf = float(np.clip(s / max(0.42, max_low), 0.0, 1.0))
                    break

    harm_norm_val = float(np.linalg.norm(harm_pc))
    if harm_norm_val > 1e-6:
        harm_unit = harm_pc / harm_norm_val
        # Fusão adaptativa: o pente harmônico elimina fantasmas do 3º e 5º harmônicos
        # (ex: G fantasma no Ebm, B fantasma no Am, C fantasma no Bbm),
        # enquanto o chroma preserva terças mais suaves (ex: G3 no Em, C4 no Am).
        fused = 0.56 * chroma + 0.44 * harm_unit
        # Bônus multiplicativo suave onde AMBOS concordam
        fused = fused + 0.16 * np.sqrt(np.maximum(0.0, chroma * harm_unit))
    else:
        fused = chroma.copy()

    f_norm = float(np.linalg.norm(fused))
    if f_norm > 1e-9:
        fused /= f_norm
    return fused, bass_pc, bass_conf, harm_pc


def _score_pychord_candidate(
    chord: Chord,
    fused_pc: np.ndarray,
    chroma: np.ndarray,
    harm_pc: np.ndarray,
    bass_pc: Optional[int],
    bass_conf: float,
) -> float:
    """Avalia o quão bem um `pychord.Chord` explica o espectro polifônico ouvido."""
    try:
        comp_notes = chord.components()
        comp_pcs = sorted({note_to_val(n) % 12 for n in comp_notes})
        root_pc = note_to_val(chord.root) % 12
    except ValueError:
        return 0.0

    if len(comp_pcs) < 2:
        return 0.0

    q_name = chord.quality.quality
    # Penaliza qualidades muito obscuras / incompletas para não poluir a identificação
    if "no5" in q_name or "omit5" in q_name:
        return 0.0

    vals = fused_pc[comp_pcs]
    chroma_vals = chroma[comp_pcs]
    total_fused = float(np.sum(fused_pc)) + 1e-9

    # 1. Cobertura das notas do acorde (exige presença real de todas as notas)
    mean_sal = float(np.mean(np.minimum(vals / 0.24, 1.0)))
    min_sal = float(np.clip(float(np.min(vals)) / 0.15, 0.0, 1.0))
    min_chroma = float(np.clip(float(np.min(chroma_vals)) / 0.12, 0.0, 1.0))
    coverage = 0.45 * mean_sal + 0.35 * min_sal + 0.20 * min_chroma

    # 2. Fração da energia total explicada pelo acorde
    explained = float(np.sum(vals)) / total_fused

    # 3. Alinhamento com o baixo detectado
    bass_bonus = 0.0
    if bass_pc is not None and bass_conf > 0.0:
        if not chord.on and root_pc == bass_pc:
            bass_bonus = 0.14 * bass_conf
        elif chord.on:
            try:
                on_pc = note_to_val(chord.on) % 12
                if on_pc == bass_pc:
                    bass_bonus = 0.05 * bass_conf
                else:
                    bass_bonus = -0.08 * bass_conf
            except ValueError:
                pass
        elif root_pc != bass_pc:
            bass_bonus = -0.07 * bass_conf

    # 4. Preferência harmônica (Navalha de Occam musical: tríades limpas > tétrades > extensões raras)
    prio = _PREFERRED_QUALITY_PRIORITY.get(q_name, 5)
    simplicity = max(0.0, 0.08 - 0.015 * prio)
    if chord.on:
        simplicity -= 0.05  # Prefere posição fundamental quando a energia é equivalente

    # 5. Penalização por sobre-ajuste ou bônus para extensões/tétrades realmente presentes no pente harmônico
    has_harm = float(np.max(harm_pc)) > 0.15
    complexity_pen = max(0, len(comp_pcs) - 3) * 0.055
    ext_adj = 0.0
    if len(comp_pcs) >= 4 and has_harm:
        min_harm = float(np.min(harm_pc[comp_pcs]))
        min_ch = float(np.min(chroma_vals))
        # Só promove para tétrade (7, M7, m7, add9, etc.) se TODAS as 4 notas tiverem
        # energia forte tanto no pente harmônico quanto no chromagrama (evita 3º harmônico fantasma!)
        if min_harm >= 0.30 and min_ch >= 0.26 and prio <= 2:
            ext_adj = 0.055
        elif min_harm < 0.22 or min_ch < 0.20:
            ext_adj = -0.10

    # 6. Bônus se a terça característica (maior/menor) ou sus4/sus2 está confirmada pelo pente harmônico
    third_bonus = 0.0
    intervals = {c % 12 for c in chord.quality.components}
    if has_harm:
        m3_pc = (root_pc + 3) % 12
        M3_pc = (root_pc + 4) % 12
        if 3 in intervals and 4 not in intervals:
            if harm_pc[m3_pc] > harm_pc[M3_pc] + 0.08:
                third_bonus = 0.06
            elif harm_pc[M3_pc] > harm_pc[m3_pc] + 0.12:
                third_bonus = -0.08
        elif 4 in intervals and 3 not in intervals:
            if harm_pc[M3_pc] > harm_pc[m3_pc] + 0.08:
                third_bonus = 0.06
            elif harm_pc[m3_pc] > harm_pc[M3_pc] + 0.12:
                third_bonus = -0.08
        elif 5 in intervals and 3 not in intervals and 4 not in intervals:
            # Acorde sus4: confirma se a 4ª justa realmente soa e as terças não
            p4_pc = (root_pc + 5) % 12
            if harm_pc[p4_pc] >= 0.18 and harm_pc[p4_pc] > max(harm_pc[m3_pc], harm_pc[M3_pc]) + 0.10:
                third_bonus = 0.09
        elif 2 in intervals and 3 not in intervals and 4 not in intervals:
            # Acorde sus2: exige que a 2ª maior realmente tenha fundamental no pente harmônico (evita falso sus2 por 9º harmônico!)
            m2_pc = (root_pc + 2) % 12
            if harm_pc[m2_pc] < 0.14:
                third_bonus = -0.10

    score = 0.48 * coverage + 0.36 * explained + bass_bonus + simplicity + third_bonus + ext_adj - complexity_pen
    return float(np.clip(score, 0.0, 1.0))


def identify_chords_with_pychord(
    chroma: np.ndarray,
    chord_defs: Dict[str, object],
    chord_templates: Dict[str, np.ndarray],
    chord_out_masks: Dict[str, np.ndarray],
    note_scores: Optional[Dict[int, float]] = None,
) -> ChordIdentificationResult:
    """Identifica o acorde tocado combinando templates espectrais + análise simbólica `pychord`.

    Retorna:
      - `best_chord`, `best_chord_score`, `chord_scores`: scores calibrados (0..1) para os
        24 acordes jogáveis da biblioteca (`CHORDS`), usados pelo gameplay e Laboratório.
      - `pychord_best`, `pychord_chords`: acordes exatos reconhecidos pelo `pychord`
        (incluindo 7ª, M7, m7, sus4, add9, power chords e baixos invertidos como D/F# e G/B!).
      - `detected_notes`, `bass_note`: notas ativas ouvidas no violão (do grave ao agudo).
    """
    if float(np.linalg.norm(chroma)) < 1e-6:
        return ChordIdentificationResult()

    fused_pc, bass_pc, bass_conf, harm_pc = _extract_harmonic_features(chroma, note_scores)
    has_harm = bool(note_scores) and float(np.max(harm_pc)) > 0.15

    # 1. Extrai as notas ativas (pitch classes mais salientes) para consulta ao pychord
    sorted_pcs = sorted(range(12), key=lambda pc: float(fused_pc[pc]), reverse=True)
    peak_sal = float(fused_pc[sorted_pcs[0]])
    active_pcs = [
        pc for pc in sorted_pcs
        if float(fused_pc[pc]) >= max(0.16, peak_sal * 0.30) and float(chroma[pc]) >= 0.10
    ][:5]

    # Garante que o baixo confirmado entra na lista de notas ativas
    if bass_pc is not None and bass_pc not in active_pcs and float(chroma[bass_pc]) >= 0.12:
        active_pcs.append(bass_pc)

    # Ordena as notas detectadas com o baixo primeiro (se conhecido) para exibição e análise
    anchor_pc = bass_pc if bass_pc is not None else (active_pcs[0] if active_pcs else 0)
    detected_notes_tuple = _close_position_notes(active_pcs, anchor_pc) if active_pcs else ()
    bass_note = _CANONICAL_MAJOR_BY_PC[bass_pc] if bass_pc is not None else ""

    # 2. Consulta `pychord.find_chords_from_notes` em subconjuntos de notas (tríades e tétrades)
    candidate_note_sets: List[Tuple[str, ...]] = []
    seen_sets = set()

    def _enqueue_set(pcs_list: Sequence[int], b_pc: int) -> None:
        if len(pcs_list) < 2:
            return
        nt = _close_position_notes(pcs_list, b_pc)
        if len(nt) >= 2 and nt not in seen_sets:
            seen_sets.add(nt)
            candidate_note_sets.append(nt)

    if len(active_pcs) >= 3:
        # a) Conjunto principal de 3 notas mais fortes (com baixo garantido)
        top3 = list(active_pcs[:3])
        if bass_pc is not None and bass_pc not in top3:
            top3 = [bass_pc] + [p for p in active_pcs if p != bass_pc][:2]
        _enqueue_set(top3, anchor_pc)

        # b) Conjunto puro do pente harmônico (elimina fantasmas do 3º/5º harmônico em tríades e tétrades!)
        if has_harm:
            harm_active = [pc for pc in range(12) if float(harm_pc[pc]) >= 0.16]
            harm_active.sort(key=lambda pc: float(harm_pc[pc]), reverse=True)
            if len(harm_active) >= 3:
                _enqueue_set(harm_active[:3], bass_pc if bass_pc is not None else harm_active[0])
            if len(harm_active) >= 4:
                _enqueue_set(harm_active[:4], bass_pc if bass_pc is not None else harm_active[0])

        # c) Conjunto de 4 notas (e combinações de 4 notas ancoradas no baixo para A7, D7, Cadd9, Am7, etc.)
        if len(active_pcs) >= 4:
            top4 = list(active_pcs[:4])
            if bass_pc is not None and bass_pc not in top4:
                top4 = [bass_pc] + [p for p in active_pcs if p != bass_pc][:3]
            _enqueue_set(top4, anchor_pc)

            if bass_pc is not None and len(active_pcs) >= 5:
                non_bass4 = [p for p in active_pcs if p != bass_pc][:4]
                for skip in range(len(non_bass4)):
                    sub = [bass_pc] + [p for idx, p in enumerate(non_bass4) if idx != skip]
                    _enqueue_set(sub, bass_pc)

        # d) Combinações de 3 notas ancoradas no baixo usando até a 4ª nota mais forte
        # (crucial quando a 3ª do acorde é a 4ª nota mais intensa no espectro, como G3 em Em ou C4 em Am!)
        if bass_pc is not None and len(active_pcs) >= 4:
            non_bass = [p for p in active_pcs if p != bass_pc][:4]
            for i in range(len(non_bass)):
                for j in range(i + 1, len(non_bass)):
                    _enqueue_set([bass_pc, non_bass[i], non_bass[j]], bass_pc)

        # e) Também testa as 3 notas de maior energia sem forçar baixo (para captar inversões)
        top3_raw = active_pcs[:3]
        _enqueue_set(top3_raw, top3_raw[0])
    elif len(active_pcs) == 2:
        _enqueue_set(active_pcs, anchor_pc)

    # Executa `pychord.find_chords_from_notes` (com cache) e ranqueia todos os acordes únicos
    scored_pychords: Dict[str, Tuple[float, Chord]] = {}
    for note_set in candidate_note_sets:
        for ch in _find_chords_from_notes_cached(note_set):
            disp = _format_chord_display(ch)
            sc = _score_pychord_candidate(ch, fused_pc, chroma, harm_pc, bass_pc, bass_conf)
            if sc <= 0.0:
                continue
            prev = scored_pychords.get(disp)
            if prev is None or sc > prev[0]:
                scored_pychords[disp] = (sc, ch)

    ranked_pychords = sorted(scored_pychords.items(), key=lambda kv: kv[1][0], reverse=True)
    pychord_chords = [name for name, (sc, _) in ranked_pychords[:4] if sc >= 0.48]
    pychord_best = pychord_chords[0] if pychord_chords else None

    # Extrai evidência simbólica do pychord por acorde canônico (dos 24 acordes jogáveis)
    pychord_canonical_boost: Dict[str, float] = {}
    for _disp, (sc, ch) in ranked_pychords[:8]:
        if sc < 0.45:
            continue
        cid = chord_to_canonical_id(ch)
        if cid is None:
            continue
        q_name = ch.quality.quality
        is_exact_triad = q_name in ("", "m") and not ch.on
        if is_exact_triad:
            boost = 0.10 * sc
        elif not ch.on:
            boost = 0.06 * sc
        else:
            boost = 0.025 * sc
        if boost > pychord_canonical_boost.get(cid, 0.0):
            pychord_canonical_boost[cid] = boost

    # 3. Calcula o score híbrido final (0..1) para cada um dos 24 acordes jogáveis em CHORDS
    total_chroma = float(np.sum(chroma)) + 1e-9
    total_fused = float(np.sum(fused_pc)) + 1e-9
    scores: Dict[str, float] = {}
    best_id: Optional[str] = None
    best_score = -1.0

    for cid, template in chord_templates.items():
        cdef = chord_defs[cid]
        pcs = cdef.pitch_classes

        # Similaridade de cosseno no perfil fundido (chroma + pente harmônico) e no chroma puro
        cos_chroma = float(np.dot(chroma, template))
        cos_fused = float(np.dot(fused_pc, template))
        cos_sim = 0.55 * cos_fused + 0.45 * cos_chroma if has_harm else cos_chroma

        # Cobertura rigorosa no chromagrama (continua bloqueando voz monofônica / nota isolada!)
        pc_vals_c = chroma[pcs]
        mean_cov_c = float(np.mean(np.minimum(pc_vals_c / 0.22, 1.0)))
        min_cov_c = float(np.clip(float(np.min(pc_vals_c)) / 0.16, 0.0, 1.0))
        cov_chroma = 0.55 * mean_cov_c + 0.45 * min_cov_c

        if has_harm:
            pc_vals_f = fused_pc[pcs]
            mean_cov_f = float(np.mean(np.minimum(pc_vals_f / 0.22, 1.0)))
            min_cov_f = float(np.clip(float(np.min(pc_vals_f)) / 0.15, 0.0, 1.0))
            cov_fused = 0.55 * mean_cov_f + 0.45 * min_cov_f
            # Mantém o teto de min_cov_c para voz monofônica nunca passar!
            coverage = min(cov_chroma + 0.12, 0.55 * cov_fused + 0.45 * cov_chroma)
            out_ratio = 0.55 * (float(np.sum(fused_pc * chord_out_masks[cid])) / total_fused) + 0.45 * (
                float(np.sum(chroma * chord_out_masks[cid])) / total_chroma
            )
        else:
            coverage = cov_chroma
            out_ratio = float(np.sum(chroma * chord_out_masks[cid])) / total_chroma

        base_score = cos_sim * 0.54 + coverage * 0.36 - out_ratio * 0.24

        # Evidência do baixo real (resolve Am vs E, Bbm vs Fm, Ab vs Eb, G#m vs Eb, C vs Am, G vs Em!)
        bass_adj = 0.0
        if bass_pc is not None and bass_conf > 0.0:
            if bass_pc == cdef.bass_pitch_class:
                bass_adj = 0.06 * bass_conf
            elif bass_pc in pcs:
                # Baixo pertence ao acorde, mas está em inversão (penalidade leve)
                bass_adj = -0.04 * bass_conf
            else:
                # Nota mais grave NEM pertence ao acorde (ex: baixo A2 não pertence a E!)
                bass_adj = -0.14 * bass_conf

        # Discriminação fina de terça maior vs menor pelo pente harmônico
        # (elimina erro do 5º harmônico: ex. Ebm vs Eb, Em vs E, Dm vs D)
        third_adj = 0.0
        if has_harm:
            root_pc = cdef.bass_pitch_class
            m3_pc = (root_pc + 3) % 12
            M3_pc = (root_pc + 4) % 12
            is_minor_cdef = (m3_pc in pcs) and (M3_pc not in pcs)
            if is_minor_cdef:
                diff_3 = float(harm_pc[m3_pc] - harm_pc[M3_pc])
                if diff_3 > 0.06:
                    third_adj = min(0.07, diff_3 * 0.22)
                elif diff_3 < -0.10:
                    third_adj = max(-0.10, diff_3 * 0.25)
            else:
                diff_3 = float(harm_pc[M3_pc] - harm_pc[m3_pc])
                if diff_3 > 0.06:
                    third_adj = min(0.07, diff_3 * 0.22)
                elif diff_3 < -0.10:
                    third_adj = max(-0.10, diff_3 * 0.25)

        # Bônus simbólico confirmado pelo `pychord` (somente quando há cobertura acústica polifônica real!)
        py_boost = pychord_canonical_boost.get(cid, 0.0) if cov_chroma >= 0.45 else 0.0

        score = float(np.clip(base_score + bass_adj + third_adj + py_boost, 0.0, 1.0))
        scores[cid] = score
        if score > best_score:
            best_score = score
            best_id = cid

    # Se o pychord não encontrou nada explícito, mas o acorde vencedor tem ótima confiança, mantém consistente
    return ChordIdentificationResult(
        best_chord=best_id,
        best_chord_score=max(0.0, best_score),
        chord_scores=scores,
        pychord_best=pychord_best,
        pychord_chords=pychord_chords,
        detected_notes=list(detected_notes_tuple),
        bass_note=bass_note,
    )
