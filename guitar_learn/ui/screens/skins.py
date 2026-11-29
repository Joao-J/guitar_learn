"""Tela de Skins: escolher, criar (editor de cores), importar e exportar `.vfskin`."""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import pygame

from guitar_learn import skins as skins_mod
from guitar_learn.config import (
    COLOR_ACCENT, COLOR_ACCENT_2, COLOR_BG, COLOR_BG_ALT, COLOR_BORDER, COLOR_DANGER, COLOR_PANEL,
    COLOR_PANEL_LIGHT, COLOR_SUCCESS, COLOR_TEXT, COLOR_TEXT_DIM, COLOR_WARNING, EXPORT_DIR, IMPORT_DIR,
    SKIN_EXT, SKINS_DIR, STRING_COLORS,
)
from guitar_learn.packs import PackError, export_skin
from guitar_learn.ui import filedialog
from guitar_learn.ui.theme import (
    draw_amp_divider,
    draw_arcade_button,
    draw_arcade_header,
    draw_arcade_panel,
    draw_button,
    draw_rounded_panel,
    draw_text,
)

# campos de cor editáveis: (chave, rótulo)
COLOR_SLOTS: List[Tuple[str, str]] = [(f"string_{i}", f"Corda {6 - i}ª") for i in range(6)] + [
    ("play_bg", "Fundo"), ("stage_bg", "Palco"), ("hit_line", "Linha de acerto"), ("measure_line", "Linha de compasso"),
]


class SkinsScreen:
    def __init__(self, app) -> None:
        self.app = app
        self.skins: List[skins_mod.Skin] = []
        self.selected_id: str = app.settings.skin_id
        self.slot: str = "string_0"
        self.prompt: Optional[dict] = None
        self._rects: Dict[str, pygame.Rect] = {}
        self._drag_ch: Optional[int] = None
        self.refresh()

    def refresh(self, select_id: Optional[str] = None) -> None:
        self.skins = skins_mod.list_skins()
        if select_id:
            self.selected_id = select_id
        if all(s.id != self.selected_id for s in self.skins):
            self.selected_id = "default"

    def on_enter(self) -> None:
        self.refresh()

    @property
    def selected(self) -> skins_mod.Skin:
        return next((s for s in self.skins if s.id == self.selected_id), self.skins[0])

    # ---- cores
    def _get_color(self, skin: skins_mod.Skin, slot: str) -> Tuple[int, int, int]:
        if slot.startswith("string_"):
            return tuple(skin.string_colors[int(slot[7:])])
        return tuple(getattr(skin, slot))

    def _set_color(self, skin: skins_mod.Skin, slot: str, color: Tuple[int, int, int]) -> None:
        color = tuple(max(0, min(255, int(c))) for c in color)
        if slot.startswith("string_"):
            skin.string_colors[int(slot[7:])] = color
            skin.tint_gems = True       # gemas acompanham as cores escolhidas
        else:
            setattr(skin, slot, color)
        skins_mod.save_skin(skin)
        if skins_mod.active().id == skin.id:
            skins_mod.apply_skin(skin)

    # ---- eventos
    def handle_event(self, event: pygame.event.Event) -> None:
        if self.prompt is not None:
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    self.prompt = None
                elif event.key == pygame.K_RETURN:
                    cb, text = self.prompt["cb"], self.prompt["text"]
                    self.prompt = None
                    cb(text)
                elif event.key == pygame.K_BACKSPACE:
                    self.prompt["text"] = self.prompt["text"][:-1]
            elif event.type == pygame.TEXTINPUT and len(self.prompt["text"]) < 32 and ord(event.text[0]) >= 32:
                self.prompt["text"] += event.text
            return
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.app.goto("menu")
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for name, rect in self._rects.items():
                if rect.collidepoint(event.pos):
                    if name.startswith("slider_"):
                        self._drag_ch = int(name[7:])
                        self._slide(event.pos)
                    else:
                        self._on_button(name)
                    return
        elif event.type == pygame.MOUSEMOTION and self._drag_ch is not None:
            self._slide(event.pos)
        elif event.type == pygame.MOUSEBUTTONUP:
            self._drag_ch = None

    def _slide(self, pos) -> None:
        sk = self.selected
        if sk.builtin or self._drag_ch is None:
            return
        rect = self._rects.get(f"slider_{self._drag_ch}")
        if rect is None:
            return
        val = int(max(0, min(255, (pos[0] - rect.left) / max(1, rect.width) * 255)))
        col = list(self._get_color(sk, self.slot))
        col[self._drag_ch] = val
        self._set_color(sk, self.slot, tuple(col))

    def _on_button(self, name: str) -> None:
        sk = self.selected
        if name == "back":
            self.app.goto("menu")
        elif name.startswith("skin_"):
            self.selected_id = name[5:]
        elif name.startswith("slot_"):
            self.slot = name[5:]
        elif name == "apply":
            skins_mod.apply_skin(sk)
            self.app.settings.skin_id = sk.id
            self.app.settings.save()
            self.app.toast(f"Skin ativada: {sk.name}")
        elif name == "new":
            self.prompt = {"label": "Nome da nova skin (cópia da selecionada)", "text": "Minha skin", "cb": self._create}
        elif name == "delete":
            if skins_mod.delete_skin(sk):
                if self.app.settings.skin_id == sk.id:
                    skins_mod.apply_skin(skins_mod.Skin())
                    self.app.settings.skin_id = "default"
                    self.app.settings.save()
                self.refresh(select_id="default")
        elif name == "export":
            try:
                dest = None
                if filedialog.dialogs_available():
                    dest = filedialog.pick_save_file("Exportar skin", f"{sk.id}{SKIN_EXT}", SKIN_EXT)
                    if dest is None:
                        return
                out = export_skin(sk, dest)
                self.app.toast(f"Exportada: {out}")
            except (PackError, OSError) as exc:
                self.app.toast(str(exc), "err", 5)
        elif name == "import":
            path = filedialog.pick_open_file("Importar skin ou música", [SKIN_EXT, ".vfchart"]) if filedialog.dialogs_available() else None
            if path:
                self.app.import_files([str(path)])
            elif not filedialog.dialogs_available():
                filedialog.open_folder(IMPORT_DIR)
                self.app.toast(f"Coloque o arquivo em {IMPORT_DIR} ou arraste-o para a janela.")
        elif name == "folder":
            if sk.builtin or not filedialog.open_folder(sk.directory):
                self.app.toast("Crie uma skin nova para editar os sprites (PNG) na pasta dela.", "err")
        elif name == "reload":
            self.refresh()
            skins_mod.apply_skin(self.selected if self.selected.id == self.app.settings.skin_id else skins_mod.get_skin(self.app.settings.skin_id))
            self.app.toast("Skins recarregadas.")

    def _create(self, name: str) -> None:
        new = skins_mod.duplicate_skin(self.selected, name or "Minha skin")
        self.refresh(select_id=new.id)
        self.app.toast(f"Skin criada: {new.name}. Edite as cores aqui ou os PNG na pasta.")

    def update(self, dt: float) -> None:
        pass

    # ---- desenho
    def _btn(self, surf, name, rect, label, mouse, accent=COLOR_ACCENT, filled=False, size=13, enabled=True):
        draw_button(surf, rect, label, mouse, accent=accent, filled=filled, font_size=size, enabled=enabled)
        if enabled:
            self._rects[name] = rect

    def draw(self, surf: pygame.Surface) -> None:
        w, h = surf.get_size()
        mouse = pygame.mouse.get_pos()
        self._rects = {}
        self.app.backdrop.draw(surf, dim=True, energy=0.14)
        r_back = draw_arcade_header(
            surf,
            w,
            "PERSONALIZAÇÃO & SKINS",
            "Cores das cordas, palco, gemas e pacotes .vfskin • arraste um arquivo .vfskin na janela para instalar",
            mouse,
            back_label="MENU",
            accent=COLOR_ACCENT_2,
        )
        self._rects["back"] = r_back
        self._btn(surf, "import", pygame.Rect(w - 150, 15, 132, 38), "IMPORTAR .VFSKIN", mouse, COLOR_WARNING, True, size=12)

        # lista
        lx, ly, lw = 20, 80, int(w * 0.34)
        for i, sk in enumerate(self.skins):
            r = pygame.Rect(lx, ly + i * 64, lw, 56)
            sel = sk.id == self.selected_id
            draw_rounded_panel(surf, r, bg=COLOR_PANEL_LIGHT if sel else COLOR_PANEL, border=COLOR_ACCENT if sel else COLOR_BORDER, radius=10, border_width=2 if sel else 1)
            for j, c in enumerate(sk.string_colors):
                pygame.draw.circle(surf, c, (r.left + 22 + j * 16, r.top + 18), 6)
            active = sk.id == self.app.settings.skin_id
            draw_text(surf, sk.name + ("  (ativa)" if active else ""), (r.left + 14, r.top + 30), size=14, color=COLOR_SUCCESS if active else COLOR_TEXT, bold=True)
            if r.bottom < h - 60:
                self._rects[f"skin_{sk.id}"] = r

        # painel de detalhes
        px = lx + lw + 20
        panel = pygame.Rect(px, 80, w - px - 20, h - 100)
        draw_rounded_panel(surf, panel, bg=COLOR_PANEL, border=COLOR_BORDER, radius=14)
        sk = self.selected
        draw_text(surf, sk.name, (panel.left + 20, panel.top + 16), size=22, color=COLOR_TEXT, bold=True)
        sub = sk.description or ("por " + sk.author if sk.author else "")
        draw_text(surf, sub[:90], (panel.left + 20, panel.top + 46), size=12, color=COLOR_TEXT_DIM)
        extra = f"{len(sk.custom_sprites())} sprites personalizados" if not sk.builtin else "skin original (não editável — use Nova skin)"
        draw_text(surf, extra, (panel.left + 20, panel.top + 64), size=12, color=COLOR_WARNING)

        by = panel.top + 92
        bx = panel.left + 20
        for name, label, accent, bw, en in (
            ("apply", "Ativar", COLOR_SUCCESS, 100, True), ("new", "Nova skin", COLOR_ACCENT, 110, True),
            ("folder", "Abrir pasta", COLOR_ACCENT_2, 112, not sk.builtin), ("export", "Exportar .vfskin", COLOR_WARNING, 150, not sk.builtin),
            ("delete", "Excluir", COLOR_DANGER, 90, not sk.builtin),
        ):
            if bx + bw < panel.right - 10:
                self._btn(surf, name, pygame.Rect(bx, by, bw, 36), label, mouse, accent, name == "apply", enabled=en)
            bx += bw + 8

        # editor de cores
        cy = by + 56
        draw_text(surf, "CORES" + ("" if not sk.builtin else "  (crie uma skin nova para editar)"), (panel.left + 20, cy), size=12, color=COLOR_TEXT_DIM, bold=True)
        cy += 22
        cols = 5
        sw = (panel.width - 40 - (cols - 1) * 8) // cols
        for i, (slot, label) in enumerate(COLOR_SLOTS):
            r = pygame.Rect(panel.left + 20 + (i % cols) * (sw + 8), cy + (i // cols) * 54, sw, 46)
            col = self._get_color(sk, slot)
            sel = slot == self.slot
            draw_rounded_panel(surf, r, bg=col, border=(255, 255, 255) if sel else COLOR_BORDER, radius=8, border_width=3 if sel else 1)
            lum = 0.3 * col[0] + 0.59 * col[1] + 0.11 * col[2]
            draw_text(surf, label, r.center, size=11, color=(10, 12, 20) if lum > 120 else (240, 244, 255), bold=True, align="center")
            self._rects[f"slot_{slot}"] = r
        sy = cy + 2 * 54 + 14
        cur = self._get_color(sk, self.slot)
        for ch, (lab, tint) in enumerate((("R", (255, 80, 80)), ("G", (80, 230, 110)), ("B", (90, 140, 255)))):
            r = pygame.Rect(panel.left + 56, sy + ch * 34, panel.width - 150, 14)
            draw_text(surf, lab, (panel.left + 24, r.centery), size=14, color=tint, bold=True, align="midleft")
            pygame.draw.rect(surf, (14, 18, 30), r, border_radius=7)
            pygame.draw.rect(surf, tint, (r.left, r.top, int(r.width * cur[ch] / 255), r.height), border_radius=7)
            pygame.draw.circle(surf, (255, 255, 255), (r.left + int(r.width * cur[ch] / 255), r.centery), 9)
            draw_text(surf, str(cur[ch]), (r.right + 14, r.centery), size=13, color=COLOR_TEXT, align="midleft")
            if not sk.builtin:
                self._rects[f"slider_{ch}"] = r.inflate(0, 20)

        # pré-visualização das gemas
        from guitar_learn.ui.assets import tint_surface, STRING_GEM_KEYS
        py_ = sy + 3 * 34 + 14
        draw_text(surf, "PRÉVIA DAS GEMAS", (panel.left + 20, py_), size=12, color=COLOR_TEXT_DIM, bold=True)
        sprites = __import__("guitar_learn.ui.assets", fromlist=["get_sprites"]).get_sprites()
        for i in range(6):
            spr = sprites.get(STRING_GEM_KEYS[i])
            cx = panel.left + 50 + i * 64
            if spr is not None:
                img = pygame.transform.smoothscale(spr, (48, 38))
                if sk.tint_gems and skins_mod.active().id != sk.id:
                    img = tint_surface(img, sk.string_colors[i])
                surf.blit(img, img.get_rect(center=(cx, py_ + 50)))
            else:
                pygame.draw.circle(surf, sk.string_colors[i], (cx, py_ + 50), 18)

        if self.prompt is not None:
            dim = pygame.Surface((w, h), pygame.SRCALPHA)
            dim.fill((6, 8, 16, 190))
            surf.blit(dim, (0, 0))
            box = pygame.Rect(w // 2 - 240, h // 2 - 70, 480, 140)
            draw_rounded_panel(surf, box, bg=COLOR_PANEL, border=COLOR_WARNING, radius=14, border_width=2)
            draw_text(surf, self.prompt["label"], (box.left + 20, box.top + 16), size=14, color=COLOR_TEXT_DIM, bold=True)
            f = pygame.Rect(box.left + 20, box.top + 48, box.width - 40, 40)
            draw_rounded_panel(surf, f, bg=(14, 18, 30), border=COLOR_ACCENT, radius=8, border_width=2)
            draw_text(surf, self.prompt["text"] + "|", (f.left + 12, f.centery), size=18, align="midleft")
            draw_text(surf, "Enter confirma • Esc cancela", (box.left + 20, box.bottom - 30), size=12, color=COLOR_TEXT_DIM)
