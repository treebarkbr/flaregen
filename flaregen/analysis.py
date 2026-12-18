"""Ghost extraction and analysis pipeline."""

from __future__ import annotations

import json
import math
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np

from .coatings import SpectralModel
from .optics import LensError, OpticalSystem, normalize_config, normalize_lens

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_EXPORT_ROOT = PROJECT_ROOT / "exports"


def default_export_root() -> Path:
    return DEFAULT_EXPORT_ROOT


def _slug(text: str) -> str:
    out = "".join(ch.lower() if ch.isalnum() else "-" for ch in text)
    while "--" in out:
        out = out.replace("--", "-")
    return out.strip("-") or "lens"


def make_run_dir(root: Path, lens_name: str) -> Path:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    base = f"{_slug(lens_name)}-{stamp}"
    candidate = root / base
    counter = 2
    while candidate.exists():
        candidate = root / f"{base}-{counter}"
        counter += 1
    candidate.mkdir(parents=True)
    return candidate


def _pupil_samples() -> list[tuple[float, float]]:
    samples: list[tuple[float, float]] = [(0.0, 0.0)]
    rings = 5
    spokes = 8
    for ring in range(rings):
        radius = math.sqrt((ring + 0.5) / rings)
        phase = ring * math.pi / spokes
        for spoke in range(spokes):
            angle = phase + 2.0 * math.pi * spoke / spokes
            samples.append((radius * math.cos(angle), radius * math.sin(angle)))
    return samples


def _ghost_bundle(system: OpticalSystem, j: int, i: int, direct_chief: np.ndarray) -> Optional[dict[str, Any]]:
    stop_radius = system.stop_surface.stop_radius
    samples = _pupil_samples()
    images: list[np.ndarray] = []
    paths: list[float] = []
    chief: Optional[np.ndarray] = None
    total = len(samples)
    for n, (fx, fy) in enumerate(samples):
        result = system.trace_ghost(j, i, xs=fx * stop_radius, ys=fy * stop_radius)
        if result is None:
            continue
        if n == 0:
            chief = result.image
        images.append(result.image)
        paths.append(result.glass_path_mm)
    if not images:
        return None
    arr = np.asarray(images, dtype=float)
    center = chief if chief is not None else arr.mean(axis=0)
    offsets = arr - center
    radii = np.linalg.norm(offsets, axis=1)
    rms = float(np.sqrt(np.mean(radii**2)))
    r95 = float(np.percentile(radii, 95)) if len(radii) > 1 else 0.0
    direct_x = float(direct_chief[0])
    direct_y = float(direct_chief[1])
    s = float(center[0] / direct_x) if abs(direct_x) > 1e-9 else 0.0
    s_y = float(center[1] / direct_y) if abs(direct_y) > 1e-9 else 0.0
    fill = float(len(images) / total)
    return {
        "centroid": [float(center[0]), float(center[1])],
        "s": s,
        "s_y": s_y,
        "rms_radius_mm": rms,
        "radius_95_mm": r95,
        "valid_rays": len(images),
        "total_rays": total,
        "fill_fraction": fill,
        "glass_path_mm": float(np.mean(paths)),
        "glass_path_std_mm": float(np.std(paths)),
    }


def _ray_polyline(system: OpticalSystem, result, include_hits: bool = True) -> Optional[dict[str, Any]]:
    if result is None:
        return None
    points = []
    if include_hits:
        for hit in result.hits:
            points.append([float(hit[0]), float(hit[2])])
    points.append([float(result.image[0]), float(system.z_image)])
    return {"points_xz": points, "image": [float(result.image[0]), float(result.image[1])]}


def collect_ghosts(system: OpticalSystem, spectral: SpectralModel) -> tuple[list[dict[str, Any]], Optional[np.ndarray]]:
    direct = system.trace_direct()
    theta = math.radians(float(system.config["field_angle_deg"]))
    if direct is None:
        direct_chief = np.array([system.metrics["efl_mm"] * math.tan(theta), 0.0])
    else:
        direct_chief = direct.image
    surfaces = system.ghost_surface_indices()
    raw: list[dict[str, Any]] = []
    for a_pos, j in enumerate(surfaces):
        for i in surfaces[a_pos + 1 :]:
            bundle = _ghost_bundle(system, j, i, direct_chief)
            if bundle is None:
                continue
            spec = spectral.ghost_spectrum(j, i, bundle["glass_path_mm"], aperture_factor=bundle["fill_fraction"])
            efl = float(system.metrics["efl_mm"])
            size_deg = math.degrees(2.0 * math.atan2(bundle["radius_95_mm"], efl)) if efl > 0 else 0.0
            raw.append(
                {
                    "j": j,
                    "i": i,
                    "pair": f"{j + 1:02d}-{i + 1:02d}",
                    "surface_labels": [system.surfaces[j].index, system.surfaces[i].index],
                    **bundle,
                    **spec,
                    "size_deg": float(size_deg),
                }
            )
    raw.sort(key=lambda g: g["brightness"], reverse=True)
    limit = int(system.config["max_ghosts"])
    kept = raw[:limit]
    for rank, ghost in enumerate(kept, start=1):
        ghost["rank"] = rank
        ghost["id"] = f"G{rank:02d}"
    return kept, direct_chief


def analyze(
    lens: Optional[dict[str, Any]],
    config: Optional[dict[str, Any]],
    out_root: Optional[Path] = None,
    progress: Optional[Callable[[str], None]] = None,
) -> dict[str, Any]:
    from .export import write_export
    from .render import render_layout, render_ghost_sheet, render_sprites

    def note(message: str) -> None:
        if progress is not None:
            progress(message)

    note("Building optical model…")
    norm_lens = normalize_lens(lens)
    public_lens = dict(norm_lens)
    public_lens["glasses"] = {
        name: {"nd": float(glass.nd), "vd": float(glass.vd)} for name, glass in norm_lens["glasses"].items()
    }
    norm_config = normalize_config(config)
    system = OpticalSystem(norm_lens, norm_config)
    spectral = SpectralModel(system)
    note("Tracing ghost bundles…")
    ghosts, direct_chief = collect_ghosts(system, spectral)
    if not ghosts:
        raise LensError(
            "No ghost rays survived. Try a larger aperture (lower f-number), a wider field angle, or fewer clipped apertures."
        )
    out_root = Path(out_root) if out_root is not None else default_export_root()
    run_dir = make_run_dir(out_root, norm_lens["name"])

    note("Rendering sprites…")
    render_sprites(ghosts, run_dir, system, spectral)
    note("Rendering contact sheet…")
    render_ghost_sheet(ghosts, run_dir, norm_lens["name"], system)
    render_ghost_sheet(
        ghosts, run_dir, norm_lens["name"], system, theme="dark", output_name="ghost_sheet_preview.png"
    )
    note("Rendering layout…")
    render_layout(ghosts, run_dir, system)
    render_layout(ghosts, run_dir, system, theme="dark", output_name="layout_preview.png")

    direct = system.trace_direct()
    result: dict[str, Any] = {
        "format": "flaregen/analysis/1",
        "created": datetime.now().isoformat(timespec="seconds"),
        "run_dir": str(run_dir),
        "lens": public_lens,
        "config": norm_config,
        "layout_image": "layout.png",
        "ghost_sheet": "ghost_sheet.png",
        "layout_preview": "layout_preview.png",
        "ghost_sheet_preview": "ghost_sheet_preview.png",
        "metrics": system.metrics,
        "warnings": list(system.warnings),
        "direct_chief_mm": [float(direct_chief[0]), float(direct_chief[1])],
        "direct_image_mm": None if direct is None else [float(direct.image[0]), float(direct.image[1])],
        "ghost_count": len(ghosts),
        "ghosts": ghosts,
        "coating_summary": spectral.coating_summary(),
    }
    note("Writing export pack…")
    paths = write_export(result, run_dir)
    result.update(paths)
    return result
