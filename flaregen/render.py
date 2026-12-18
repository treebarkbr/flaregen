"""Image rendering: aperture sprites, ghost contact sheet, and ray layout."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Optional

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .optics import OpticalSystem

BG = (13, 14, 16)
SHEET_BG = (9, 10, 12)
TILE_BG = (17, 18, 21)
TILE_BORDER = (255, 255, 255, 18)
TEXT = (247, 248, 248)
MUTED = (143, 149, 158)
FAINT = (98, 104, 112)
GHOST_COLORS = ["#ffb35c", "#b58cff", "#5fd4ff"]


def _font(size: int, *, bold: bool = False, mono: bool = False) -> ImageFont.FreeTypeFont:
    if mono:
        candidates = [
            "/home/nocone/.local/share/fonts/JetBrainsMono[wght].ttf",
            "/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Medium.ttf",
            "/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Regular.ttf",
            "/usr/share/fonts/truetype/hack/Hack-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        ]
    else:
        candidates = [
            "/home/nocone/.local/share/fonts/Inter-VariableFont_opsz,wght.ttf",
            "/usr/share/fonts/inter/InterVariable.ttf",
            "/usr/share/fonts/inter/Inter.ttc",
            "/usr/share/fonts/truetype/inter/Inter-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    for path in candidates:
        if Path(path).exists():
            try:
                font = ImageFont.truetype(path, size)
                try:
                    if mono:
                        font.set_variation_by_name("SemiBold" if bold else "Medium")
                    else:
                        font.set_variation_by_name("SemiBold" if bold else "Regular")
                except Exception:
                    pass
                return font
            except OSError:
                continue
    return ImageFont.load_default()


def _rgba(rgb: tuple[int, int, int], alpha: int = 255) -> tuple[int, int, int, int]:
    return (int(rgb[0]), int(rgb[1]), int(rgb[2]), int(alpha))


def _sprite_mask(system: OpticalSystem, size: int) -> Image.Image:
    supersample = 3
    big = size * supersample
    iris = system.iris
    center = big / 2.0
    outer_radius = 0.455 * big
    angles = np.linspace(0.0, 2.0 * math.pi, 1080, endpoint=False)
    radii = np.array([iris.radius_factor(float(a)) for a in angles], dtype=float)
    radii = radii / max(float(radii.max()), 1e-9)

    def polygon(scale: float) -> list[tuple[float, float]]:
        pts = []
        for angle, radius in zip(angles, radii):
            r = outer_radius * scale * radius
            pts.append((center + r * math.cos(angle), center + r * math.sin(angle)))
        return pts

    outer = Image.new("L", (big, big), 0)
    draw = ImageDraw.Draw(outer)
    draw.polygon(polygon(1.0), fill=255)
    inner = Image.new("L", (big, big), 0)
    ImageDraw.Draw(inner).polygon(polygon(0.24), fill=255)
    hole_softness = max(0.5 * supersample, iris.edge_softness * big * 0.115)
    inner = inner.filter(ImageFilter.GaussianBlur(hole_softness))
    inner_arr = np.asarray(inner, dtype=np.float32) / 255.0
    outer_arr = np.asarray(outer, dtype=np.float32) / 255.0
    mask = np.clip(outer_arr * (1.0 - inner_arr), 0.0, 1.0)
    ring = Image.fromarray(np.uint8(np.round(mask * 255.0)), mode="L")
    edge_softness = max(0.55 * supersample, iris.edge_softness * big * 0.34)
    ring = ring.filter(ImageFilter.GaussianBlur(edge_softness))
    ring = ring.resize((size, size), Image.Resampling.LANCZOS)
    return ring


def render_sprites(ghosts: list[dict[str, Any]], run_dir: Path, system: OpticalSystem, spectral) -> None:
    sprite_dir = Path(run_dir) / "sprites"
    sprite_dir.mkdir(parents=True, exist_ok=True)
    size = int(system.config["sprite_size"])
    mask = _sprite_mask(system, size)
    for ghost in ghosts:
        sprite = Image.new("RGBA", (size, size), (255, 255, 255, 0))
        sprite.putalpha(mask)
        filename = f"{ghost['id']}_{ghost['pair']}.png"
        sprite.save(sprite_dir / filename)
        ghost["sprite"] = f"sprites/{filename}"


def _load_sprite(path: Path, size: int) -> Optional[Image.Image]:
    try:
        image = Image.open(path).convert("RGBA")
    except OSError:
        return None
    return image.resize((size, size), Image.Resampling.LANCZOS)


def _display_gain(brightness: float, max_brightness: float) -> float:
    if max_brightness <= 1e-12:
        return 0.0
    rel = max(0.0, min(1.5, brightness / max_brightness))
    if rel <= 0.0:
        return 0.0
    gain = rel**0.46
    return float(max(0.10, min(1.0, gain)))


def _tinted_sprite(sprite: Image.Image, tint: list[float], gain: float) -> Image.Image:
    rgb = tuple(int(round(min(1.0, max(0.0, c)) * 255.0)) for c in tint)
    alpha = sprite.getchannel("A").point(lambda value: int(value * gain))
    out = Image.new("RGBA", sprite.size, (*rgb, 0))
    out.putalpha(alpha)
    return out


def render_ghost_sheet(
    ghosts: list[dict[str, Any]], run_dir: Path, lens_name: str, system: OpticalSystem
) -> None:
    if not ghosts:
        return
    S = 2
    cols = 6 if len(ghosts) > 6 else max(1, len(ghosts))
    rows = math.ceil(len(ghosts) / cols)
    cell = 196
    gap = 14
    margin = 36
    header = 82
    footer = 30
    width = cols * cell + (cols - 1) * gap + 2 * margin
    height = header + rows * cell + (rows - 1) * gap + footer + margin // 2
    W, H = width * S, height * S
    canvas = Image.new("RGBA", (W, H), (*SHEET_BG, 255))
    draw = ImageDraw.Draw(canvas)

    f_title = _font(25 * S, bold=True)
    f_sub = _font(10 * S, mono=True)
    f_count = _font(12 * S)
    f_pair = _font(13 * S, bold=True)
    f_meta = _font(11 * S, mono=True)
    f_small = _font(10 * S, mono=True)

    draw.text((margin * S, 26 * S), "Ghost sheet", font=f_title, fill=TEXT)
    sub = f"{lens_name.upper()}   ·   {system.config['field_angle_deg']:g}° FIELD   ·   f/{system.config['f_number']:g}"
    draw.text((margin * S, 60 * S), sub, font=f_sub, fill=MUTED)
    count_text = f"{len(ghosts)} ghost{'s' if len(ghosts) != 1 else ''}"
    count_width = draw.textlength(count_text, font=f_count)
    draw.text((W - margin * S - count_width, 32 * S), count_text, font=f_count, fill=TEXT)

    max_brightness = max(float(g["brightness"]) for g in ghosts)
    run_path = Path(run_dir)
    for index, ghost in enumerate(ghosts):
        row, col = divmod(index, cols)
        x0 = margin + col * (cell + gap)
        y0 = header + row * (cell + gap)
        x1, y1 = x0 + cell, y0 + cell
        box = [x0 * S, y0 * S, x1 * S, y1 * S]
        draw.rounded_rectangle(box, radius=18 * S, fill=TILE_BG, outline=TILE_BORDER, width=max(1, S))
        sprite = _load_sprite(run_path / ghost["sprite"], 128 * S)
        gain = _display_gain(float(ghost["brightness"]), max_brightness)
        if sprite is not None:
            tinted = _tinted_sprite(sprite, list(ghost["tint"]), gain)
            sx = (x0 + (cell - 128) / 2) * S
            sy = (y0 + 14) * S
            canvas.alpha_composite(tinted, (int(sx), int(sy)))
        draw.text(((x0 + 16) * S, (y0 + 146) * S), ghost["pair"], font=f_pair, fill=TEXT)
        bright_text = f"{ghost['brightness']:.2f}×"
        bw = draw.textlength(bright_text, font=f_meta)
        draw.text(((x1 - 16) * S - bw, (y0 + 147) * S), bright_text, font=f_meta, fill=MUTED)
        s_text = f"s {ghost['s']:+.3f}"
        draw.text(((x0 + 16) * S, (y0 + 167) * S), s_text, font=f_small, fill=MUTED)
        deg_text = f"{ghost['size_deg']:.2f}°"
        dw = draw.textlength(deg_text, font=f_small)
        draw.text(((x1 - 16) * S - dw, (y0 + 167) * S), deg_text, font=f_small, fill=MUTED)
        hex_text = ghost["tint_hex"].upper()
        hex_w = draw.textlength(hex_text, font=f_small)
        draw.text(((x1 - 16) * S - hex_w, (y0 + 60) * S), hex_text, font=f_small, fill=FAINT)

    footer_text = "GHOST ID   ·   PAIR   ·   RELATIVE BRIGHTNESS   ·   IMAGE-OFFSET FACTOR s   ·   ANGULAR DIAMETER"
    draw.text((margin * S, (height - 26) * S), footer_text, font=_font(9 * S, mono=True), fill=FAINT)
    canvas = canvas.resize((width, height), Image.Resampling.LANCZOS)
    canvas.convert("RGB").save(run_path / "ghost_sheet.png")


def _surface_z(surface, y: np.ndarray) -> np.ndarray:
    if surface.radius is None:
        return np.full_like(y, surface.z, dtype=float)
    r = float(surface.radius)
    return surface.z + r - math.copysign(1.0, r) * np.sqrt(np.maximum(0.0, r * r - y * y))


def render_layout(ghosts: list[dict[str, Any]], run_dir: Path, system: OpticalSystem) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Polygon

    bg = "#0d0e10"
    fig = plt.figure(figsize=(13.2, 5.2), dpi=150)
    fig.patch.set_facecolor(bg)
    ax = fig.add_axes([0.012, 0.055, 0.976, 0.925])
    ax.set_facecolor(bg)
    ax.set_axis_off()

    surfaces = system.surfaces
    glass_fill = "#5d7fa8"
    glass_edge = "#9cb7d8"
    ys_edge = 0.985
    for k, surface in enumerate(surfaces):
        if surface.is_stop or surface.n_after <= 1.001:
            continue
        nxt = None
        for cand in surfaces[k + 1 :]:
            if not cand.is_stop:
                nxt = cand
                break
        if nxt is None:
            continue
        y_max = min(surface.semi_diameter, nxt.semi_diameter) * ys_edge
        if y_max <= 0:
            continue
        ys = np.linspace(-y_max, y_max, 90)
        zl = _surface_z(surface, ys)
        zr = _surface_z(nxt, ys)
        pts = list(zip(zl, ys)) + list(zip(zr[::-1], ys[::-1]))
        ax.add_patch(
            Polygon(
                pts,
                closed=True,
                facecolor=glass_fill,
                edgecolor=glass_edge,
                linewidth=0.9,
                alpha=0.30,
                joinstyle="round",
                zorder=2,
            )
        )
        # brighter outline along both surfaces
        ax.plot(zl, ys, color=glass_edge, lw=1.0, alpha=0.85, zorder=3)
        ax.plot(zr, ys, color=glass_edge, lw=1.0, alpha=0.85, zorder=3)

    stop = system.stop_surface
    sr = system.iris.max_extent * stop.stop_radius
    ax.plot([stop.z, stop.z], [-sr, sr], color="#ffb35c", lw=2.4, solid_capstyle="round", zorder=6)
    for y_cap in (-sr, sr):
        ax.plot([stop.z - 1.6, stop.z + 1.6], [y_cap, y_cap], color="#ffb35c", lw=1.4, alpha=0.8, zorder=6)

    # image plane
    y_plot = max([s.semi_diameter for s in surfaces] + [sr]) * 0.48
    ax.plot(
        [system.z_image, system.z_image],
        [-y_plot, y_plot],
        color="#ffffff",
        lw=1.1,
        alpha=0.34,
        zorder=4,
    )
    ax.plot([-4.0, system.z_image + 4.0], [0.0, 0.0], color="#ffffff", lw=0.7, alpha=0.13, zorder=1)

    # ruler
    ruler_y = -y_plot - 3.2
    ax.plot([-4.0, system.z_image + 4.0], [ruler_y, ruler_y], color="#ffffff", lw=0.7, alpha=0.10, zorder=1)
    ticks = list(range(0, int(system.z_image) + 1, 25))
    for tick in ticks:
        ax.plot([tick, tick], [ruler_y, ruler_y + 0.9], color="#ffffff", lw=0.7, alpha=0.22, zorder=1)
        ax.text(tick, ruler_y - 0.6, f"{tick}", color="#70767f", fontsize=7.2, ha="center", va="top", family="DejaVu Sans")
    ax.text(system.z_image + 4.0, ruler_y - 0.6, "mm", color="#626870", fontsize=7.2, ha="right", va="top")

    # direct marginal rays
    stop_radius = stop.stop_radius
    for frac in (-0.97, 0.0, 0.97):
        result = system.trace_direct(xs=frac * stop_radius)
        if result is None:
            continue
        pts = [(float(h[0]), float(h[2])) for h in result.hits]
        pts.append((float(result.image[0]), float(system.z_image)))
        xs = [p[0] for p in pts]
        zs = [p[1] for p in pts]
        alpha = 0.85 if frac == 0.0 else 0.42
        ax.plot(zs, xs, color="#e6edf7", lw=1.05 if frac else 1.25, alpha=alpha, zorder=7, solid_capstyle="round")

    # top ghosts along chief ray
    legend_items = [("direct", "#e6edf7")]
    for idx, ghost in enumerate(ghosts[:3]):
        result = system.trace_ghost(int(ghost["j"]), int(ghost["i"]), xs=0.0, ys=0.0, include_hits=True)
        if result is None:
            continue
        color = GHOST_COLORS[idx % len(GHOST_COLORS)]
        pts = [(float(h[0]), float(h[2])) for h in result.hits]
        pts.append((float(result.image[0]), float(system.z_image)))
        xs = [p[0] for p in pts]
        zs = [p[1] for p in pts]
        ax.plot(zs, xs, color=color, lw=3.8, alpha=0.09, zorder=8, solid_capstyle="round")
        ax.plot(zs, xs, color=color, lw=1.25, alpha=0.92, zorder=9, solid_capstyle="round")
        legend_items.append((ghost["pair"], color))

    x_legend = 0.018
    for label, color in legend_items:
        fig.text(x_legend, 0.022, "●", color=color, fontsize=7.5, va="center", ha="left")
        fig.text(x_legend + 0.014, 0.022, label, color="#8a8f98", fontsize=7.4, va="center", ha="left", family="DejaVu Sans Mono")
        x_legend += 0.026 + len(label) * 0.0072

    y_lim = max(system.metrics["entrance_pupil_radius_mm"] * 1.25, max(s.semi_diameter for s in surfaces) * 0.78, sr * 1.22)
    ax.set_xlim(-5.0, system.z_image + 5.0)
    ax.set_ylim(-y_lim * 1.35, y_lim)
    fig.savefig(run_dir / "layout.png", facecolor=bg, dpi=150)
    plt.close(fig)
