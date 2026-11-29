"""Tela de Skins & Pacotes (.vfskin / .vfchart) — personalize o visual e importe/exporte pacotes."""
from __future__ import annotations

from typing import Dict, List, Tuple
import pygame

from guitar_learn.config import (
    CHART_EXT,
    COLOR_ACCENT,
    COLOR_ACCENT_2,
    COLOR_BG,
    COLOR_BG_ALT,
    COLOR_BORDER,
    COLOR_DANGER,
    COLOR_PANEL,
    COLOR_PANEL_LIGHT,
    COLOR_SUCCESS,
    COLOR_TEXT,
    COLOR_TEXT_DIM,
    COLOR_WARNING,
    EXPORT_DIR,
    IMPORT_DIR,
    SKIN_EXT,
    STRING_SHORT,
)
from guitar_learn import packs, skins
from guitar_learn.ui import filedialog
from guitar_learn.ui.theme import draw_button, draw_centered_text, draw_rounded_panel, draw_text


# Paletas prontas para aplicar rapidamente em uma skin customizada
SKIN_PALETTES = [
    (
        "Neon Cyber",
        [(255, 42, 133), (255, 230, 0), (0, 229, 255), (255, 110, 48), (57, 255, 20), (191, 90, 242)],
        (8, 10, 22),
        (16, 12, 34),
        (0, 229, 255),
        (191, 90, 242),
    ),
    (
        "Lo-Fi Roxo",
        [(244, 114, 182), (251, 191, 36), (129, 140, 248), (251, 146, 60), (52, 211, 153), (192, 132, 252)],
        (18, 12, 28),
        (28, 18, 44),
        (244, 114, 182),
        (167, 139, 250),
    ),
    (
        "Acústico Quente",
        [(235, 87, 87), (242, 201, 76), (86, 204, 242), (242, 153, 74), (111, 207, 151), (187, 107, 217)],
        (20, 14, 11),
        (32, 22, 16),
        (255, 214, 120),
        (215, 165, 100),
    ),
    (
        "Alto Contraste",
        [(255, 60, 60), (255, 235, 59), (41, 182, 246), (255, 152, 0), (76, 255, 80), (224, 64, 251)],
        (5, 6, 10),
        (12, 14, 22),
        (255, 255, 255),
        (255, 235, 59),
    ),
]


class SkinsScreen:
    """Gerencia skins (cores + sprites PNG) e importação/exportação de pacotes .vfskin/.vfchart."""

    def __init__(self, app) -> None:
        self.app = app
        self.all_skins: List[skins.Skin] = []
        self.selected_id: str = "default"
        self.scroll_y: int = 0
        self._skin_rects: List[Tuple[str, pygame.Rect]] = []
        self._btn_rects: Dict[str, pygame.Rect] = {}

    def on_enter(self) -> None:
        self._refresh()
        self.selected_id = skins.active().id

    def _refresh(self) -> None:
        self.all_skins = skins.list_skins()
        if all(sk.id != self.selected_id for sk in self.all_skins):
            self.selected_id = self.all_skins[0].id

    def _selected(self) -> skins.Skin:
        for sk in self.all_skins:
            if sk.id == self.selected_id:
                return sk
        return self.all_skins[0]

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.app.goto("menu")
        elif event.type == pygame.MOUSEWHEEL:
            max_sc = max(0, len(self.all_skins) * 78 - 420)
            self.scroll_y = max(0, min(max_sc, self.scroll_y - event.y * 36))
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = event.pos
            for sid, rect in self._skin_rects:
                if rect.collidepoint(pos):
                    self.selected_id = sid
                    return
            for name, rect in self._btn_rects.items():
                if rect.collidepoint(pos):
                    self._on_button(name)
                    return

    def _on_button(self, name: str) -> None:
        sk = self._selected()
        if name == "back":
            self.app.goto("menu")
        elif name == "apply":
            skins.apply_skin(sk)
            self.app.settings.active_skin = sk.id
            self.app.settings.save()
            self.app.toast(f"Skin ativada: {sk.name}")
        elif name == "duplicate":
            idx = len(self.all_skins)
            new_sk = skins.duplicate_skin(sk, f"Minha Skin {idx}")
            self._refresh()
            self.selected_id = new_sk.id
            skins.apply_skin(new_sk)
            self.app.settings.active_skin = new_sk.id
            self.app.settings.save()
            self.app.toast(f"Skin criada e ativada: {new_sk.name}")
        elif name == "open_folder":
            if sk.directory is not None:
                filedialog.open_folder(sk.directory)
                self.app.toast("Pasta aberta! Edite os PNGs e clique em 'Aplicar Skin'.")
            else:
                self.app.toast("Duplique a skin Clássica primeiro para editar os PNGs.", "err")
        elif name == "export_skin":
            if sk.builtin:
                self.app.toast("Duplique a skin Clássica para criar a sua e exportar.", "err")
                return
            dest = None
            if filedialog.dialogs_available():
                dest = filedialog.pick_save_file("Exportar Skin", f"{sk.id}{SKIN_EXT}", SKIN_EXT, initial_dir=EXPORT_DIR)
                if dest is None:
                    return
            try:
                out = packs.export_skin(sk, dest)
                self.app.toast(f"Skin exportada: {out.name}")
            except (packs.PackError, OSError) as exc:
                self.app.toast(str(exc), "err")
        elif name == "delete_skin":
            if sk.builtin:
                return
            was_active = skins.active().id == sk.id
            if skins.delete_skin(sk):
                self._refresh()
                if was_active:
                    default_sk = skins.get_skin("default")
                    skins.apply_skin(default_sk)
                    self.app.settings.active_skin = "default"
                    self.app.settings.save()
                self.app.toast(f"Skin removida: {sk.name}")
        elif name == "import_pack":
            path = filedialog.pick_open_file("Importar .vfchart ou .vfskin", [CHART_EXT, SKIN_EXT], initial_dir=IMPORT_DIR)
            if path is not None:
                self.app.import_pack_file(path)
                self._refresh()
        elif name == "scan_import":
            found = packs.scan_import_folder()
            if not found:
                filedialog.open_folder(IMPORT_DIR)
                self.app.toast("Pasta data/import/ vazia (aberta no Explorador — arraste .vfchart ou .vfskin para cá!).")
                return
            ok_cnt = 0
            for p in found:
                if self.app.import_pack_file(p, silent=True):
                    ok_cnt += 1
            self._refresh()
            self.app.toast(f"Importados {ok_cnt} de {len(found)} pacote(s) de data/import/!")
        elif name == "toggle_tint":
            if sk.builtin:
                self.app.toast("Duplique a skin Clássica primeiro para personalizar.", "err")
                return
            sk.tint_gems = not sk.tint_gems
            skins.save_skin(sk)
            if skins.active().id == sk.id:
                skins.apply_skin(sk)
        elif name.startswith("pal_"):
            if sk.builtin:
                self.app.toast("Duplique a skin Clássica primeiro para aplicar uma paleta.", "err")
                return
            p_idx = int(name.split("_")[1])
            pname, s_cols, pbg, sbg, hl, ml = SKIN_PALETTES[p_idx]
            sk.string_colors = [tuple(c) for c in s_cols]
            sk.play_bg = pbg
            sk.stage_bg = sbg
            sk.hit_line = hl
            sk.measure_line = ml
            sk.tint_gems = True
            skins.save_skin(sk)
            skins.apply_skin(sk)
            self.app.settings.active_skin = sk.id
            self.app.settings.save()
            self.app.toast(f"Paleta '{pname}' aplicada em {sk.name}!")

    def update(self, dt: float) -> None:
        pass

    def draw(self, surf: pygame.Surface) -> None:
        w, h = surf.get_size()
        mouse = pygame.mouse.get_pos()
        self._skin_rects.clear()
        self._btn_rects.clear()
        surf.fill(COLOR_BG)

        # Topo
        pygame.draw.rect(surf, COLOR_BG_ALT, (0, 0, w, 68))
        pygame.draw.line(surf, COLOR_BORDER, (0, 68), (w, 68), 1)
        r_back = pygame.Rect(20, 15, 110, 38)
        draw_button(surf, r_back, "← Menu", mouse, accent=COLOR_ACCENT, font_size=15)
        self._btn_rects["back"] = r_back
        draw_text(surf, "SKINS & PACOTES DA COMUNIDADE", (148, 13), size=22, color=COLOR_ACCENT_2, bold=True)
        draw_text(
            surf,
            "Personalize cores/sprites ou arraste qualquer arquivo .vfchart / .vfskin direto para a janela!",
            (148, 41),
            size=12,
            color=COLOR_TEXT_DIM,
        )

        r_imp = pygame.Rect(w - 372, 15, 196, 38)
        r_scan = pygame.Rect(w - 166, 15, 146, 38)
        draw_button(surf, r_imp, "Importar .vfchart / .vfskin", mouse, accent=COLOR_SUCCESS, filled=True, font_size=12)
        draw_button(surf, r_scan, "Pasta data/import", mouse, accent=COLOR_WARNING, font_size=12)
        self._btn_rects["import_pack"] = r_imp
        self._btn_rects["scan_import"] = r_scan

        # Coluna esquerda: lista de skins
        left_p = pygame.Rect(20, 84, int(w * 0.42) - 20, h - 102)
        draw_rounded_panel(surf, left_p, bg=COLOR_PANEL, border=COLOR_BORDER, radius=16)
        lx = left_p.left + 16
        ly = left_p.top + 14
        draw_text(surf, f"SKINS INSTALADAS ({len(self.all_skins)})", (lx, ly), size=12, color=COLOR_TEXT_DIM, bold=True)

        clip_r = pygame.Rect(lx, ly + 26, left_p.width - 32, left_p.height - 104)
        prev_clip = surf.get_clip()
        surf.set_clip(clip_r)
        active_id = skins.active().id
        for idx, sk in enumerate(self.all_skins):
            cy = clip_r.top + idx * 78 - self.scroll_y
            cr = pygame.Rect(clip_r.left, cy, clip_r.width, 68)
            if cr.bottom < clip_r.top or cr.top > clip_r.bottom:
                continue
            is_sel = sk.id == self.selected_id
            is_act = sk.id == active_id
            bg = COLOR_PANEL_LIGHT if is_sel else COLOR_BG_ALT
            border = COLOR_SUCCESS if is_act else (COLOR_ACCENT if is_sel else COLOR_BORDER)
            draw_rounded_panel(surf, cr, bg=bg, border=border, radius=10, border_width=2 if (is_sel or is_act) else 1)
            draw_text(surf, sk.name, (cr.left + 12, cr.top + 10), size=15, color=COLOR_TEXT, bold=True)
            tag = "ATIVA" if is_act else ("PADRÃO" if sk.builtin else "CUSTOM")
            tcol = COLOR_SUCCESS if is_act else (COLOR_TEXT_DIM if sk.builtin else COLOR_ACCENT_2)
            draw_text(surf, tag, (cr.right - 12, cr.top + 12), size=11, color=tcol, bold=True, align="topright")
            # Amostra das 6 cores de corda
            for s in range(6):
                pygame.draw.circle(surf, sk.string_colors[s], (cr.left + 20 + s * 22, cr.bottom - 18), 7)
            self._skin_rects.append((sk.id, cr))
        surf.set_clip(prev_clip)

        r_dup = pygame.Rect(lx, left_p.bottom - 56, left_p.width - 32, 42)
        draw_button(surf, r_dup, "+ Criar Nova Skin (Duplicar Selecionada)", mouse, accent=COLOR_ACCENT, filled=True, font_size=13)
        self._btn_rects["duplicate"] = r_dup

        # Coluna direita: Prévia visual + Paletas + Ações
        right_p = pygame.Rect(left_p.right + 18, 84, w - left_p.right - 38, h - 102)
        draw_rounded_panel(surf, right_p, bg=COLOR_PANEL, border=COLOR_BORDER, radius=16)

        sk = self._selected()
        rx = right_p.left + 22
        ry = right_p.top + 16
        rw = right_p.width - 44

        draw_text(surf, sk.name, (rx, ry), size=24, color=COLOR_TEXT, bold=True)
        sub = f"Por {sk.author}  •  {sk.description}" if sk.author else sk.description
        draw_text(surf, sub[:78], (rx, ry + 32), size=12, color=COLOR_TEXT_DIM)

        # Mini prévia da pista com as cores reais desta skin!
        prev_r = pygame.Rect(rx, ry + 58, rw, 176)
        draw_rounded_panel(surf, prev_r, bg=sk.play_bg, border=COLOR_BORDER, radius=12)
        stage_r = prev_r.inflate(-60, -14)
        pygame.draw.rect(surf, sk.stage_bg, stage_r, border_radius=10)
        # Linha de compasso + linha de impacto
        pygame.draw.line(surf, sk.measure_line, (stage_r.left + 24, stage_r.top + 54), (stage_r.right - 24, stage_r.top + 54), 2)
        pygame.draw.line(surf, sk.hit_line, (stage_r.left + 16, stage_r.bottom - 44), (stage_r.right - 16, stage_r.bottom - 44), 4)
        # 6 cordas + gemas coloridas
        step_x = (stage_r.width - 64) / 5.0
        for s in range(6):
            sx = int(stage_r.left + 32 + s * step_x)
            scol = sk.string_colors[s]
            pygame.draw.line(surf, tuple(int(c * 0.55) for c in scol), (sx, stage_r.top + 10), (sx, stage_r.bottom - 14), 2)
            gy = stage_r.bottom - 44 if s % 2 == 0 else stage_r.top + 66
            pygame.draw.ellipse(surf, scol, (sx - 20, gy - 14, 40, 28))
            pygame.draw.ellipse(surf, (12, 14, 22), (sx - 20, gy - 14, 40, 28), 2)
            draw_centered_text(surf, str(s), (sx, gy), size=16, color=(255, 255, 255), bold=True, outline_color=(10, 10, 14), outline_width=2)
            draw_centered_text(surf, STRING_SHORT[s], (sx, stage_r.bottom - 16), size=12, color=scol, bold=True)

        # Paletas rápidas (para skins customizadas)
        py = prev_r.bottom + 18
        draw_text(surf, "PALETAS RÁPIDAS (PARA SKINS CUSTOMIZADAS)", (rx, py), size=12, color=COLOR_TEXT_DIM, bold=True)
        pw = (rw - 24) // 4
        for idx, (pname, s_cols, *_rest) in enumerate(SKIN_PALETTES):
            pr = pygame.Rect(rx + idx * (pw + 8), py + 22, pw, 38)
            draw_button(surf, pr, pname, mouse, accent=s_cols[0], font_size=12, enabled=not sk.builtin)
            self._btn_rects[f"pal_{idx}"] = pr

        # Opção Tingir Gemas + Pasta de Sprites PNG
        opt_y = py + 76
        r_tint = pygame.Rect(rx, opt_y, (rw - 12) // 2, 38)
        r_dir = pygame.Rect(r_tint.right + 12, opt_y, rw - r_tint.width - 12, 38)
        draw_button(
            surf,
            r_tint,
            f"Tingir Gemas c/ Cores: {'ON' if sk.tint_gems else 'OFF'}",
            mouse,
            accent=COLOR_ACCENT_2,
            filled=sk.tint_gems and not sk.builtin,
            font_size=12,
            enabled=not sk.builtin,
        )
        draw_button(
            surf,
            r_dir,
            f"Abrir Pasta PNGs ({len(sk.custom_sprites())} sprites)",
            mouse,
            accent=COLOR_WARNING,
            font_size=12,
            enabled=not sk.builtin,
        )
        self._btn_rects["toggle_tint"] = r_tint
        self._btn_rects["open_folder"] = r_dir

        # Botões principais na base
        bot_y = right_p.bottom - 104
        r_apply = pygame.Rect(rx, bot_y, rw, 44)
        draw_button(
            surf,
            r_apply,
            "Skin Ativa no Momento" if sk.id == active_id else f"Aplicar Skin: {sk.name}",
            mouse,
            accent=COLOR_SUCCESS,
            filled=True,
            font_size=15,
        )
        self._btn_rects["apply"] = r_apply

        r_exp = pygame.Rect(rx, bot_y + 52, (rw - 12) * 2 // 3, 38)
        r_del = pygame.Rect(r_exp.right + 12, bot_y + 52, rw - r_exp.width - 12, 38)
        draw_button(surf, r_exp, f"Exportar Pacote ({SKIN_EXT})", mouse, accent=COLOR_ACCENT_2, font_size=13, enabled=not sk.builtin)
        draw_button(surf, r_del, "Excluir Skin", mouse, accent=COLOR_DANGER, font_size=13, enabled=not sk.builtin)
        self._btn_rects["export_skin"] = r_exp
        self._btn_rects["delete_skin"] = r_del
