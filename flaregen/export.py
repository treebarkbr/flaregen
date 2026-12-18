"""Export helpers: JSON, CSV, and a portable ZIP bundle."""

from __future__ import annotations

import csv
import json
import zipfile
from pathlib import Path
from typing import Any


def _json_default(value: Any):
    try:
        import numpy as np

        if isinstance(value, np.floating):
            return float(value)
        if isinstance(value, np.integer):
            return int(value)
        if isinstance(value, np.ndarray):
            return value.tolist()
    except Exception:
        pass
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def ghost_public(ghost: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": ghost["id"],
        "rank": ghost["rank"],
        "pair": ghost["pair"],
        "surface_indices": [ghost["j"] + 1, ghost["i"] + 1],
        "s": round(float(ghost["s"]), 6),
        "s_y": round(float(ghost["s_y"]), 6),
        "centroid_mm": [round(float(v), 6) for v in ghost["centroid"]],
        "rms_radius_mm": round(float(ghost["rms_radius_mm"]), 6),
        "radius_95_mm": round(float(ghost["radius_95_mm"]), 6),
        "size_deg": round(float(ghost["size_deg"]), 6),
        "brightness": round(float(ghost["brightness"]), 6),
        "tint": [round(float(v), 6) for v in ghost["tint"]],
        "tint_linear": [round(float(v), 6) for v in ghost["tint_linear"]],
        "tint_hex": ghost["tint_hex"],
        "glass_path_mm": round(float(ghost["glass_path_mm"]), 4),
        "fill_fraction": round(float(ghost["fill_fraction"]), 4),
        "valid_rays": int(ghost["valid_rays"]),
        "total_rays": int(ghost["total_rays"]),
        "sprite": ghost["sprite"],
        "render_model": ghost.get("render_model", ""),
        "caustic_contrast": round(float(ghost.get("caustic_contrast", 0.0)), 4),
        "caustic_fill": round(float(ghost.get("caustic_fill", ghost.get("fill_fraction", 0.0))), 4),
        "sprite_extent_mm": round(float(ghost.get("sprite_extent_mm", 0.0)), 6),
        "dispersion": ghost.get("dispersion", {}),
    }


def make_ghosts_document(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "format": "flaregen/ghosts/1",
        "lens": result["lens"]["name"],
        "field_angle_deg": result["config"]["field_angle_deg"],
        "f_number": result["config"]["f_number"],
        "chromatic_aberration": result["config"].get("chromatic_aberration", True),
        "direct_image_mm": result["direct_image_mm"],
        "ghosts": [ghost_public(g) for g in result["ghosts"]],
    }


def write_export(result: dict[str, Any], run_dir: Path) -> dict[str, Any]:
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    ghosts_doc = make_ghosts_document(result)
    (run_dir / "ghosts.json").write_text(json.dumps(ghosts_doc, indent=2, ensure_ascii=False), encoding="utf-8")

    analysis_doc = dict(result)
    analysis_doc["run_dir"] = "."
    (run_dir / "analysis.json").write_text(
        json.dumps(analysis_doc, indent=2, ensure_ascii=False, default=_json_default), encoding="utf-8"
    )

    with (run_dir / "ghosts.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "pair", "s", "size_deg", "brightness", "tint_hex", "tint_r", "tint_g", "tint_b", "sprite"])
        for ghost in ghosts_doc["ghosts"]:
            writer.writerow(
                [
                    ghost["id"],
                    ghost["pair"],
                    ghost["s"],
                    ghost["size_deg"],
                    ghost["brightness"],
                    ghost["tint_hex"],
                    *ghost["tint"],
                    ghost["sprite"],
                ]
            )

    zip_path = run_dir.parent / f"{run_dir.name}.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(run_dir.rglob("*")):
            if path.is_file():
                archive.write(path, arcname=f"{run_dir.name}/{path.relative_to(run_dir).as_posix()}")
    return {
        "layout_image": "layout.png",
        "ghost_sheet": "ghost_sheet.png",
        "ghosts_json": "ghosts.json",
        "analysis_json": "analysis.json",
        "ghosts_csv": "ghosts.csv",
        "zip_path": str(zip_path),
    }
