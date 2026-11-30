"""Configurações globais, cores, persistência de preferências e progresso do jogador."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

APP_TITLE = "Violão Flash — Aprenda Violão de Verdade"
DEFAULT_WIDTH = 1280
DEFAULT_HEIGHT = 720
FPS = 60

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
SONGS_DIR = DATA_DIR / "songs"
SKINS_DIR = DATA_DIR / "skins"
EXPORT_DIR = DATA_DIR / "export"
IMPORT_DIR = DATA_DIR / "import"
SETTINGS_FILE = DATA_DIR / "settings.json"

# Extensões próprias do jogo (ambas são arquivos ZIP com um manifest.json dentro)
CHART_EXT = ".vfchart"   # música/fase (chart + metadados)
SKIN_EXT = ".vfskin"     # aparência (cores + sprites)
PROGRESS_FILE = DATA_DIR / "progress.json"

# Áudio / DSP
SAMPLE_RATE = 44100
BLOCK_SIZE = 512          # ~11.6 ms de atualização
ANALYSIS_WINDOW = 4096    # ~92.9 ms -> excelente resolução até E2 (82.4 Hz)
MIN_GUITAR_HZ = 70.0
MAX_GUITAR_HZ = 1100.0

# Cores das 6 cordas (6ª corda Mi grave -> 1ª corda Mi agudo)
STRING_COLORS = [
    (255, 71, 87),    # 6ª E2 - Vermelho
    (255, 195, 18),   # 5ª A2 - Amarelo
    (30, 144, 255),   # 4ª D3 - Azul
    (255, 127, 80),   # 3ª G3 - Laranja
    (46, 213, 115),   # 2ª B3 - Verde
    (165, 94, 234),   # 1ª E4 - Roxo
]

STRING_NAMES = ["6ª E", "5ª A", "4ª D", "3ª G", "2ª B", "1ª e"]
STRING_SHORT = ["E", "A", "D", "G", "B", "e"]
STRING_OPEN_MIDI = [40, 45, 50, 55, 59, 64]  # E2, A2, D3, G3, B3, E4

# Tema visual Arcade Rock Neon (preto carbono + azul elétrico + roxo + magenta + detalhes vermelhos)
COLOR_BG = (8, 9, 15)
COLOR_BG_ALT = (13, 15, 25)
COLOR_PANEL = (17, 20, 33)
COLOR_PANEL_LIGHT = (26, 30, 50)
COLOR_BORDER = (52, 60, 96)
COLOR_TEXT = (244, 246, 255)
COLOR_TEXT_DIM = (146, 156, 190)
COLOR_ACCENT = (0, 212, 255)        # Azul elétrico principal
COLOR_ACCENT_2 = (148, 72, 255)     # Roxo neon
COLOR_MAGENTA = (255, 42, 138)      # Magenta neon
COLOR_SUCCESS = (38, 224, 136)      # Verde laser (afinado / perfeito / ativo)
COLOR_WARNING = (255, 196, 38)      # Dourado / âmbar (estrelas / recorde / rank S)
COLOR_DANGER = (255, 46, 77)        # Vermelho palco (alertas / erro / detalhes)

RANK_COLORS = {
    "S": (255, 204, 48),
    "A": (0, 212, 255),
    "B": (162, 88, 255),
    "C": (255, 42, 138),
    "D": (255, 58, 84),
}


def compute_arcade_rank(accuracy: float, hit_count: int = 0, total_notes: int = 0) -> str:
    """Calcula a classificação arcade (S, A, B, C, D) de acordo com precisão e aproveitamento."""
    if total_notes > 0 and hit_count == 0:
        return "D"
    if accuracy >= 95.0 and (total_notes == 0 or hit_count >= max(1, int(total_notes * 0.90))):
        return "S"
    if accuracy >= 88.0:
        return "A"
    if accuracy >= 75.0:
        return "B"
    if accuracy >= 55.0:
        return "C"
    return "D"


def compute_max_possible_score(num_events: int) -> int:
    """Pontuação máxima teórica da música (todos PERFEITO com multiplicador 1x -> 4x)."""
    total = 0
    for i in range(max(0, int(num_events))):
        combo = i + 1
        mult = 4 if combo >= 20 else (3 if combo >= 12 else (2 if combo >= 5 else 1))
        total += 100 * mult
    return total


@dataclass
class UserSettings:
    input_device: Optional[int] = None      # None = microfone padrão do sistema
    noise_gate: float = 0.030               # Threshold RMS (faixa do violão) para ignorar ruído e conversa
    calibrated_noise_floor: float = 0.0     # Piso de ruído/voz medido na calibração
    mic_gain: float = 1.0                   # Ganho digital aplicado ao sinal do microfone
    pluck_only_mode: bool = True            # Exige ataque de toque + estabilidade de corda (bloqueia voz!)
    pitch_tolerance_cents: float = 44.0     # Tolerância em cents para aceitar nota (acomoda ataque das cordas graves)
    chord_threshold: float = 0.66           # Similaridade mínima (0..1) para reconhecer acorde polifônico
    wait_mode_default: bool = False         # False = Modo Guitar Hero (ritmo contínuo); True = Modo Treino
    metronome_enabled: bool = False         # Clique seco de metrônomo
    backing_drums_enabled: bool = True      # Bateria/ritmo suave estilo Guitar Hero (não interfere no mic)
    guide_audio_enabled: bool = False       # Toca som de referência (recomendado usar fone de ouvido)
    keyboard_sim_mode: bool = False         # Permite testar sem microfone usando teclas 1..6 / ESPAÇO
    speed_multiplier: float = 1.0           # Velocidade da pista (0.5, 0.75, 1.0)
    audio_latency_ms: float = 140.0         # Compensação do tempo de resposta do microfone (ms)
    # Frequência exata (Hz) calibrada para cada corda solta [6ª E, 5ª A, 4ª D, 3ª G, 2ª B, 1ª e]
    # 0.0 = usa o padrão universal A=440 Hz
    calibrated_string_hz: List[float] = field(default_factory=lambda: [0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    skin_id: str = "default"                # Skin ativa (pasta em data/skins/ ou "default")
    ui_sfx_enabled: bool = True             # Efeitos sonoros leves nos botões e menus arcade
    menu_music_enabled: bool = True         # Música ambiente de fundo na tela inicial e menus
    highway_sway_enabled: bool = True       # Balanço 3D da pista e das notas no ritmo da música

    def get_string_open_hz(self, string_idx: int) -> float:
        """Retorna a frequência (Hz) calibrada da corda solta ou o padrão 440Hz."""
        if 0 <= string_idx < len(self.calibrated_string_hz):
            hz = float(self.calibrated_string_hz[string_idx])
            if 55.0 <= hz <= 500.0:
                return hz
        midi = STRING_OPEN_MIDI[max(0, min(5, string_idx))]
        return 440.0 * (2.0 ** ((midi - 69.0) / 12.0))

    def get_target_freq(self, string_idx: int, fret: int) -> float:
        """Calcula o Hz exato alvo para (corda, casa) usando a calibração real do violão do usuário."""
        base_hz = self.get_string_open_hz(string_idx)
        return base_hz * (2.0 ** (fret / 12.0))

    @property
    def calibrated_strings_count(self) -> int:
        return sum(1 for hz in self.calibrated_string_hz[:6] if 55.0 <= float(hz) <= 500.0)

    @classmethod
    def load(cls) -> "UserSettings":
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if not SETTINGS_FILE.exists():
            return cls()
        try:
            raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            valid = {k: v for k, v in raw.items() if k in cls.__dataclass_fields__}
            if "calibrated_string_hz" in valid:
                arr = valid["calibrated_string_hz"]
                if isinstance(arr, list) and len(arr) == 6:
                    valid["calibrated_string_hz"] = [float(x) for x in arr]
                else:
                    valid["calibrated_string_hz"] = [0.0] * 6
            return cls(**valid)
        except Exception:
            return cls()

    def save(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(
            json.dumps(asdict(self), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )


@dataclass
class LessonRecord:
    best_score: int = 0
    best_accuracy: float = 0.0
    best_stars: int = 0
    best_combo: int = 0
    best_rank: str = ""
    plays: int = 0


_RANK_ORDER = {"": 0, "D": 1, "C": 2, "B": 3, "A": 4, "S": 5}


@dataclass
class PlayerProgress:
    records: Dict[str, LessonRecord] = field(default_factory=dict)

    @classmethod
    def load(cls) -> "PlayerProgress":
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if not PROGRESS_FILE.exists():
            return cls()
        try:
            raw = json.loads(PROGRESS_FILE.read_text(encoding="utf-8"))
            valid_fields = set(LessonRecord.__dataclass_fields__.keys())
            records = {}
            for k, v in raw.get("records", {}).items():
                if isinstance(v, dict):
                    clean = {fk: fv for fk, fv in v.items() if fk in valid_fields}
                    rec = LessonRecord(**clean)
                    if not rec.best_rank and rec.plays > 0:
                        rec.best_rank = compute_arcade_rank(rec.best_accuracy)
                    records[k] = rec
            return cls(records=records)
        except Exception:
            return cls()

    def update(
        self,
        lesson_id: str,
        score: int,
        accuracy: float,
        stars: int,
        max_combo: int = 0,
        rank: str = "",
    ) -> bool:
        """Salva resultado e retorna True se houve NOVO RECORDE PESSOAL de pontuação."""
        rec = self.records.get(lesson_id, LessonRecord())
        prev_best = rec.best_score
        is_new_record = score > 0 and (rec.plays == 0 or score > prev_best)
        rec.plays += 1
        rec.best_score = max(rec.best_score, score)
        rec.best_accuracy = max(rec.best_accuracy, accuracy)
        rec.best_stars = max(rec.best_stars, stars)
        rec.best_combo = max(rec.best_combo, max_combo)
        calc_rank = rank or compute_arcade_rank(accuracy)
        if _RANK_ORDER.get(calc_rank, 0) >= _RANK_ORDER.get(rec.best_rank, 0):
            rec.best_rank = calc_rank
        self.records[lesson_id] = rec
        self.save()
        return is_new_record

    def save(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        payload = {
            "records": {k: asdict(v) for k, v in self.records.items()}
        }
        PROGRESS_FILE.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
