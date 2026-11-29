"""Motor de Grooves musicais por gênero e seção (16 semicolcheias por compasso 4/4 ou 24 em 6/8).

Substitui a batida genérica de metrônomo por levadas reais para cada estilo musical:
- Baião/Xote (Asa Branca)
- Stomp Rock 4-no-chão (Seven Nation Army)
- Grunge sincopado (Come As You Are)
- Classic Rock (Smoke on the Water)
- Soul/R&B com clave/aro sincopado (Stand By Me)
- Rock Nacional (Pais e Filhos, Tempo Perdido)
- Alt Rock dinâmico (Zombie)
- Folk Acústico suave (Wish You Were Here)
- Balada 6/8 e Blues 6/8 (Nothing Else Matters, House of the Rising Sun)
- Acústico Suave (Aquecimento, Ode à Alegria) e Pop Acústico (Cifra Club)
"""
from __future__ import annotations

from typing import Dict, List, Tuple

DrumHit = Tuple[str, float]  # (kind, volume)


def classify_section_energy(section_name: str, mode: str = "mixed") -> str:
    """Classifica o nome da seção musical em 'intro', 'verse', 'chorus', 'bridge' ou 'outro'."""
    s = (section_name or "").upper()
    if any(k in s for k in ("OUTRO", "FINAL", "ENCERRAMENTO", "DESPEDIDA", "CODA")):
        return "outro"
    if any(k in s for k in ("REFRÃO", "REFRAO", "CHORUS", "CLÍMAX", "CLIMAX", "EXPLOSÃO", "EXPLOSAO", "SOLO")):
        return "chorus"
    if any(k in s for k in ("PRÉ-REFRÃO", "PRE-REFRAO", "PONTE", "BRIDGE")):
        return "bridge"
    if any(k in s for k in ("INTRO", "AQUECIMENTO", "INTERLÚDIO", "INTERLUDIO", "DEDILHADO", "ARPEJO", "SUAVE")):
        return "intro"
    if any(k in s for k in ("VERSO", "PARTE", "TEMA", "BLOCO", "BASE", "LEVADA")):
        return "verse"
    return "intro" if mode == "notes" else "verse"


def infer_groove_for_custom_song(bpm: float, mode: str, time_sig: int = 4) -> str:
    """Escolhe automaticamente um groove adequado para músicas importadas do Cifra Club."""
    if time_sig == 6:
        return "ballad_68" if bpm <= 110 else "blues_68"
    if mode == "notes":
        return "soft_acoustic" if bpm <= 92 else "folk_rock"
    if bpm <= 78:
        return "slow_ballad"
    if bpm >= 106:
        return "rock_nacional"
    return "acoustic_pop"


# Padrões 4/4 em grade de 16 semicolcheias (step 0..15):
# Beat 1 = 0, Beat 2 = 4, Beat 3 = 8, Beat 4 = 12
# Colcheias nos contratempos: 2, 6, 10, 14 | Semicolcheias sincopadas: 3, 7, 11, 15
_GROOVES_44: Dict[str, Dict[str, Dict[int, List[DrumHit]]]] = {
    # 1. Acústico suave (Aquecimento, Ode à Alegria): percussão levíssima sem bateria pesada
    "soft_acoustic": {
        "intro": {
            0: [("shaker", 0.08)],
            4: [("rim", 0.08)],
            8: [("shaker", 0.07)],
            12: [("rim", 0.08)],
        },
        "verse": {
            0: [("kick", 0.12), ("shaker", 0.09)],
            4: [("rim", 0.10), ("shaker", 0.07)],
            6: [("shaker", 0.06)],
            8: [("shaker", 0.08)],
            10: [("kick", 0.09)],
            12: [("rim", 0.10), ("shaker", 0.07)],
            14: [("shaker", 0.06)],
        },
        "chorus": {
            0: [("kick", 0.14), ("shaker", 0.10)],
            4: [("rim", 0.12), ("shaker", 0.08)],
            6: [("shaker", 0.07)],
            8: [("kick", 0.11), ("shaker", 0.09)],
            12: [("rim", 0.12), ("shaker", 0.08)],
            14: [("shaker", 0.07)],
        },
    },

    # 2. Baião / Xote nordestino (Asa Branca): zabumba sincopada + triângulo/ganzá!
    "baiao": {
        "intro": {
            0: [("kick", 0.16), ("shaker", 0.09)],
            3: [("kick", 0.11)],
            4: [("shaker", 0.11)],
            6: [("rim", 0.10)],
            8: [("kick", 0.15), ("shaker", 0.09)],
            11: [("kick", 0.11)],
            12: [("shaker", 0.11)],
            14: [("rim", 0.10)],
        },
        "verse": {
            0: [("kick", 0.19), ("shaker", 0.10)],
            2: [("shaker", 0.06)],
            3: [("kick", 0.13)],
            4: [("rim", 0.11), ("shaker", 0.12)],
            6: [("kick", 0.14), ("shaker", 0.07)],
            8: [("kick", 0.18), ("shaker", 0.10)],
            10: [("shaker", 0.06)],
            11: [("kick", 0.13)],
            12: [("rim", 0.11), ("shaker", 0.12)],
            14: [("kick", 0.14), ("shaker", 0.07)],
        },
        "chorus": {
            0: [("kick", 0.21), ("shaker", 0.12)],
            2: [("shaker", 0.07)],
            3: [("kick", 0.15)],
            4: [("snare", 0.12), ("shaker", 0.13)],
            6: [("kick", 0.16), ("rim", 0.09)],
            8: [("kick", 0.20), ("shaker", 0.12)],
            10: [("shaker", 0.07)],
            11: [("kick", 0.15)],
            12: [("snare", 0.12), ("shaker", 0.13)],
            14: [("kick", 0.16), ("rim", 0.09)],
        },
    },

    # 3. Grunge 90s (Come As You Are): bumbo sincopado + caixa seca em 2 e 4
    "grunge": {
        "intro": {
            0: [("hat", 0.09)],
            4: [("rim", 0.09), ("hat", 0.08)],
            8: [("hat", 0.09)],
            12: [("rim", 0.09), ("hat", 0.08)],
        },
        "verse": {
            0: [("kick", 0.20), ("hat", 0.10)],
            2: [("hat", 0.06)],
            4: [("snare", 0.16), ("hat", 0.10)],
            6: [("kick", 0.15), ("hat", 0.06)],
            8: [("hat", 0.09)],
            10: [("kick", 0.18), ("hat", 0.07)],
            12: [("snare", 0.16), ("hat", 0.10)],
            14: [("hat", 0.06)],
        },
        "chorus": {
            0: [("kick", 0.23), ("open_hat", 0.11)],
            2: [("hat", 0.07)],
            4: [("snare", 0.19), ("hat", 0.10)],
            6: [("kick", 0.17), ("hat", 0.07)],
            8: [("kick", 0.20), ("open_hat", 0.10)],
            10: [("kick", 0.18), ("hat", 0.07)],
            12: [("snare", 0.19), ("hat", 0.10)],
            14: [("kick", 0.14), ("hat", 0.08)],
        },
    },

    # 4. Stomp Rock (Seven Nation Army): o clássico 4-no-chão de estádio!
    "stomp_rock": {
        "intro": {
            0: [("kick", 0.22)],
            4: [("kick", 0.20)],
            8: [("kick", 0.22)],
            12: [("kick", 0.20)],
        },
        "verse": {
            0: [("kick", 0.22), ("hat", 0.08)],
            4: [("kick", 0.20), ("rim", 0.10)],
            8: [("kick", 0.22), ("hat", 0.08)],
            12: [("kick", 0.20), ("rim", 0.10)],
        },
        "bridge": {
            0: [("kick", 0.21), ("tom", 0.15)],
            2: [("tom", 0.12)],
            4: [("kick", 0.21), ("snare", 0.15)],
            6: [("tom", 0.13)],
            8: [("kick", 0.22), ("tom", 0.16)],
            10: [("snare", 0.14)],
            12: [("kick", 0.23), ("snare", 0.18)],
            14: [("snare", 0.16)],
        },
        "chorus": {
            0: [("kick", 0.24), ("open_hat", 0.11)],
            2: [("hat", 0.07)],
            4: [("kick", 0.22), ("snare", 0.20)],
            6: [("hat", 0.07)],
            8: [("kick", 0.24), ("open_hat", 0.11)],
            10: [("hat", 0.07)],
            12: [("kick", 0.22), ("snare", 0.20)],
            14: [("hat", 0.08)],
        },
    },

    # 5. Classic Rock (Smoke on the Water)
    "classic_rock": {
        "intro": {
            0: [("hat", 0.11), ("kick", 0.14)],
            4: [("hat", 0.09), ("rim", 0.10)],
            8: [("hat", 0.11), ("kick", 0.14)],
            12: [("hat", 0.09), ("rim", 0.10)],
        },
        "verse": {
            0: [("kick", 0.20), ("hat", 0.10)],
            2: [("hat", 0.06)],
            4: [("snare", 0.16), ("hat", 0.10)],
            6: [("hat", 0.06)],
            8: [("kick", 0.18), ("hat", 0.10)],
            10: [("kick", 0.15), ("hat", 0.06)],
            12: [("snare", 0.16), ("hat", 0.10)],
            14: [("hat", 0.07)],
        },
        "chorus": {
            0: [("kick", 0.23), ("open_hat", 0.11)],
            2: [("hat", 0.07)],
            4: [("snare", 0.19), ("hat", 0.10)],
            6: [("kick", 0.16), ("hat", 0.07)],
            8: [("kick", 0.21), ("hat", 0.10)],
            10: [("kick", 0.16), ("hat", 0.07)],
            12: [("snare", 0.19), ("open_hat", 0.10)],
            14: [("hat", 0.07)],
        },
    },

    # 6. Balada Lenta (Primeiros Acordes, Knockin' on Heaven's Door): groove espaçado e calmo
    "slow_ballad": {
        "intro": {
            0: [("kick", 0.15), ("shaker", 0.08)],
            4: [("shaker", 0.06)],
            8: [("rim", 0.11), ("shaker", 0.08)],
            12: [("shaker", 0.06)],
        },
        "verse": {
            0: [("kick", 0.18), ("hat", 0.09)],
            4: [("rim", 0.12), ("hat", 0.07)],
            6: [("kick", 0.12)],
            8: [("kick", 0.16), ("hat", 0.09)],
            12: [("snare", 0.14), ("hat", 0.08)],
            14: [("hat", 0.05)],
        },
        "chorus": {
            0: [("kick", 0.21), ("hat", 0.10)],
            2: [("hat", 0.06)],
            4: [("snare", 0.16), ("hat", 0.09)],
            6: [("kick", 0.15), ("hat", 0.06)],
            8: [("kick", 0.19), ("hat", 0.10)],
            10: [("kick", 0.14), ("hat", 0.06)],
            12: [("snare", 0.17), ("hat", 0.09)],
            14: [("hat", 0.06)],
        },
    },

    # 7. Soul / R&B Groove (Stand By Me): o balanço sincopado clássico de percussão!
    "soul_groove": {
        "intro": {
            0: [("kick", 0.15), ("shaker", 0.08)],
            3: [("rim", 0.11)],
            6: [("rim", 0.12)],
            8: [("shaker", 0.08)],
            12: [("rim", 0.12)],
            14: [("shaker", 0.07)],
        },
        "verse": {
            0: [("kick", 0.19), ("shaker", 0.09)],
            2: [("shaker", 0.06)],
            3: [("rim", 0.12)],
            4: [("shaker", 0.08)],
            6: [("kick", 0.15), ("rim", 0.13)],
            8: [("shaker", 0.09)],
            10: [("kick", 0.17), ("shaker", 0.06)],
            12: [("snare", 0.14), ("rim", 0.10)],
            14: [("shaker", 0.07)],
        },
        "chorus": {
            0: [("kick", 0.22), ("shaker", 0.10)],
            2: [("shaker", 0.07)],
            3: [("rim", 0.13)],
            4: [("snare", 0.14), ("shaker", 0.09)],
            6: [("kick", 0.17), ("rim", 0.13)],
            8: [("shaker", 0.10)],
            10: [("kick", 0.19), ("shaker", 0.07)],
            12: [("snare", 0.17), ("shaker", 0.09)],
            14: [("shaker", 0.07)],
        },
    },

    # 8. Rock Nacional (Pais e Filhos, Tempo Perdido): pulsação viva com intro leve e refrão aberto
    "rock_nacional": {
        "intro": {
            0: [("shaker", 0.09), ("kick", 0.12)],
            4: [("rim", 0.10)],
            8: [("shaker", 0.08)],
            10: [("kick", 0.10)],
            12: [("rim", 0.10)],
        },
        "verse": {
            0: [("kick", 0.20), ("hat", 0.10)],
            2: [("hat", 0.06)],
            4: [("snare", 0.16), ("hat", 0.10)],
            6: [("kick", 0.15), ("hat", 0.06)],
            8: [("kick", 0.18), ("hat", 0.10)],
            10: [("hat", 0.06)],
            12: [("snare", 0.16), ("hat", 0.10)],
            14: [("kick", 0.13), ("hat", 0.07)],
        },
        "chorus": {
            0: [("kick", 0.23), ("open_hat", 0.11)],
            2: [("hat", 0.07)],
            4: [("snare", 0.19), ("hat", 0.10)],
            6: [("kick", 0.17), ("hat", 0.07)],
            8: [("kick", 0.21), ("open_hat", 0.10)],
            10: [("kick", 0.15), ("hat", 0.07)],
            12: [("snare", 0.19), ("hat", 0.10)],
            14: [("kick", 0.15), ("hat", 0.08)],
        },
    },

    # 9. Alt Rock (Zombie): intro atmosférica -> verso tenso -> refrão pesado!
    "alt_rock": {
        "intro": {
            0: [("kick", 0.14), ("hat", 0.07)],
            8: [("hat", 0.07)],
            12: [("rim", 0.09)],
        },
        "verse": {
            0: [("kick", 0.19), ("hat", 0.10)],
            2: [("hat", 0.06)],
            4: [("snare", 0.16), ("hat", 0.09)],
            6: [("hat", 0.06)],
            8: [("kick", 0.18), ("hat", 0.10)],
            10: [("kick", 0.15), ("hat", 0.06)],
            12: [("snare", 0.17), ("hat", 0.09)],
            14: [("hat", 0.06)],
        },
        "chorus": {
            0: [("kick", 0.24), ("open_hat", 0.12)],
            2: [("kick", 0.16), ("hat", 0.08)],
            4: [("snare", 0.21), ("hat", 0.10)],
            6: [("hat", 0.08)],
            8: [("kick", 0.23), ("open_hat", 0.11)],
            10: [("kick", 0.18), ("hat", 0.08)],
            12: [("snare", 0.21), ("hat", 0.10)],
            14: [("tom", 0.14), ("hat", 0.08)],
        },
    },

    # 10. Folk Rock Acústico (Wish You Were Here): respira na intro, quente no verso
    "folk_rock": {
        "intro": {
            0: [("shaker", 0.07)],
            8: [("shaker", 0.06)],
        },
        "verse": {
            0: [("kick", 0.16), ("shaker", 0.09)],
            4: [("rim", 0.11), ("shaker", 0.07)],
            6: [("shaker", 0.06)],
            8: [("shaker", 0.08)],
            10: [("kick", 0.14), ("shaker", 0.06)],
            12: [("snare", 0.13), ("shaker", 0.08)],
            14: [("shaker", 0.06)],
        },
        "chorus": {
            0: [("kick", 0.19), ("shaker", 0.10)],
            4: [("snare", 0.15), ("shaker", 0.08)],
            6: [("kick", 0.14)],
            8: [("kick", 0.17), ("shaker", 0.09)],
            10: [("kick", 0.13)],
            12: [("snare", 0.16), ("shaker", 0.09)],
            14: [("shaker", 0.07)],
        },
    },

    # 11. Pop Acústico (padrão versátil p/ músicas importadas do Cifra Club)
    "acoustic_pop": {
        "intro": {
            0: [("kick", 0.14), ("shaker", 0.08)],
            4: [("rim", 0.10)],
            8: [("shaker", 0.08)],
            10: [("kick", 0.11)],
            12: [("rim", 0.10)],
        },
        "verse": {
            0: [("kick", 0.18), ("shaker", 0.09)],
            2: [("shaker", 0.05)],
            4: [("rim", 0.12), ("hat", 0.08)],
            6: [("kick", 0.14), ("shaker", 0.06)],
            8: [("hat", 0.08)],
            10: [("kick", 0.15), ("shaker", 0.06)],
            12: [("snare", 0.14), ("hat", 0.09)],
            14: [("shaker", 0.06)],
        },
        "chorus": {
            0: [("kick", 0.21), ("open_hat", 0.10)],
            2: [("hat", 0.06)],
            4: [("snare", 0.17), ("hat", 0.09)],
            6: [("kick", 0.16), ("hat", 0.06)],
            8: [("kick", 0.19), ("hat", 0.09)],
            10: [("kick", 0.15), ("hat", 0.06)],
            12: [("snare", 0.18), ("hat", 0.09)],
            14: [("shaker", 0.07)],
        },
    },

    # 12. Lo-Fi / Trap Acústico (Konai, Kamaitachi, Baco Exu do Blues, Matuê, MOB79):
    # Half-time moderno com caixa/rim no tempo 3 (step 8), chimbal sincopado em semicolcheia e sub-bumbo!
    "lofi_trap": {
        "intro": {
            0: [("shaker", 0.07)],
            4: [("hat", 0.06)],
            8: [("rim", 0.10)],
            12: [("hat", 0.06)],
        },
        "verse": {
            0: [("kick", 0.21), ("hat", 0.09)],
            2: [("hat", 0.06)],
            4: [("hat", 0.08)],
            6: [("kick", 0.15), ("hat", 0.07)],
            7: [("hat", 0.05)],
            8: [("snare", 0.15), ("rim", 0.10), ("hat", 0.09)],
            10: [("hat", 0.07)],
            11: [("kick", 0.16)],
            12: [("hat", 0.08)],
            14: [("hat", 0.06)],
            15: [("hat", 0.05)],
        },
        "chorus": {
            0: [("kick", 0.24), ("open_hat", 0.10)],
            2: [("hat", 0.08)],
            3: [("hat", 0.06)],
            4: [("hat", 0.09)],
            6: [("kick", 0.18), ("hat", 0.08)],
            7: [("hat", 0.06)],
            8: [("snare", 0.19), ("rim", 0.11), ("hat", 0.09)],
            10: [("kick", 0.17), ("hat", 0.08)],
            11: [("hat", 0.06)],
            12: [("hat", 0.09)],
            14: [("kick", 0.15), ("hat", 0.07)],
            15: [("hat", 0.06)],
        },
    },
}

# Padrões 6/8 em grade de 24 passos (4 subdivisões x 6 batidas: batidas em 0, 4, 8, 12, 16, 20)
_GROOVES_68: Dict[str, Dict[str, Dict[int, List[DrumHit]]]] = {
    # Balada 6/8 (Nothing Else Matters): intro quase em silêncio -> balada rock crescente!
    "ballad_68": {
        "intro": {
            0: [("shaker", 0.07)],
            12: [("shaker", 0.06)],
        },
        "verse": {
            0: [("kick", 0.18), ("hat", 0.09)],
            4: [("hat", 0.06)],
            8: [("hat", 0.07)],
            12: [("rim", 0.13), ("hat", 0.09)],
            16: [("hat", 0.06)],
            20: [("kick", 0.13), ("hat", 0.07)],
        },
        "chorus": {
            0: [("kick", 0.22), ("open_hat", 0.10)],
            4: [("hat", 0.07)],
            8: [("hat", 0.08)],
            12: [("snare", 0.18), ("hat", 0.09)],
            16: [("hat", 0.07)],
            20: [("kick", 0.17), ("hat", 0.08)],
        },
    },

    # Blues / Rock 6/8 (House of the Rising Sun)
    "blues_68": {
        "intro": {
            0: [("kick", 0.16), ("hat", 0.08)],
            4: [("hat", 0.06)],
            8: [("hat", 0.07)],
            12: [("rim", 0.12), ("hat", 0.08)],
            16: [("hat", 0.06)],
            20: [("hat", 0.07)],
        },
        "verse": {
            0: [("kick", 0.19), ("hat", 0.09)],
            4: [("hat", 0.06)],
            8: [("hat", 0.08)],
            12: [("snare", 0.15), ("hat", 0.09)],
            16: [("hat", 0.06)],
            20: [("kick", 0.14), ("hat", 0.08)],
        },
        "chorus": {
            0: [("kick", 0.23), ("open_hat", 0.11)],
            4: [("hat", 0.07)],
            8: [("kick", 0.15), ("hat", 0.08)],
            12: [("snare", 0.19), ("hat", 0.10)],
            16: [("hat", 0.07)],
            20: [("kick", 0.18), ("hat", 0.09)],
        },
    },
}


def get_groove_hits(
    groove: str,
    time_sig: int,
    step_index: int,
    section_energy: str,
    is_section_start: bool = False,
) -> List[DrumHit]:
    """Retorna os toques de bateria/percussão para a semicolcheia atual (`step_index`).

    `step_index = int(floor(current_beat * 4))`:
    - Negativo (< 0): contagem inicial de baquetas (1, 2, 3, 4!).
    - >= 0: toca o groove específico da música adaptado à energia da seção (intro/verse/chorus/bridge/outro).
    """
    # Contagem inicial (count-in): baquetas secas apenas nos tempos inteiros!
    if step_index < 0:
        if step_index % 4 == 0:
            beat_num = step_index // 4
            accent = (beat_num == -4 or beat_num == -1)
            return [("rim", 0.18 if accent else 0.13)]
        return []

    steps_per_bar = max(3, time_sig) * 4
    step_in_bar = step_index % steps_per_bar
    bar_idx = step_index // steps_per_bar

    # Mapeia energia para o sub-padrão disponível no groove
    tier_key = section_energy
    if tier_key == "outro":
        tier_key = "intro"

    if time_sig == 6:
        g_map = _GROOVES_68.get(groove, _GROOVES_68["ballad_68"])
    else:
        g_map = _GROOVES_44.get(groove, _GROOVES_44["acoustic_pop"])

    pattern = g_map.get(tier_key) or g_map.get("verse") or g_map.get("intro", {})
    hits = list(pattern.get(step_in_bar, []))

    # Prato (crash) suave na entrada de Refrão / Clímax para marcar a dinâmica da banda!
    if is_section_start and step_in_bar == 0 and section_energy == "chorus":
        hits.append(("crash", 0.13))

    # Pequena virada musical no final de cada 4º compasso durante versos/refrões (evita monotonia!)
    if (
        time_sig == 4
        and section_energy in ("verse", "chorus")
        and groove not in ("soft_acoustic", "folk_rock")
        and (bar_idx % 4) == 3
    ):
        if step_in_bar == 14:
            hits.append(("tom", 0.13))
        elif step_in_bar == 15:
            hits.append(("snare", 0.11))

    return hits
