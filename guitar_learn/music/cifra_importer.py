"""Importador de músicas de sites de cifras (Cifra Club, Letras, Ultimate Guitar, texto colado).

Suporta:
- Download direto via URL (ex: https://www.cifraclub.com.br/legiao-urbana/tempo-perdido/)
- Colagem direta de cifras com acordes acima da letra e/ou tablaturas ASCII de 6 cordas
- Seções musicais ([Intro], [Verso], [Refrão], [Solo], [Ponte], [Final], etc.)
- Marcadores de repetição ((2x), 2x, x2)
- Normalização inteligente de cifras brasileiras (C7M, G/B, D4, Am7, F#m7, Bb9 -> acordes jogáveis)
- Salvamento permanente em data/songs/*.json para tocar quando quiser!
"""
from __future__ import annotations

from dataclasses import dataclass, field
import gzip
import html
import json
from pathlib import Path
import re
import unicodedata
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse
import urllib.request
import urllib.error

from guitar_learn.audio.grooves import infer_groove_for_custom_song
from guitar_learn.config import SONGS_DIR
from guitar_learn.music.chords import CHORDS
from guitar_learn.music.lessons import ChartEvent, Lesson


# Mapeamento enarmônico para as 12 raízes canônicas em CHORDS
_ENHARMONIC_MAJOR = {
    "C": "C",
    "B#": "C",
    "C#": "C#",
    "Db": "C#",
    "D": "D",
    "D#": "Eb",
    "Eb": "Eb",
    "E": "E",
    "Fb": "E",
    "F": "F",
    "E#": "F",
    "F#": "F#",
    "Gb": "F#",
    "G": "G",
    "G#": "Ab",
    "Ab": "Ab",
    "A": "A",
    "A#": "Bb",
    "Bb": "Bb",
    "B": "B",
    "Cb": "B",
}

_ENHARMONIC_MINOR = {
    "C": "Cm",
    "B#": "Cm",
    "C#": "C#m",
    "Db": "C#m",
    "D": "Dm",
    "D#": "Ebm",
    "Eb": "Ebm",
    "E": "Em",
    "Fb": "Em",
    "F": "Fm",
    "E#": "Fm",
    "F#": "F#m",
    "Gb": "F#m",
    "G": "Gm",
    "G#": "G#m",
    "Ab": "G#m",
    "A": "Am",
    "A#": "Bbm",
    "Bb": "Bbm",
    "B": "Bm",
    "Cb": "Bm",
}

# Regex para reconhecer símbolos de acordes (Cifra Club / padrão internacional)
# Ex: C, Am, F#m7, G/B, D4, C7M, Bb9, E7(9), Bm7(5-), Cadd9, Dsus4, A°
_CHORD_RE = re.compile(
    r"^([A-G])([#b]?)"
    r"(m(?!aj)|min|dim|aug|sus|add|maj|M|\+|°|º)?"
    r"([0-9#bMmajaddsusdimaug°º+\-()]*)"
    r"(?:/([A-G][#b]?))?$"
)

_REPEAT_RE = re.compile(r"^\(?([2-8])\s*[xX]\)?$|^\(?[xX]\s*([2-8])\)?$")
_INLINE_REPEAT_RE = re.compile(r"\(?\s*([2-8])\s*[xX]\s*\)?|\(?\s*[xX]\s*([2-8])\s*\)?")

_SECTION_BRACKET_RE = re.compile(r"^\s*\[([^\[\]]{2,48})\]\s*(.*)$")
_SECTION_COLON_RE = re.compile(
    r"^\s*(intro(?:dução|ducao)?|verso(?:\s*\d*)?|estrofe(?:\s*\d*)?|primeira\s+parte|"
    r"segunda\s+parte|terceira\s+parte|pr[eé]-?refr[aã]o|refr[aã]o|chorus|verse(?:\s*\d*)?|"
    r"ponte|bridge|solo|interl[uú]dio|final|outro|coda)\s*[:\-]?\s*(.*)$",
    re.IGNORECASE,
)

# Linha de tablatura ASCII: e|---0--2--|, B|---1---|, E||--0--|, etc.
_TAB_LINE_RE = re.compile(r"^\s*([eEbBgGdDaA1-6])\s*\|+([-0-9hHpPbBrRsS/\\~xXvV^().|*\s]+)$")

# Conectores/decoradores ignorados em linhas de cifra
_CHORD_LINE_FILLERS = {"|", "||", "/", "-", "–", "—", "~", "*", "↓", "↑", "→", "(", ")", "[", "]", ",", "."}


@dataclass
class FetchedCifra:
    title: str
    artist: str
    raw_text: str
    bpm: float = 88.0
    key: str = ""
    capo: str = ""
    source_url: str = ""


@dataclass
class ParseSummary:
    lesson: Lesson
    chord_count: int
    note_count: int
    unique_chords: List[str] = field(default_factory=list)
    sections_found: List[str] = field(default_factory=list)
    mapped_notes: Dict[str, str] = field(default_factory=dict)


def normalize_chord_symbol(token: str) -> Optional[str]:
    """Valida e converte um símbolo de cifra (ex: 'C7M', 'G/B', 'F#m7', 'D4') para um ID em CHORDS.

    Retorna None se o token não for um acorde válido.
    """
    cleaned = token.strip().strip(".,;:!?\"'()[]{}")
    if not cleaned or len(cleaned) > 14:
        return None

    m = _CHORD_RE.match(cleaned)
    if not m:
        return None

    root_letter, accidental, quality, ext, _bass = m.groups()
    root = f"{root_letter}{accidental}"
    quality = quality or ""
    ext = ext or ""

    # Evita falsos positivos bizarros (ex: "A1234", "Em99")
    if ext and re.search(r"[a-z]{4,}", ext.lower()):
        # Permite apenas palavras musicais conhecidas na extensão
        ext_clean = re.sub(r"(maj|min|add|sus|dim|aug)", "", ext, flags=re.IGNORECASE)
        if re.search(r"[a-zA-Z]{2,}", ext_clean):
            return None

    # Determina se é acorde menor (m, min, dim, °) ou maior
    is_minor = False
    if quality in ("m", "min", "dim", "°", "º"):
        is_minor = True
    elif quality == "" and ext.startswith("m") and not ext.startswith("maj"):
        is_minor = True

    mapped = _ENHARMONIC_MINOR.get(root) if is_minor else _ENHARMONIC_MAJOR.get(root)
    if mapped and mapped in CHORDS:
        return mapped
    return None


def _extract_repeat_count(text: str) -> int:
    m = _INLINE_REPEAT_RE.search(text)
    if not m:
        return 1
    num = m.group(1) or m.group(2)
    return max(1, min(8, int(num))) if num else 1


def _parse_chord_line(line: str) -> Optional[Tuple[List[Tuple[int, str, str]], int]]:
    """Se `line` for uma linha de acordes, retorna ([(col_idx, raw_sym, norm_id), ...], repeat_count).

    Retorna None se a linha for letra de música ou texto comum.
    """
    stripped = line.strip()
    if not stripped:
        return None

    # Ignora linhas de tablatura
    if _TAB_LINE_RE.match(line):
        return None

    # Ignora linhas de metadados comuns do Cifra Club
    lower = stripped.lower()
    if lower.startswith(("tom:", "afinação:", "afinacao:", "capotraste", "bpm:", "tuning:", "capo:")):
        return None

    # Tokeniza preservando a posição da coluna de cada acorde na linha
    matches = list(re.finditer(r"\S+", line))
    if not matches:
        return None

    chords_found: List[Tuple[int, str, str]] = []
    non_chord_words = 0
    repeat_count = 1

    for m in matches:
        raw_tok = m.group(0)
        if raw_tok in _CHORD_LINE_FILLERS:
            continue
        rm = _REPEAT_RE.match(raw_tok)
        if rm:
            num = rm.group(1) or rm.group(2)
            repeat_count = max(repeat_count, int(num))
            continue

        # Permite acordes colados por barra/hífen como "C-G-Am-F" ou "G|D|Em"
        if re.search(r"[|\-]", raw_tok) and not raw_tok.endswith("-") and not "(" in raw_tok:
            sub_parts = [p for p in re.split(r"[|\-–—]+", raw_tok) if p]
            if sub_parts and all(normalize_chord_symbol(p) is not None for p in sub_parts):
                offset = 0
                for sp in sub_parts:
                    cid = normalize_chord_symbol(sp)
                    if cid:
                        chords_found.append((m.start() + offset, sp, cid))
                    offset += len(sp) + 1
                continue

        cid = normalize_chord_symbol(raw_tok)
        if cid is not None:
            chords_found.append((m.start(), raw_tok.strip(".,;:()[]"), cid))
        else:
            non_chord_words += 1

    if not chords_found:
        return None

    total_meaningful = len(chords_found) + non_chord_words
    # Exige alta pureza de acordes para não confundir letra em português ("A vida é...") com cifra!
    if non_chord_words > 0:
        if len(chords_found) < 2:
            return None
        if (len(chords_found) / total_meaningful) < 0.72:
            return None

    return chords_found, repeat_count


def _is_tab_line(line: str) -> Optional[Tuple[str, str]]:
    """Retorna (string_label, content) se for uma linha de tablatura ASCII."""
    m = _TAB_LINE_RE.match(line)
    if not m:
        return None
    label = m.group(1)
    content = m.group(2)
    # Precisa ter pelo menos 4 hífens ou barras para não confundir texto comum
    if content.count("-") < 4:
        return None
    return label, content


def _map_tab_strings(labels: List[str]) -> List[int]:
    """Mapeia os rótulos das linhas de tablatura (de cima p/ baixo) para string_idx (0=6ª E .. 5=1ª e)."""
    n = len(labels)
    if n == 6:
        # Padrão universal de tablatura: topo = 1ª corda (e, idx 5), base = 6ª corda (E, idx 0)
        return [5, 4, 3, 2, 1, 0]

    mapping: List[int] = []
    used = set()
    for i, lbl in enumerate(labels):
        if lbl in ("1", "2", "3", "4", "5", "6"):
            s_idx = 6 - int(lbl)
        elif lbl == "e":
            s_idx = 5
        elif lbl in ("B", "b"):
            s_idx = 4
        elif lbl in ("G", "g"):
            s_idx = 3
        elif lbl in ("D", "d"):
            s_idx = 2
        elif lbl in ("A", "a"):
            s_idx = 1
        elif lbl == "E":
            s_idx = 5 if (i == 0 and 5 not in used) else 0
        else:
            s_idx = max(0, min(5, 5 - i))
        used.add(s_idx)
        mapping.append(s_idx)
    return mapping


def _parse_tab_block(tab_rows: List[Tuple[str, str]], start_beat: float, note_step_beats: float = 0.75, section: str = "") -> Tuple[List[ChartEvent], float]:
    """Converte um bloco de tablatura ASCII (4-6 linhas) em uma lista de ChartEvent(kind='note')."""
    if not tab_rows:
        return [], start_beat

    labels = [r[0] for r in tab_rows]
    contents = [r[1] for r in tab_rows]
    string_indices = _map_tab_strings(labels)
    max_len = max(len(c) for c in contents)
    padded = [c.ljust(max_len, "-") for c in contents]

    # Encontra todos os números de casa (1 ou 2 dígitos) com sua coluna inicial
    col_notes: Dict[int, List[Tuple[int, int]]] = {}
    for row_i, content in enumerate(padded):
        s_idx = string_indices[row_i]
        for m in re.finditer(r"\d{1,2}", content):
            fret = int(m.group(0))
            if 0 <= fret <= 15:
                col_notes.setdefault(m.start(), []).append((s_idx, fret))

    if not col_notes:
        return [], start_beat

    sorted_cols = sorted(col_notes.keys())
    # Estima espaçamento típico entre notas consecutivas na tablatura
    diffs = [b - a for a, b in zip(sorted_cols, sorted_cols[1:]) if (b - a) >= 1]
    median_diff = sorted(diffs)[len(diffs) // 2] if diffs else 3
    median_diff = max(2, min(8, median_diff))

    events: List[ChartEvent] = []
    cur_beat = start_beat
    prev_col = sorted_cols[0]

    for idx, col in enumerate(sorted_cols):
        if idx > 0:
            col_gap = col - prev_col
            ratio = col_gap / float(median_diff)
            if ratio >= 2.2:
                step = note_step_beats * 2.0
            elif ratio >= 1.45:
                step = note_step_beats * 1.5
            else:
                step = note_step_beats
            cur_beat += step
        prev_col = col

        # Se houver mais de uma nota na mesma coluna, prioriza a nota melódica mais aguda
        notes_here = col_notes[col]
        notes_here.sort(key=lambda item: item[0], reverse=True)
        s_idx, fret = notes_here[0]

        events.append(
            ChartEvent(
                beat=round(cur_beat, 3),
                kind="note",
                duration_beats=note_step_beats,
                string_idx=s_idx,
                fret=fret,
                hint="Tablatura",
                section=section if idx == 0 else "",
            )
        )

    return events, cur_beat + max(1.0, note_step_beats * 1.5)


def parse_cifra_text(
    raw_text: str,
    title: str = "Música Importada",
    artist: str = "Cifra Club",
    bpm: float = 88.0,
    beats_per_chord: float = 4.0,
    import_mode: str = "auto",  # "auto" (tab+acordes), "chords", "tabs"
    source_url: str = "",
) -> ParseSummary:
    """Converte texto de cifra/tablatura (Cifra Club, Ultimate Guitar, etc.) em uma `Lesson` jogável!"""
    lines = raw_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")

    # Tenta detectar BPM ou Tom no texto se não informado explicitamente
    detected_key = ""
    for ln in lines[:15]:
        km = re.search(r"\bTom\s*:\s*([A-G][#b]?m?)\b", ln, re.IGNORECASE)
        if km and not detected_key:
            detected_key = km.group(1)

    events: List[ChartEvent] = []
    cur_beat = 0.0
    cur_section = ""
    pending_section = ""
    sections_found: List[str] = []
    mapped_notes: Dict[str, str] = {}
    unique_chords_order: List[str] = []

    i = 0
    n_lines = len(lines)
    while i < n_lines:
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue

        # 1. Detecta cabeçalho de seção ([Intro], [Verso 1], [Refrão], [Solo], etc.)
        sec_m = _SECTION_BRACKET_RE.match(line)
        if not sec_m:
            sec_m = _SECTION_COLON_RE.match(line)
        if sec_m:
            sec_title = sec_m.group(1).strip().upper()
            rest = sec_m.group(2).strip()
            cur_section = sec_title
            pending_section = sec_title
            if sec_title not in sections_found:
                sections_found.append(sec_title)

            # Se há acordes na mesma linha após [Intro] (ex: "[Intro] C  Am  Bm  Em (2x)")
            if rest and import_mode != "tabs":
                parsed = _parse_chord_line(rest)
                if parsed is not None:
                    chords_found, rep = parsed
                    rep = max(rep, _extract_repeat_count(rest))
                    for r in range(rep):
                        for ci, (_col, raw_sym, norm_id) in enumerate(chords_found):
                            if norm_id not in unique_chords_order:
                                unique_chords_order.append(norm_id)
                            if raw_sym != norm_id:
                                mapped_notes[raw_sym] = norm_id
                            hint = f"{raw_sym} ({CHORDS[norm_id].name})" if raw_sym != norm_id else CHORDS[norm_id].name
                            events.append(
                                ChartEvent(
                                    beat=round(cur_beat, 3),
                                    kind="chord",
                                    duration_beats=beats_per_chord,
                                    chord_id=norm_id,
                                    strum="down",
                                    hint=hint,
                                    section=pending_section if (r == 0 and ci == 0) else "",
                                )
                            )
                            cur_beat += beats_per_chord
                    pending_section = ""
            i += 1
            continue

        # 2. Detecta bloco de tablatura ASCII (4 a 6 linhas consecutivas)
        tab_first = _is_tab_line(line)
        if tab_first is not None:
            tab_rows: List[Tuple[str, str]] = [tab_first]
            j = i + 1
            while j < n_lines and len(tab_rows) < 6:
                nxt_tab = _is_tab_line(lines[j])
                if nxt_tab is not None:
                    tab_rows.append(nxt_tab)
                    j += 1
                else:
                    break
            if len(tab_rows) >= 4:
                if import_mode in ("auto", "tabs"):
                    sec_lbl = pending_section or (cur_section if not events else "")
                    note_step = 0.75 if bpm >= 95 else 1.0
                    tab_evs, cur_beat = _parse_tab_block(tab_rows, cur_beat, note_step_beats=note_step, section=sec_lbl)
                    if tab_evs:
                        events.extend(tab_evs)
                        pending_section = ""
                i = j
                continue

        # 3. Detecta linha de acordes (com possível linha de letra logo abaixo!)
        if import_mode != "tabs":
            parsed = _parse_chord_line(line)
            if parsed is not None:
                chords_found, rep = parsed
                # Verifica se a linha seguinte é letra da música para exibir como dica!
                lyric_line = ""
                if i + 1 < n_lines:
                    nxt = lines[i + 1].strip()
                    if (
                        nxt
                        and not _is_tab_line(lines[i + 1])
                        and not _SECTION_BRACKET_RE.match(lines[i + 1])
                        and _parse_chord_line(lines[i + 1]) is None
                    ):
                        lyric_line = nxt
                        # Checa se a letra tem marcador "(2x)" no final
                        rep = max(rep, _extract_repeat_count(lyric_line))
                        i += 1  # consome linha de letra associada

                # Calcula duração de cada acorde (ajusta proporcionalmente quando há vários acordes colados)
                durations: List[float] = []
                if len(chords_found) == 1:
                    durations = [beats_per_chord]
                else:
                    cols = [c[0] for c in chords_found]
                    for ci in range(len(chords_found)):
                        if ci + 1 < len(chords_found):
                            gap_chars = cols[ci + 1] - cols[ci]
                            if gap_chars <= 5:
                                durations.append(max(2.0, beats_per_chord * 0.5))
                            else:
                                durations.append(beats_per_chord)
                        else:
                            durations.append(beats_per_chord)

                for r in range(rep):
                    for ci, (_col, raw_sym, norm_id) in enumerate(chords_found):
                        if norm_id not in unique_chords_order:
                            unique_chords_order.append(norm_id)
                        if raw_sym != norm_id:
                            mapped_notes[raw_sym] = norm_id
                        dur = durations[ci]
                        lyric_snip = lyric_line[:44] + ("..." if len(lyric_line) > 44 else "") if lyric_line else ""
                        if lyric_snip:
                            hint = f"{raw_sym} — {lyric_snip}"
                        elif raw_sym != norm_id:
                            hint = f"{raw_sym} (tocado como {norm_id})"
                        else:
                            hint = CHORDS[norm_id].name

                        sec_to_set = pending_section if (r == 0 and ci == 0) else ""
                        events.append(
                            ChartEvent(
                                beat=round(cur_beat, 3),
                                kind="chord",
                                duration_beats=dur,
                                chord_id=norm_id,
                                strum="down",
                                hint=hint,
                                section=sec_to_set,
                            )
                        )
                        cur_beat += dur
                pending_section = ""
                i += 1
                continue

        i += 1

    chord_count = sum(1 for e in events if e.kind == "chord")
    note_count = sum(1 for e in events if e.kind == "note")

    if chord_count > 0 and note_count > 0:
        mode = "mixed"
        category = "Música Completa"
    elif note_count > 0:
        mode = "notes"
        category = "Dedilhado"
    else:
        mode = "chords"
        category = "Acordes"

    # Estima dificuldade baseada nos acordes (pestana?) e número de acordes únicos
    has_barre = any(CHORDS[c].difficulty >= 3 for c in unique_chords_order if c in CHORDS)
    if has_barre or len(unique_chords_order) >= 7:
        difficulty = 4 if len(unique_chords_order) >= 6 else 3
    elif len(unique_chords_order) >= 4 or mode == "mixed":
        difficulty = 2
    else:
        difficulty = 1

    slug = _slugify(f"{artist}_{title}")
    chords_preview = ", ".join(unique_chords_order[:6]) + ("..." if len(unique_chords_order) > 6 else "")
    sub_parts = ["Importada"]
    if detected_key:
        sub_parts.append(f"Tom: {detected_key}")
    if chords_preview:
        sub_parts.append(f"Acordes: {chords_preview}")
    elif note_count:
        sub_parts.append(f"{note_count} notas de tablatura")

    desc_parts = [f"Importada de {'Cifra Club / Web' if source_url else 'cifra colada'}."]
    if unique_chords_order:
        desc_parts.append(f"Acordes: {', '.join(unique_chords_order)}.")
    if note_count > 0:
        desc_parts.append(f"Inclui {note_count} notas de tablatura.")

    eff_bpm = float(max(45.0, min(200.0, bpm)))
    lesson = Lesson(
        id=f"custom_{slug}",
        title=title.strip() or "Música Importada",
        subtitle=" • ".join(sub_parts),
        category=category,
        difficulty=difficulty,
        mode=mode,
        bpm=eff_bpm,
        description=" ".join(desc_parts),
        events=events,
        tier=5,  # Tier 5 = Músicas Importadas (Cifra Club / Custom)
        artist=artist.strip() or "Cifra Club",
        time_sig=4,
        groove=infer_groove_for_custom_song(eff_bpm, mode, time_sig=4),
    )

    return ParseSummary(
        lesson=lesson,
        chord_count=chord_count,
        note_count=note_count,
        unique_chords=unique_chords_order,
        sections_found=sections_found,
        mapped_notes=mapped_notes,
    )


def extract_cifra_from_html(html_text: str, source_url: str = "") -> FetchedCifra:
    """Extrai título, artista, BPM, tom e conteúdo da cifra de páginas HTML (Cifra Club e similares)."""
    # 1. Título e Artista
    title = ""
    artist = ""

    # Cifra Club usa <h1 class="t1">Título</h1> e <h2 class="t3"><a>Artista</a></h2>
    m_t1 = re.search(r'<h1[^>]*class="[^"]*\bt1\b[^"]*"[^>]*>(.*?)</h1>', html_text, re.IGNORECASE | re.DOTALL)
    m_t3 = re.search(r'<h2[^>]*class="[^"]*\bt3\b[^"]*"[^>]*>(.*?)</h2>', html_text, re.IGNORECASE | re.DOTALL)
    if m_t1:
        title = _strip_html(m_t1.group(1)).strip()
    if m_t3:
        artist = _strip_html(m_t3.group(1)).strip()

    # Fallback via <title> ou og:title (ex: "Tempo Perdido - Legião Urbana - Cifra Club")
    if not title:
        m_og = re.search(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']', html_text, re.IGNORECASE)
        raw_t = html.unescape(m_og.group(1)) if m_og else ""
        if not raw_t:
            m_tt = re.search(r"<title[^>]*>(.*?)</title>", html_text, re.IGNORECASE | re.DOTALL)
            raw_t = _strip_html(m_tt.group(1)) if m_tt else ""
        raw_t = re.sub(r"\s*[-|•]\s*Cifra\s*Club.*$", "", raw_t, flags=re.IGNORECASE).strip()
        raw_t = re.sub(r"\s*\(cifra.*?\)\s*$", "", raw_t, flags=re.IGNORECASE).strip()
        if " - " in raw_t:
            parts = raw_t.split(" - ", 1)
            title = title or parts[0].strip()
            artist = artist or parts[1].strip()
        elif raw_t:
            title = raw_t

    # Fallback pela URL (ex: cifraclub.com.br/legiao-urbana/tempo-perdido/)
    if source_url and (not title or not artist):
        parsed_u = urlparse(source_url)
        segs = [s for s in parsed_u.path.split("/") if s]
        if len(segs) >= 2:
            if not artist:
                artist = segs[-2].replace("-", " ").title()
            if not title:
                title = segs[-1].replace("-", " ").title()

    # 2. Tom, Capotraste e BPM
    key = ""
    m_key = re.search(r"Tom\s*:\s*(?:<[^>]+>)*\s*([A-G][#b]?m?)", html_text, re.IGNORECASE)
    if m_key:
        key = m_key.group(1).strip()

    capo = ""
    m_capo = re.search(r"Capotraste[^<\n]{0,30}", html_text, re.IGNORECASE)
    if m_capo:
        capo = _strip_html(m_capo.group(0)).strip()

    bpm = 88.0
    m_bpm = re.search(r'"(?:bpm|tempo)"\s*:\s*(\d{2,3})', html_text, re.IGNORECASE)
    if not m_bpm:
        m_bpm = re.search(r"\b(\d{2,3})\s*BPM\b", html_text, re.IGNORECASE)
    if m_bpm:
        val = int(m_bpm.group(1))
        if 45 <= val <= 200:
            bpm = float(val)

    # 3. Extração do bloco <pre> (onde o Cifra Club e a maioria dos sites de cifra renderizam acordes + tabs)
    pre_blocks = re.findall(r"<pre[^>]*>(.*?)</pre>", html_text, re.IGNORECASE | re.DOTALL)
    cleaned_blocks = []
    for blk in pre_blocks:
        # Remove scripts/styles eventuais dentro do bloco e preserva quebras de linha e espaços exatos!
        blk_no_br = re.sub(r"<br\s*/?>", "\n", blk, flags=re.IGNORECASE)
        txt = _strip_html(blk_no_br, collapse_spaces=False)
        if len(txt.strip()) >= 12:
            cleaned_blocks.append(txt.strip("\n"))

    raw_text = "\n\n".join(cleaned_blocks)
    if not raw_text.strip():
        # Caso a URL seja um arquivo .txt puro (sem tags HTML)
        if "<html" not in html_text.lower() and "<body" not in html_text.lower():
            raw_text = html_text.strip()

    return FetchedCifra(
        title=title or "Música do Cifra Club",
        artist=artist or "Cifra Club",
        raw_text=raw_text,
        bpm=bpm,
        key=key,
        capo=capo,
        source_url=source_url,
    )


def fetch_cifra_from_url(url: str, timeout: float = 12.0) -> FetchedCifra:
    """Baixa uma página de cifra (ex: Cifra Club) e extrai título, artista e cifra/tablatura."""
    clean_url = url.strip()
    if not clean_url:
        raise ValueError("Cole um link válido do Cifra Club ou outro site de cifras.")
    if not re.match(r"^https?://", clean_url, re.IGNORECASE):
        clean_url = "https://" + clean_url

    parsed = urlparse(clean_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("URL inválida. Exemplo: https://www.cifraclub.com.br/legiao-urbana/tempo-perdido/")

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.8",
        "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip",
    }
    req = urllib.request.Request(clean_url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw_bytes = resp.read()
            if resp.headers.get("Content-Encoding", "").lower() == "gzip":
                raw_bytes = gzip.decompress(raw_bytes)
            charset = resp.headers.get_content_charset() or "utf-8"
            html_text = raw_bytes.decode(charset, errors="replace")
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429):
            raise RuntimeError(
                f"O site bloqueou o download automático (HTTP {exc.code}). "
                "Copie a cifra no navegador e clique em 'Colar Cifra (Ctrl+V)'!"
            ) from exc
        raise RuntimeError(f"Erro ao acessar o link (HTTP {exc.code}). Verifique a URL ou cole a cifra manualmente.") from exc
    except Exception as exc:
        raise RuntimeError(
            f"Não foi possível baixar o link ({exc}). Verifique a internet ou use 'Colar Cifra (Ctrl+V)'."
        ) from exc

    fetched = extract_cifra_from_html(html_text, source_url=clean_url)
    if not fetched.raw_text.strip():
        raise RuntimeError(
            "Não encontrei o bloco de cifra (<pre>) nessa página. "
            "Copie o texto da cifra no navegador e clique em 'Colar Cifra (Ctrl+V)'!"
        )
    return fetched


def save_imported_lesson(lesson: Lesson) -> Path:
    """Salva a música em data/songs/<id>.json para aparecer no Menu principal."""
    from guitar_learn.music.chart_io import lesson_to_dict

    SONGS_DIR.mkdir(parents=True, exist_ok=True)
    path = SONGS_DIR / f"{lesson.id}.json"
    if not lesson.source or lesson.source == "builtin":
        lesson.source = "imported"
    path.write_text(json.dumps(lesson_to_dict(lesson), indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def delete_imported_lesson(lesson_id: str) -> bool:
    """Remove uma música do usuário salva em data/songs/ (nunca as lições embutidas)."""
    if not re.fullmatch(r"[a-z0-9_\-]{1,80}", lesson_id or ""):
        return False
    path = SONGS_DIR / f"{lesson_id}.json"
    if path.exists():
        path.unlink()
        return True
    return False


def _strip_html(text: str, collapse_spaces: bool = True) -> str:
    text = re.sub(r"<script[^>]*>.*?</script>", "", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<style[^>]*>.*?</style>", "", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    if collapse_spaces:
        text = re.sub(r"\s+", " ", text)
    return text


def _slugify(text: str) -> str:
    norm = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", norm).strip("_").lower()
    return (slug[:48] or "musica")
