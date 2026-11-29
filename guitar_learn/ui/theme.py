"""Sistema Visual Arcade Rock — tipografia gamer, painéis chanfrados, ícones vetoriais, logo, diagramas e medidores."""
from __future__ import annotations

from functools import lru_cache
import math
from typing import Dict, List, Optional, Tuple
import pygame

from guitar_learn.config import (
    COLOR_ACCENT,
    COLOR_ACCENT_2,
    COLOR_BG,
    COLOR_BG_ALT,
    COLOR_BORDER,
    COLOR_DANGER,
    COLOR_MAGENTA,
    COLOR_PANEL,
    COLOR_PANEL_LIGHT,
    COLOR_SUCCESS,
    COLOR_TEXT,
    COLOR_TEXT_DIM,
    COLOR_WARNING,
    RANK_COLORS,
    STRING_COLORS,
    STRING_SHORT,
)
from guitar_learn.music.chords import ChordDef


_FONT_FAMILIES = {
    "display": ("franklingothicdemicond", "bahnschrift", "impact", "segoeuiblack", "segoeui"),
    "arcade": ("franklingothicheavy", "segoeuiblack", "impact", "bahnschrift", "segoeui"),
    "ui": ("bahnschrift", "segoeui", "arial", "dejavusans"),
    "mono": ("consolas", "cascadiamonoregular", "bahnschrift", "segoeui"),
}


@lru_cache(maxsize=96)
def get_font(size: int, bold: bool = False, style: str = "ui") -> pygame.font.Font:
    families = _FONT_FAMILIES.get(style, _FONT_FAMILIES["ui"])
    for name in families:
        path = pygame.font.match_font(name, bold=bold)
        if path:
            return pygame.font.Font(path, max(8, int(size)))
    return pygame.font.SysFont(None, max(8, int(size)), bold=bold)


def draw_text(
    surf: pygame.Surface,
    text: str,
    pos: Tuple[float, float],
    size: int = 18,
    color: Tuple[int, int, int] = COLOR_TEXT,
    bold: bool = False,
    align: str = "topleft",
    style: str = "ui",
    shadow: bool = False,
) -> pygame.Rect:
    font = get_font(size, bold=bold, style=style)
    rendered = font.render(str(text), True, color)
    rect = rendered.get_rect()
    setattr(rect, align, (int(round(pos[0])), int(round(pos[1]))))
    if shadow:
        sh = font.render(str(text), True, (4, 5, 10))
        surf.blit(sh, (rect.x + 2, rect.y + 2))
    surf.blit(rendered, rect)
    return rect


def draw_centered_text(
    surf: pygame.Surface,
    text: str,
    center: Tuple[float, float],
    size: int = 22,
    color: Tuple[int, int, int] = COLOR_TEXT,
    bold: bool = True,
    outline_color: Optional[Tuple[int, int, int]] = None,
    outline_width: int = 2,
    style: str = "ui",
) -> pygame.Rect:
    """Centraliza texto usando o bounding-box REAL dos pixels desenhados (perfeito para números e badges!)."""
    font = get_font(size, bold=bold, style=style)
    fg = font.render(str(text), True, color)
    bb = fg.get_bounding_rect(min_alpha=12)
    if bb.width == 0 or bb.height == 0:
        rect = fg.get_rect(center=(int(round(center[0])), int(round(center[1]))))
        surf.blit(fg, rect)
        return rect

    draw_x = int(round(center[0] - bb.centerx))
    draw_y = int(round(center[1] - bb.centery))

    if outline_color is not None and outline_width > 0:
        bg = font.render(str(text), True, outline_color)
        ow = int(outline_width)
        for ox in range(-ow, ow + 1):
            for oy in range(-ow, ow + 1):
                if ox == 0 and oy == 0:
                    continue
                if ox * ox + oy * oy <= ow * ow + 1:
                    surf.blit(bg, (draw_x + ox, draw_y + oy))

    surf.blit(fg, (draw_x, draw_y))
    return pygame.Rect(draw_x + bb.left, draw_y + bb.top, bb.width, bb.height)


def _chamfer_points(rect: pygame.Rect, cut: int) -> List[Tuple[int, int]]:
    """Retorna vértices de um retângulo chanfrado (corte diagonal nos cantos — estética arcade/hardware)."""
    c = max(0, min(cut, rect.width // 3, rect.height // 3))
    x0, y0, x1, y1 = rect.left, rect.top, rect.right - 1, rect.bottom - 1
    if c <= 1:
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return [
        (x0 + c, y0),
        (x1 - c, y0),
        (x1, y0 + c),
        (x1, y1 - c),
        (x1 - c, y1),
        (x0 + c, y1),
        (x0, y1 - c),
        (x0, y0 + c),
    ]


def draw_arcade_panel(
    surf: pygame.Surface,
    rect: pygame.Rect,
    bg: Tuple[int, int, int] = COLOR_PANEL,
    border: Optional[Tuple[int, int, int]] = COLOR_BORDER,
    cut: int = 10,
    border_width: int = 1,
    accent_edge: Optional[str] = None,
    accent_color: Tuple[int, int, int] = COLOR_ACCENT,
    alpha: int = 242,
    bevel: bool = True,
) -> None:
    """Painel metálico escuro chanfrado com chanfro interno sutil e barra neon opcional."""
    if rect.width <= 2 or rect.height <= 2:
        return
    pts = _chamfer_points(rect, cut)
    if alpha >= 252:
        pygame.draw.polygon(surf, bg, pts)
    else:
        local_rect = pygame.Rect(0, 0, rect.width, rect.height)
        local_pts = _chamfer_points(local_rect, cut)
        panel_s = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
        pygame.draw.polygon(panel_s, (*bg, alpha), local_pts)
        surf.blit(panel_s, rect.topleft)

    # Chanfro metálico sutil na borda superior
    if bevel and rect.width > cut * 2 + 6:
        c = max(0, min(cut, rect.width // 3, rect.height // 3))
        hi = tuple(min(255, ch + 22) for ch in bg)
        pygame.draw.line(surf, hi, (rect.left + c + 2, rect.top + 1), (rect.right - c - 3, rect.top + 1), 1)

    if border is not None and border_width > 0:
        pygame.draw.polygon(surf, border, pts, width=border_width)

    # Barra de energia neon opcional (esquerda ou topo)
    if accent_edge == "left":
        c = max(2, min(cut, rect.height // 3))
        pygame.draw.rect(surf, accent_color, (rect.left, rect.top + c, 4, max(4, rect.height - c * 2)))
    elif accent_edge == "top":
        c = max(2, min(cut, rect.width // 3))
        pygame.draw.rect(surf, accent_color, (rect.left + c, rect.top, max(4, rect.width - c * 2), 3))


def draw_rounded_panel(
    surf: pygame.Surface,
    rect: pygame.Rect,
    bg: Tuple[int, int, int] = COLOR_PANEL,
    border: Optional[Tuple[int, int, int]] = COLOR_BORDER,
    radius: int = 12,
    border_width: int = 1,
) -> None:
    """Wrapper compatível — renderiza todos os painéis com chanfro arcade consistente."""
    cut = max(4, min(12, int(radius * 0.72)))
    draw_arcade_panel(surf, rect, bg=bg, border=border, cut=cut, border_width=border_width, alpha=244)


def draw_amp_divider(
    surf: pygame.Surface,
    x1: int,
    x2: int,
    y: int,
    accent: Tuple[int, int, int] = COLOR_ACCENT,
) -> None:
    """Separador visual inspirado em chassis de amplificador/pedal (linha metálica + ticks neon)."""
    pygame.draw.line(surf, (38, 44, 72), (x1, y), (x2, y), 1)
    span = x2 - x1
    if span > 60:
        seg = min(46, span // 5)
        pygame.draw.line(surf, accent, (x1, y), (x1 + seg, y), 2)
        pygame.draw.rect(surf, COLOR_MAGENTA, (x1 + seg + 5, y - 1, 6, 3))
        pygame.draw.line(surf, (68, 76, 114), (x2 - 18, y), (x2, y), 2)


def draw_vector_icon(
    surf: pygame.Surface,
    kind: str,
    center: Tuple[float, float],
    size: int = 16,
    color: Tuple[int, int, int] = COLOR_TEXT,
) -> None:
    """Ícones vetoriais limpos e temáticos (zero emojis, zero glifos quebrados no Windows)."""
    cx, cy = int(round(center[0])), int(round(center[1]))
    r = max(4, size // 2)
    if kind == "play":
        pts = [(cx - r + 2, cy - r + 1), (cx + r, cy), (cx - r + 2, cy + r - 1)]
        pygame.draw.polygon(surf, color, pts)
    elif kind == "back":
        pts = [(cx + r - 2, cy - r + 2), (cx - r + 1, cy), (cx + r - 2, cy + r - 2)]
        pygame.draw.polygon(surf, color, pts)
    elif kind == "music":
        # Colcheia dupla estilizada
        pygame.draw.circle(surf, color, (cx - r // 2, cy + r // 2), max(2, r // 3))
        pygame.draw.circle(surf, color, (cx + r // 2 - 1, cy + r // 3), max(2, r // 3))
        pygame.draw.line(surf, color, (cx - r // 2 + 2, cy + r // 2), (cx - r // 2 + 2, cy - r + 2), 2)
        pygame.draw.line(surf, color, (cx + r // 2 + 1, cy + r // 3), (cx + r // 2 + 1, cy - r), 2)
        pygame.draw.line(surf, color, (cx - r // 2 + 2, cy - r + 2), (cx + r // 2 + 1, cy - r), 3)
    elif kind == "trophy":
        cup = [(cx - r + 2, cy - r + 1), (cx + r - 2, cy - r + 1), (cx + r // 2, cy + 1), (cx - r // 2, cy + 1)]
        pygame.draw.polygon(surf, color, cup, 2)
        pygame.draw.line(surf, color, (cx, cy + 1), (cx, cy + r - 2), 2)
        pygame.draw.line(surf, color, (cx - r // 2, cy + r - 1), (cx + r // 2, cy + r - 1), 2)
        pygame.draw.arc(surf, color, (cx - r - 1, cy - r + 2, r // 2 + 2, r - 2), math.pi * 0.5, math.pi * 1.5, 2)
        pygame.draw.arc(surf, color, (cx + r // 2 - 1, cy - r + 2, r // 2 + 2, r - 2), -math.pi * 0.5, math.pi * 0.5, 2)
    elif kind == "palette":
        pygame.draw.circle(surf, color, (cx, cy), r - 1, 2)
        for dx, dy, c in ((-3, -2, COLOR_ACCENT), (3, -2, COLOR_MAGENTA), (0, 3, COLOR_WARNING)):
            pygame.draw.circle(surf, c, (cx + dx, cy + dy), 2)
    elif kind == "gear":
        pygame.draw.circle(surf, color, (cx, cy), max(3, r - 3), 2)
        for k in range(6):
            ang = math.radians(k * 60)
            x1 = cx + math.cos(ang) * (r - 3)
            y1 = cy + math.sin(ang) * (r - 3)
            x2 = cx + math.cos(ang) * r
            y2 = cy + math.sin(ang) * r
            pygame.draw.line(surf, color, (x1, y1), (x2, y2), 2)
    elif kind == "power":
        pygame.draw.arc(surf, color, (cx - r + 1, cy - r + 2, (r - 1) * 2, (r - 1) * 2), math.radians(-55), math.radians(235), 2)
        pygame.draw.line(surf, color, (cx, cy - r), (cx, cy), 2)
    elif kind == "tuner":
        # Diapasão / agulha de afinador
        pygame.draw.arc(surf, color, (cx - r + 1, cy - r + 2, (r - 1) * 2, (r - 1) * 2), 0.15, math.pi - 0.15, 2)
        pygame.draw.line(surf, color, (cx, cy + 3), (cx + r // 2, cy - r + 3), 2)
        pygame.draw.circle(surf, color, (cx, cy + 3), 2)
    elif kind == "chord":
        # Mini grade de acorde
        box = pygame.Rect(cx - r + 1, cy - r + 1, (r - 1) * 2, (r - 1) * 2)
        pygame.draw.rect(surf, color, box, 1)
        pygame.draw.line(surf, color, (box.left, box.top + 3), (box.right, box.top + 3), 2)
        for f in (1, 2):
            sx = box.left + int(box.width * f / 3)
            pygame.draw.line(surf, color, (sx, box.top), (sx, box.bottom), 1)
        pygame.draw.circle(surf, COLOR_ACCENT, (box.centerx - 2, box.centery + 2), 2)
        pygame.draw.circle(surf, COLOR_MAGENTA, (box.centerx + 3, box.centery - 1), 2)
    elif kind == "import":
        pygame.draw.line(surf, color, (cx, cy - r + 1), (cx, cy + 2), 2)
        pygame.draw.polygon(surf, color, [(cx - 4, cy - 1), (cx + 4, cy - 1), (cx, cy + 4)])
        pygame.draw.line(surf, color, (cx - r + 1, cy + r - 1), (cx + r - 1, cy + r - 1), 2)
    elif kind == "editor":
        pygame.draw.line(surf, color, (cx - r + 2, cy + r - 2), (cx + r - 2, cy - r + 2), 3)
        pygame.draw.circle(surf, COLOR_ACCENT, (cx - r + 2, cy + r - 2), 2)
    elif kind == "lightning":
        pts = [
            (cx + 2, cy - r),
            (cx - r // 2 - 1, cy + 1),
            (cx, cy + 1),
            (cx - 2, cy + r),
            (cx + r // 2 + 1, cy - 1),
            (cx, cy - 1),
        ]
        pygame.draw.polygon(surf, color, pts)
    elif kind == "sound":
        pygame.draw.polygon(surf, color, [(cx - r + 1, cy - 3), (cx - 2, cy - 3), (cx + 2, cy - r + 2), (cx + 2, cy + r - 2), (cx - 2, cy + 3), (cx - r + 1, cy + 3)])
        pygame.draw.arc(surf, color, (cx + 2, cy - 5, 6, 10), -0.9, 0.9, 2)
    elif kind == "mic":
        pygame.draw.rect(surf, color, (cx - 3, cy - r + 1, 6, r + 1), border_radius=3)
        pygame.draw.arc(surf, color, (cx - 6, cy - 3, 12, 10), math.pi, 2 * math.pi, 2)
        pygame.draw.line(surf, color, (cx, cy + 5), (cx, cy + r), 2)
    elif kind == "pause":
        pygame.draw.rect(surf, color, (cx - 5, cy - r + 2, 3, (r - 2) * 2))
        pygame.draw.rect(surf, color, (cx + 2, cy - r + 2, 3, (r - 2) * 2))
    elif kind == "restart":
        pygame.draw.arc(surf, color, (cx - r + 2, cy - r + 2, (r - 2) * 2, (r - 2) * 2), 0.4, math.pi * 1.85, 2)
        pygame.draw.polygon(surf, color, [(cx + r - 2, cy - 4), (cx + r - 2, cy + 2), (cx + 2, cy - 1)])
    elif kind == "plus":
        pygame.draw.line(surf, color, (cx - r + 2, cy), (cx + r - 2, cy), 2)
        pygame.draw.line(surf, color, (cx, cy - r + 2), (cx, cy + r - 2), 2)
    elif kind == "guitar":
        pygame.draw.circle(surf, color, (cx - 3, cy + 3), max(3, r // 2), 2)
        pygame.draw.line(surf, color, (cx, cy), (cx + r - 1, cy - r + 1), 2)
    elif kind == "check":
        pygame.draw.lines(surf, color, False, [(cx - r + 2, cy), (cx - 1, cy + r - 3), (cx + r - 1, cy - r + 3)], 2)


def draw_arcade_button(
    surf: pygame.Surface,
    rect: pygame.Rect,
    label: str,
    mouse_pos: Tuple[int, int],
    accent: Tuple[int, int, int] = COLOR_ACCENT,
    filled: bool = False,
    selected: bool = False,
    pressed: bool = False,
    font_size: int = 16,
    icon: Optional[str] = None,
    style: str = "display",
    enabled: bool = True,
    sublabel: str = "",
    cut: int = 9,
) -> bool:
    """Botão arcade chanfrado com estados normal, hover, selecionado e pressionado + ícone vetorial."""
    hovered = enabled and rect.collidepoint(mouse_pos)
    active_hi = hovered or selected
    r = rect.move(0, 1) if pressed else rect

    if not enabled:
        bg = (18, 20, 30)
        border = (40, 44, 62)
        fg = (92, 100, 128)
        edge_col = None
    elif filled:
        boost = 20 if hovered else (10 if selected else 0)
        if pressed:
            boost = -18
        bg = tuple(max(0, min(255, int(c * 0.90) + boost)) for c in accent)
        border = tuple(min(255, c + 48) for c in accent) if active_hi else accent
        lum = 0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]
        fg = (8, 10, 18) if lum > 135 else COLOR_TEXT
        edge_col = (255, 255, 255) if active_hi else None
    else:
        bg = (28, 32, 54) if active_hi else (18, 21, 35)
        if pressed:
            bg = (22, 26, 44)
        border = accent if active_hi else COLOR_BORDER
        fg = COLOR_TEXT if active_hi else (218, 224, 244)
        edge_col = accent if active_hi else None

    draw_arcade_panel(
        surf,
        r,
        bg=bg,
        border=border,
        cut=cut,
        border_width=2 if (active_hi or filled) else 1,
        accent_edge="left" if (edge_col and not filled) else None,
        accent_color=edge_col or accent,
        alpha=250,
    )

    # Brilho superior fino quando em hover/selecionado (controlado, sem exagero)
    if active_hi and enabled:
        c = max(2, min(cut, r.width // 3))
        pygame.draw.line(surf, border, (r.left + c, r.top + 1), (r.right - c - 1, r.top + 1), 2)

    if sublabel:
        tx = r.left + (42 if icon else 16)
        if icon:
            draw_vector_icon(surf, icon, (r.left + 22, r.centery), size=min(18, r.height - 14), color=fg if filled else accent)
        draw_text(surf, label, (tx, r.centery - 9), size=font_size, color=fg, bold=True, align="midleft", style=style)
        sub_c = (18, 22, 36) if (filled and fg == (8, 10, 18)) else COLOR_TEXT_DIM
        sub_sz = max(11, font_size - 6)
        sub_font = get_font(sub_sz, bold=False, style="ui")
        max_sub_w = max(40, r.right - tx - 14)
        sub_txt = str(sublabel)
        if sub_font.size(sub_txt)[0] > max_sub_w:
            while len(sub_txt) > 3 and sub_font.size(sub_txt + "...")[0] > max_sub_w:
                sub_txt = sub_txt[:-1]
            sub_txt = sub_txt.rstrip() + "..."
        draw_text(surf, sub_txt, (tx, r.centery + 11), size=sub_sz, color=sub_c, align="midleft", style="ui")
    elif icon:
        font = get_font(font_size, bold=True, style=style)
        tw = font.size(label)[0]
        ico_sz = min(16, max(12, font_size - 1))
        total = ico_sz + 8 + tw
        sx = r.centerx - total // 2
        draw_vector_icon(surf, icon, (sx + ico_sz // 2, r.centery), size=ico_sz, color=fg if filled else accent)
        draw_text(surf, label, (sx + ico_sz + 8, r.centery), size=font_size, color=fg, bold=True, align="midleft", style=style)
    else:
        draw_text(surf, label, r.center, size=font_size, color=fg, bold=True, align="center", style=style)

    return hovered


def draw_button(
    surf: pygame.Surface,
    rect: pygame.Rect,
    label: str,
    mouse_pos: Tuple[int, int],
    accent: Tuple[int, int, int] = COLOR_ACCENT,
    filled: bool = False,
    font_size: int = 17,
    enabled: bool = True,
) -> bool:
    """Wrapper compatível — usa o estilo arcade chanfrado em toda a interface."""
    return draw_arcade_button(
        surf,
        rect,
        label,
        mouse_pos,
        accent=accent,
        filled=filled,
        font_size=font_size,
        style="ui",
        enabled=enabled,
        cut=7,
    )


def draw_sprite_button(
    surf: pygame.Surface,
    rect: pygame.Rect,
    sprite_key: str,
    mouse_pos: Tuple[int, int],
    fallback_label: str = "",
    accent: Tuple[int, int, int] = COLOR_ACCENT,
) -> bool:
    """Mantido para compatibilidade com skins personalizadas; sem sprite customizado usa botão arcade."""
    from guitar_learn.ui.assets import get_sprites

    sprites = get_sprites()
    # Se o usuário ativou uma skin personalizada com sprite próprio, respeita o sprite dela!
    if sprites.override_dir is not None and (sprites.override_dir / f"{sprite_key}.png").exists():
        hovered = rect.collidepoint(mouse_pos)
        scale_boost = 1.05 if hovered else 1.0
        w = max(8, int(rect.width * scale_boost))
        h = max(8, int(rect.height * scale_boost))
        spr = sprites.get_scaled(sprite_key, w, h)
        if spr is not None:
            draw_rect = spr.get_rect(center=rect.center)
            surf.blit(spr, draw_rect)
            return hovered

    icon_map = {
        "btn_jogar": ("play", COLOR_ACCENT),
        "btn_musicas": ("music", COLOR_ACCENT_2),
        "btn_pause": ("pause", COLOR_WARNING),
        "btn_sair": ("back", COLOR_DANGER),
    }
    icon, col = icon_map.get(sprite_key, (None, accent))
    return draw_arcade_button(
        surf,
        rect,
        fallback_label or sprite_key.replace("btn_", "").upper(),
        mouse_pos,
        accent=col,
        filled=(sprite_key == "btn_jogar"),
        font_size=15 if rect.height < 48 else 18,
        icon=icon,
        style="display",
    )


def draw_arcade_header(
    surf: pygame.Surface,
    w: int,
    title: str,
    subtitle: str,
    mouse: Tuple[int, int],
    back_label: str = "MENU",
    accent: Tuple[int, int, int] = COLOR_ACCENT,
    height: int = 68,
) -> pygame.Rect:
    """Barra superior unificada estilo console/arcade para todas as telas internas."""
    bar = pygame.Rect(0, 0, w, height)
    bg_s = pygame.Surface((w, height), pygame.SRCALPHA)
    bg_s.fill((10, 12, 22, 236))
    surf.blit(bg_s, (0, 0))
    pygame.draw.line(surf, (42, 48, 78), (0, height - 1), (w, height - 1), 1)
    pygame.draw.line(surf, accent, (0, height - 2), (min(360, w // 2), height - 2), 2)
    pygame.draw.line(surf, COLOR_MAGENTA, (min(360, w // 2), height - 2), (min(420, w // 2 + 60), height - 2), 2)

    r_back = pygame.Rect(18, (height - 38) // 2, 108, 38)
    draw_arcade_button(surf, r_back, back_label, mouse, accent=accent, font_size=15, icon="back", style="display", cut=8)

    tx = r_back.right + 20
    if subtitle:
        draw_text(surf, title, (tx, 11), size=24, color=COLOR_TEXT, bold=True, style="display", shadow=True)
        draw_text(surf, subtitle, (tx, 41), size=12, color=COLOR_TEXT_DIM, style="ui")
    else:
        draw_text(surf, title, (tx, height // 2), size=26, color=COLOR_TEXT, bold=True, align="midleft", style="display", shadow=True)
    return r_back


def draw_game_logo(
    surf: pygame.Surface,
    pos: Tuple[int, int],
    scale: float = 1.0,
    pulse: float = 0.0,
) -> pygame.Rect:
    """Logo arcade original VIOLÃO FLASH com raio neon, 6 cordas e tipografia de impacto."""
    x, y = pos
    s = scale

    # 6 cordas energizadas discretas cruzando por trás do logo
    string_w = int(390 * s)
    for i in range(6):
        sy = int(y + (20 + i * 11) * s)
        col = COLOR_ACCENT if i < 2 else (COLOR_ACCENT_2 if i < 4 else COLOR_MAGENTA)
        dim_col = tuple(int(c * (0.28 + 0.16 * pulse)) for c in col)
        pygame.draw.line(surf, dim_col, (x - int(8 * s), sy), (x + string_w, sy), 1)

    # Placa angular inclinada por trás de "FLASH"
    badge_pts = [
        (x + int(196 * s), y + int(42 * s)),
        (x + int(396 * s), y + int(42 * s)),
        (x + int(382 * s), y + int(92 * s)),
        (x + int(182 * s), y + int(92 * s)),
    ]
    pygame.draw.polygon(surf, (24, 14, 42), badge_pts)
    pygame.draw.polygon(surf, COLOR_MAGENTA, badge_pts, 2)

    # Raio vetorial entre VIOLÃO e FLASH
    bolt = [
        (x + int(184 * s), y + int(6 * s)),
        (x + int(154 * s), y + int(54 * s)),
        (x + int(176 * s), y + int(54 * s)),
        (x + int(160 * s), y + int(102 * s)),
        (x + int(204 * s), y + int(46 * s)),
        (x + int(180 * s), y + int(46 * s)),
    ]
    pygame.draw.polygon(surf, COLOR_ACCENT, bolt)
    pygame.draw.polygon(surf, (235, 250, 255), bolt, 1)

    # Palavra VIOLÃO (branco metálico com sombra elétrica)
    draw_text(surf, "VIOLÃO", (x + int(3 * s), y + int(3 * s)), size=int(48 * s), color=(0, 82, 128), bold=True, style="arcade")
    draw_text(surf, "VIOLÃO", (x, y), size=int(48 * s), color=COLOR_TEXT, bold=True, style="arcade")

    # Palavra FLASH (azul elétrico vibrante com destaque)
    fx, fy = x + int(204 * s), y + int(45 * s)
    draw_text(surf, "FLASH", (fx + int(2 * s), fy + int(2 * s)), size=int(46 * s), color=(110, 12, 68), bold=True, style="arcade")
    draw_text(surf, "FLASH", (fx, fy), size=int(46 * s), color=COLOR_ACCENT, bold=True, style="arcade")

    # Tag inferior ARCADE GUITAR HERO EXPERIENCE
    tag_rect = pygame.Rect(x, y + int(58 * s), int(152 * s), int(22 * s))
    draw_arcade_panel(surf, tag_rect, bg=(14, 18, 34), border=COLOR_ACCENT_2, cut=5, border_width=1, alpha=250)
    draw_text(surf, "ARCADE EDITION", tag_rect.center, size=int(12 * s), color=COLOR_ACCENT, bold=True, align="center", style="mono")

    return pygame.Rect(x, y, int(400 * s), int(104 * s))


def draw_rank_badge(
    surf: pygame.Surface,
    center: Tuple[float, float],
    rank: str,
    size: int = 44,
    pulse: float = 0.0,
) -> None:
    """Emblema arcade em diamante/escudo para classificação S, A, B, C, D (ou --)."""
    cx, cy = int(round(center[0])), int(round(center[1]))
    col = RANK_COLORS.get(rank, (72, 80, 110))
    r = int(size * 0.52 * (1.0 + 0.05 * pulse))
    pts = [(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)]
    inner_r = max(4, r - 4)
    inner_pts = [(cx, cy - inner_r), (cx + inner_r, cy), (cx, cy + inner_r), (cx - inner_r, cy)]

    if rank in RANK_COLORS:
        glow = pygame.Surface((r * 2 + 12, r * 2 + 12), pygame.SRCALPHA)
        g_pts = [(p[0] - cx + r + 6, p[1] - cy + r + 6) for p in pts]
        pygame.draw.polygon(glow, (*col, 48), g_pts)
        surf.blit(glow, (cx - r - 6, cy - r - 6))

    pygame.draw.polygon(surf, (12, 14, 24), pts)
    pygame.draw.polygon(surf, col, pts, 2)
    pygame.draw.polygon(surf, tuple(int(c * 0.45) for c in col), inner_pts, 1)

    lbl = rank if rank else "--"
    draw_centered_text(
        surf,
        lbl,
        (cx, cy),
        size=max(14, int(size * 0.56)),
        color=col if rank else COLOR_TEXT_DIM,
        bold=True,
        outline_color=(8, 10, 18),
        outline_width=1,
        style="arcade",
    )


def draw_difficulty_pips(
    surf: pygame.Surface,
    pos: Tuple[int, int],
    difficulty: int,
    max_diff: int = 4,
    show_label: bool = True,
) -> None:
    """Barras inclinadas estilo amplificador/velocímetro indicando dificuldade (1..4)."""
    x, y = pos
    diff = max(1, min(max_diff, int(difficulty)))
    cols = [COLOR_SUCCESS, COLOR_ACCENT, COLOR_MAGENTA, COLOR_DANGER]
    active_col = cols[diff - 1]
    for i in range(max_diff):
        bx = x + i * 11
        bh = 8 + i * 3
        by = y + (17 - bh)
        pts = [(bx + 2, by), (bx + 8, by), (bx + 6, by + bh), (bx, by + bh)]
        fill = active_col if i < diff else (36, 42, 66)
        pygame.draw.polygon(surf, fill, pts)
    if show_label:
        lbl = {1: "FÁCIL", 2: "MÉDIO", 3: "DIFÍCIL", 4: "EXPERT"}.get(diff, "MÉDIO")
        draw_text(surf, lbl, (x + max_diff * 11 + 6, y + 3), size=11, color=active_col, bold=True, style="mono")


def draw_stars(
    surf: pygame.Surface,
    center_x: float,
    y: float,
    filled_count: int,
    max_stars: int = 3,
    size: int = 16,
    spacing: int = 24,
) -> None:
    """Desenha estrelas vetoriais nítidas (independente de glifos Unicode da fonte)."""
    start_x = center_x - ((max_stars - 1) * spacing) / 2.0
    r_outer = max(6.0, size * 0.52)
    r_inner = r_outer * 0.44
    for i in range(max_stars):
        cx = start_x + i * spacing
        col = COLOR_WARNING if i < filled_count else (46, 52, 78)
        pts = []
        for k in range(10):
            ang = math.radians(-90 + k * 36)
            r = r_outer if k % 2 == 0 else r_inner
            pts.append((cx + math.cos(ang) * r, y + math.sin(ang) * r))
        pygame.draw.polygon(surf, col, pts)
        if i < filled_count:
            pygame.draw.polygon(surf, (255, 244, 185), pts, width=1)


def draw_chord_diagram(
    surf: pygame.Surface,
    rect: pygame.Rect,
    chord: ChordDef,
    title_prefix: str = "",
    highlight: bool = False,
) -> None:
    """Desenha diagrama de acorde de violão em chassi arcade escuro."""
    border_col = chord.color if highlight else COLOR_BORDER
    draw_arcade_panel(
        surf,
        rect,
        bg=COLOR_PANEL,
        border=border_col,
        cut=10,
        border_width=2 if highlight else 1,
        accent_edge="top" if highlight else None,
        accent_color=chord.color,
        alpha=244,
    )

    top_y = rect.top + 10
    if title_prefix:
        draw_text(surf, title_prefix, (rect.centerx, top_y), size=11, color=COLOR_ACCENT if highlight else COLOR_TEXT_DIM, bold=True, align="midtop", style="mono")
        top_y += 16

    draw_text(surf, chord.id, (rect.centerx, top_y), size=28, color=chord.color, bold=True, align="midtop", style="arcade")
    draw_text(surf, chord.name, (rect.centerx, top_y + 32), size=13, color=COLOR_TEXT_DIM, align="midtop", style="ui")

    grid_top = top_y + 68
    grid_bottom = rect.bottom - 24
    grid_left = rect.left + 32
    grid_right = rect.right - 28
    grid_w = max(60, grid_right - grid_left)
    grid_h = max(66, grid_bottom - grid_top)

    num_frets = 4
    min_fret = min((f for f in chord.frets if f > 0), default=1)
    base_fret = 1 if max(chord.frets) <= 4 else min_fret

    nut_thickness = 5 if base_fret == 1 else 2
    pygame.draw.line(surf, COLOR_TEXT, (grid_left, grid_top), (grid_right, grid_top), nut_thickness)

    if base_fret > 1:
        draw_text(
            surf,
            f"{base_fret}ª",
            (grid_left - 14, grid_top + grid_h / (num_frets * 2)),
            size=13,
            color=COLOR_WARNING,
            bold=True,
            align="center",
            style="mono",
        )

    fret_h = grid_h / num_frets
    for f in range(1, num_frets + 1):
        y = int(grid_top + f * fret_h)
        pygame.draw.line(surf, (70, 82, 118), (grid_left, y), (grid_right, y), 2)

    str_step = grid_w / 5.0
    for s in range(6):
        x = int(grid_left + s * str_step)
        thickness = 3 if s < 2 else (2 if s < 4 else 1)
        pygame.draw.line(surf, (132, 144, 178), (x, grid_top), (x, grid_bottom), thickness)

        fret = chord.frets[s]
        if fret < 0:
            draw_text(surf, "X", (x, grid_top - 13), size=14, color=COLOR_DANGER, bold=True, align="center", style="mono")
        elif fret == 0:
            pygame.draw.circle(surf, STRING_COLORS[s], (x, grid_top - 13), 5, 2)

        draw_text(surf, STRING_SHORT[s], (x, grid_bottom + 12), size=11, color=STRING_COLORS[s], bold=True, align="center", style="mono")

    if chord.barre is not None:
        b_fret, s_start, s_end = chord.barre
        rel = b_fret - base_fret + 1
        if 1 <= rel <= num_frets:
            cy = int(grid_top + (rel - 0.5) * fret_h)
            x1 = int(grid_left + s_start * str_step)
            x2 = int(grid_left + s_end * str_step)
            barre_rect = pygame.Rect(x1 - 9, cy - 9, (x2 - x1) + 18, 18)
            pygame.draw.rect(surf, chord.color, barre_rect, border_radius=9)

    for s in range(6):
        fret = chord.frets[s]
        finger = chord.fingers[s]
        if fret > 0:
            rel = fret - base_fret + 1
            if 1 <= rel <= num_frets:
                cx = int(grid_left + s * str_step)
                cy = int(grid_top + (rel - 0.5) * fret_h)
                pygame.draw.circle(surf, chord.color, (cx, cy), 12)
                pygame.draw.circle(surf, (12, 14, 24), (cx, cy), 12, 2)
                if finger > 0:
                    draw_centered_text(surf, str(finger), (cx, cy), size=15, color=(10, 12, 20), bold=True, style="mono")


def draw_fretboard_horizontal(
    surf: pygame.Surface,
    rect: pygame.Rect,
    target_string: Optional[int] = None,
    target_fret: Optional[int] = None,
    detected_midi: int = 0,
    num_frets: int = 7,
) -> None:
    """Mini braço de violão horizontal em chassi arcade escuro."""
    draw_arcade_panel(surf, rect, bg=(14, 16, 28), border=COLOR_BORDER, cut=8, alpha=244)

    if target_fret is not None and target_fret > num_frets:
        num_frets = min(12, target_fret + 1)

    left = rect.left + 38
    right = rect.right - 16
    top = rect.top + 16
    bottom = rect.bottom - 24
    w = max(80, right - left)
    h = max(40, bottom - top)

    pygame.draw.rect(surf, (32, 24, 22), (left, top, w, h))
    pygame.draw.line(surf, (235, 228, 215), (left, top), (left, bottom), 5)

    fret_w = w / num_frets
    for f in range(1, num_frets + 1):
        fx = int(left + f * fret_w)
        pygame.draw.line(surf, (148, 156, 178), (fx, top), (fx, bottom), 2)
        draw_centered_text(surf, str(f), (fx - fret_w * 0.5, bottom + 13), size=12, color=COLOR_TEXT, bold=True, style="mono")
        if f in (3, 5, 7, 9):
            pygame.draw.circle(surf, (88, 84, 96), (int(fx - fret_w * 0.5), int((top + bottom) * 0.5)), 4)

    str_step = h / 5.0
    for s in range(6):
        y = int(bottom - s * str_step)
        thickness = 3 if s < 2 else (2 if s < 4 else 1)
        col = STRING_COLORS[s] if target_string == s else (130, 140, 168)
        pygame.draw.line(surf, col, (left, y), (right, y), thickness)
        draw_centered_text(surf, STRING_SHORT[s], (left - 19, y), size=14, color=STRING_COLORS[s], bold=True, style="mono")

    if target_string is not None and target_fret is not None:
        y = int(bottom - target_string * str_step)
        col = STRING_COLORS[target_string]
        if target_fret == 0:
            pygame.draw.circle(surf, (12, 14, 24), (left, y), 13)
            pygame.draw.circle(surf, col, (left, y), 13, 3)
            draw_centered_text(surf, "0", (left, y), size=15, color=(255, 255, 255), bold=True, style="mono")
        elif 1 <= target_fret <= num_frets:
            cx = int(left + (target_fret - 0.5) * fret_w)
            pygame.draw.circle(surf, col, (cx, y), 13)
            pygame.draw.circle(surf, (10, 12, 20), (cx, y), 13, 2)
            draw_centered_text(
                surf,
                str(target_fret),
                (cx, y),
                size=15 if target_fret < 10 else 13,
                color=(255, 255, 255),
                bold=True,
                outline_color=(10, 12, 20),
                outline_width=1,
                style="mono",
            )


def draw_mic_meter(
    surf: pygame.Surface,
    rect: pygame.Rect,
    rms: float,
    noise_gate: float,
    mic_ok: bool,
    detected_label: str = "",
    is_musical: Optional[bool] = None,
    is_pluck: bool = False,
) -> None:
    """Medidor VU de microfone segmentado em LEDs (inspirado em rack/amplificador de guitarra)."""
    border_col = COLOR_ACCENT if is_pluck else COLOR_BORDER
    draw_arcade_panel(surf, rect, bg=(10, 12, 22), border=border_col, cut=6, border_width=2 if is_pluck else 1, alpha=248)
    inner = rect.inflate(-8, -8)
    level = min(1.0, rms * 6.0)

    # Segmentos LED discretos no fundo
    segs = max(12, min(28, inner.width // 9))
    seg_w = (inner.width - (segs - 1) * 2) / segs
    lit_segs = int(round(level * segs))
    for i in range(segs):
        sx = int(inner.left + i * (seg_w + 2))
        sw = max(2, int(seg_w))
        if i < lit_segs:
            if rms < noise_gate:
                col = (54, 66, 98)
            elif is_musical is False:
                col = (128, 86, 56)
            else:
                frac = i / max(1, segs - 1)
                col = COLOR_DANGER if frac > 0.85 else (COLOR_MAGENTA if frac > 0.68 else COLOR_ACCENT)
        else:
            col = (20, 24, 38)
        pygame.draw.rect(surf, col, (sx, inner.top, sw, inner.height))

    # Marcador vermelho do Noise Gate
    gate_x = int(inner.left + min(0.95, noise_gate * 6.0) * inner.width)
    pygame.draw.line(surf, COLOR_DANGER, (gate_x, inner.top - 1), (gate_x, inner.bottom + 1), 2)

    txt = detected_label if mic_ok else "Microfone off (Teclado)"
    draw_text(surf, txt, rect.center, size=12, color=COLOR_TEXT, bold=True, align="center", style="ui", shadow=True)
