"""Tela de Gameplay Arcade & Tela de Resultados — HUD minimalista inspirado em instrumentos + celebração S/A/B/C/D."""
from __future__ import annotations

import math
import random
from typing import Dict, List, Optional, Tuple
import pygame

from guitar_learn import skins as skins_mod
from guitar_learn.config import (
    COLOR_ACCENT,
    COLOR_ACCENT_2,
    COLOR_BG,
    COLOR_BG_ALT,
    COLOR_BORDER,
    COLOR_DANGER,
    COLOR_MAGENTA,
    COLOR_PANEL,
    COLOR_SUCCESS,
    COLOR_TEXT,
    COLOR_TEXT_DIM,
    COLOR_WARNING,
    RANK_COLORS,
    STRING_COLORS,
    STRING_NAMES,
    STRING_SHORT,
    compute_arcade_rank,
    compute_max_possible_score,
)
from guitar_learn.game.session import GameSession
from guitar_learn.music.chords import CHORDS
from guitar_learn.music.lessons import Lesson
from guitar_learn.music.theory import midi_to_name, midi_to_pt_name
from guitar_learn.ui.assets import cover_key_for_lesson, get_sprites
from guitar_learn.ui.theme import (
    draw_amp_divider,
    draw_arcade_button,
    draw_arcade_panel,
    draw_centered_text,
    draw_chord_diagram,
    draw_fretboard_horizontal,
    draw_mic_meter,
    draw_rank_badge,
    draw_stars,
    draw_text,
    get_font,
)


class PlayScreen:
    LOOKAHEAD_BEATS = 6.0

    def __init__(self, app) -> None:
        self.app = app
        self.session: Optional[GameSession] = None
        self.lesson: Optional[Lesson] = None
        self._saved_result: bool = False
        self._is_new_record: bool = False
        self._prev_best_score: int = 0
        self._results_t: float = 0.0
        self._confetti: List[dict] = []
        self._btn_rects: Dict[str, pygame.Rect] = {}
        self._pulse_t: float = 0.0
        self._hit_bursts: List[dict] = []
        self._miss_flash: float = 0.0
        self._score_pop: float = 0.0
        self._combo_pop: float = 0.0
        self._combo_milestone_txt: str = ""
        self._combo_milestone_timer: float = 0.0
        self._toast_text: str = ""
        self._toast_timer: float = 0.0

    def start(self, lesson: Lesson, wait_mode: bool, speed: float, restarted: bool = False) -> None:
        audio = getattr(self.app, "audio", None)
        if audio is not None:
            audio.clear_output()
            audio.dsp.reset_state()
        self.lesson = lesson
        self.session = GameSession(lesson, self.app.settings, wait_mode=wait_mode, speed=speed)
        self._saved_result = False
        self._is_new_record = False
        rec = self.app.progress.records.get(lesson.id)
        self._prev_best_score = rec.best_score if rec else 0
        self._results_t = 0.0
        self._confetti.clear()
        self._pulse_t = 0.0
        self._hit_bursts.clear()
        self._miss_flash = 0.0
        self._score_pop = 0.0
        self._combo_pop = 0.0
        self._combo_milestone_txt = ""
        self._combo_milestone_timer = 0.0
        if restarted:
            self._toast_text = "MÚSICA REINICIADA  [R]"
            self._toast_timer = 1.4

    def restart(self) -> None:
        if self.session is None or self.lesson is None:
            return
        self.app.play_ui_sfx("start")
        self.start(self.lesson, self.session.wait_mode, self.session.speed, restarted=True)

    def handle_event(self, event: pygame.event.Event) -> None:
        if self.session is None:
            return

        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                if self.session.finished:
                    self.app.play_ui_sfx("back")
                    self.app.goto(self.app.play_return)
                else:
                    self.app.play_ui_sfx("click")
                    self.session.paused = not self.session.paused
            elif event.key == pygame.K_r:
                self.restart()
            elif event.key == pygame.K_w and not self.session.finished:
                self.session.wait_mode = not self.session.wait_mode
            elif event.key == pygame.K_m:
                self.app.settings.metronome_enabled = not self.app.settings.metronome_enabled
                self.app.settings.save()
            elif event.key == pygame.K_b:
                self.app.settings.backing_drums_enabled = not self.app.settings.backing_drums_enabled
                self.app.settings.save()
            elif event.key == pygame.K_h and not self.session.paused and not self.session.finished:
                self._hear_current_target()
            elif event.key == pygame.K_SPACE:
                if self.app.settings.keyboard_sim_mode and not self.session.paused and not self.session.finished:
                    self._sim_hit(None, hit_any=True)
                elif not self.session.finished:
                    self.session.paused = not self.session.paused
            elif self.app.settings.keyboard_sim_mode and not self.session.paused and not self.session.finished:
                key_map = {
                    pygame.K_1: 0, pygame.K_a: 0,
                    pygame.K_2: 1, pygame.K_s: 1,
                    pygame.K_3: 2, pygame.K_d: 2,
                    pygame.K_4: 3, pygame.K_f: 3,
                    pygame.K_5: 4, pygame.K_g: 4,
                    pygame.K_6: 5, pygame.K_h: 5,
                }
                if event.key in key_map:
                    self._sim_hit(key_map[event.key], hit_any=False)

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = event.pos
            for name, rect in self._btn_rects.items():
                if rect.collidepoint(pos):
                    self._on_button(name)
                    return

    def _sim_hit(self, string_idx: Optional[int], hit_any: bool) -> None:
        if self.session is None:
            return
        target = self.session.get_next_pending_event()
        if self.session.trigger_simulated_hit(string_idx=string_idx, hit_any=hit_any) and target is not None:
            self._on_hit_feedback(target.event)
            if target.event.kind == "note":
                self.app.audio.play_note(target.event.target_midi, duration=0.85, volume=0.28)
            elif target.event.chord_id:
                self.app.audio.play_chord(target.event.chord_id, duration=1.1, volume=0.30)

    def _hear_current_target(self) -> None:
        if self.session is None:
            return
        target = self.session.get_next_pending_event()
        if target is None:
            return
        self.session.mute_detection_briefly(1.25)
        if target.event.kind == "note":
            self.app.audio.play_note(target.event.target_midi, duration=1.1, volume=0.35)
        elif target.event.chord_id:
            self.app.audio.play_chord(target.event.chord_id, duration=1.35, volume=0.36)

    def _on_hit_feedback(self, ev) -> None:
        self._spawn_particles_for_event(ev)
        self._score_pop = 1.0
        self._combo_pop = 1.0
        if self.session and self.session.combo > 0 and self.session.combo % 10 == 0:
            self._combo_milestone_txt = f"{self.session.combo}x COMBO EM CHAMAS!"
            self._combo_milestone_timer = 1.35

    def _on_button(self, name: str) -> None:
        if self.session is None:
            return
        if name == "menu":
            self.app.play_ui_sfx("back")
            self.app.goto(self.app.play_return)
        elif name == "main_menu":
            self.app.play_ui_sfx("back")
            self.app.goto("menu")
        elif name == "songs":
            self.app.play_ui_sfx("click")
            self.app.goto("songs")
        elif name == "resume":
            self.app.play_ui_sfx("click")
            self.session.paused = False
        elif name == "pause":
            self.app.play_ui_sfx("click")
            self.session.paused = not self.session.paused
        elif name == "restart":
            self.restart()
        elif name == "toggle_wait":
            self.app.play_ui_sfx("click")
            self.session.wait_mode = not self.session.wait_mode
        elif name == "toggle_drums":
            self.app.play_ui_sfx("click")
            self.app.settings.backing_drums_enabled = not self.app.settings.backing_drums_enabled
            self.app.settings.save()
        elif name == "hear":
            self._hear_current_target()
        elif name == "next_lesson":
            if self.lesson not in self.app.lessons:
                self.app.goto(self.app.play_return)
                return
            self.app.play_ui_sfx("start")
            idx = self.app.lessons.index(self.lesson)
            nxt = self.app.lessons[(idx + 1) % len(self.app.lessons)]
            self.start(nxt, self.session.wait_mode, self.session.speed)

    def _spawn_celebration_confetti(self) -> None:
        rng = random.Random()
        cols = (COLOR_ACCENT, COLOR_ACCENT_2, COLOR_MAGENTA, COLOR_WARNING, COLOR_SUCCESS)
        self._confetti.clear()
        for _ in range(56):
            self._confetti.append({
                "x": rng.uniform(0.18, 0.82),
                "y": rng.uniform(-0.15, 0.25),
                "vx": rng.uniform(-0.14, 0.14),
                "vy": rng.uniform(0.18, 0.45),
                "sz": rng.randint(4, 9),
                "color": rng.choice(cols),
                "rot": rng.uniform(0, 6.28),
            })

    def update(self, dt: float) -> None:
        if self.session is None:
            return
        dt_c = min(dt, 0.05)
        self._pulse_t += dt_c
        self._toast_timer = max(0.0, self._toast_timer - dt_c)
        self._miss_flash = max(0.0, self._miss_flash - dt_c * 2.8)
        self._score_pop = max(0.0, self._score_pop - dt_c * 5.2)
        self._combo_pop = max(0.0, self._combo_pop - dt_c * 4.5)
        self._combo_milestone_timer = max(0.0, self._combo_milestone_timer - dt_c)

        alive_b = []
        for b in self._hit_bursts:
            b["life"] -= dt_c
            if b["life"] > 0:
                alive_b.append(b)
        self._hit_bursts = alive_b

        analysis = self.app.audio.get_analysis()
        prev_target = self.session.get_next_pending_event()
        fb = self.session.update(dt, analysis, audio_engine=self.app.audio)

        if fb["hit"] and prev_target is not None:
            self._on_hit_feedback(prev_target.event)
        if fb["miss"]:
            self._miss_flash = 1.0

        if self.session.finished:
            self._results_t += dt_c
            for c in self._confetti:
                c["x"] += c["vx"] * dt_c
                c["y"] += c["vy"] * dt_c
                c["rot"] += 4.0 * dt_c
                if c["y"] > 1.08:
                    c["y"] = -0.05

        if self.session.finished and not self._saved_result:
            self._saved_result = True
            rank = compute_arcade_rank(self.session.accuracy, self.session.hit_count, self.session.total_notes)
            if self.lesson in self.app.lessons:
                self._is_new_record = self.app.progress.update(
                    self.lesson.id,
                    self.session.score,
                    self.session.accuracy,
                    self.session.stars,
                    max_combo=self.session.max_combo,
                    rank=rank,
                )
            if rank in ("S", "A", "B") or self._is_new_record:
                self._spawn_celebration_confetti()
                if self._is_new_record:
                    self.app.play_ui_sfx("record")

    def _highway_geometry(self, w: int, h: int) -> dict:
        cx = w * 0.485
        neck_top_y = 58.0
        bottom_y = h - 16.0
        neck_h = bottom_y - neck_top_y
        neck_w = min(int(w * 0.49), int(neck_h * (388.0 / 459.0) * 1.12))
        top_y = neck_top_y + neck_h * 0.14
        hit_y = h - 90.0
        top_half_w = neck_w * 0.118
        hit_half_w = neck_w * 0.405
        return {
            "cx": cx,
            "neck_top_y": neck_top_y,
            "neck_w": neck_w,
            "neck_h": neck_h,
            "top_y": top_y,
            "hit_y": hit_y,
            "bottom_y": bottom_y,
            "top_half_w": top_half_w,
            "hit_half_w": hit_half_w,
        }

    def _project(self, geom: dict, beats_ahead: float, lane_norm: float) -> Tuple[float, float, float]:
        linear_t = 1.0 - (beats_ahead / self.LOOKAHEAD_BEATS)
        persp = 0.0 if linear_t <= 0.0 else (linear_t ** 1.45)
        y = geom["top_y"] + persp * (geom["hit_y"] - geom["top_y"])
        half_w = geom["top_half_w"] + persp * (geom["hit_half_w"] - geom["top_half_w"])
        x = geom["cx"] + lane_norm * half_w
        scale = 0.40 + 0.60 * max(0.0, min(1.22, persp))
        return x, y, scale

    def _spawn_particles_for_event(self, ev) -> None:
        if self.session is None:
            return
        w, h = pygame.display.get_surface().get_size()
        geom = self._highway_geometry(w, h)
        if ev.kind == "note":
            lane_norm = -1.0 + (ev.string_idx + 0.5) * (2.0 / 6.0)
            x, y, _ = self._project(geom, 0.0, lane_norm)
            self.session.spawn_hit_particles(x, y, STRING_COLORS[ev.string_idx], count=18)
            self._hit_bursts.append({"x": x, "y": y, "life": 0.34, "max_life": 0.34, "big": False})
        else:
            col = CHORDS[ev.chord_id].color if ev.chord_id in CHORDS else COLOR_ACCENT
            for frac in (-0.65, 0.0, 0.65):
                x, y, _ = self._project(geom, 0.0, frac)
                self.session.spawn_hit_particles(x, y, col, count=10)
                self._hit_bursts.append({"x": x, "y": y, "life": 0.40, "max_life": 0.40, "big": True})

    def draw(self, surf: pygame.Surface) -> None:
        if self.session is None or self.lesson is None:
            return
        w, h = surf.get_size()
        mouse = pygame.mouse.get_pos()
        self._btn_rects.clear()
        skin = skins_mod.active()

        # Se skin padrão, desenha palco rock atmosférico reativo ao pulso da música; se skin customizada, respeita play_bg
        if skin.builtin:
            energy = self.session.beat_pulse * (0.45 if self.session.multiplier < 3 else 1.0)
            self.app.backdrop.draw(surf, dim=True, energy=energy, show_beams=True)
        else:
            surf.fill(skin.play_bg)

        geom = self._highway_geometry(w, h)

        # Iluminação lateral de palco reativa a combos altos (x3 roxo / x4 magenta-azul elétrico)
        mult = self.session.multiplier
        if mult >= 2:
            side_col = COLOR_ACCENT if mult == 2 else (COLOR_ACCENT_2 if mult == 3 else COLOR_MAGENTA)
            al = int((18 + 20 * self.session.beat_pulse) * (1.0 if mult >= 3 else 0.6))
            glow_s = pygame.Surface((w, h), pygame.SRCALPHA)
            pygame.draw.polygon(glow_s, (*side_col, al), [(0, 52), (int(w * 0.22), 52), (int(w * 0.12), h), (0, h)])
            pygame.draw.polygon(glow_s, (*side_col, al), [(w, 52), (int(w * 0.78), 52), (int(w * 0.88), h), (w, h)])
            surf.blit(glow_s, (0, 0))

        analysis = self.app.audio.get_analysis()

        self._draw_top_bar(surf, w, mouse)
        self._draw_highway(surf, geom)
        self._draw_left_hud(surf, h, analysis)
        self._draw_right_panel(surf, w, h, analysis)
        self._draw_effects(surf, geom)
        self._draw_status_banners(surf, geom)

        # Feedback discreto de borda vermelha ao errar uma nota
        if self._miss_flash > 0.04 and not self.session.finished:
            mf = pygame.Surface((w, h), pygame.SRCALPHA)
            a = int(70 * self._miss_flash)
            pygame.draw.rect(mf, (*COLOR_DANGER, a), (0, 52, 10, h - 52))
            pygame.draw.rect(mf, (*COLOR_DANGER, a), (w - 10, 52, 10, h - 52))
            surf.blit(mf, (0, 0))

        if self.session.finished:
            self._draw_results_overlay(surf, w, h, mouse)
        elif self.session.paused:
            self._draw_pause_overlay(surf, w, h, mouse)

    def _draw_top_bar(self, surf: pygame.Surface, w: int, mouse: Tuple[int, int]) -> None:
        """Faixa superior minimalista (52px): título, barra de progresso estilizada e controles rápidos."""
        bar_h = 52
        bg_s = pygame.Surface((w, bar_h), pygame.SRCALPHA)
        bg_s.fill((9, 11, 20, 232))
        surf.blit(bg_s, (0, 0))
        pygame.draw.line(surf, (44, 52, 82), (0, bar_h - 1), (w, bar_h - 1), 1)

        r_back = pygame.Rect(12, 9, 88, 34)
        draw_arcade_button(surf, r_back, "SAIR", mouse, accent=COLOR_ACCENT, font_size=13, icon="back", cut=6)
        self._btn_rects["menu"] = r_back

        # Título e artista compactos
        title_s = self.lesson.title if len(self.lesson.title) <= 28 else self.lesson.title[:26] + "..."
        draw_text(surf, title_s, (112, 7), size=17, color=COLOR_TEXT, bold=True, style="display")
        sub = f"{self.lesson.artist + '  •  ' if self.lesson.artist else ''}{int(self.session.effective_bpm)} BPM"
        if self.session.current_section:
            sub += f"  •  {self.session.current_section}"
        draw_text(surf, sub, (112, 29), size=11, color=COLOR_ACCENT, style="mono")

        # Barra de progresso da música centralizada e estilizada com tempo decorrido / total
        total_span = max(1.0, self.session.end_beat)
        ratio = max(0.0, min(1.0, self.session.current_beat / total_span))
        total_s = self.lesson.duration_seconds(self.session.speed)
        cur_s = max(0.0, min(total_s, total_s * ratio))
        time_s = f"{int(cur_s // 60)}:{int(cur_s % 60):02d} / {int(total_s // 60)}:{int(total_s % 60):02d}"

        prog_w = min(220, max(130, w - 920))
        prog_x = w - 418 - prog_w - 18
        if prog_x > 370:
            draw_text(surf, time_s, (prog_x + prog_w // 2, 11), size=11, color=COLOR_TEXT_DIM, align="midtop", style="mono")
            pr = pygame.Rect(prog_x, 29, prog_w, 10)
            pygame.draw.rect(surf, (18, 22, 38), pr)
            pygame.draw.rect(surf, (52, 62, 98), pr, 1)
            if ratio > 0:
                fw = max(2, int((pr.width - 2) * ratio))
                pygame.draw.rect(surf, COLOR_ACCENT, (pr.left + 1, pr.top + 1, fw, pr.height - 2))
                pygame.draw.rect(surf, COLOR_MAGENTA, (pr.left + fw - 3, pr.top, 4, pr.height))

        # Botões rápidos compactos (não invadem o gameplay!)
        r_hear = pygame.Rect(w - 410, 10, 92, 32)
        r_drums = pygame.Rect(w - 312, 10, 96, 32)
        r_wait = pygame.Rect(w - 210, 10, 104, 32)
        r_pause = pygame.Rect(w - 100, 10, 88, 32)
        draw_arcade_button(surf, r_hear, "OUVIR [H]", mouse, accent=COLOR_WARNING, font_size=11, cut=5)
        draw_arcade_button(surf, r_drums, f"BAT: {'ON' if self.app.settings.backing_drums_enabled else 'OFF'}", mouse, accent=COLOR_ACCENT_2, filled=self.app.settings.backing_drums_enabled, font_size=11, cut=5)
        draw_arcade_button(surf, r_wait, f"ESPERA: {'ON' if self.session.wait_mode else 'OFF'}", mouse, accent=COLOR_SUCCESS, filled=self.session.wait_mode, font_size=11, cut=5)
        draw_arcade_button(surf, r_pause, "PAUSA", mouse, accent=COLOR_MAGENTA, font_size=12, icon="pause", cut=5)
        self._btn_rects["hear"] = r_hear
        self._btn_rects["toggle_drums"] = r_drums
        self._btn_rects["toggle_wait"] = r_wait
        self._btn_rects["pause"] = r_pause

    def _draw_highway(self, surf: pygame.Surface, geom: dict) -> None:
        cx = geom["cx"]
        top_y = geom["top_y"]
        hit_y = geom["hit_y"]
        bottom_y = geom["bottom_y"]
        top_hw = geom["top_half_w"]
        hit_hw = geom["hit_half_w"]

        ext_ratio = (bottom_y - top_y) / max(1.0, (hit_y - top_y))
        bot_hw = top_hw + ext_ratio * (hit_hw - top_hw)

        # Moldura neon da pista que acende conforme o multiplicador sobe (estilo Guitar Hero / Guitar Flash)
        mult = self.session.multiplier
        pulse = self.session.beat_pulse
        rail_col = COLOR_ACCENT if mult <= 2 else (COLOR_ACCENT_2 if mult == 3 else COLOR_MAGENTA)
        rail_w = 3 if mult <= 2 else 5
        pygame.draw.line(surf, rail_col, (cx - top_hw - 6, top_y), (cx - bot_hw - 10, bottom_y), rail_w)
        pygame.draw.line(surf, rail_col, (cx + top_hw + 6, top_y), (cx + bot_hw + 10, bottom_y), rail_w)

        if mult >= 3:
            glow_poly = [
                (cx - top_hw - 12, top_y),
                (cx + top_hw + 12, top_y),
                (cx + bot_hw + 22, bottom_y),
                (cx - bot_hw - 22, bottom_y),
            ]
            ov = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
            pygame.draw.polygon(ov, (*rail_col, int(36 + 26 * pulse)), glow_poly)
            surf.blit(ov, (0, 0))

        # Braço de violão de madeira 3D (sprite fretboard_neck.png — 100% compatível com skins!)
        sprites = get_sprites()
        neck_spr = sprites.get_scaled("fretboard_neck", geom["neck_w"], geom["neck_h"])
        if neck_spr is not None:
            neck_rect = neck_spr.get_rect(midtop=(int(cx), int(geom["neck_top_y"])))
            surf.blit(neck_spr, neck_rect)
            shade = pygame.Surface(neck_rect.size, pygame.SRCALPHA)
            shade.fill((8, 6, 12, 48))
            surf.blit(shade, neck_rect)
        else:
            poly = [(cx - top_hw, top_y), (cx + top_hw, top_y), (cx + bot_hw, bottom_y), (cx - bot_hw, bottom_y)]
            pygame.draw.polygon(surf, (32, 22, 24), poly)

        # Linhas de compasso deslizando no ritmo
        tsig = max(3, self.lesson.time_sig)
        first_beat = int(math.floor(self.session.current_beat))
        for b in range(first_beat, first_beat + int(self.LOOKAHEAD_BEATS) + 2):
            ahead = b - self.session.current_beat
            if -0.2 <= ahead <= self.LOOKAHEAD_BEATS and (b % tsig == 0):
                x1, y, _ = self._project(geom, ahead, -0.96)
                x2, _, _ = self._project(geom, ahead, 0.96)
                pygame.draw.line(surf, skins_mod.active().measure_line, (x1, y), (x2, y), 2)

        # Flash energético colorido nas cordas ao acertar
        for s in range(6):
            flash = self.session.lane_flash[s]
            if flash > 0.05:
                lane_norm = -1.0 + (s + 0.5) * (2.0 / 6.0)
                tx, ty, _ = self._project(geom, self.LOOKAHEAD_BEATS, lane_norm)
                bx = cx + lane_norm * bot_hw
                col = tuple(min(255, int(c * (0.45 + 0.55 * flash))) for c in STRING_COLORS[s])
                pygame.draw.line(surf, col, (tx, ty), (bx, bottom_y), 4)

        # Linha de impacto neon
        hl_col = COLOR_SUCCESS if self.session.chord_flash > 0.1 else skins_mod.active().hit_line
        if self.session.waiting_for_hit:
            wp = 0.5 + 0.5 * math.sin(self._pulse_t * 8.0)
            hl_col = (int(60 + 195 * wp), int(212 + 40 * wp), 255)
        pygame.draw.line(surf, hl_col, (cx - hit_hw - 12, hit_y), (cx + hit_hw + 12, hit_y), 4)

        # 6 receptores 3D metálicos + indicadores das cordas
        for s in range(6):
            lane_norm = -1.0 + (s + 0.5) * (2.0 / 6.0)
            rx, ry, _ = self._project(geom, 0.0, lane_norm)
            col = STRING_COLORS[s]
            flash = self.session.lane_flash[s]
            rw = int(60 + 10 * flash)
            rh = int(46 + 8 * flash)

            pygame.draw.ellipse(surf, (12, 12, 18), (int(rx - rw * 0.52), int(ry - rh * 0.52), int(rw * 1.04), int(rh * 1.04)))
            gem_rec = sprites.get_gem(s, rw, rh)
            if gem_rec is not None:
                rec_copy = gem_rec.copy()
                rec_copy.set_alpha(255 if flash > 0.1 else 168)
                surf.blit(rec_copy, rec_copy.get_rect(center=(int(rx), int(ry))))
                if flash > 0.08:
                    pygame.draw.ellipse(surf, (255, 250, 235), (int(rx - rw * 0.54), int(ry - rh * 0.54), int(rw * 1.08), int(rh * 1.08)), 3)
            else:
                pygame.draw.circle(surf, col, (int(rx), int(ry)), 22, 3)

            pill = pygame.Rect(int(rx - 15), int(ry + 25), 30, 21)
            pygame.draw.rect(surf, (12, 14, 24), pill)
            pygame.draw.rect(surf, col, pill, width=2)
            draw_centered_text(surf, STRING_SHORT[s], pill.center, size=14, color=col, bold=True, style="mono")
            if self.app.settings.keyboard_sim_mode:
                draw_text(surf, f"[{s + 1}]", (rx, ry + 54), size=10, color=COLOR_TEXT_DIM, align="center", style="mono")

        # Notas e barras de acorde
        visible = []
        for ae in self.session.events:
            if ae.state == "hit":
                continue
            ahead = ae.event.beat - self.session.current_beat
            if -1.05 <= ahead <= self.LOOKAHEAD_BEATS:
                visible.append((ahead, ae))
        visible.sort(key=lambda item: item[0], reverse=True)

        next_pending = self.session.get_next_pending_event()
        for ahead, ae in visible:
            ev = ae.event
            is_next = next_pending is not None and ae.index == next_pending.index
            if ev.kind == "note":
                self._draw_note_gem(surf, geom, ahead, ev, ae.state, is_next)
            else:
                self._draw_chord_bar(surf, geom, ahead, ev, ae.state, is_next)

    def _draw_note_gem(self, surf: pygame.Surface, geom: dict, ahead: float, ev, state: str, is_next: bool) -> None:
        lane_norm = -1.0 + (ev.string_idx + 0.5) * (2.0 / 6.0)
        x, y, scale = self._project(geom, ahead, lane_norm)
        col = (90, 94, 114) if state == "miss" else STRING_COLORS[ev.string_idx]

        if ev.duration_beats >= 1.5 and ahead + ev.duration_beats > 0:
            tail_ahead = min(self.LOOKAHEAD_BEATS, ahead + ev.duration_beats * 0.72)
            tx, ty, _ = self._project(geom, tail_ahead, lane_norm)
            pygame.draw.line(surf, tuple(int(c * 0.65) for c in col), (int(x), int(y)), (int(tx), int(ty)), max(5, int(11 * scale)))
            pygame.draw.line(surf, (255, 250, 235), (int(x), int(y)), (int(tx), int(ty)), max(2, int(4 * scale)))

        gw = max(34, int(68 * scale))
        gh = max(26, int(54 * scale))

        if is_next and state == "pending":
            p = 4 + int(3 * math.sin(self._pulse_t * 10.0))
            pygame.draw.ellipse(surf, (240, 250, 255), (int(x - gw / 2 - p), int(y - gh / 2 - p), gw + p * 2, gh + p * 2), 3)

        gem_spr = get_sprites().get_gem(ev.string_idx, gw, gh) if state != "miss" else None
        if gem_spr is not None:
            surf.blit(gem_spr, gem_spr.get_rect(center=(int(round(x)), int(round(y)))))
        else:
            pygame.draw.ellipse(surf, col, (int(x - gw / 2), int(y - gh / 2), gw, gh))

        fret_txt = str(ev.fret)
        font_sz = max(18, int(31 * scale)) if len(fret_txt) == 1 else max(15, int(25 * scale))
        draw_centered_text(
            surf,
            fret_txt,
            (x, y - gh * 0.06),
            size=font_sz,
            color=(255, 255, 255),
            bold=True,
            outline_color=(8, 10, 16),
            outline_width=2,
            style="ui",
        )

    def _draw_chord_bar(self, surf: pygame.Surface, geom: dict, ahead: float, ev, state: str, is_next: bool) -> None:
        x_left, y, scale = self._project(geom, ahead, -0.94)
        x_right, _, _ = self._project(geom, ahead, 0.94)
        cdef = CHORDS.get(ev.chord_id)
        col = (90, 94, 114) if state == "miss" else (cdef.color if cdef else COLOR_ACCENT)

        bar_h = max(20, int(46 * scale))
        bar_rect = pygame.Rect(int(x_left), int(y - bar_h / 2), int(x_right - x_left), bar_h)

        if ev.duration_beats > 1.0:
            tail_ahead = min(self.LOOKAHEAD_BEATS, ahead + ev.duration_beats * 0.80)
            tl, ty, _ = self._project(geom, tail_ahead, -0.78)
            tr, _, _ = self._project(geom, tail_ahead, 0.78)
            min_x, max_x = int(min(tl, x_left + 12)), int(max(tr, x_right - 12))
            min_y, max_y = int(min(ty, y)), int(max(ty, y))
            if max_x > min_x + 2 and max_y > min_y + 2:
                ov = pygame.Surface((max_x - min_x, max_y - min_y), pygame.SRCALPHA)
                pts = [(tl - min_x, ty - min_y), (tr - min_x, ty - min_y), (x_right - 12 - min_x, y - min_y), (x_left + 12 - min_x, y - min_y)]
                pygame.draw.polygon(ov, (*col, 58), pts)
                pygame.draw.polygon(ov, (*col, 130), pts, width=2)
                surf.blit(ov, (min_x, min_y))

        draw_arcade_panel(surf, bar_rect, bg=(18, 16, 26), border=col, cut=max(4, int(9 * scale)), border_width=3 if is_next else 2, alpha=248)
        strip_w = max(6, int(12 * scale))
        pygame.draw.rect(surf, col, (bar_rect.left + 2, bar_rect.top + 3, strip_w, bar_rect.height - 6))
        pygame.draw.rect(surf, col, (bar_rect.right - strip_w - 2, bar_rect.top + 3, strip_w, bar_rect.height - 6))

        arrow = "v" if ev.strum != "up" else "^"
        lbl = f"{arrow}  {ev.chord_id}  —  {cdef.name}" if (cdef and scale > 0.68) else f"{arrow} {ev.chord_id}"
        draw_centered_text(
            surf,
            lbl,
            bar_rect.center,
            size=max(15, int(23 * scale)),
            color=COLOR_TEXT,
            bold=True,
            outline_color=(8, 10, 16),
            outline_width=1,
            style="display",
        )

    def _draw_left_hud(self, surf: pygame.Surface, h: int, analysis) -> None:
        """HUD esquerdo minimalista e estiloso inspirado em amplificador / pedal de guitarra."""
        x = 16
        w_hud = 236
        sprites = get_sprites()

        # 1. Módulo de PONTUAÇÃO + MULTIPLICADOR (grande e super legível!)
        score_r = pygame.Rect(x, 66, w_hud, 94)
        mult = self.session.multiplier
        mult_col = [COLOR_TEXT_DIM, COLOR_ACCENT, COLOR_SUCCESS, COLOR_ACCENT_2, COLOR_MAGENTA][mult]
        draw_arcade_panel(surf, score_r, bg=(12, 14, 26), border=mult_col, cut=10, border_width=2 if mult >= 3 else 1, accent_edge="left", accent_color=mult_col, alpha=224)

        draw_text(surf, "PONTUAÇÃO", (score_r.left + 14, score_r.top + 8), size=10, color=COLOR_TEXT_DIM, bold=True, style="mono")
        sc_sz = int(31 + 5 * self._score_pop)
        draw_text(surf, f"{self.session.score:,}".replace(",", "."), (score_r.left + 14, score_r.top + 22), size=sc_sz, color=COLOR_TEXT, bold=True, style="arcade", shadow=True)

        # Badge de Multiplicador (estilo seletor de ganho de amplificador)
        m_box = pygame.Rect(score_r.right - 56, score_r.top + 10, 44, 38)
        draw_arcade_panel(surf, m_box, bg=(8, 10, 18), border=mult_col, cut=6, border_width=2, alpha=250)
        draw_centered_text(surf, f"x{mult}", m_box.center, size=20, color=mult_col, bold=True, style="arcade")

        # Precisão embutida limpa na base do módulo
        acc = self.session.accuracy
        acc_col = COLOR_SUCCESS if acc >= 85 else (COLOR_WARNING if acc >= 60 else COLOR_DANGER)
        draw_text(surf, f"PRECISÃO {acc:.0f}%", (score_r.left + 14, score_r.bottom - 22), size=12, color=acc_col, bold=True, style="mono")
        draw_text(surf, f"{self.session.hit_count}/{self.session.total_notes}", (score_r.right - 12, score_r.bottom - 22), size=12, color=COLOR_TEXT_DIM, align="topright", style="mono")

        # 2. Módulo de COMBO & ENERGIA DE PALCO
        combo_r = pygame.Rect(x, score_r.bottom + 10, w_hud, 114)
        c_hot = self.session.combo >= 10
        c_border = COLOR_MAGENTA if c_hot else (COLOR_ACCENT if self.session.combo >= 3 else COLOR_BORDER)
        draw_arcade_panel(surf, combo_r, bg=(12, 14, 26), border=c_border, cut=10, border_width=2 if c_hot else 1, alpha=216)

        if self.session.combo >= 3:
            pulse_s = 1.0 + 0.05 * self.session.beat_pulse
            fire_spr = sprites.get_scaled("combo_fire_bg", int(134 * pulse_s), int(88 * pulse_s))
            if fire_spr is not None:
                surf.blit(fire_spr, fire_spr.get_rect(center=(combo_r.centerx, combo_r.centery + 4)))

        draw_centered_text(surf, "COMBO", (combo_r.centerx, combo_r.top + 13), size=11, color=COLOR_MAGENTA if c_hot else COLOR_TEXT_DIM, bold=True, outline_color=(8, 10, 18), outline_width=1, style="mono")
        c_sz = int(34 + 6 * self._combo_pop)
        c_col = COLOR_WARNING if c_hot else (COLOR_ACCENT if self.session.combo >= 3 else COLOR_TEXT)
        draw_centered_text(surf, f"{self.session.combo}x", (combo_r.centerx, combo_r.centery + 6), size=c_sz, color=c_col, bold=True, outline_color=(8, 10, 18), outline_width=2, style="arcade")

        # Barra de energia Overdrive (enche até 20x -> x4)
        ov_r = pygame.Rect(combo_r.left + 16, combo_r.bottom - 18, combo_r.width - 32, 7)
        pygame.draw.rect(surf, (18, 22, 38), ov_r)
        ov_ratio = min(1.0, self.session.combo / 20.0)
        if ov_ratio > 0:
            pygame.draw.rect(surf, COLOR_MAGENTA if ov_ratio >= 1.0 else COLOR_ACCENT, (ov_r.left, ov_r.top, int(ov_r.width * ov_ratio), ov_r.height))
        pygame.draw.rect(surf, (58, 66, 102), ov_r, 1)

        # 3. Medidor VU de Rock (inspirado em VU analógico de amplificador!)
        rock_r = pygame.Rect(x, combo_r.bottom + 10, w_hud, 118)
        draw_arcade_panel(surf, rock_r, bg=(12, 14, 26), border=COLOR_BORDER, cut=10, alpha=216)
        rm = self.session.rock_meter
        rm_spr = sprites.get_scaled("rock_meter", 204, 102)
        if rm_spr is not None:
            rm_rect = rm_spr.get_rect(center=(rock_r.centerx, rock_r.centery + 4))
            surf.blit(rm_spr, rm_rect)
            pivot_x = rm_rect.centerx
            pivot_y = rm_rect.bottom - 16
            ang_deg = -64.0 + rm * 128.0
            ang_rad = math.radians(ang_deg - 90.0)
            tip_x = pivot_x + math.cos(ang_rad) * 68.0
            tip_y = pivot_y + math.sin(ang_rad) * 68.0
            pygame.draw.line(surf, (10, 10, 16), (pivot_x, pivot_y), (tip_x, tip_y), 6)
            needle_col = COLOR_SUCCESS if rm >= 0.72 else (COLOR_WARNING if rm >= 0.36 else COLOR_DANGER)
            pygame.draw.line(surf, needle_col, (pivot_x, pivot_y), (tip_x, tip_y), 3)
            pygame.draw.circle(surf, COLOR_TEXT, (int(tip_x), int(tip_y)), 4)

        # 4. Sensor LED de Microfone compacto (parte inferior esquerda)
        mic_box = pygame.Rect(x, h - 134, w_hud, 118)
        draw_arcade_panel(surf, mic_box, bg=(12, 14, 26), border=COLOR_ACCENT if self.session.pluck_indicator > 0.15 else COLOR_BORDER, cut=9, alpha=216)
        draw_text(surf, "SENSOR DO VIOLÃO", (mic_box.left + 12, mic_box.top + 8), size=10, color=COLOR_TEXT_DIM, bold=True, style="mono")
        if self.session.voice_rejected_timer > 0.05:
            draw_text(surf, "VOZ BLOQ.", (mic_box.right - 12, mic_box.top + 8), size=10, color=COLOR_DANGER, bold=True, align="topright", style="mono")
        elif self.session.pluck_indicator > 0.15:
            draw_text(surf, "TOQUE OK", (mic_box.right - 12, mic_box.top + 8), size=10, color=COLOR_ACCENT, bold=True, align="topright", style="mono")

        target = self.session.get_next_pending_event()
        is_chord_target = target is not None and target.event.kind == "chord"
        if analysis.is_active and not analysis.is_musical:
            det_lbl = "Ignorando ruído..."
        elif is_chord_target:
            det_lbl = f"{analysis.best_chord} ({int(analysis.best_chord_score * 100)}%)" if (analysis.is_musical and analysis.best_chord) else "Toque o acorde..."
        else:
            det_lbl = f"{analysis.note_name} ({analysis.note_pt})" if (analysis.is_musical and analysis.note_name) else "Dedilhe a corda..."

        draw_mic_meter(
            surf,
            pygame.Rect(mic_box.left + 10, mic_box.top + 26, mic_box.width - 20, 28),
            analysis.rms,
            analysis.effective_gate,
            self.app.audio.mic_ok,
            det_lbl,
            is_musical=analysis.is_musical if analysis.is_active else None,
            is_pluck=self.session.pluck_indicator > 0.15,
        )

        shortcuts = "[H] Ouvir  [W] Espera  [R] Rein."
        shortcuts2 = "[1-6 / ESPACO] Teclado Demo" if self.app.settings.keyboard_sim_mode else "[B] Bat   [M] Metro   [ESC] Pausa"
        draw_text(surf, shortcuts, (mic_box.left + 12, mic_box.bottom - 38), size=10, color=COLOR_TEXT_DIM, style="mono")
        draw_text(surf, shortcuts2, (mic_box.left + 12, mic_box.bottom - 20), size=10, color=COLOR_TEXT_DIM, style="mono")

    def _draw_right_panel(self, surf: pygame.Surface, w: int, h: int, analysis) -> None:
        """Guia lateral limpo de instrumento (diagramas de acordes ou braço horizontal de dedilhado)."""
        panel_w = 266
        px = w - panel_w - 16
        upcoming = self.session.get_upcoming_events(count=2)

        next_is_chord = bool(upcoming and upcoming[0].event.kind == "chord")
        if not upcoming:
            next_is_chord = self.lesson.mode == "chords"

        if next_is_chord:
            if upcoming and upcoming[0].event.chord_id in CHORDS:
                ev0 = upcoming[0].event
                cur_chord = CHORDS[ev0.chord_id]
                r1 = pygame.Rect(px, 66, panel_w, 280)
                draw_chord_diagram(surf, r1, cur_chord, title_prefix="ACORDE ATUAL", highlight=True)

                tip_rect = pygame.Rect(px, 354, panel_w, 78)
                draw_arcade_panel(surf, tip_rect, bg=(12, 14, 26), border=COLOR_BORDER, cut=8, alpha=220)
                has_custom_hint = bool(ev0.hint and ev0.hint != cur_chord.name)
                if has_custom_hint:
                    draw_text(surf, "TRECHO / CIFRA", (tip_rect.left + 12, tip_rect.top + 8), size=10, color=COLOR_ACCENT, bold=True, style="mono")
                    self._draw_small_wrapped(surf, ev0.hint, tip_rect.left + 12, tip_rect.top + 24, panel_w - 24, 13, COLOR_TEXT)
                else:
                    draw_text(surf, "DICA DE POSIÇÃO", (tip_rect.left + 12, tip_rect.top + 8), size=10, color=COLOR_WARNING, bold=True, style="mono")
                    self._draw_small_wrapped(surf, cur_chord.tip, tip_rect.left + 12, tip_rect.top + 24, panel_w - 24, 12, COLOR_TEXT_DIM)

            if len(upcoming) >= 2:
                ev2 = upcoming[1].event
                if ev2.kind == "chord" and ev2.chord_id in CHORDS:
                    nxt_chord = CHORDS[ev2.chord_id]
                    r2 = pygame.Rect(px, 442, panel_w, min(258, h - 458))
                    draw_chord_diagram(surf, r2, nxt_chord, title_prefix="PRÓXIMO ACORDE", highlight=False)
                elif ev2.kind == "note":
                    r2 = pygame.Rect(px, 442, panel_w, 114)
                    draw_arcade_panel(surf, r2, bg=(12, 14, 26), border=COLOR_ACCENT, cut=9, alpha=224)
                    draw_text(surf, "EM SEGUIDA: DEDILHADO", (r2.left + 14, r2.top + 12), size=11, color=COLOR_ACCENT, bold=True, style="mono")
                    draw_text(surf, f"{STRING_NAMES[ev2.string_idx]} — Casa {ev2.fret}", (r2.left + 14, r2.top + 42), size=20, color=STRING_COLORS[ev2.string_idx], bold=True, style="display")
        else:
            info_rect = pygame.Rect(px, 66, panel_w, 152)
            draw_arcade_panel(surf, info_rect, bg=(12, 14, 26), border=COLOR_BORDER, cut=10, accent_edge="top", accent_color=COLOR_ACCENT, alpha=224)
            draw_text(surf, "PRÓXIMA NOTA", (info_rect.left + 14, info_rect.top + 10), size=10, color=COLOR_ACCENT, bold=True, style="mono")

            target_s = None
            target_f = None
            next_chord_preview = None
            if upcoming:
                ev = upcoming[0].event
                target_s = ev.string_idx
                target_f = ev.fret
                col = STRING_COLORS[target_s]
                midi = ev.target_midi
                draw_text(surf, f"{midi_to_name(midi)} ({midi_to_pt_name(midi)})", (info_rect.left + 14, info_rect.top + 30), size=26, color=col, bold=True, style="arcade")
                fret_desc = "Corda SOLTA (0)" if target_f == 0 else f"Aperte CASA {target_f}"
                draw_text(surf, f"{STRING_NAMES[target_s]}  •  {fret_desc}", (info_rect.left + 14, info_rect.top + 66), size=14, color=COLOR_TEXT, bold=True)
                if ev.hint:
                    draw_text(surf, ev.hint[:34], (info_rect.left + 14, info_rect.top + 92), size=12, color=COLOR_WARNING)
                if len(upcoming) >= 2:
                    ev2 = upcoming[1].event
                    if ev2.kind == "note":
                        draw_text(surf, f"Depois: {STRING_NAMES[ev2.string_idx]} casa {ev2.fret}", (info_rect.left + 14, info_rect.top + 120), size=11, color=COLOR_TEXT_DIM, style="mono")
                    elif ev2.chord_id in CHORDS:
                        next_chord_preview = CHORDS[ev2.chord_id]
                        draw_text(surf, f"Prepare acorde: {ev2.chord_id}", (info_rect.left + 14, info_rect.top + 120), size=12, color=next_chord_preview.color, bold=True, style="mono")

            fb_rect = pygame.Rect(px, 228, panel_w, 160)
            draw_fretboard_horizontal(
                surf, fb_rect, target_string=target_s, target_fret=target_f,
                detected_midi=analysis.midi if analysis.is_musical else 0, num_frets=7,
            )

            if next_chord_preview is not None:
                r_prev = pygame.Rect(px, 398, panel_w, min(286, h - 414))
                draw_chord_diagram(surf, r_prev, next_chord_preview, title_prefix="PREPARE O ACORDE", highlight=True)
            else:
                leg_rect = pygame.Rect(px, 398, panel_w, min(270, h - 414))
                draw_arcade_panel(surf, leg_rect, bg=(12, 14, 26), border=COLOR_BORDER, cut=10, alpha=214)
                draw_text(surf, "6 CORDAS DO VIOLÃO", (leg_rect.left + 14, leg_rect.top + 10), size=10, color=COLOR_TEXT_DIM, bold=True, style="mono")
                sprites = get_sprites()
                for s in range(6):
                    ly = leg_rect.top + 36 + s * 36
                    g_mini = sprites.get_gem(s, 22, 16)
                    if g_mini is not None:
                        surf.blit(g_mini, g_mini.get_rect(center=(leg_rect.left + 26, ly + 8)))
                    else:
                        pygame.draw.circle(surf, STRING_COLORS[s], (leg_rect.left + 26, ly + 8), 8)
                    draw_text(surf, STRING_NAMES[s], (leg_rect.left + 46, ly), size=14, color=STRING_COLORS[s] if target_s == s else COLOR_TEXT, bold=(target_s == s), style="mono")
                    desc = ["Mi grave", "Lá", "Ré", "Sol", "Si", "Mi agudo"][s]
                    draw_text(surf, desc, (leg_rect.left + 112, ly + 1), size=12, color=COLOR_TEXT_DIM)

    def _draw_effects(self, surf: pygame.Surface, geom: dict) -> None:
        sprites = get_sprites()
        for b in self._hit_bursts:
            t = 1.0 - (b["life"] / b["max_life"])
            base_sz = 138 if b["big"] else 110
            sz = int(base_sz * (0.65 + 0.65 * t))
            alpha = int(255 * max(0.0, 1.0 - t))
            spr = sprites.get_scaled("spark_burst", sz, sz)
            if spr is not None:
                c = spr.copy()
                c.set_alpha(alpha)
                surf.blit(c, c.get_rect(center=(int(b["x"]), int(b["y"]))), special_flags=pygame.BLEND_RGBA_ADD)
            rays = sprites.get_scaled("spark_rays", int(sz * 1.1), int(sz * 0.95))
            if rays is not None:
                rc = rays.copy()
                rc.set_alpha(int(alpha * 0.85))
                surf.blit(rc, rc.get_rect(center=(int(b["x"]), int(b["y"] - 14))), special_flags=pygame.BLEND_RGBA_ADD)

        for p in self.session.particles:
            alpha = max(0.0, p.life / p.max_life)
            col = tuple(int(c * alpha) for c in p.color)
            pygame.draw.circle(surf, col, (int(p.x), int(p.y)), max(1, int(p.radius * alpha)))

        # Feedback de marco de combo alto (10x, 20x, 30x...)
        if self._combo_milestone_timer > 0 and self._combo_milestone_txt:
            al = min(1.0, self._combo_milestone_timer / 0.35)
            y_m = int(geom["top_y"] + 88 - (1.35 - self._combo_milestone_timer) * 18)
            col_m = tuple(int(c * al) for c in COLOR_MAGENTA)
            draw_centered_text(surf, self._combo_milestone_txt, (geom["cx"], y_m), size=26, color=col_m, bold=True, outline_color=(8, 10, 18), outline_width=2, style="arcade")

        if self.session.last_judgment_timer > 0 and self.session.last_judgment_text:
            alpha_f = min(1.0, self.session.last_judgment_timer / 0.30)
            pop = 1.0 + 0.14 * max(0.0, (self.session.last_judgment_timer - 0.65) / 0.20)
            txt = self.session.last_judgment_text
            jy = int(geom["hit_y"] - 96 - (0.85 - self.session.last_judgment_timer) * 24)
            col = tuple(int(c * alpha_f) for c in self.session.last_judgment_color)
            draw_centered_text(
                surf,
                txt,
                (geom["cx"], jy),
                size=int(32 * pop),
                color=col,
                bold=True,
                outline_color=(8, 10, 18),
                outline_width=2,
                style="arcade",
            )

    def _draw_status_banners(self, surf: pygame.Surface, geom: dict) -> None:
        if self._toast_timer > 0 and self._toast_text:
            tb = pygame.Rect(int(geom["cx"] - 155), int(geom["top_y"] + 50), 310, 32)
            draw_arcade_panel(surf, tb, bg=(12, 22, 32), border=COLOR_ACCENT, cut=7, border_width=2)
            draw_text(surf, self._toast_text, tb.center, size=13, color=COLOR_ACCENT, bold=True, align="center", style="mono")
        if self.session.current_beat < 0.0 and not self.session.paused:
            count = int(math.ceil(-self.session.current_beat))
            draw_centered_text(surf, f"PREPARE-SE... {count}", (geom["cx"], geom["top_y"] + 150), size=44, color=COLOR_ACCENT, bold=True, outline_color=(8, 10, 18), outline_width=2, style="arcade")
            return

        if self.session.section_banner_timer > 0 and self.session.current_section and not self.session.waiting_for_hit:
            banner = pygame.Rect(int(geom["cx"] - 210), int(geom["top_y"] + 4), 420, 34)
            draw_arcade_panel(surf, banner, bg=(16, 14, 32), border=COLOR_MAGENTA, cut=8, border_width=2, accent_edge="left", accent_color=COLOR_MAGENTA)
            draw_text(surf, self.session.current_section, banner.center, size=15, color=COLOR_TEXT, bold=True, align="center", style="display")
            return

        if self.session.waiting_for_hit:
            target = self.session.get_next_pending_event()
            if target is not None:
                ev = target.event
                if ev.kind == "note":
                    msg = f"TOQUE AGORA: {STRING_NAMES[ev.string_idx]} — Casa {ev.fret} ({midi_to_name(ev.target_midi)})"
                else:
                    cname = CHORDS[ev.chord_id].name if ev.chord_id in CHORDS else ""
                    msg = f"TOQUE O ACORDE: {ev.chord_id} ({cname})"
                banner = pygame.Rect(int(geom["cx"] - 235), int(geom["top_y"] + 4), 470, 36)
                draw_arcade_panel(surf, banner, bg=(12, 26, 44), border=COLOR_ACCENT, cut=8, border_width=2, accent_edge="left", accent_color=COLOR_ACCENT)
                draw_text(surf, msg, banner.center, size=15, color=COLOR_TEXT, bold=True, align="center", style="display")

    def _draw_pause_overlay(self, surf: pygame.Surface, w: int, h: int, mouse) -> None:
        dim = pygame.Surface((w, h), pygame.SRCALPHA)
        dim.fill((5, 6, 14, 198))
        surf.blit(dim, (0, 0))

        box = pygame.Rect(w // 2 - 210, h // 2 - 170, 420, 340)
        draw_arcade_panel(surf, box, bg=(14, 17, 30), border=COLOR_ACCENT, cut=14, border_width=2, accent_edge="top", accent_color=COLOR_MAGENTA, alpha=250)
        draw_text(surf, "JOGO PAUSADO", (box.centerx, box.top + 24), size=28, color=COLOR_TEXT, bold=True, align="midtop", style="arcade")
        draw_text(surf, self.lesson.title, (box.centerx, box.top + 60), size=14, color=COLOR_ACCENT, align="midtop")
        draw_amp_divider(surf, box.left + 28, box.right - 28, box.top + 86, accent=COLOR_ACCENT)

        r1 = pygame.Rect(box.left + 44, box.top + 106, box.width - 88, 52)
        r2 = pygame.Rect(box.left + 44, box.top + 170, box.width - 88, 48)
        r3 = pygame.Rect(box.left + 44, box.top + 230, box.width - 88, 48)
        draw_arcade_button(surf, r1, "CONTINUAR", mouse, accent=COLOR_ACCENT, filled=True, font_size=19, icon="play", style="arcade", cut=10)
        draw_arcade_button(surf, r2, "REINICIAR MÚSICA [R]", mouse, accent=COLOR_ACCENT_2, font_size=16, icon="restart", style="display", cut=9)
        draw_arcade_button(surf, r3, "VOLTAR", mouse, accent=COLOR_DANGER, font_size=16, icon="back", style="display", cut=9)
        self._btn_rects["resume"] = r1
        self._btn_rects["restart"] = r2
        self._btn_rects["menu"] = r3

    def _draw_results_overlay(self, surf: pygame.Surface, w: int, h: int, mouse) -> None:
        """Tela de Resultados Arcade com Rank S/A/B/C/D, contagem animada, celebração e recorde pessoal."""
        dim = pygame.Surface((w, h), pygame.SRCALPHA)
        dim.fill((5, 6, 14, 212))
        surf.blit(dim, (0, 0))

        # Partículas de celebração para boas pontuações (Rank S, A, B ou Novo Recorde!)
        for c in self._confetti:
            cx, cy = int(c["x"] * w), int(c["y"] * h)
            sz = c["sz"]
            dx = int(math.cos(c["rot"]) * sz)
            dy = int(math.sin(c["rot"]) * sz)
            pygame.draw.polygon(surf, c["color"], [(cx - dx, cy - dy), (cx + dy, cy - dx), (cx + dx, cy + dy), (cx - dy, cy + dx)])

        rank = compute_arcade_rank(self.session.accuracy, self.session.hit_count, self.session.total_notes)
        rank_col = RANK_COLORS.get(rank, COLOR_ACCENT)

        # Entrada suave do painel
        prog = min(1.0, self._results_t / 0.45)
        ease = 1.0 - (1.0 - prog) ** 3
        slide_y = int((1.0 - ease) * 36)

        bw, bh = min(760, w - 60), min(520, h - 56)
        box = pygame.Rect((w - bw) // 2, (h - bh) // 2 + slide_y, bw, bh)
        draw_arcade_panel(surf, box, bg=(13, 16, 29), border=rank_col, cut=16, border_width=2, accent_edge="top", accent_color=rank_col, alpha=250)

        # Faixa de cabeçalho + Capa + Título
        cov_r = pygame.Rect(box.left + 26, box.top + 22, 74, 74)
        cov = get_sprites().get_ui_scaled(cover_key_for_lesson(self.lesson), 74, 74)
        if cov is not None:
            surf.blit(cov, cov_r)
        pygame.draw.rect(surf, rank_col, cov_r, 2)

        headline = "SHOW ÉPICO!" if rank == "S" else ("MÚSICA CONCLUÍDA!" if rank in ("A", "B") else "FIM DA APRESENTAÇÃO")
        draw_text(surf, headline, (cov_r.right + 18, box.top + 20), size=30, color=rank_col, bold=True, style="arcade", shadow=True)
        sub = f"{self.lesson.title}  —  {self.lesson.artist}" if self.lesson.artist else self.lesson.title
        draw_text(surf, sub, (cov_r.right + 18, box.top + 56), size=16, color=COLOR_TEXT, bold=True, style="display")
        draw_text(surf, f"{int(self.session.effective_bpm)} BPM  •  {self.session.total_notes} notas", (cov_r.right + 18, box.top + 78), size=12, color=COLOR_TEXT_DIM, style="mono")

        # Ribbon animado de NOVO RECORDE PESSOAL!
        if self._is_new_record:
            rec_badge = pygame.Rect(box.right - 228, box.top + 26, 202, 34)
            pulse_b = 0.5 + 0.5 * math.sin(self._results_t * 7.0)
            b_col = COLOR_WARNING if pulse_b > 0.4 else COLOR_MAGENTA
            draw_arcade_panel(surf, rec_badge, bg=(38, 18, 42), border=b_col, cut=7, border_width=2, alpha=252)
            draw_text(surf, "NOVO RECORDE!", rec_badge.center, size=15, color=b_col, bold=True, align="center", style="arcade")

        draw_amp_divider(surf, box.left + 26, box.right - 26, box.top + 112, accent=rank_col)

        # Área principal: Esquerda = Emblema GIGANTE de Rank (S/A/B/C/D) + Estrelas | Direita = Pontuação animada + Stats
        left_cx = box.left + 160
        rank_t = max(0.0, min(1.0, (self._results_t - 0.15) / 0.35))
        rank_pop = 1.35 - 0.35 * (1.0 - (1.0 - rank_t) ** 3) if rank_t < 1.0 else (1.0 + 0.03 * math.sin(self._results_t * 5.0))
        draw_text(surf, "CLASSIFICAÇÃO", (left_cx, box.top + 128), size=11, color=COLOR_TEXT_DIM, bold=True, align="midtop", style="mono")
        draw_rank_badge(surf, (left_cx, box.top + 234), rank, size=int(134 * rank_pop))
        draw_stars(surf, left_cx, box.top + 332, self.session.stars, size=32, spacing=42)

        # Direita: Pontuação final contando até o valor real + grade de estatísticas
        rx = box.left + 324
        rw = box.right - rx - 28
        score_prog = min(1.0, self._results_t / 0.75)
        disp_score = int(round(self.session.score * (1.0 - (1.0 - score_prog) ** 3)))

        sc_panel = pygame.Rect(rx, box.top + 130, rw, 84)
        draw_arcade_panel(surf, sc_panel, bg=(9, 11, 20), border=COLOR_ACCENT, cut=10, border_width=1, accent_edge="left", accent_color=COLOR_ACCENT)
        draw_text(surf, "PONTUAÇÃO FINAL", (sc_panel.left + 16, sc_panel.top + 10), size=11, color=COLOR_ACCENT, bold=True, style="mono")
        draw_text(surf, f"{disp_score:,}".replace(",", "."), (sc_panel.left + 16, sc_panel.top + 28), size=40, color=COLOR_TEXT, bold=True, style="arcade", shadow=True)
        max_pts = compute_max_possible_score(self.session.total_notes)
        draw_text(surf, f"MÁX: {max_pts:,}".replace(",", "."), (sc_panel.right - 14, sc_panel.bottom - 20), size=12, color=COLOR_TEXT_DIM, align="bottomright", style="mono")

        # 4 cards de estatísticas em grade 2x2
        g_y = sc_panel.bottom + 14
        cw = (rw - 12) // 2
        ch = 64
        stat_cards = [
            ("PRECISÃO", f"{self.session.accuracy:.1f}%", COLOR_SUCCESS if self.session.accuracy >= 80 else COLOR_WARNING),
            ("MAIOR COMBO", f"{self.session.max_combo}x", COLOR_MAGENTA),
            ("ACERTOS / ERROS", f"{self.session.perfect_count}P • {self.session.good_count}B • {self.session.miss_count}E", COLOR_ACCENT),
            ("RECORDE PESSOAL", f"{max(self._prev_best_score, self.session.score):,}".replace(",", "."), COLOR_WARNING),
        ]
        for i, (slbl, sval, scol) in enumerate(stat_cards):
            col_i, row_i = i % 2, i // 2
            sr = pygame.Rect(rx + col_i * (cw + 12), g_y + row_i * (ch + 10), cw, ch)
            draw_arcade_panel(surf, sr, bg=(16, 19, 34), border=(46, 54, 86), cut=7)
            draw_text(surf, slbl, (sr.left + 12, sr.top + 8), size=10, color=COLOR_TEXT_DIM, bold=True, style="mono")
            draw_text(surf, sval, (sr.left + 12, sr.top + 28), size=20 if i != 2 else 16, color=scol, bold=True, style="arcade")

        # Botões de ação na base
        draw_amp_divider(surf, box.left + 26, box.right - 26, box.bottom - 88, accent=COLOR_ACCENT_2)
        by = box.bottom - 72
        btn_gap = 12
        btn_w = (box.width - 52 - btn_gap * 2) // 3
        r_again = pygame.Rect(box.left + 26, by, btn_w, 50)
        r_songs = pygame.Rect(r_again.right + btn_gap, by, btn_w, 50)
        r_menu = pygame.Rect(r_songs.right + btn_gap, by, btn_w, 50)
        draw_arcade_button(surf, r_again, "JOGAR NOVAMENTE", mouse, accent=COLOR_ACCENT, filled=True, font_size=15, icon="restart", style="display", cut=9)
        draw_arcade_button(surf, r_songs, "OUTRA MÚSICA", mouse, accent=COLOR_ACCENT_2, font_size=15, icon="music", style="display", cut=9)
        draw_arcade_button(surf, r_menu, "MENU PRINCIPAL", mouse, accent=COLOR_MAGENTA, font_size=15, icon="back", style="display", cut=9)
        self._btn_rects["restart"] = r_again
        self._btn_rects["songs"] = r_songs
        self._btn_rects["main_menu"] = r_menu

    @staticmethod
    def _draw_small_wrapped(surf, text, x, y, max_w, size, color):
        font = get_font(size)
        words = text.split(" ")
        line = ""
        cy = y
        for wd in words:
            t = f"{line} {wd}".strip()
            if font.size(t)[0] <= max_w:
                line = t
            else:
                draw_text(surf, line, (x, cy), size=size, color=color)
                cy += size + 4
                line = wd
        if line:
            draw_text(surf, line, (x, cy), size=size, color=color)
