"""Motor de renderização 3D em perspectiva para a pista de violão, notas em relevo 3D e balanço rítmico."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional, Tuple

import pygame

from guitar_learn import skins as skins_mod
from guitar_learn.config import (
    COLOR_ACCENT,
    COLOR_ACCENT_2,
    COLOR_MAGENTA,
    COLOR_SUCCESS,
    COLOR_TEXT,
    COLOR_TEXT_DIM,
    COLOR_WARNING,
    STRING_COLORS,
    STRING_SHORT,
)
from guitar_learn.music.chords import CHORDS
from guitar_learn.ui.theme import draw_centered_text, draw_text

# Tabela pré-calculada de 24 vértices para elipses 3D suaves com rotação de câmera
_ELLIPSE_N = 24
_UNIT_CIRCLE: List[Tuple[float, float]] = [
    (math.cos(2.0 * math.pi * i / _ELLIPSE_N), math.sin(2.0 * math.pi * i / _ELLIPSE_N))
    for i in range(_ELLIPSE_N)
]
# Arco frontal (0 .. pi, lado virado para a câmera) para extrusão lateral 3D dos cilindros
_FRONT_ARC_N = 12
_FRONT_ARC: List[Tuple[float, float]] = [
    (math.cos(math.pi * i / _FRONT_ARC_N), math.sin(math.pi * i / _FRONT_ARC_N))
    for i in range(_FRONT_ARC_N + 1)
]


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge1 == edge0:
        return 0.0
    t = _clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _scale_color(col: Tuple[int, int, int], factor: float, lift: float = 0.0) -> Tuple[int, int, int]:
    return (
        int(_clamp(col[0] * factor + lift, 0, 255)),
        int(_clamp(col[1] * factor + lift, 0, 255)),
        int(_clamp(col[2] * factor + lift, 0, 255)),
    )


def _lerp_color(
    a: Tuple[int, int, int],
    b: Tuple[int, int, int],
    t: float,
) -> Tuple[int, int, int]:
    t = _clamp(t, 0.0, 1.0)
    return (
        int(a[0] + (b[0] - a[0]) * t),
        int(a[1] + (b[1] - a[1]) * t),
        int(a[2] + (b[2] - a[2]) * t),
    )


@dataclass
class HighwayCamera:
    """Câmera 3D pinhole ajustada dinamicamente ao centro da tela entre os painéis do HUD."""

    cx: float
    cy: float
    focal_x: float
    focal_y: float
    cam_x: float
    cam_y: float
    cam_z: float
    cos_pitch: float
    sin_pitch: float
    cos_roll: float
    sin_roll: float
    roll_rad: float
    top_y: float
    hit_y: float
    bottom_y: float
    hit_half_w: float
    top_half_w: float
    z_near: float
    z_far: float
    z_per_beat: float
    sway_env: float
    beat_phase: float
    beat_pulse: float

    def project(self, x: float, y: float, z: float) -> Tuple[float, float, float, float]:
        """Projeta ponto 3D (x, y, z) -> (sx, sy, scale_px, rz_depth)."""
        dx = x - self.cam_x
        dy = y - self.cam_y
        dz = z - self.cam_z

        ry = dy * self.cos_pitch + dz * self.sin_pitch
        rz = -dy * self.sin_pitch + dz * self.cos_pitch
        if rz < 0.25:
            rz = 0.25

        rx_r = dx * self.cos_roll - ry * self.sin_roll
        ry_r = dx * self.sin_roll + ry * self.cos_roll

        inv_z = 1.0 / rz
        sx = self.cx + rx_r * inv_z * self.focal_x
        sy = self.cy - ry_r * inv_z * self.focal_y
        scale = self.focal_x * inv_z
        return sx, sy, scale, rz

    def beats_to_z(self, ahead: float) -> float:
        return ahead * self.z_per_beat

    def ellipse_radii(self, x: float, y: float, z: float, world_radius: float) -> Tuple[float, float, float, float]:
        """Retorna (sx, sy, rx, ry) de um disco horizontal 3D em (x, y, z) com raio no mundo."""
        sx, sy, sc, _ = self.project(x, y, z)
        rx = max(2.0, world_radius * sc)
        _, sy_front, _, _ = self.project(x, y, z - world_radius)
        _, sy_back, _, _ = self.project(x, y, z + world_radius)
        ry = max(1.5, abs(sy_front - sy_back) * 0.5)
        return sx, sy, rx, ry

    def ellipse_points(
        self,
        sx: float,
        sy: float,
        rx: float,
        ry: float,
    ) -> List[Tuple[float, float]]:
        cr = self.cos_roll
        sr = -self.sin_roll
        pts: List[Tuple[float, float]] = []
        for ux, uy in _UNIT_CIRCLE:
            lx = ux * rx
            ly = uy * ry
            pts.append((sx + lx * cr - ly * sr, sy + lx * sr + ly * cr))
        return pts

    def front_arc_points(
        self,
        sx: float,
        sy: float,
        rx: float,
        ry: float,
    ) -> List[Tuple[float, float]]:
        cr = self.cos_roll
        sr = -self.sin_roll
        pts: List[Tuple[float, float]] = []
        for ux, uy in _FRONT_ARC:
            lx = ux * rx
            ly = uy * ry
            pts.append((sx + lx * cr - ly * sr, sy + lx * sr + ly * cr))
        return pts


class Highway3DRenderer:
    """Renderizador 3D da pista de violão com trastes móveis, relevo nas notas e balanço no ritmo."""

    LOOKAHEAD_BEATS = 6.0
    Z_PER_BEAT = 1.32
    Z_NEAR = -1.12
    NECK_HALF_W = 0.90
    NECK_THICKNESS = 0.145
    CAM_BASE_Y = 2.08
    CAM_BASE_Z = -2.42
    CAM_PITCH_DEG = 24.5

    def __init__(self) -> None:
        self._sway_env: float = 0.0
        self._groove_time: float = 0.0
        self._string_vib_phase: float = 0.0
        self._alpha_size: Tuple[int, int] = (0, 0)
        self._track_alpha: Optional[pygame.Surface] = None
        self._notes_alpha: Optional[pygame.Surface] = None

    def reset(self) -> None:
        self._sway_env = 0.0
        self._groove_time = 0.0
        self._string_vib_phase = 0.0

    def update(self, dt: float, session, sway_enabled: bool) -> None:
        dt_c = min(dt, 0.05)
        self._string_vib_phase += dt_c * 72.0

        active_groove = (
            sway_enabled
            and session is not None
            and not session.paused
            and not session.finished
            and not session.waiting_for_hit
        )
        target_env = 1.0 if active_groove else 0.0
        # Transição suave (sem trancos ao pausar, aguardar no Modo Espera ou ativar/desativar)
        rate = 4.5 if target_env > self._sway_env else 6.5
        self._sway_env += (target_env - self._sway_env) * min(1.0, dt_c * rate)
        if active_groove:
            self._groove_time += dt_c

    def _ensure_alpha_layers(self, size: Tuple[int, int]) -> Tuple[pygame.Surface, pygame.Surface]:
        if size != self._alpha_size or self._track_alpha is None or self._notes_alpha is None:
            self._alpha_size = size
            self._track_alpha = pygame.Surface(size, pygame.SRCALPHA)
            self._notes_alpha = pygame.Surface(size, pygame.SRCALPHA)
        return self._track_alpha, self._notes_alpha

    @classmethod
    def lane_x(cls, string_idx: int) -> float:
        lane_norm = -1.0 + (string_idx + 0.5) * (2.0 / 6.0)
        return lane_norm * cls.NECK_HALF_W

    def build_camera(self, w: int, h: int, session=None) -> HighwayCamera:
        # Área central livre entre HUD esquerdo (252px) e painel direito (282px)
        left_bound = 258.0
        right_bound = float(w) - 286.0
        if right_bound - left_bound < 340.0:
            left_bound = float(w) * 0.22
            right_bound = float(w) * 0.78

        stage_cx = (left_bound + right_bound) * 0.5
        avail_half_w = max(160.0, (right_bound - left_bound) * 0.455)

        top_y = 64.0
        hit_y = float(h) - 118.0
        bottom_y = float(h) - 12.0
        z_far = self.LOOKAHEAD_BEATS * self.Z_PER_BEAT

        beat_phase = session.current_beat if session is not None else 0.0
        beat_pulse = session.beat_pulse if session is not None else 0.0

        # Pista 3D 100% firme e estável (sem balanço de câmera/pista para leitura precisa do tempo!)
        cam_x = 0.0
        cam_y = self.CAM_BASE_Y
        cam_z = self.CAM_BASE_Z
        roll_rad = 0.0

        pitch_rad = math.radians(self.CAM_PITCH_DEG)
        cos_p = math.cos(pitch_rad)
        sin_p = math.sin(pitch_rad)
        cos_r = 1.0
        sin_r = 0.0

        # Calibração de distância focal na posição neutra para manter a pista estável na janela
        ry_0 = -self.CAM_BASE_Y * cos_p + (-self.CAM_BASE_Z) * sin_p
        rz_0 = self.CAM_BASE_Y * sin_p + (-self.CAM_BASE_Z) * cos_p
        ndc_y_0 = ry_0 / rz_0

        ry_far = -self.CAM_BASE_Y * cos_p + (z_far - self.CAM_BASE_Z) * sin_p
        rz_far = self.CAM_BASE_Y * sin_p + (z_far - self.CAM_BASE_Z) * cos_p
        ndc_y_far = ry_far / rz_far

        ndc_x_edge_0 = self.NECK_HALF_W / rz_0

        focal_y = (hit_y - top_y) / max(0.15, (ndc_y_far - ndc_y_0))
        focal_x = min(focal_y * 0.96, avail_half_w / max(0.08, ndc_x_edge_0))
        cy = hit_y + ndc_y_0 * focal_y

        hit_half_w = ndc_x_edge_0 * focal_x
        top_half_w = (self.NECK_HALF_W / rz_far) * focal_x

        return HighwayCamera(
            cx=stage_cx,
            cy=cy,
            focal_x=focal_x,
            focal_y=focal_y,
            cam_x=cam_x,
            cam_y=cam_y,
            cam_z=cam_z,
            cos_pitch=cos_p,
            sin_pitch=sin_p,
            cos_roll=cos_r,
            sin_roll=sin_r,
            roll_rad=roll_rad,
            top_y=top_y,
            hit_y=hit_y,
            bottom_y=bottom_y,
            hit_half_w=hit_half_w,
            top_half_w=top_half_w,
            z_near=self.Z_NEAR,
            z_far=z_far,
            z_per_beat=self.Z_PER_BEAT,
            sway_env=self._sway_env,
            beat_phase=beat_phase,
            beat_pulse=beat_pulse,
        )

    def note_rhythm_motion(self, cam: HighwayCamera, ahead: float, lane_idx: int) -> Tuple[float, float, float]:
        """Calcula (dx_sway, dy_bob, pulse_scale) da nota no ritmo da música.

        O balanço desacelera suavemente até 0.0 quando `ahead -> 0`, fazendo a nota
        pousar com precisão cirúrgica no centro do receptor 3D no exato instante de tocar!
        """
        if cam.sway_env <= 0.002:
            return 0.0, 0.0, 1.0

        # Amortecimento próximo da linha de impacto: 1.0 longe -> 0.0 ao chegar no receptor
        approach_damp = _smoothstep(0.08, 0.78, ahead)
        env = cam.sway_env * approach_damp

        # Onda vertical 3D que percorre a profundidade da pista em fase com o compasso
        # Sem desvio lateral (dx_sway = 0.0) para manter a corda sempre perfeitamente alinhada!
        phase_bob = cam.beat_phase * math.pi + lane_idx * 0.42 + ahead * 0.55
        bounce = abs(math.sin(phase_bob))
        dy_bob = (0.012 + 0.036 * (bounce ** 1.35)) * env
        dx_sway = 0.0

        # Pulso leve de respiração no tempo forte (dá vida à nota mesmo perto da linha)
        pulse_scale = 1.0 + (0.045 * cam.beat_pulse * cam.sway_env * (0.35 + 0.65 * approach_damp))
        return dx_sway, dy_bob, pulse_scale

    # ------------------------------------------------------------------ Render principal
    def draw(self, surf: pygame.Surface, cam: HighwayCamera, session, lesson, pulse_t: float, keyboard_sim_mode: bool) -> None:
        w, h = surf.get_size()
        track_ov, notes_ov = self._ensure_alpha_layers((w, h))
        track_ov.fill((0, 0, 0, 0))
        notes_ov.fill((0, 0, 0, 0))

        skin = skins_mod.active()
        mult = session.multiplier
        pulse = session.beat_pulse
        rail_col = COLOR_ACCENT if mult <= 2 else (COLOR_ACCENT_2 if mult == 3 else COLOR_MAGENTA)

        # Coleta eventos visíveis e calcula distância da próxima nota em cada corda
        visible = []
        nearest_lane_ahead: List[Optional[float]] = [None] * 6
        nearest_chord_ahead: Optional[float] = None
        for ae in session.events:
            if ae.state == "hit":
                continue
            ahead = ae.event.beat - session.current_beat
            if -0.95 <= ahead <= self.LOOKAHEAD_BEATS:
                visible.append((ahead, ae))
            if ae.state == "pending" and -0.35 <= ahead <= 1.55:
                if ae.event.kind == "note":
                    s = ae.event.string_idx
                    prev = nearest_lane_ahead[s]
                    if prev is None or ahead < prev:
                        nearest_lane_ahead[s] = ahead
                else:
                    if nearest_chord_ahead is None or ahead < nearest_chord_ahead:
                        nearest_chord_ahead = ahead
        visible.sort(key=lambda item: item[0], reverse=True)
        next_pending = session.get_next_pending_event()

        # 1. Sombra e aura do horizonte + laterais 3D do braço de madeira
        self._draw_neck_chassis_and_surface(surf, track_ov, cam, session, rail_col, mult, pulse, nearest_lane_ahead)

        # 2. Inlays de madrepérola + trastes 3D móveis (compassos, tempos e meio-tempos)
        self._draw_scrolling_3d_frets_and_inlays(surf, track_ov, cam, session, lesson, skin)

        # 3. Trilhos neon 3D laterais
        self._draw_3d_rails(surf, track_ov, cam, rail_col, mult, pulse)

        # 4. Névoa de profundidade no horizonte (faz notas e trastes surgirem suavemente do fundo 3D)
        self._draw_horizon_fade(track_ov, cam, skin)

        # 4b. Zona de impacto translúcida e sombras dos receptores na madeira (sempre ABAIXO dos receptores 3D!)
        self._draw_strike_floor_and_receptor_shadows(track_ov, cam, session, skin, pulse_t, nearest_chord_ahead)

        # Aplica camada translúcida da pista
        surf.blit(track_ov, (0, 0))

        # 5. As 6 cordas 3D tensionadas (com sombra na madeira e vibração física ao acertar!)
        self._draw_3d_strings(surf, cam, session)

        # 6. Barra de impacto 3D (Strike Bar) + 6 receptores 3D em relevo com mira de sincronia
        self._draw_3d_strike_zone_and_receptors(
            surf,
            notes_ov,
            cam,
            session,
            skin,
            pulse_t,
            nearest_lane_ahead,
            nearest_chord_ahead,
            keyboard_sim_mode,
        )

        # 7. Passada A das notas: sombras de contato na madeira + sustains 3D + feixes de alinhamento
        #    (desenhados sobre a pista e receptores, sempre abaixo dos corpos 3D das notas!)
        prepared_notes = []
        for ahead, ae in visible:
            ev = ae.event
            is_next = next_pending is not None and ae.index == next_pending.index
            fade = _smoothstep(self.LOOKAHEAD_BEATS, self.LOOKAHEAD_BEATS - 0.85, ahead)
            if ahead < -0.45:
                fade *= _smoothstep(-0.95, -0.45, ahead)
            if fade <= 0.03:
                continue
            if ev.kind == "note":
                dx_s, dy_b, p_sc = self.note_rhythm_motion(cam, ahead, ev.string_idx)
                nx = self.lane_x(ev.string_idx) + dx_s
                nz = cam.beats_to_z(ahead)
                self._draw_note_shadow_and_sustain(notes_ov, cam, ahead, ev, ae.state, is_next, nx, dy_b, nz, fade)
                prepared_notes.append(("note", ahead, ev, ae.state, is_next, nx, dy_b, nz, p_sc, fade))
            else:
                dx_s, dy_b, p_sc = self.note_rhythm_motion(cam, ahead, 2)
                nz = cam.beats_to_z(ahead)
                self._draw_chord_shadow_and_sustain(notes_ov, cam, ahead, ev, ae.state, is_next, dx_s * 0.55, dy_b * 0.8, nz, fade)
                prepared_notes.append(("chord", ahead, ev, ae.state, is_next, dx_s * 0.55, dy_b * 0.8, nz, p_sc, fade))

        surf.blit(notes_ov, (0, 0))

        # 8. Passada B das notas (de trás para frente): gemas 3D com relevo cilíndrico + blocos 3D de acorde
        for item in prepared_notes:
            kind, ahead, ev, state, is_next, nx, dy_b, nz, p_sc, fade = item
            if kind == "note":
                self._draw_3d_note_gem(surf, cam, ahead, ev, state, is_next, nx, dy_b, nz, p_sc, fade, pulse_t)
            else:
                self._draw_3d_chord_bar(surf, cam, ahead, ev, state, is_next, nx, dy_b, nz, p_sc, fade, pulse_t)

    # ------------------------------------------------------------------ 1. Braço 3D de madeira
    def _draw_neck_chassis_and_surface(
        self,
        surf: pygame.Surface,
        ov: pygame.Surface,
        cam: HighwayCamera,
        session,
        rail_col: Tuple[int, int, int],
        mult: int,
        pulse: float,
        nearest_lane_ahead: List[Optional[float]],
    ) -> None:
        hw = self.NECK_HALF_W
        z0 = cam.z_far
        z1 = cam.z_near
        thick = -self.NECK_THICKNESS

        # Sombra projetada do braço no palco
        sh_pts = [
            cam.project(-hw - 0.18, thick - 0.05, z0)[:2],
            cam.project(hw + 0.18, thick - 0.05, z0)[:2],
            cam.project(hw + 0.24, thick - 0.05, z1)[:2],
            cam.project(-hw - 0.24, thick - 0.05, z1)[:2],
        ]
        pygame.draw.polygon(ov, (2, 3, 8, 175), sh_pts)

        # Halo de energia sob a pista quando multiplicador >= 3
        if mult >= 3:
            glow_pts = [
                cam.project(-hw - 0.20, -0.02, z0)[:2],
                cam.project(hw + 0.20, -0.02, z0)[:2],
                cam.project(hw + 0.26, -0.02, z1)[:2],
                cam.project(-hw - 0.26, -0.02, z1)[:2],
            ]
            pygame.draw.polygon(ov, (*rail_col, int(34 + 26 * pulse)), glow_pts)

        # Laterais 3D chanfradas do braço do violão (dão volume e espessura real!)
        left_wall = [
            cam.project(-hw, 0.0, z0)[:2],
            cam.project(-hw, 0.0, z1)[:2],
            cam.project(-hw - 0.06, thick, z1)[:2],
            cam.project(-hw - 0.06, thick, z0)[:2],
        ]
        right_wall = [
            cam.project(hw, 0.0, z0)[:2],
            cam.project(hw, 0.0, z1)[:2],
            cam.project(hw + 0.06, thick, z1)[:2],
            cam.project(hw + 0.06, thick, z0)[:2],
        ]
        pygame.draw.polygon(surf, (28, 16, 14), left_wall)
        pygame.draw.polygon(surf, (22, 13, 12), right_wall)
        pygame.draw.line(surf, (78, 52, 42), left_wall[0], left_wall[1], 2)
        pygame.draw.line(surf, (66, 44, 36), right_wall[0], right_wall[1], 2)

        # Superfície da escala em faixas de profundidade (gradiente 3D de iluminação + perspectiva)
        bands = 16
        far_wood = (22, 14, 18)
        mid_wood = (58, 32, 22)
        near_wood = (84, 46, 29)
        for i in range(bands):
            t0 = i / bands
            t1 = (i + 1) / bands
            zb0 = z0 + (z1 - z0) * t0
            zb1 = z0 + (z1 - z0) * t1
            tm = 0.5 * (t0 + t1)
            if tm < 0.65:
                col = _lerp_color(far_wood, mid_wood, tm / 0.65)
            else:
                col = _lerp_color(mid_wood, near_wood, (tm - 0.65) / 0.35)
            quad = [
                cam.project(-hw, 0.0, zb0)[:2],
                cam.project(hw, 0.0, zb0)[:2],
                cam.project(hw, 0.0, zb1)[:2],
                cam.project(-hw, 0.0, zb1)[:2],
            ]
            pygame.draw.polygon(surf, col, quad)

        # Frisos claros (binding de violão acústico) nas quinas da escala
        b_l0 = cam.project(-hw, 0.004, z0)[:2]
        b_l1 = cam.project(-hw, 0.004, z1)[:2]
        b_r0 = cam.project(hw, 0.004, z0)[:2]
        b_r1 = cam.project(hw, 0.004, z1)[:2]
        pygame.draw.line(surf, (212, 186, 144), b_l0, b_l1, 3)
        pygame.draw.line(surf, (212, 186, 144), b_r0, b_r1, 3)

        # Veios sutis da madeira convergindo para o ponto de fuga 3D
        for g in range(-7, 8):
            gx = (g / 8.0) * hw
            gp0 = cam.project(gx, 0.001, z0)[:2]
            gp1 = cam.project(gx, 0.001, z1)[:2]
            grain_col = (44, 24, 18, 42) if (g % 2 == 0) else (106, 62, 38, 28)
            pygame.draw.line(ov, grain_col, gp0, gp1, 1)

        # 6 trilhas individuais com brilho sutil por cor de corda + destaque ao aproximar nota
        lane_w = (2.0 * hw) / 6.0
        for s in range(6):
            lx0 = -hw + s * lane_w
            lx1 = lx0 + lane_w
            scol = STRING_COLORS[s]
            flash = session.lane_flash[s]
            near_a = nearest_lane_ahead[s]
            prox = 0.0
            if near_a is not None and -0.15 <= near_a <= 1.25:
                prox = 1.0 - _clamp(abs(near_a) / 1.25, 0.0, 1.0)

            base_alpha = 12 if (s % 2 == 0) else 20
            active_alpha = int(min(105, base_alpha + flash * 68 + prox * 34))
            lane_poly = [
                cam.project(lx0 + 0.012, 0.002, z0)[:2],
                cam.project(lx1 - 0.012, 0.002, z0)[:2],
                cam.project(lx1 - 0.012, 0.002, z1)[:2],
                cam.project(lx0 + 0.012, 0.002, z1)[:2],
            ]
            pygame.draw.polygon(ov, (*scol, active_alpha), lane_poly)

            # Canaleta sutil entre faixas
            if s > 0:
                div0 = cam.project(lx0, 0.002, z0)[:2]
                div1 = cam.project(lx0, 0.002, z1)[:2]
                pygame.draw.line(ov, (12, 8, 12, 92), div0, div1, 1)

    # ------------------------------------------------------------------ 2. Trastes 3D móveis & Inlays
    def _draw_scrolling_3d_frets_and_inlays(
        self,
        surf: pygame.Surface,
        ov: pygame.Surface,
        cam: HighwayCamera,
        session,
        lesson,
        skin,
    ) -> None:
        hw = self.NECK_HALF_W
        tsig = max(3, lesson.time_sig)
        cur_beat = session.current_beat
        first_half = int(math.floor((cur_beat - 0.75) * 2.0))
        last_half = int(math.ceil((cur_beat + self.LOOKAHEAD_BEATS) * 2.0))

        # 2a. Bolinhas de madrepérola (inlays) deslizando no meio dos espaços entre trastes
        first_beat = int(math.floor(cur_beat - 1.0))
        last_beat = int(math.ceil(cur_beat + self.LOOKAHEAD_BEATS + 1.0))
        for b in range(first_beat, last_beat):
            if b % 2 != 0:
                continue
            ahead_mid = (b + 0.5) - cur_beat
            if -0.55 <= ahead_mid <= self.LOOKAHEAD_BEATS - 0.15:
                fade = _smoothstep(self.LOOKAHEAD_BEATS, self.LOOKAHEAD_BEATS - 1.1, ahead_mid)
                if fade <= 0.05:
                    continue
                z_m = cam.beats_to_z(ahead_mid)
                double_dot = (b % 8 == 0)
                xs = (-0.28, 0.28) if double_dot else (0.0,)
                for ix in xs:
                    sx, sy, rx, ry = cam.ellipse_radii(ix, 0.003, z_m, 0.068)
                    pts = cam.ellipse_points(sx, sy, rx, ry)
                    al = int(165 * fade)
                    pygame.draw.polygon(ov, (238, 228, 206, al), pts)
                    pygame.draw.polygon(ov, (120, 96, 78, int(al * 0.6)), pts, 1)

        # 2b. Trastes 3D metálicos (meio-tempo, tempo inteiro e barra de compasso em relevo)
        for h_idx in range(first_half, last_half + 1):
            beat_val = h_idx * 0.5
            ahead = beat_val - cur_beat
            if not (-0.65 <= ahead <= self.LOOKAHEAD_BEATS):
                continue
            fade = _smoothstep(self.LOOKAHEAD_BEATS, self.LOOKAHEAD_BEATS - 0.95, ahead)
            if fade <= 0.04:
                continue

            z = cam.beats_to_z(ahead)
            is_whole = (h_idx % 2 == 0)
            beat_int = h_idx // 2
            is_measure = is_whole and (beat_int % tsig == 0)

            if not is_whole:
                # Subdivisão de meio tempo (colcheia): linha guia sutil para leitura rítmica
                p0 = cam.project(-hw + 0.02, 0.003, z)[:2]
                p1 = cam.project(hw - 0.02, 0.003, z)[:2]
                pygame.draw.line(ov, (210, 195, 175, int(42 * fade)), p0, p1, 1)
                continue

            if is_measure:
                # Barra de compasso 3D em relevo com cor da skin + brilho metálico
                m_col = skin.measure_line
                # Sombra projetada atrás/abaixo do traste
                sh0 = cam.project(-hw, 0.001, z - 0.035)[:2]
                sh1 = cam.project(hw, 0.001, z - 0.035)[:2]
                pygame.draw.line(ov, (6, 4, 12, int(175 * fade)), sh0, sh1, 4)

                # Face frontal 3D do traste de compasso (y = 0 .. 0.026)
                f_bl = cam.project(-hw, 0.0, z)[:2]
                f_br = cam.project(hw, 0.0, z)[:2]
                f_tr = cam.project(hw, 0.026, z)[:2]
                f_tl = cam.project(-hw, 0.026, z)[:2]
                pygame.draw.polygon(ov, (*_scale_color(m_col, 0.65), int(230 * fade)), [f_bl, f_br, f_tr, f_tl])

                # Topo luminoso + brilho de compasso
                pygame.draw.line(ov, (*m_col, int(245 * fade)), f_tl, f_tr, 3)
                pygame.draw.line(ov, (255, 248, 255, int(185 * fade)), f_tl, f_tr, 1)

                # Marcadores de compasso nos trilhos laterais
                for side in (-1.0, 1.0):
                    mp = cam.project(side * (hw + 0.055), 0.032, z)
                    mr = max(2, int(0.032 * mp[2]))
                    pygame.draw.circle(ov, (*m_col, int(220 * fade)), (int(mp[0]), int(mp[1])), mr)
            else:
                # Traste metálico 3D de tempo (1, 2, 3, 4)
                sh0 = cam.project(-hw + 0.01, 0.001, z - 0.024)[:2]
                sh1 = cam.project(hw - 0.01, 0.001, z - 0.024)[:2]
                pygame.draw.line(ov, (10, 6, 8, int(135 * fade)), sh0, sh1, 3)

                f_bl = cam.project(-hw + 0.01, 0.0, z)[:2]
                f_br = cam.project(hw - 0.01, 0.0, z)[:2]
                f_tr = cam.project(hw - 0.01, 0.015, z)[:2]
                f_tl = cam.project(-hw + 0.01, 0.015, z)[:2]
                pygame.draw.polygon(ov, (128, 122, 118, int(205 * fade)), [f_bl, f_br, f_tr, f_tl])
                pygame.draw.line(ov, (230, 224, 214, int(220 * fade)), f_tl, f_tr, 2)

    # ------------------------------------------------------------------ 3. Trilhos neon 3D
    def _draw_3d_rails(
        self,
        surf: pygame.Surface,
        ov: pygame.Surface,
        cam: HighwayCamera,
        rail_col: Tuple[int, int, int],
        mult: int,
        pulse: float,
    ) -> None:
        hw = self.NECK_HALF_W
        z0 = cam.z_far
        z1 = cam.z_near
        rail_h = 0.048 + 0.014 * pulse

        for side in (-1.0, 1.0):
            in_x = side * (hw + 0.018)
            out_x = side * (hw + 0.072)

            # Face lateral do trilho 3D
            wall = [
                cam.project(out_x, 0.0, z0)[:2],
                cam.project(out_x, 0.0, z1)[:2],
                cam.project(out_x, rail_h, z1)[:2],
                cam.project(out_x, rail_h, z0)[:2],
            ]
            pygame.draw.polygon(surf, _scale_color(rail_col, 0.42), wall)

            # Face superior luminosa do trilho 3D
            top = [
                cam.project(in_x, rail_h, z0)[:2],
                cam.project(out_x, rail_h, z0)[:2],
                cam.project(out_x, rail_h, z1)[:2],
                cam.project(in_x, rail_h, z1)[:2],
            ]
            pygame.draw.polygon(surf, _scale_color(rail_col, 0.85 + 0.15 * pulse), top)

            # Brilho neon central no topo do trilho
            c0 = cam.project((in_x + out_x) * 0.5, rail_h + 0.004, z0)[:2]
            c1 = cam.project((in_x + out_x) * 0.5, rail_h + 0.004, z1)[:2]
            pygame.draw.line(ov, (*rail_col, int(110 + 75 * pulse)), c0, c1, 6 if mult >= 3 else 4)
            pygame.draw.line(surf, _lerp_color(rail_col, (255, 255, 255), 0.55), c0, c1, 2)

    # ------------------------------------------------------------------ 4. Névoa de horizonte
    def _draw_horizon_fade(self, ov: pygame.Surface, cam: HighwayCamera, skin) -> None:
        hw = self.NECK_HALF_W + 0.14
        bg_col = (9, 11, 20) if skin.builtin else skin.play_bg
        steps = 6
        z_start = cam.z_far
        z_end = cam.z_far - 1.55
        for i in range(steps):
            t0 = i / steps
            t1 = (i + 1) / steps
            zb0 = z_start + (z_end - z_start) * t0
            zb1 = z_start + (z_end - z_start) * t1
            al = int(215 * ((1.0 - t0) ** 1.8))
            if al < 6:
                continue
            quad = [
                cam.project(-hw, 0.06, zb0)[:2],
                cam.project(hw, 0.06, zb0)[:2],
                cam.project(hw, 0.06, zb1)[:2],
                cam.project(-hw, 0.06, zb1)[:2],
            ]
            pygame.draw.polygon(ov, (*bg_col, al), quad)

    # ------------------------------------------------------------------ 5. Cordas 3D vibrando
    def _draw_3d_strings(self, surf: pygame.Surface, cam: HighwayCamera, session) -> None:
        z0 = cam.z_far
        z1 = cam.z_near
        lane_lifts = getattr(session, "lane_lift", [0.0] * 6)
        for s in range(6):
            sx_w = self.lane_x(s)
            flash = max(session.lane_flash[s], lane_lifts[s] * 0.85)
            is_wound = s < 3  # 6ª E, 5ª A, 4ª D são bordões de bronze; 3ª G, 2ª B, 1ª e são aço

            # Sombra fina da corda projetada na escala de madeira
            sh0 = cam.project(sx_w + 0.008, 0.002, z0)[:2]
            sh1 = cam.project(sx_w + 0.012, 0.002, z1)[:2]
            pygame.draw.line(surf, (16, 10, 10), sh0, sh1, 2 if is_wound else 1)

            base_col = (196, 148, 92) if is_wound else (206, 214, 228)
            col = _lerp_color(base_col, STRING_COLORS[s], min(1.0, flash * 0.92))
            if flash > 0.25:
                col = _lerp_color(col, (255, 255, 255), (flash - 0.25) * 0.55)

            thickness = max(1, (4 - s // 2) + (1 if flash > 0.15 else 0))

            if flash > 0.06:
                # Vibração física 3D da corda ao ser dedilhada!
                pts = []
                segs = 14
                amp = 0.022 * flash
                for i in range(segs + 1):
                    u = i / segs
                    z = z0 + (z1 - z0) * u
                    env_wave = math.sin(u * math.pi)
                    vib = math.sin(self._string_vib_phase + u * 18.0 + s * 1.7) * amp * env_wave
                    pts.append(cam.project(sx_w + vib, 0.032, z)[:2])
                pygame.draw.lines(surf, col, False, pts, thickness)
            else:
                p0 = cam.project(sx_w, 0.030, z0)[:2]
                p1 = cam.project(sx_w, 0.030, z1)[:2]
                pygame.draw.line(surf, col, p0, p1, thickness)
                # Reflexo metálico fino na corda
                if is_wound:
                    pygame.draw.line(surf, (238, 206, 152), p0, p1, 1)

    # ------------------------------------------------------------------ 6. Linha de Impacto & Receptores 3D
    def _draw_strike_floor_and_receptor_shadows(
        self,
        ov: pygame.Surface,
        cam: HighwayCamera,
        session,
        skin,
        pulse_t: float,
        nearest_chord_ahead: Optional[float],
    ) -> None:
        hw = self.NECK_HALF_W
        hl_col = COLOR_SUCCESS if session.chord_flash > 0.1 else skin.hit_line
        if session.waiting_for_hit:
            wp = 0.5 + 0.5 * math.sin(pulse_t * 8.0)
            hl_col = (int(60 + 195 * wp), int(218 + 36 * wp), 255)

        chord_lock = 0.0
        if nearest_chord_ahead is not None and -0.20 <= nearest_chord_ahead <= 1.25:
            chord_lock = 1.0 - _clamp(abs(nearest_chord_ahead) / 1.25, 0.0, 1.0)

        # Faixa luminosa expandida da zona de acerto (z = -0.22 .. +0.26) com guias visuais claras
        zone_poly = [
            cam.project(-hw, 0.004, 0.26)[:2],
            cam.project(hw, 0.004, 0.26)[:2],
            cam.project(hw, 0.004, -0.22)[:2],
            cam.project(-hw, 0.004, -0.22)[:2],
        ]
        zone_alpha = int(34 + 24 * session.beat_pulse + 58 * chord_lock + 70 * session.chord_flash)
        pygame.draw.polygon(ov, (*hl_col, min(155, zone_alpha)), zone_poly)
        # Bordas frontal e traseira sutis delimitando o espaço amplo de acerto da nota
        z_back_l = cam.project(-hw, 0.006, 0.26)[:2]
        z_back_r = cam.project(hw, 0.006, 0.26)[:2]
        z_front_l = cam.project(-hw, 0.006, -0.22)[:2]
        z_front_r = cam.project(hw, 0.006, -0.22)[:2]
        pygame.draw.line(ov, (*hl_col, 130), z_back_l, z_back_r, 2)
        pygame.draw.line(ov, (*hl_col, 115), z_front_l, z_front_r, 2)

        # Sombra projetada dos 6 receptores sobre a madeira (sempre sob os receptores 3D!)
        rec_r = 0.140
        for s in range(6):
            rx_w = self.lane_x(s)
            bsx, bsy, brx, bry = cam.ellipse_radii(rx_w, 0.002, 0.0, rec_r * 1.15)
            pygame.draw.polygon(ov, (4, 5, 10, 185), cam.ellipse_points(bsx, bsy, brx, bry))

    def _draw_3d_strike_zone_and_receptors(
        self,
        surf: pygame.Surface,
        ov: pygame.Surface,
        cam: HighwayCamera,
        session,
        skin,
        pulse_t: float,
        nearest_lane_ahead: List[Optional[float]],
        nearest_chord_ahead: Optional[float],
        keyboard_sim_mode: bool,
    ) -> None:
        hw = self.NECK_HALF_W
        hl_col = COLOR_SUCCESS if session.chord_flash > 0.1 else skin.hit_line
        if session.waiting_for_hit:
            wp = 0.5 + 0.5 * math.sin(pulse_t * 8.0)
            hl_col = (int(60 + 195 * wp), int(218 + 36 * wp), 255)

        # Barra de impacto 3D metálica/neon em relevo (traste principal de z = 0)
        bar_h = 0.030
        b_fl = cam.project(-hw - 0.04, 0.0, -0.024)[:2]
        b_fr = cam.project(hw + 0.04, 0.0, -0.024)[:2]
        b_tr = cam.project(hw + 0.04, bar_h, -0.024)[:2]
        b_tl = cam.project(-hw - 0.04, bar_h, -0.024)[:2]
        b_bl = cam.project(-hw - 0.04, bar_h, 0.024)[:2]
        b_br = cam.project(hw + 0.04, bar_h, 0.024)[:2]

        pygame.draw.polygon(surf, _scale_color(hl_col, 0.45), [b_fl, b_fr, b_tr, b_tl])
        pygame.draw.polygon(surf, _scale_color(hl_col, 0.92), [b_tl, b_tr, b_br, b_bl])
        # Linha laser central exata de z = 0
        z0_l = cam.project(-hw - 0.06, bar_h + 0.004, 0.0)[:2]
        z0_r = cam.project(hw + 0.06, bar_h + 0.004, 0.0)[:2]
        pygame.draw.line(ov, (*hl_col, int(95 + 65 * session.beat_pulse)), z0_l, z0_r, 7)
        pygame.draw.line(surf, (245, 252, 255), z0_l, z0_r, 2)

        # 6 receptores 3D em relevo (bases sobem em 3D estilo Guitar Hero ao tocar cada corda!)
        rec_r = 0.140
        lane_lifts = getattr(session, "lane_lift", [0.0] * 6)
        for s in range(6):
            rx_w = self.lane_x(s)
            col = STRING_COLORS[s]
            flash = session.lane_flash[s]
            lift_raw = _clamp(max(flash, lane_lifts[s]), 0.0, 1.0)
            # Curva ease-out ágil: sobe rápido ao tocar a corda e pousa suavemente de volta na barra
            lift = 1.0 - (1.0 - lift_raw) ** 2
            near_a = nearest_lane_ahead[s]

            # Elevação 3D real da base estilo Guitar Hero (+0.095 no mundo = salto nítido pra cima!)
            base_y = 0.002 + 0.024 * lift
            rim_y = 0.032 + 0.095 * lift

            # Anel de aproximação / mira de tempo (encolhe sobre o receptor conforme a nota chega!)
            if near_a is not None and 0.0 <= near_a <= 1.40:
                t_app = near_a / 1.40
                ring_r = rec_r * (1.04 + 0.92 * t_app)
                rsx, rsy, rrx, rry = cam.ellipse_radii(rx_w, 0.014, 0.0, ring_r)
                ring_pts = cam.ellipse_points(rsx, rsy, rrx, rry)
                ring_al = int(235 * (1.0 - t_app * 0.55))
                ring_col = (255, 250, 210) if near_a <= 0.36 else col
                pygame.draw.polygon(ov, (*ring_col, ring_al), ring_pts, 3 if near_a <= 0.38 else 2)

            # Anel de energia + brilho ao redor da base elevada (efeito Guitar Hero ao acionar a corda!)
            if lift_raw > 0.05:
                wave_r = rec_r * (1.08 + (1.0 - lift_raw) * 1.05)
                wsx, wsy, wrx, wry = cam.ellipse_radii(rx_w, rim_y, 0.0, wave_r)
                pygame.draw.polygon(ov, (*col, int(215 * lift_raw)), cam.ellipse_points(wsx, wsy, wrx, wry), 3)
                # Halo luminoso sob a base erguida
                gsx, gsy, grx, gry = cam.ellipse_radii(rx_w, 0.006, 0.0, rec_r * (1.12 + 0.16 * lift))
                pygame.draw.polygon(ov, (*col, int(115 * lift)), cam.ellipse_points(gsx, gsy, grx, gry))

            # Colarinho fixo inferior preso na barra de impacto (mostra a base se destacando da pista!)
            if lift > 0.04:
                sock_sx, sock_sy, sock_rx, sock_ry = cam.ellipse_radii(rx_w, 0.004, 0.0, rec_r * 1.02)
                pygame.draw.polygon(surf, (24, 28, 42), cam.ellipse_points(sock_sx, sock_sy, sock_rx, sock_ry))
                pygame.draw.polygon(surf, _scale_color(col, 0.55 + 0.45 * lift), cam.ellipse_points(sock_sx, sock_sy, sock_rx * 0.90, sock_ry * 0.90), 2)

            # Parede cilíndrica 3D do pistão/base que sobe (brilha na cor da corda ao subir!)
            bsx, bsy, brx, bry = cam.ellipse_radii(rx_w, base_y, 0.0, rec_r * (1.05 + 0.03 * lift))
            tsx, tsy, trx, try_ = cam.ellipse_radii(rx_w, rim_y, 0.0, rec_r * (1.0 + 0.08 * lift))
            b_arc = cam.front_arc_points(bsx, bsy, brx, bry)
            t_arc = cam.front_arc_points(tsx, tsy, trx, try_)
            n_seg = len(b_arc) - 1
            for i in range(n_seg):
                u = (i + 0.5) / n_seg
                facing = math.sin(u * math.pi)
                shade = 0.32 + 0.54 * facing
                metal_seg = _scale_color((92, 102, 126), shade)
                neon_seg = _scale_color(col, shade + 0.25 * lift, lift=36.0 * (facing ** 2.5) * lift)
                seg_col = _lerp_color(metal_seg, neon_seg, 0.34 + 0.62 * lift)
                pygame.draw.polygon(surf, seg_col, [b_arc[i], b_arc[i + 1], t_arc[i + 1], t_arc[i]])
            pygame.draw.lines(surf, (10, 12, 20), False, b_arc, 2)
            if lift > 0.12:
                pygame.draw.lines(surf, _lerp_color(col, (255, 255, 255), 0.55 * lift), False, t_arc, 2)

            # Aro metálico superior + anel colorido da corda + cavidade interna (todos sobem junto!)
            outer_pts = cam.ellipse_points(tsx, tsy, trx, try_)
            color_ring_pts = cam.ellipse_points(tsx, tsy, trx * 0.86, try_ * 0.86)
            well_pts = cam.ellipse_points(tsx, tsy, trx * 0.66, try_ * 0.66)
            core_pts = cam.ellipse_points(tsx, tsy, trx * 0.48, try_ * 0.48)

            sweet = near_a is not None and -0.32 <= near_a <= 0.42
            active_glow = max(lift, 0.65 if sweet else 0.0)
            bezel_col = _lerp_color((178, 188, 212), (255, 252, 232), active_glow)
            pygame.draw.polygon(surf, bezel_col, outer_pts)
            ring_tint = _lerp_color(col, (255, 255, 255), 0.30 * lift) if lift > 0.1 else _scale_color(col, 0.92 if not sweet else 1.15)
            pygame.draw.polygon(surf, ring_tint, color_ring_pts)
            well_col = _lerp_color((14, 16, 26), _scale_color(col, 0.45), lift * 0.75)
            pygame.draw.polygon(surf, well_col, well_pts)

            # Núcleo luminoso colorido do receptor (acende forte ao subir ou na janela de acerto)
            core_glow = max(lift, 0.82 if sweet else 0.36)
            core_col = _lerp_color(_scale_color(col, 0.35), col, core_glow)
            if lift > 0.25 or sweet:
                core_col = _lerp_color(core_col, (255, 255, 255), 0.62 * max(lift, 0.55 if sweet else 0.0))
            pygame.draw.polygon(surf, core_col, core_pts)
            pygame.draw.aalines(surf, (12, 14, 22), True, outer_pts)

            # Rótulo compacto da corda abaixo do receptor
            lbl_x, lbl_y, _, _ = cam.project(rx_w, 0.0, -0.35)
            pill = pygame.Rect(int(lbl_x - 15), int(lbl_y - 9), 30, 20)
            pygame.draw.rect(surf, (12, 14, 24), pill)
            pygame.draw.rect(surf, col, pill, width=2)
            draw_centered_text(surf, STRING_SHORT[s], pill.center, size=13, color=col, bold=True, style="mono")
            if keyboard_sim_mode:
                draw_text(surf, f"[{s + 1}]", (lbl_x, lbl_y + 18), size=10, color=COLOR_TEXT_DIM, align="center", style="mono")

    # ------------------------------------------------------------------ 7. Sombras e sustains 3D
    def _draw_note_shadow_and_sustain(
        self,
        ov: pygame.Surface,
        cam: HighwayCamera,
        ahead: float,
        ev,
        state: str,
        is_next: bool,
        nx: float,
        dy_b: float,
        nz: float,
        fade: float,
    ) -> None:
        col = (90, 94, 114) if state == "miss" else STRING_COLORS[ev.string_idx]

        # Cauda de sustain 3D com relevo (ribbon acompanhando a perspectiva e o ritmo)
        if ev.duration_beats >= 1.5 and ahead + ev.duration_beats > 0:
            tail_ahead = min(self.LOOKAHEAD_BEATS, ahead + ev.duration_beats * 0.72)
            if tail_ahead > ahead + 0.05:
                segs = 6
                half_w = 0.042
                left_top = []
                right_top = []
                left_bot = []
                right_bot = []
                for i in range(segs + 1):
                    u = i / segs
                    a_seg = ahead + (tail_ahead - ahead) * u
                    dx_seg, dy_seg, _ = self.note_rhythm_motion(cam, a_seg, ev.string_idx)
                    x_seg = self.lane_x(ev.string_idx) + dx_seg
                    z_seg = cam.beats_to_z(a_seg)
                    y_top = 0.030 + dy_seg * 0.55
                    left_top.append(cam.project(x_seg - half_w, y_top, z_seg)[:2])
                    right_top.append(cam.project(x_seg + half_w, y_top, z_seg)[:2])
                    left_bot.append(cam.project(x_seg - half_w * 1.18, 0.004, z_seg)[:2])
                    right_bot.append(cam.project(x_seg + half_w * 1.18, 0.004, z_seg)[:2])
                shadow_poly = left_bot + list(reversed(right_bot))
                top_poly = left_top + list(reversed(right_top))
                pygame.draw.polygon(ov, (6, 6, 12, int(115 * fade)), shadow_poly)
                pygame.draw.polygon(ov, (*_scale_color(col, 0.78), int(190 * fade)), top_poly)
                pygame.draw.polygon(ov, (255, 252, 240, int(160 * fade)), top_poly, 2)

        # Sombra de contato 3D na escala (y = 0) — fica fixa no plano exato de timing!
        sh_expand = 1.0 + dy_b * 2.2
        sh_alpha = int(_clamp(195 - dy_b * 700.0, 95, 200) * fade)
        sx, sy, rx, ry = cam.ellipse_radii(nx, 0.003, nz, 0.132 * sh_expand)
        pygame.draw.polygon(ov, (4, 5, 10, sh_alpha), cam.ellipse_points(sx, sy, rx, ry))

        # Feixe vertical sutil de ancoragem quando a nota flutua no balanço ou está próxima do impacto
        if state == "pending" and (dy_b > 0.008 or (is_next and 0.0 <= ahead <= 1.2)):
            p_gnd = cam.project(nx, 0.005, nz)[:2]
            p_note = cam.project(nx, dy_b + 0.035, nz)[:2]
            beam_al = int(120 * fade) if is_next else int(75 * fade)
            pygame.draw.line(ov, (*col, beam_al), p_gnd, p_note, 3 if is_next else 2)

    def _draw_chord_shadow_and_sustain(
        self,
        ov: pygame.Surface,
        cam: HighwayCamera,
        ahead: float,
        ev,
        state: str,
        is_next: bool,
        dx_s: float,
        dy_b: float,
        nz: float,
        fade: float,
    ) -> None:
        cdef = CHORDS.get(ev.chord_id)
        col = (90, 94, 114) if state == "miss" else (cdef.color if cdef else COLOR_ACCENT)
        hw = self.NECK_HALF_W * 0.94

        # Tapete de sustain 3D para acordes longos
        if ev.duration_beats > 1.0:
            tail_ahead = min(self.LOOKAHEAD_BEATS, ahead + ev.duration_beats * 0.78)
            if tail_ahead > ahead + 0.05:
                tz = cam.beats_to_z(tail_ahead)
                pts = [
                    cam.project(-hw * 0.84 + dx_s, 0.015, tz)[:2],
                    cam.project(hw * 0.84 + dx_s, 0.015, tz)[:2],
                    cam.project(hw * 0.88 + dx_s, 0.015, nz)[:2],
                    cam.project(-hw * 0.88 + dx_s, 0.015, nz)[:2],
                ]
                pygame.draw.polygon(ov, (*col, int(68 * fade)), pts)
                pygame.draw.polygon(ov, (*col, int(155 * fade)), pts, 2)

        # Sombra de contato do bloco 3D de acorde sobre a madeira
        dz = 0.145
        sh_pts = [
            cam.project(-hw + dx_s, 0.004, nz + dz)[:2],
            cam.project(hw + dx_s, 0.004, nz + dz)[:2],
            cam.project(hw + dx_s, 0.004, nz - dz)[:2],
            cam.project(-hw + dx_s, 0.004, nz - dz)[:2],
        ]
        pygame.draw.polygon(ov, (4, 5, 12, int(175 * fade)), sh_pts)

    # ------------------------------------------------------------------ 8a. Nota 3D com relevo cilíndrico
    def _draw_3d_note_gem(
        self,
        surf: pygame.Surface,
        cam: HighwayCamera,
        ahead: float,
        ev,
        state: str,
        is_next: bool,
        nx: float,
        dy_b: float,
        nz: float,
        p_sc: float,
        fade: float,
        pulse_t: float,
    ) -> None:
        base_col = (92, 96, 118) if state == "miss" else STRING_COLORS[ev.string_idx]
        # Clareia levemente com proximidade para reforçar percepção de profundidade 3D
        depth_lit = 0.72 + 0.28 * _smoothstep(self.LOOKAHEAD_BEATS, 0.5, ahead)
        col = _scale_color(base_col, depth_lit * (0.55 + 0.45 * fade))

        sweet_spot = state == "pending" and (-0.32 <= ahead <= 0.42)

        r_world = 0.136 * p_sc * (1.06 if sweet_spot else 1.0)
        h_world = 0.072 * p_sc  # Altura real do relevo 3D da gema!
        y_bot = 0.014 + dy_b
        y_top = y_bot + h_world

        bsx, bsy, brx, bry = cam.ellipse_radii(nx, y_bot, nz, r_world * 1.04)
        tsx, tsy, trx, try_ = cam.ellipse_radii(nx, y_top, nz, r_world * 0.94)

        # Halo de próxima nota / janela exata de toque ("TOQUE AGORA!")
        if state == "pending" and (sweet_spot or is_next):
            halo_pad = 1.18 + (0.07 * math.sin(pulse_t * 14.0) if sweet_spot else 0.05 * math.sin(pulse_t * 9.0))
            halo_col = (255, 250, 210) if sweet_spot else (225, 245, 255)
            halo_pts = cam.ellipse_points(bsx, bsy, brx * halo_pad, bry * halo_pad)
            pygame.draw.polygon(surf, halo_col, halo_pts, 3 if sweet_spot else 2)

        # Base metálica inferior (colarinho escuro de relevo)
        base_pts = cam.ellipse_points(bsx, bsy, brx, bry)
        pygame.draw.polygon(surf, (18, 20, 30), base_pts)

        # Parede lateral 3D extrudada em faixas sombreadas (efeito cilíndrico 3D sólido!)
        b_arc = cam.front_arc_points(bsx, bsy, brx, bry)
        t_arc = cam.front_arc_points(tsx, tsy, trx, try_)
        n_seg = len(b_arc) - 1
        for i in range(n_seg):
            # Iluminação cilíndrica: mais escura nas bordas, brilhante no centro frontal
            u = (i + 0.5) / n_seg
            facing = math.sin(u * math.pi)  # 0 nas bordas, 1 no centro frontal
            shade = 0.34 + 0.54 * (facing ** 1.15)
            lift = 28.0 * (facing ** 3.0)
            seg_col = _scale_color(col, shade, lift=lift)
            quad = [b_arc[i], b_arc[i + 1], t_arc[i + 1], t_arc[i]]
            pygame.draw.polygon(surf, seg_col, quad)

        # Linha de contorno inferior e chanfro superior da parede 3D
        pygame.draw.lines(surf, (10, 12, 20), False, b_arc, 2)
        bevel_col = (255, 252, 232) if sweet_spot else _lerp_color(col, (255, 255, 255), 0.45)
        pygame.draw.lines(surf, bevel_col, False, t_arc, 2)

        # Topo 3D chanfrado da gema (anel externo + cúpula saturada + brilho especular)
        top_outer = cam.ellipse_points(tsx, tsy, trx, try_)
        top_inner = cam.ellipse_points(tsx, tsy, trx * 0.80, try_ * 0.80)
        rim_col = (255, 250, 220) if sweet_spot else _lerp_color(col, (245, 248, 255), 0.38)
        pygame.draw.polygon(surf, rim_col, top_outer)
        pygame.draw.polygon(surf, col, top_inner)

        # Reflexo especular curvo na metade traseira-superior da cúpula (reforça volume 3D!)
        spec_pts = cam.ellipse_points(tsx, tsy - try_ * 0.24, trx * 0.56, try_ * 0.34)
        pygame.draw.polygon(surf, _lerp_color(col, (255, 255, 255), 0.58), spec_pts)
        pygame.draw.polygon(surf, (14, 16, 24), top_outer, 1)

        # Número da casa (fret) centralizado no topo 3D da gema com alto contraste
        fret_txt = str(ev.fret)
        sc_norm = _clamp(trx / 32.0, 0.35, 1.30)
        font_sz = max(14, int(28 * sc_norm)) if len(fret_txt) == 1 else max(12, int(23 * sc_norm))
        draw_centered_text(
            surf,
            fret_txt,
            (tsx, tsy - try_ * 0.04),
            size=font_sz,
            color=(255, 255, 255),
            bold=True,
            outline_color=(8, 10, 16),
            outline_width=2,
            style="ui",
        )

    # ------------------------------------------------------------------ 8b. Bloco 3D de Acorde
    def _draw_3d_chord_bar(
        self,
        surf: pygame.Surface,
        cam: HighwayCamera,
        ahead: float,
        ev,
        state: str,
        is_next: bool,
        dx_s: float,
        dy_b: float,
        nz: float,
        p_sc: float,
        fade: float,
        pulse_t: float,
    ) -> None:
        cdef = CHORDS.get(ev.chord_id)
        base_col = (90, 94, 114) if state == "miss" else (cdef.color if cdef else COLOR_ACCENT)
        depth_lit = 0.74 + 0.26 * _smoothstep(self.LOOKAHEAD_BEATS, 0.5, ahead)
        col = _scale_color(base_col, depth_lit * (0.55 + 0.45 * fade))
        sweet_spot = state == "pending" and (-0.32 <= ahead <= 0.42)

        hw = self.NECK_HALF_W * 0.94
        dz_half = 0.132 * p_sc
        h_world = 0.088 * p_sc
        y_bot = 0.016 + dy_b
        y_top = y_bot + h_world

        # Vértices 3D do prisma retangular chanfrado do acorde (inclui laterais visíveis no balanço 3D!)
        fl_b = cam.project(-hw + dx_s, y_bot, nz - dz_half)[:2]
        fr_b = cam.project(hw + dx_s, y_bot, nz - dz_half)[:2]
        bl_b = cam.project(-hw + dx_s, y_bot, nz + dz_half)[:2]
        br_b = cam.project(hw + dx_s, y_bot, nz + dz_half)[:2]
        fl_t = cam.project(-hw + dx_s, y_top, nz - dz_half)[:2]
        fr_t = cam.project(hw + dx_s, y_top, nz - dz_half)[:2]
        bl_t = cam.project(-hw + dx_s, y_top, nz + dz_half)[:2]
        br_t = cam.project(hw + dx_s, y_top, nz + dz_half)[:2]

        # Laterais 3D do bloco (visíveis conforme a câmera balança lateralmente no ritmo!)
        side_col = _scale_color(col, 0.38)
        pygame.draw.polygon(surf, side_col, [bl_b, fl_b, fl_t, bl_t])
        pygame.draw.polygon(surf, side_col, [fr_b, br_b, br_t, fr_t])

        # Face frontal 3D extrudada (essa borda desliza direto contra a barra de impacto!)
        front_col = _scale_color(col, 0.58)
        pygame.draw.polygon(surf, front_col, [fl_b, fr_b, fr_t, fl_t])
        # Friso central luminoso na face frontal
        mid_l = ((fl_b[0] + fl_t[0]) * 0.5, (fl_b[1] + fl_t[1]) * 0.5)
        mid_r = ((fr_b[0] + fr_t[0]) * 0.5, (fr_b[1] + fr_t[1]) * 0.5)
        pygame.draw.line(surf, _lerp_color(col, (255, 255, 255), 0.35), mid_l, mid_r, 2)

        # Face superior em perspectiva (deck escuro estilizado + abas laterais coloridas)
        top_poly = [bl_t, br_t, fr_t, fl_t]
        pygame.draw.polygon(surf, (20, 18, 30), top_poly)

        # Abas coloridas em relevo nas pontas esquerda e direita do bloco 3D
        cap_w = 0.16
        l_cap = [
            bl_t,
            cam.project(-hw + cap_w + dx_s, y_top, nz + dz_half)[:2],
            cam.project(-hw + cap_w + dx_s, y_top, nz - dz_half)[:2],
            fl_t,
        ]
        r_cap = [
            cam.project(hw - cap_w + dx_s, y_top, nz + dz_half)[:2],
            br_t,
            fr_t,
            cam.project(hw - cap_w + dx_s, y_top, nz - dz_half)[:2],
        ]
        pygame.draw.polygon(surf, col, l_cap)
        pygame.draw.polygon(surf, col, r_cap)

        # Borda brilhante (acende branco-dourado na janela exata de tocar!)
        edge_col = (255, 252, 222) if sweet_spot else (col if not is_next else _lerp_color(col, (255, 255, 255), 0.35))
        bw = 3 if (sweet_spot or is_next) else 2
        pygame.draw.polygon(surf, edge_col, top_poly, bw)
        pygame.draw.line(surf, (10, 12, 20), fl_b, fr_b, 2)
        pygame.draw.line(surf, edge_col, fl_t, fr_t, bw)

        # Texto do acorde + seta de batida centralizado no topo 3D
        cx_t, cy_t, sc_t, _ = cam.project(dx_s, y_top + 0.005, nz)
        sc_norm = _clamp(sc_t / 300.0, 0.42, 1.25)
        arrow = "↓" if ev.strum != "up" else "↑"
        lbl = f"{arrow}  {ev.chord_id}  —  {cdef.name}" if (cdef and sc_norm > 0.72) else f"{arrow} {ev.chord_id}"
        draw_centered_text(
            surf,
            lbl,
            (cx_t, cy_t),
            size=max(14, int(22 * sc_norm)),
            color=COLOR_TEXT,
            bold=True,
            outline_color=(8, 10, 16),
            outline_width=2,
            style="display",
        )
