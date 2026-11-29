"""Loop principal da aplicação Violão Flash (Pygame-CE) com palco animado, transições e SFX arcade."""
from __future__ import annotations

from pathlib import Path
from typing import List

import pygame

from guitar_learn import skins as skins_mod
from guitar_learn.audio.engine import AudioEngine
from guitar_learn.config import (
    APP_TITLE,
    COLOR_ACCENT,
    COLOR_DANGER,
    COLOR_SUCCESS,
    DEFAULT_HEIGHT,
    DEFAULT_WIDTH,
    FPS,
    PlayerProgress,
    UserSettings,
)
from guitar_learn.music.lessons import Lesson, load_all_lessons
from guitar_learn.packs import PackError, import_any
from guitar_learn.ui.screens.chords_lab import ChordsLabScreen
from guitar_learn.ui.screens.cifra_import import CifraImportScreen
from guitar_learn.ui.screens.editor import EditorScreen
from guitar_learn.ui.screens.menu import MenuScreen
from guitar_learn.ui.screens.play import PlayScreen
from guitar_learn.ui.screens.records import RecordsScreen
from guitar_learn.ui.screens.settings import SettingsScreen
from guitar_learn.ui.screens.skins import SkinsScreen
from guitar_learn.ui.screens.songs import SongSelectScreen
from guitar_learn.ui.screens.tuner import TunerScreen
from guitar_learn.ui.stage_fx import ScreenTransition, StageBackdrop
from guitar_learn.ui.theme import draw_arcade_panel, draw_text, get_font


class GuitarLearnApp:
    def __init__(self, start_audio: bool = True) -> None:
        pygame.init()
        pygame.display.set_caption(APP_TITLE)
        self.screen = pygame.display.set_mode((DEFAULT_WIDTH, DEFAULT_HEIGHT), pygame.RESIZABLE)
        self.clock = pygame.time.Clock()

        self.settings = UserSettings.load()
        self.progress = PlayerProgress.load()
        self.lessons = load_all_lessons()
        skins_mod.apply_skin(skins_mod.get_skin(self.settings.skin_id))
        self.toasts: List[dict] = []
        self.play_return: str = "songs"
        self.audio = AudioEngine(self.settings)
        if start_audio:
            self.audio.start()

        self.backdrop = StageBackdrop(particle_count=26)
        self.transition = ScreenTransition()

        # SongSelectScreen precisa existir antes de MenuScreen usar suas propriedades
        self.screens = {
            "songs": SongSelectScreen(self),
            "records": RecordsScreen(self),
            "play": PlayScreen(self),
            "tuner": TunerScreen(self),
            "chords_lab": ChordsLabScreen(self),
            "settings": SettingsScreen(self),
            "cifra_import": CifraImportScreen(self),
            "editor": EditorScreen(self),
            "skins": SkinsScreen(self),
        }
        self.screens["menu"] = MenuScreen(self)

        self.active_name = "menu"
        self.active = self.screens["menu"]
        self.running = True
        self.sync_bgm()

    def sync_bgm(self) -> None:
        """Mantém música de fundo apenas nas telas de menu/navegação (silencia no jogo/afinador/calibração)."""
        if self.audio is not None:
            on_menu = self.active_name in ("menu", "songs", "records", "skins")
            self.audio.set_menu_bgm(on_menu)

    def play_ui_sfx(self, kind: str = "click") -> None:
        """Toca efeito sonoro discreto de interface (respeita settings.ui_sfx_enabled)."""
        if self.audio is not None:
            self.audio.play_ui_sfx(kind)

    def reload_lessons(self, select_id: str | None = None) -> None:
        self.lessons = load_all_lessons()
        songs: SongSelectScreen = self.screens["songs"]
        if select_id and any(ls.id == select_id for ls in self.lessons):
            songs.selected_lesson_id = select_id
        elif self.lessons and all(ls.id != songs.selected_lesson_id for ls in self.lessons):
            songs.selected_lesson_id = self.lessons[0].id

    def goto(self, name: str, transition: bool = True) -> None:
        if transition and name != self.active_name and self.screen is not None:
            self.transition.trigger(self.screen, accent=COLOR_ACCENT)
        self.active_name = name
        self.active = self.screens[name]
        self.sync_bgm()
        if hasattr(self.active, "on_enter"):
            self.active.on_enter()

    # ------------------------------------------------------------------ avisos e importação
    def toast(self, text: str, kind: str = "ok", seconds: float = 3.2) -> None:
        self.toasts.append({"text": text, "kind": kind, "t": seconds})
        del self.toasts[:-4]

    def import_files(self, paths: List[str]) -> None:
        """Importa `.vfchart` / `.vfskin` (arrastar e soltar, menu ou linha de comando)."""
        last_chart_id = None
        for raw in paths:
            try:
                res = import_any(Path(raw))
            except PackError as exc:
                self.toast(f"{Path(raw).name}: {exc}", "err", 5.0)
                continue
            self.toast(res.message, "ok")
            if res.kind == "chart":
                last_chart_id = res.id
            else:
                skins_screen: SkinsScreen = self.screens["skins"]
                skins_screen.refresh(select_id=res.id)
        if last_chart_id:
            self.reload_lessons(select_id=last_chart_id)
            songs: SongSelectScreen = self.screens["songs"]
            songs.active_tier = 5
            if self.active_name != "songs":
                self.goto("songs")

    def _draw_toasts(self, dt: float) -> None:
        if not self.toasts:
            return
        w, h = self.screen.get_size()
        y = h - 24
        for t in reversed(self.toasts):
            t["t"] -= dt
            col = COLOR_SUCCESS if t["kind"] == "ok" else COLOR_DANGER
            msg = t["text"] if len(t["text"]) < 110 else t["text"][:107] + "..."
            tw = get_font(15, True).size(msg)[0] + 40
            r = pygame.Rect(0, 0, min(tw, w - 24), 36)
            r.midbottom = (w // 2, y)
            draw_arcade_panel(
                self.screen, r, bg=(12, 15, 28), border=col, cut=8, border_width=2,
                accent_edge="left", accent_color=col, alpha=248,
            )
            draw_text(self.screen, msg, r.center, size=14, color=col, bold=True, align="center")
            y -= 44
        self.toasts = [t for t in self.toasts if t["t"] > 0]

    def start_lesson(self, lesson: Lesson, wait_mode: bool, speed: float, return_to: str = "songs") -> None:
        if self.screen is not None:
            self.transition.trigger(self.screen, accent=COLOR_ACCENT)
        self.play_return = return_to
        play_screen: PlayScreen = self.screens["play"]
        self.active_name = "play"
        self.active = play_screen
        self.sync_bgm()
        play_screen.start(lesson, wait_mode=wait_mode, speed=speed)

    def run(self) -> None:
        try:
            while self.running:
                dt = self.clock.tick(FPS) / 1000.0
                for event in pygame.event.get():
                    if event.type == pygame.QUIT:
                        self.running = False
                    elif event.type == pygame.DROPFILE:
                        self.import_files([event.file])
                    elif event.type == pygame.VIDEORESIZE:
                        w = max(980, event.w)
                        h = max(620, event.h)
                        self.screen = pygame.display.set_mode((w, h), pygame.RESIZABLE)
                    else:
                        self.active.handle_event(event)

                self.backdrop.update(dt)
                self.transition.update(dt)
                self.active.update(dt)
                self.active.draw(self.screen)
                self.transition.draw(self.screen)
                self._draw_toasts(dt)
                pygame.display.flip()
        finally:
            self.shutdown()

    def shutdown(self) -> None:
        self.audio.stop()
        pygame.quit()
        from guitar_learn.ui import assets, theme
        theme.get_font.cache_clear()
        assets._BANK = None
