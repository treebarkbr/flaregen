"""Image rendering: ray-traced ghost sprites, contact sheet, and ray layout."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Optional

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import gaussian_filter, map_coordinates

from .optics import OpticalSystem

BG = (243, 241, 235)
SHEET_BG = (243, 241, 235)
TILE_BG = (10, 10, 10)
TILE_BORDER = (17, 17, 17, 255)
TEXT = (17, 17, 17)
MUTED = (105, 102, 95)
FAINT = (150, 146, 136)
ACCENT = (225, 32, 22)
HAIRLINE = (203, 199, 189)
GHOST_COLORS = ["#e12016", "#171717", "#8d887e"]

# Export sheets use warm paper stock; in-app previews use a quiet dark stock so
# a large sheet does not glare inside the dark desktop UI. Both share geometry.
STOCK = {
    "light": {
        "bg": "#f3f1eb",
        "sheet_bg": (243, 241, 235),
        "tile_bg": (10, 10, 10),
        "ink": "#111111",
        "muted": "#69665f",
        "accent": (225, 32, 22),
        "accent_hex": "#e12016",
        "hairline": (203, 199, 189),
        "plate_note": (170, 168, 160),
        "glass_fill": "#b9b4a8",
        "glass_edge": "#24231f",
        "glass_alpha": 0.52,
        "ghost_colors": GHOST_COLORS,
        "muted_hex": "#6d6a63",
    },
    "dark": {
        "bg": "#131316",
        "sheet_bg": (19, 19, 22),
        "tile_bg": (8, 8, 10),
        "ink": "#f5f5f7",
        "muted": "#a1a1a6",
        "accent": (10, 132, 255),
        "accent_hex": "#0a84ff",
        "hairline": (47, 47, 51),
        "plate_note": (140, 140, 147),
        "glass_fill": "#7f8ea6",
        "glass_edge": "#e6ebf4",
        "glass_alpha": 0.38,
        "ghost_colors": ["#ff453a", "#ffd60a", "#64d2ff"],
        "muted_hex": "#a1a1a6",
    },
}

PATCH_RES = 161
COARSE_PATCH_RES = 61
CAUSTIC_BLUR = 0.80
CHANNEL_WAVELENGTHS = (645.0, 548.0, 460.0)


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


def _srgb_encode(linear: np.ndarray) -> np.ndarray:
    linear = np.clip(linear, 0.0, 1.0)
    return np.where(linear <= 0.0031308, linear * 12.92, 1.055 * np.power(linear, 1.0 / 2.4) - 0.055)


def _coarse_stats(
    system: OpticalSystem,
    j: int,
    i: int,
    stop_radius: float,
    bounds: tuple[float, float, float, float],
    wavelength: float,
    resolution: int = 25,
):
    u0, u1, v0, v1 = bounds
    ug = np.linspace(u0, u1, resolution)
    vg = np.linspace(v0, v1, resolution)
    u, v = np.meshgrid(ug, vg, indexing="xy")
    patch = system.trace_ghost_patch(j, i, u * stop_radius, v * stop_radius, glass_index=wavelength)
    valid = patch["valid"]
    points = patch["image"][valid]
    if points.shape[0] < 4:
        return None
    center = points.mean(axis=0)
    radius = float(np.sqrt(np.mean(np.sum((points - center) ** 2, axis=1))))
    return center, max(radius, 1e-9)


def _trace_caustic(system: OpticalSystem, ghost: dict[str, Any], size: int):
    """Trace a dense stop-plane patch and splat rays onto the ghost sprite."""
    j = int(ghost["j"])
    i = int(ghost["i"])
    stop_radius = float(system.stop_surface.stop_radius)
    extent = float(system.iris.max_extent) * 1.02

    coarse_grid = np.linspace(-extent, extent, COARSE_PATCH_RES)
    coarse_u, coarse_v = np.meshgrid(coarse_grid, coarse_grid, indexing="xy")
    coarse = system.trace_ghost_patch(
        j, i, coarse_u * stop_radius, coarse_v * stop_radius
    )
    coarse_valid = coarse["valid"]
    if coarse_valid.any():
        rows, cols = np.nonzero(coarse_valid)
        pad = 2.0 * (2.0 * extent) / (COARSE_PATCH_RES - 1)
        u0 = max(-extent, float(coarse_grid[cols.min()]) - pad)
        u1 = min(extent, float(coarse_grid[cols.max()]) + pad)
        v0 = max(-extent, float(coarse_grid[rows.min()]) - pad)
        v1 = min(extent, float(coarse_grid[rows.max()]) + pad)
    else:
        u0 = v0 = -extent
        u1 = v1 = extent

    u, v = np.meshgrid(
        np.linspace(u0, u1, PATCH_RES),
        np.linspace(v0, v1, PATCH_RES),
        indexing="xy",
    )
    patch = system.trace_ghost_patch(j, i, u * stop_radius, v * stop_radius)
    valid = patch["valid"]
    points = patch["image"][valid]
    if points.shape[0] < 8:
        return None

    mn = points.min(axis=0)
    mx = points.max(axis=0)
    center = (mn + mx) / 2.0
    base_half = max(float(np.ptp(points, axis=0).max()) * 0.55, 1e-9)
    if not math.isfinite(base_half) or base_half <= 1e-9:
        return None
    main_center = points.mean(axis=0)
    main_rms = max(float(np.sqrt(np.mean(np.sum((points - main_center) ** 2, axis=1)))), 1e-9)

    bounds = (u0, u1, v0, v1)
    channels: list[tuple[float, np.ndarray]] = []
    half = base_half
    if not bool(system.config.get("chromatic_aberration", True)):
        channels = [(1.0, main_center)] * len(CHANNEL_WAVELENGTHS)
    else:
        for wavelength in CHANNEL_WAVELENGTHS:
            stats = _coarse_stats(system, j, i, stop_radius, bounds, wavelength)
            if stats is None:
                scale = 1.0
                ch_center = main_center
            else:
                raw_center, ch_rms = stats
                scale = float(np.clip(ch_rms / main_rms, 0.86, 1.14))
                shift = raw_center - main_center
                limit = max(0.25 * base_half, 1e-9)
                shift = shift / max(1.0, float(np.linalg.norm(shift)) / limit)
                ch_center = main_center + shift
            projected = (ch_center - center)[None, :] + scale * (points - main_center[None, :])
            reach = float(np.max(np.abs(projected)))
            if math.isfinite(reach):
                half = max(half, reach / 0.89)
            channels.append((scale, ch_center))

    ss = 2 if size <= 384 else 1
    sub = size * ss
    px = (points[:, 0] - center[0]) / half * (sub / 2.0) + sub / 2.0 - 0.5
    py = sub / 2.0 - 0.5 - (points[:, 1] - center[1]) / half * (sub / 2.0)
    x0 = np.floor(px).astype(int)
    y0 = np.floor(py).astype(int)
    fx = px - x0
    fy = py - y0
    buf = np.zeros((sub, sub), dtype=np.float64)
    for dy, dx, weight in (
        (0, 0, (1.0 - fx) * (1.0 - fy)),
        (0, 1, fx * (1.0 - fy)),
        (1, 0, (1.0 - fx) * fy),
        (1, 1, fx * fy),
    ):
        xx = x0 + dx
        yy = y0 + dy
        ok = (xx >= 0) & (xx < sub) & (yy >= 0) & (yy < sub)
        np.add.at(buf, (yy[ok], xx[ok]), weight[ok])
    buf = gaussian_filter(buf, sigma=max(0.55, CAUSTIC_BLUR * ss), mode="constant")
    if ss > 1:
        field = buf.reshape(size, ss, size, ss).mean(axis=(1, 3))
    else:
        field = buf
    if float(field.max()) <= 1e-15:
        return None

    channel_scales = []
    channel_fields = []
    xs_out = (np.arange(size, dtype=np.float64) + 0.5 - size / 2.0) * half / (size / 2.0)
    ys_out = (size / 2.0 - (np.arange(size, dtype=np.float64) + 0.5)) * half / (size / 2.0)
    mx_grid, my_grid = np.meshgrid(xs_out + center[0], ys_out + center[1], indexing="xy")
    for scale, ch_center in channels:
        channel_scales.append(scale)
        base_x = main_center[0] + (mx_grid - ch_center[0]) / scale
        base_y = main_center[1] + (my_grid - ch_center[1]) / scale
        sample_x = (base_x - center[0]) / half * (size / 2.0) + size / 2.0 - 0.5
        sample_y = size / 2.0 - 0.5 - (base_y - center[1]) / half * (size / 2.0)
        channel_fields.append(
            map_coordinates(
                field,
                [sample_y, sample_x],
                order=1,
                mode="constant",
                cval=0.0,
                prefilter=False,
            )
        )

    positive = field[field > 0.0]
    ref = max(float(np.percentile(positive, 40.0)) if positive.size else 1.0, 1e-12)
    hi = max(float(np.percentile(positive, 99.5)) if positive.size else 1.0, ref)
    tint = np.clip(np.asarray(ghost.get("tint_linear", [1.0, 1.0, 1.0]), dtype=float), 0.0, 1.0)
    if float(tint.max()) <= 1e-12:
        tint = np.ones(3, dtype=float)
    intensity = []
    for channel in range(3):
        e_map = channel_fields[channel]
        shape = np.clip(e_map / (0.25 * ref), 0.0, 1.0)
        tone = np.clip(e_map / hi, 0.0, 1.0) ** 0.42
        intensity.append(shape * (0.12 + 0.88 * tone) * float(tint[channel]))
    stack = np.stack(intensity, axis=0)
    peak = np.maximum(stack.max(axis=0), 1e-12)
    alpha = np.clip(peak, 0.0, 1.0)
    chroma = stack / peak[None, :, :]
    rgb = _srgb_encode(chroma)
    rgba = np.zeros((size, size, 4), dtype=np.uint8)
    rgba[..., :3] = np.uint8(np.clip(np.round(rgb.transpose(1, 2, 0) * 255.0), 0.0, 255.0))
    rgba[..., 3] = np.uint8(np.clip(np.round(alpha * 255.0), 0.0, 255.0))
    rgba[rgba[..., 3] == 0, :3] = 0
    inside = field > 0.05 * float(field.max())
    median = float(np.median(field[inside])) if inside.any() else 1.0
    stats_out = {
        "patch_samples": int(valid.sum()),
        "caustic_contrast": float(field.max() / max(median, 1e-12)),
        "caustic_fill": float((alpha > 0.08).mean()),
        "dispersion": [round(v, 4) for v in channel_scales],
        "sprite_extent_mm": float(2.0 * half),
    }
    return Image.fromarray(rgba, mode="RGBA"), stats_out

def _tint_rgb(tint) -> tuple[int, int, int]:
    out = []
    for value in list(tint)[:3]:
        value = min(1.0, max(0.0, float(value)))
        linear = value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
        out.append(int(round(linear * 255.0)))
    while len(out) < 3:
        out.append(255)
    return (out[0], out[1], out[2])


def _fallback_sprite(system: OpticalSystem, ghost: dict[str, Any], size: int) -> Image.Image:
    iris = system.iris
    y, x = np.mgrid[0:size, 0:size]
    cx = (size - 1) / 2.0
    dx = (x - cx) / (0.46 * size)
    dy = (y - cx) / (0.46 * size)
    rho = np.hypot(dx, dy)
    angle = np.arctan2(dy, dx)
    blades = max(3, int(getattr(iris, "blades", 9)))
    roundness = float(getattr(iris, "roundness", 1.0))
    rotation = float(getattr(iris, "rotation_rad", 0.0))
    seg = 2.0 * math.pi / blades
    diff = ((angle - rotation + seg / 2.0) % seg) - seg / 2.0
    factor = (1.0 - roundness) / np.maximum(np.cos(diff), 0.15) + roundness
    edge = np.clip((factor / max(float(iris.max_extent), 1e-6) * 0.92 - rho) * 26.0, 0.0, 1.0)
    gradient = 0.34 + 0.66 * np.exp(-((rho / 0.62) ** 2))
    alpha = np.clip(edge * gradient, 0.0, 1.0)
    rgb = _tint_rgb(ghost.get("tint", [1.0, 1.0, 1.0]))
    rgba = np.zeros((size, size, 4), dtype=np.uint8)
    rgba[..., 0], rgba[..., 1], rgba[..., 2] = rgb
    rgba[..., 3] = np.uint8(np.round(alpha * 255.0))
    rgba[rgba[..., 3] == 0, :3] = 0
    return Image.fromarray(rgba, mode="RGBA")


def render_sprites(ghosts: list[dict[str, Any]], run_dir: Path, system: OpticalSystem, spectral) -> None:
    sprite_dir = Path(run_dir) / "sprites"
    sprite_dir.mkdir(parents=True, exist_ok=True)
    size = int(system.config["sprite_size"])
    for ghost in ghosts:
        try:
            traced = _trace_caustic(system, ghost, size)
        except Exception:
            traced = None
        if traced is not None:
            sprite, stats = traced
            ghost.update(stats)
            ghost["render_model"] = "caustic_patch_v2"
        else:
            sprite = _fallback_sprite(system, ghost, size)
            ghost["render_model"] = "iris_fallback_v1"
            ghost.setdefault(
                "sprite_extent_mm",
                float(2.0 * max(float(ghost.get("radius_95_mm", 0.0)), float(ghost.get("rms_radius_mm", 0.0)), 1e-6)),
            )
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
    return float(max(0.32, min(1.0, gain)))


def _alpha_scaled(sprite: Image.Image, gain: float) -> Image.Image:
    if gain >= 0.999:
        return sprite
    out = sprite.copy()
    alpha = out.getchannel("A").point(lambda value: int(round(value * gain)))
    out.putalpha(alpha)
    return out


def render_ghost_sheet(
    ghosts: list[dict[str, Any]],
    run_dir: Path,
    lens_name: str,
    system: OpticalSystem,
    *,
    theme: str = "light",
    output_name: str = "ghost_sheet.png",
) -> None:
    """Render a Swiss-style ghost atlas: paper ground, hairline grid, black plates."""
    if not ghosts:
        return
    stock = STOCK.get(theme, STOCK["light"])
    sheet_bg = stock["sheet_bg"]
    tile_bg = stock["tile_bg"]
    ink = stock["ink"]
    muted = stock["muted"]
    accent = stock["accent"]
    hairline = stock["hairline"]
    plate_note = stock["plate_note"]

    S = 2
    cols = 4 if len(ghosts) > 4 else max(1, len(ghosts))
    rows = math.ceil(len(ghosts) / cols)
    cell_w = 250
    cell_h = 326
    margin = 50
    header = 154
    footer = 52
    width = margin * 2 + cols * cell_w
    height = header + rows * cell_h + footer
    W, H = width * S, height * S
    canvas = Image.new("RGBA", (W, H), (*sheet_bg, 255))
    draw = ImageDraw.Draw(canvas)

    f_kicker = _font(9 * S, bold=True, mono=True)
    f_title = _font(46 * S, bold=True)
    f_meta_l = _font(9 * S, mono=True)
    f_meta = _font(10 * S, mono=True)
    f_pair = _font(18 * S, bold=True)
    f_small = _font(9 * S, mono=True)

    # Masthead: rules, title, metadata columns. No cards, no rounding.
    draw.rectangle([0, 0, W, 8 * S], fill=ink)
    draw.rectangle([0, 8 * S, W, 11 * S], fill=accent)
    draw.text((margin * S, 32 * S), "FLAREGEN  /  PHYSICAL GHOST ATLAS", font=f_kicker, fill=ink)
    draw.text((margin * S, 54 * S), "Ghost sheet", font=f_title, fill=ink)
    mx = W - margin * S
    meta_rows = [
        ("LENS", lens_name.upper()),
        ("FIELD", f"{system.config['field_angle_deg']:g}°  /  f/{system.config['f_number']:g}"),
        ("GHOSTS", f"{len(ghosts):02d}  /  RAY-TRACED CAUSTICS"),
    ]
    for idx, (label, value) in enumerate(meta_rows):
        y = (36 + idx * 24) * S
        draw.text((mx - 330 * S, y), label, font=f_meta_l, fill=muted)
        draw.text((mx - 265 * S, y), value, font=f_meta, fill=ink)
    draw.line([(margin * S, 128 * S), (W - margin * S, 128 * S)], fill=ink, width=max(1, S))

    max_brightness = max(float(g["brightness"]) for g in ghosts)
    run_path = Path(run_dir)
    grid_top = header
    grid_bottom = header + rows * cell_h
    for col in range(cols + 1):
        gx = (margin + col * cell_w) * S
        draw.line([(gx, grid_top * S), (gx, grid_bottom * S)], fill=hairline, width=max(1, S))
    for row in range(rows + 1):
        gy = (header + row * cell_h) * S
        draw.line([(margin * S, gy), ((margin + cols * cell_w) * S, gy)], fill=hairline, width=max(1, S))
    draw.line([(margin * S, grid_top * S), ((margin + cols * cell_w) * S, grid_top * S)], fill=ink, width=max(1, S))
    draw.line([(margin * S, grid_bottom * S), ((margin + cols * cell_w) * S, grid_bottom * S)], fill=ink, width=max(1, S))

    prev = _font(8 * S, bold=True, mono=True)
    plate_w = 220
    sprite_px = 176
    extents: list[float] = []
    for ghost in ghosts:
        extent = ghost.get("sprite_extent_mm")
        try:
            extent = float(extent) if extent is not None else 0.0
        except (TypeError, ValueError):
            extent = 0.0
        if not math.isfinite(extent) or extent <= 1e-9:
            extent = 2.0 * max(float(ghost.get("radius_95_mm", 0.0)), 1e-6)
        extents.append(extent)
    max_extent = max(extents) if extents else 1.0
    for index, ghost in enumerate(ghosts):
        row, col = divmod(index, cols)
        x0 = margin + col * cell_w
        y0 = header + row * cell_h
        px0, py0 = x0 + 14, y0 + 14
        draw.rectangle([px0 * S, py0 * S, (px0 + plate_w) * S, (py0 + plate_w) * S], fill=tile_bg)
        # index block over plate corner
        draw.rectangle([px0 * S, py0 * S, (px0 + 48) * S, (py0 + 22) * S], fill=accent)
        draw.text(((px0 + 7) * S, (py0 + 6) * S), ghost["id"], font=prev, fill=(255, 255, 255))
        if ghost.get("render_model", "").startswith("caustic"):
            draw.text(((px0 + plate_w - 86) * S, (py0 + 6) * S), "RAYS", font=prev, fill=plate_note)
        display_px = max(6, min(sprite_px, int(round(sprite_px * extents[index] / max_extent))))
        sprite = _load_sprite(run_path / ghost["sprite"], display_px * S)
        if sprite is not None:
            gain = _display_gain(float(ghost["brightness"]), max_brightness)
            sprite = _alpha_scaled(sprite, gain)
            sx = (px0 + (plate_w - display_px) / 2.0) * S
            sy = (py0 + (plate_w - display_px) / 2.0) * S
            canvas.alpha_composite(sprite, (int(round(sx)), int(round(sy))))

        ty = py0 + plate_w + 14
        draw.text(((x0 + 14) * S, ty * S), str(ghost["pair"]), font=f_pair, fill=ink)
        bright_text = f"{ghost['brightness']:.2f}×"
        bw = draw.textlength(bright_text, font=f_meta)
        draw.text(((x0 + cell_w - 14) * S - bw, (ty + 5) * S), bright_text, font=f_meta, fill=ink)
        draw.line([((x0 + 14) * S, (ty + 34) * S), ((x0 + cell_w - 14) * S, (ty + 34) * S)], fill=hairline, width=max(1, S))
        rows_data = [
            ("s", f"{ghost['s']:+.3f}", "SIZE", f"{ghost['size_deg']:.2f}°"),
            ("TINT", ghost["tint_hex"].upper(), "PATCH", f"{int(ghost.get('patch_samples', 0)):d}"),
        ]
        for r_i, (l1, v1, l2, v2) in enumerate(rows_data):
            yy = (ty + 42 + r_i * 20) * S
            draw.text(((x0 + 14) * S, yy), l1, font=f_small, fill=muted)
            draw.text(((x0 + 46) * S, yy), v1, font=f_small, fill=ink)
            draw.text(((x0 + cell_w - 80) * S, yy), l2, font=f_small, fill=muted)
            vw = draw.textlength(v2, font=f_small)
            draw.text(((x0 + cell_w - 14) * S - vw, yy), v2, font=f_small, fill=ink)

    foot_y = (height - 30) * S
    draw.text((margin * S, foot_y), "2400 DPI-EQUIVALENT RAY PATCH  /  CAUSTIC ENERGY FROM MAPPED PUPIL AREA  /  DISPERSION AT 645·548·460 NM", font=f_kicker, fill=muted)
    page_text = "FLAREGEN — 01"
    pw = draw.textlength(page_text, font=f_kicker)
    draw.text((W - margin * S - pw, foot_y), page_text, font=f_kicker, fill=accent)

    canvas = canvas.resize((width, height), Image.Resampling.LANCZOS)
    canvas.convert("RGB").save(run_path / output_name)


def _surface_z(surface, y: np.ndarray) -> np.ndarray:
    y_arr = np.asarray(y, dtype=float)
    return surface.z + np.asarray(surface.sag(y_arr), dtype=float)


def render_layout(
    ghosts: list[dict[str, Any]],
    run_dir: Path,
    system: OpticalSystem,
    *,
    theme: str = "light",
    output_name: str = "layout.png",
) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Polygon

    stock = STOCK.get(theme, STOCK["light"])
    bg = stock["bg"]
    ink = stock["ink"]
    muted = stock["muted_hex"]
    glass_fill = stock["glass_fill"]
    glass_edge = stock["glass_edge"]
    glass_alpha = float(stock["glass_alpha"])
    accent = stock["accent_hex"]
    ghost_colors = stock["ghost_colors"]
    fig = plt.figure(figsize=(13.2, 5.7), dpi=150)
    fig.patch.set_facecolor(bg)
    ax = fig.add_axes([0.028, 0.10, 0.944, 0.80])
    ax.set_facecolor(bg)
    ax.set_axis_off()

    fig.text(0.028, 0.945, "FLAREGEN  /  OPTICAL LAYOUT", color=ink, fontsize=8.5, fontweight="bold", family="DejaVu Sans Mono")
    fig.text(
        0.972,
        0.945,
        f"f/{system.config['f_number']:g}   ·   {system.config['field_angle_deg']:g}° FIELD   ·   {len(ghosts)} GHOSTS",
        color=muted,
        fontsize=8.5,
        ha="right",
        family="DejaVu Sans Mono",
    )
    fig.add_artist(plt.Line2D([0.028, 0.972], [0.918, 0.918], color=ink, lw=1.2, transform=fig.transFigure))
    fig.add_artist(plt.Line2D([0.028, 0.972], [0.912, 0.912], color=accent, lw=2.6, transform=fig.transFigure))

    surfaces = system.surfaces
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
                alpha=glass_alpha,
                joinstyle="round",
                zorder=2,
            )
        )
        ax.plot(zl, ys, color=glass_edge, lw=1.0, alpha=0.95, zorder=3)
        ax.plot(zr, ys, color=glass_edge, lw=1.0, alpha=0.95, zorder=3)

    stop = system.stop_surface
    sr = system.iris.max_extent * stop.stop_radius
    ax.plot([stop.z, stop.z], [-sr, sr], color=accent, lw=2.6, solid_capstyle="butt", zorder=6)
    for y_cap in (-sr, sr):
        ax.plot([stop.z - 1.6, stop.z + 1.6], [y_cap, y_cap], color=accent, lw=1.6, zorder=6)

    lens_half_height = max(s.semi_diameter for s in surfaces)
    y_plot = lens_half_height * 0.48
    ax.plot([system.z_image, system.z_image], [-y_plot, y_plot], color=ink, lw=1.4, zorder=4)
    ax.text(system.z_image, y_plot + 1.3, "IMAGE", color=ink, fontsize=7.2, ha="center", va="bottom", family="DejaVu Sans Mono")
    ax.plot([-4.0, system.z_image + 4.0], [0.0, 0.0], color=ink, lw=0.7, alpha=0.24, zorder=1, linestyle=(0, (5, 4)))

    ruler_y = -y_plot - 4.2
    ax.plot([-4.0, system.z_image + 4.0], [ruler_y, ruler_y], color=ink, lw=0.8, alpha=0.55, zorder=1)
    ticks = list(range(0, int(system.z_image) + 1, 25))
    for tick in ticks:
        ax.plot([tick, tick], [ruler_y, ruler_y + 1.1], color=ink, lw=0.8, alpha=0.65, zorder=1)
        ax.text(tick, ruler_y - 0.8, f"{tick}", color=muted, fontsize=7.2, ha="center", va="top", family="DejaVu Sans Mono")
    ax.text(system.z_image + 4.0, ruler_y - 0.8, "mm", color=muted, fontsize=7.2, ha="right", va="top", family="DejaVu Sans Mono")

    stop_radius = stop.stop_radius
    for frac in (-0.97, 0.0, 0.97):
        result = system.trace_direct(xs=frac * stop_radius)
        if result is None:
            continue
        pts = [(float(h[0]), float(h[2])) for h in result.hits]
        pts.append((float(result.image[0]), float(system.z_image)))
        xs = [p[0] for p in pts]
        zs = [p[1] for p in pts]
        alpha = 0.9 if frac == 0.0 else 0.5
        ax.plot(zs, xs, color=ink, lw=1.2 if frac else 1.45, alpha=alpha, zorder=7, solid_capstyle="round")

    legend_items = [("direct", ink)]
    for idx, ghost in enumerate(ghosts[:3]):
        result = system.trace_ghost(int(ghost["j"]), int(ghost["i"]), xs=0.0, ys=0.0, include_hits=True)
        if result is None:
            continue
        color = ghost_colors[idx % len(ghost_colors)]
        pts = [(float(h[0]), float(h[2])) for h in result.hits]
        pts.append((float(result.image[0]), float(system.z_image)))
        xs = [p[0] for p in pts]
        zs = [p[1] for p in pts]
        ax.plot(zs, xs, color=color, lw=1.5, alpha=0.95, zorder=9, solid_capstyle="round")
        legend_items.append((ghost["pair"], color))

    x_legend = 0.028
    for label, color in legend_items:
        fig.text(x_legend, 0.045, "■", color=color, fontsize=7.5, va="center", ha="left")
        fig.text(x_legend + 0.014, 0.045, label, color=ink, fontsize=7.6, va="center", ha="left", family="DejaVu Sans Mono")
        x_legend += 0.026 + len(label) * 0.0078
    fig.text(0.972, 0.045, "DIRECT RAYS  /  TOP GHOST PATHS  /  STOP", color=muted, fontsize=7.6, ha="right", va="center", family="DejaVu Sans Mono")

    y_lim = lens_half_height * 1.06
    ax.set_xlim(-5.0, system.z_image + 5.0)
    ax.set_ylim(-y_lim * 1.40, y_lim)
    fig.savefig(run_dir / output_name, facecolor=bg, dpi=150)
    plt.close(fig)


def build_layout_preview(ghosts: list[dict[str, Any]], system: OpticalSystem) -> dict[str, Any]:
    """Build geometry for the native vector preview in a fixed optical viewport."""
    surfaces = system.surfaces
    ys_edge = 0.985
    elements: list[list[list[float]]] = []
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
        elements.append([[float(z), float(y)] for z, y in pts])

    stop = system.stop_surface
    sr = system.iris.max_extent * stop.stop_radius
    lens_half_height = max(s.semi_diameter for s in surfaces)
    y_plot = lens_half_height * 0.48
    x_min = -5.0
    x_max = float(system.z_image) + 5.0
    y_lim = lens_half_height * 1.06
    y_top = float(y_lim)
    y_bottom = float(-y_lim * 1.40)
    ruler_y = float(-y_plot - 4.2)
    ticks = [[float(t), float(ruler_y)] for t in range(0, int(system.z_image) + 1, 25)]

    direct: list[dict[str, Any]] = []
    stop_radius = stop.stop_radius
    for frac in (-0.97, -0.75, -0.5, -0.25, 0.0, 0.25, 0.5, 0.75, 0.97):
        result = system.trace_direct(xs=frac * stop_radius)
        if result is None:
            continue
        pts = [[float(h[2]), float(h[0])] for h in result.hits]
        pts.append([float(system.z_image), float(result.image[0])])
        direct.append({"points": pts, "center": frac == 0.0})

    ghost_paths: list[dict[str, Any]] = []
    for ghost in ghosts[:3]:
        rays: list[dict[str, Any]] = []
        for frac in (-0.82, 0.0, 0.82):
            result = system.trace_ghost(
                int(ghost["j"]),
                int(ghost["i"]),
                xs=frac * stop_radius,
                ys=0.0,
                include_hits=True,
            )
            if result is None:
                continue
            pts = [[float(h[2]), float(h[0])] for h in result.hits]
            pts.append([float(system.z_image), float(result.image[0])])
            rays.append({"points": pts, "center": frac == 0.0})
        if rays:
            ghost_paths.append({"label": str(ghost.get("pair", "ghost")), "rays": rays})

    return {
        "f_number": float(system.config["f_number"]),
        "field_angle": float(system.config["field_angle_deg"]),
        "ghost_count": len(ghosts),
        "x_min": x_min,
        "x_max": x_max,
        "y_top": y_top,
        "y_bottom": y_bottom,
        "elements": elements,
        "stop": {"z": float(stop.z), "radius": float(sr)},
        "image": {"z": float(system.z_image), "half": float(y_plot)},
        "axis": [float(-4.0), float(system.z_image + 4.0)],
        "ruler": {"y": ruler_y, "x0": float(-4.0), "x1": x_max, "ticks": ticks},
        "direct": direct,
        "ghosts": ghost_paths,
    }
