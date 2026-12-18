#!/usr/bin/env python3
"""Build an auto-labeled lens-element segmentation dataset from OpticalBench.

The pipeline projects each element's spherical surfaces onto the calibrated
patent figure, rasterizes one mask per lens element, scores outline alignment
against drawing ink, and emits COCO instance-segmentation splits ready for
RF-DETR-Seg.  OpticalBench images are cached locally and are not redistributed
by this repository; review OpticalBench's terms before publishing a dataset.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
from typing import Any

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from flaregen.opticalbench import (  # noqa: E402
    DATA_URL,
    USER_AGENT,
    OpticalBenchError,
    convert_parsed,
    index_entries,
    parse_text,
)
from flaregen.surface_fit import (  # noqa: E402
    fit_curve_polylines,
    fit_element_surfaces,
    fitted_element_polygon,
    rasterize_fitted_element,
)

CLASS_NAME = "lens_element"
CATEGORY_ID = 1
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg")
CURVE_SAMPLES = 64


# ----------------------------------------------------------------- geometry


def element_surface_groups(lens: dict[str, Any]) -> list[dict[str, Any]]:
    """Return contiguously glass-filled surface runs (cemented groups merged)."""
    surfaces = lens.get("surfaces") or []
    groups: list[dict[str, Any]] = []
    current: list[int] = []

    def flush() -> None:
        nonlocal current
        if not current:
            return
        start, end = current[0], current[-1]
        if end + 1 >= len(surfaces):
            current = []
            return
        boundary = surfaces[start : end + 2]
        flat = all(s.get("radius") is None for s in boundary)
        groups.append(
            {
                "surface_start": start,
                "surface_end": end,
                "boundary_indices": list(range(start, end + 2)),
                "is_flat": flat,
            }
        )
        current = []

    for index, surface in enumerate(surfaces):
        glass = str(surface.get("glass") or "").strip().upper()
        if surface.get("is_stop") or glass in ("", "AIR"):
            flush()
        else:
            current.append(index)
    flush()
    return groups


def surface_z_positions(lens: dict[str, Any]) -> list[float]:
    z = 0.0
    positions: list[float] = []
    for surface in lens.get("surfaces") or []:
        positions.append(z)
        z += float(surface.get("thickness", 0.0) or 0.0)
    return positions


def sag_mm(vertex_z: float, radius: float | None, y_mm: np.ndarray) -> np.ndarray:
    """Vertex-referenced spherical sag using FlareGen's sign convention."""
    y = np.asarray(y_mm, dtype=float)
    if radius is None or radius == 0.0:
        return np.full_like(y, vertex_z)
    r = float(radius)
    radicand = np.maximum(r * r - y * y, 0.0)
    return vertex_z + np.sign(r) * (abs(r) - np.sqrt(radicand))


def element_band_polygons_px(
    lens: dict[str, Any],
    z_positions: list[float],
    group: dict[str, Any],
    origin_x: float,
    origin_y: float,
    ppmm: float,
) -> tuple[list[np.ndarray], float]:
    surfaces = lens["surfaces"]
    boundary = group["boundary_indices"]
    heights = [float(surfaces[i]["semi_diameter"]) for i in boundary]
    edge_h = min(heights) if heights else 0.0
    for i in boundary:
        radius = surfaces[i].get("radius")
        if radius is not None and abs(float(radius)) > 0.0:
            edge_h = min(edge_h, 0.97 * abs(float(radius)))
    if edge_h <= 0.0:
        return [], 0.0
    ys = np.linspace(-edge_h, edge_h, CURVE_SAMPLES)
    ys_rev = ys[::-1]
    bands: list[np.ndarray] = []
    for k in range(group["surface_start"], group["surface_end"] + 1):
        front_r = surfaces[k].get("radius")
        back_r = surfaces[k + 1].get("radius")
        front_z = sag_mm(z_positions[k], front_r, ys)
        back_z = sag_mm(z_positions[k + 1], back_r, ys_rev)
        front = np.column_stack([origin_x + ppmm * front_z, origin_y + ppmm * ys])
        back = np.column_stack([origin_x + ppmm * back_z, origin_y + ppmm * ys_rev])
        bands.append(np.vstack([front, back]))
    return bands, edge_h


def rasterize_group(
    shape: tuple[int, int],
    bands: list[np.ndarray],
) -> np.ndarray:
    mask = np.zeros(shape, dtype=np.uint8)
    for polygon in bands:
        pts = np.round(polygon).astype(np.int32).reshape((-1, 1, 2))
        cv2.fillPoly(mask, [pts], 1)
    return mask


def outlines_from_mask(mask: np.ndarray) -> list[np.ndarray]:
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    out: list[np.ndarray] = []
    for contour in contours:
        if len(contour) < 3:
            continue
        if cv2.contourArea(contour) < 8.0:
            continue
        approx = cv2.approxPolyDP(contour, 1.0, True)
        if len(approx) >= 3:
            out.append(approx.reshape((-1, 2)).astype(float))
    return out


# ------------------------------------------------------------------- images


def download_image(url: str, destination: Path, timeout: float = 30.0) -> Path:
    if destination.exists() and destination.stat().st_size > 512:
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = response.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise OpticalBenchError(f"Image download failed: {exc}") from exc
    if not payload or payload[:256].lstrip().lower().startswith((b"<!doctype", b"<html")):
        raise OpticalBenchError("Image endpoint returned HTML instead of an image.")
    tmp = destination.with_suffix(destination.suffix + ".tmp")
    tmp.write_bytes(payload)
    tmp.replace(destination)
    return destination


def pick_figure(parsed: dict[str, Any]) -> dict[str, Any] | None:
    for fig in parsed.get("figures") or []:
        source = str(fig.get("source") or "")
        if not source.lower().endswith(IMAGE_EXTENSIONS):
            continue
        if fig.get("origin_x") is None or fig.get("origin_y") is None:
            continue
        ppmm = fig.get("ppmm")
        if ppmm is None or float(ppmm) <= 0.0:
            continue
        return fig
    return None


def figure_url(source: str) -> str:
    # Source paths look like "Data/US002896506_Figure.png"; the HTTP folder is Data/.
    return DATA_URL + urllib.parse.quote(Path(source).name)


# ---------------------------------------------------------------- annotation


def build_entry(
    filename: str,
    title: str,
    text: str,
    raw_dir: Path,
    qa_dir: Path,
    min_edge_hit: float,
    max_ink_inside: float,
) -> dict[str, Any]:
    parsed = parse_text(text, filename)
    converted = convert_parsed(parsed, filename=filename, source_title=title)
    meta = converted["meta"]
    lens = converted["lens"]
    if meta.get("has_asphere"):
        raise OpticalBenchError("aspheric prescription (skipped for spherical mask geometry)")
    groups = [g for g in element_surface_groups(lens) if not g["is_flat"]]
    if not groups:
        raise OpticalBenchError("no curved glass elements found")
    fig = pick_figure(parsed)
    if fig is None:
        raise OpticalBenchError("no calibrated PNG/JPG figure block")

    source_name = Path(str(fig["source"])).name
    image_name = f"{Path(filename).stem}__{source_name}"
    image_path = raw_dir / image_name
    download_image(figure_url(str(fig["source"])), image_path)
    image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
    if image is None:
        raise OpticalBenchError("downloaded figure could not be decoded")
    height, width = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    ink = gray < 200
    dist = cv2.distanceTransform((~ink).astype(np.uint8), cv2.DIST_L2, 3)

    origin_x = float(fig["origin_x"])
    origin_y = float(fig["origin_y"])
    ppmm = float(fig["ppmm"])
    z_positions = surface_z_positions(lens)

    projected_masks: list[np.ndarray] = []
    for group in groups:
        bands, _edge_h = element_band_polygons_px(lens, z_positions, group, origin_x, origin_y, ppmm)
        if not bands:
            continue
        mask = rasterize_group((height, width), bands)
        if int(mask.sum()) < 12:
            continue
        projected_masks.append(mask)
    if not projected_masks:
        raise OpticalBenchError("projected masks are empty or outside the figure")

    element_masks: list[np.ndarray] = []
    element_polygons: list[np.ndarray | None] = []
    surface_fits: list[dict[str, Any]] = []
    fit_fallbacks = 0
    for element_idx, projected_mask in enumerate(projected_masks):
        entry: dict[str, Any] = {
            "element_index": element_idx,
            "used_refined": False,
            "iou_with_projection": None,
            "fallback_reason": "",
            "fit": None,
        }
        try:
            fit = fit_element_surfaces(
                gray,
                projected_mask,
                y_axis=origin_y,
                aspherical=False,
            )
        except Exception as exc:  # noqa: BLE001 - retain the projection if fitting fails
            fit = None
            entry["fallback_reason"] = f"fit error: {exc}"
        entry["fit"] = fit
        refined_mask = None
        refined_polygon = None
        if fit is None:
            pass
        elif not fit.get("valid"):
            entry["fallback_reason"] = "surface fit failed"
        elif any(float(fit[side].get("rms_px") or 0.0) > 1.0 for side in ("left", "right")):
            entry["fallback_reason"] = "surface fit RMS above 1 px"
        else:
            rebuilt = rasterize_fitted_element(fit, (height, width))
            polygon = fitted_element_polygon(fit)
            if rebuilt is None or polygon is None:
                entry["fallback_reason"] = "could not rasterize fitted curves"
            else:
                rebuilt_bool = rebuilt.astype(bool)
                union = float((projected_mask.astype(bool) | rebuilt_bool).sum())
                iou = float((projected_mask.astype(bool) & rebuilt_bool).sum()) / union if union > 0 else 0.0
                entry["iou_with_projection"] = round(iou, 4)
                if iou >= 0.5 and int(rebuilt.sum()) >= 12:
                    refined_mask = rebuilt
                    refined_polygon = polygon
                    entry["used_refined"] = True
                else:
                    entry["fallback_reason"] = f"fitted mask IoU {iou:.3f} below 0.50"
        if refined_mask is None:
            fit_fallbacks += 1
            element_masks.append(projected_mask)
            element_polygons.append(None)
        else:
            element_masks.append(refined_mask.astype(np.uint8))
            element_polygons.append(refined_polygon)
        surface_fits.append(entry)

    all_mask = np.zeros((height, width), dtype=np.uint8)
    for mask in element_masks:
        all_mask |= mask
    if int(all_mask.sum()) < 24:
        raise OpticalBenchError("projected masks are empty or outside the figure")

    contours, _ = cv2.findContours(all_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    boundary_points = np.vstack([c.reshape((-1, 2)) for c in contours if len(c) >= 3]).astype(float) if contours else np.zeros((0, 2))
    if len(boundary_points) == 0:
        raise OpticalBenchError("no outline points were produced")
    in_bounds = (
        (boundary_points[:, 0] >= 0)
        & (boundary_points[:, 0] < width)
        & (boundary_points[:, 1] >= 0)
        & (boundary_points[:, 1] < height)
    )
    inbounds_frac = float(in_bounds.mean())
    pts = boundary_points[in_bounds]
    if len(pts) == 0:
        raise OpticalBenchError("outline lies outside the figure bounds")
    xi = np.clip(np.round(pts[:, 0]).astype(int), 0, width - 1)
    yi = np.clip(np.round(pts[:, 1]).astype(int), 0, height - 1)
    d = dist[yi, xi]
    edge_hit = float((d <= 2.5).mean())
    edge_hit_2px = float((d <= 2.0).mean())
    ink_inside = float(ink[all_mask > 0].mean())
    quality = edge_hit - 0.35 * ink_inside

    accepted = inbounds_frac >= 0.94 and edge_hit >= min_edge_hit and ink_inside <= max_ink_inside

    mask_area_frac = float(all_mask.mean())
    record: dict[str, Any] = {
        "file": filename,
        "title": title,
        "image_file": image_name,
        "image_width": width,
        "image_height": height,
        "figure_source": str(fig["source"]),
        "figure_origin_x": origin_x,
        "figure_origin_y": origin_y,
        "ppmm": ppmm,
        "focal_length_mm": meta.get("focal_length"),
        "f_number": meta.get("f_number"),
        "element_count": len(element_masks),
        "accepted": bool(accepted),
        "qa": {
            "edge_hit_2_5px": round(edge_hit, 4),
            "edge_hit_2px": round(edge_hit_2px, 4),
            "ink_inside": round(ink_inside, 4),
            "quality": round(quality, 4),
            "inbounds": round(inbounds_frac, 4),
            "mask_area_frac": round(mask_area_frac, 5),
            "surface_fitted_elements": int(len(element_masks) - fit_fallbacks),
            "surface_fit_fallbacks": int(fit_fallbacks),
        },
        "warnings": list(converted.get("warnings") or []),
        "surface_fits": surface_fits,
        "lens": lens,
    }
    if fit_fallbacks:
        record["warnings"].append(f"surface fit fallback for {fit_fallbacks} element(s)")

    annotations: list[dict[str, Any]] = []
    for element_idx, (mask, polygon) in enumerate(zip(element_masks, element_polygons)):
        if polygon is not None and np.isfinite(polygon).all() and len(polygon) >= 3:
            poly = np.asarray(polygon, dtype=np.float32)
            area = float(abs(cv2.contourArea(poly)))
            if area >= 8.0:
                x0, y0 = np.min(poly, axis=0)
                x1, y1 = np.max(poly, axis=0)
                x = float(max(0.0, min(width, x0)))
                y = float(max(0.0, min(height, y0)))
                x_end = float(max(0.0, min(width, x1)))
                y_end = float(max(0.0, min(height, y1)))
                annotations.append(
                    {
                        "element_index": element_idx,
                        "segmentation": [[float(v) for v in polygon.reshape(-1)]],
                        "bbox": [x, y, max(0.0, x_end - x), max(0.0, y_end - y)],
                        "area": round(area, 2),
                    }
                )
                continue
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            area = float(cv2.contourArea(contour))
            if len(contour) < 3 or area < 8.0:
                continue
            x, y, bw, bh = cv2.boundingRect(contour)
            approx = cv2.approxPolyDP(contour, 1.0, True).reshape((-1, 2))
            if len(approx) < 3:
                continue
            segmentation = [float(v) for v in approx.reshape(-1)]
            annotations.append(
                {
                    "element_index": element_idx,
                    "segmentation": [segmentation],
                    "bbox": [float(x), float(y), float(bw), float(bh)],
                    "area": round(area, 2),
                }
            )
    record["annotations"] = annotations

    if accepted:
        qa_dir.mkdir(parents=True, exist_ok=True)
        overlay = image.copy()
        rng = random.Random(17)
        for element_idx, mask in enumerate(element_masks):
            color = (int(80 + rng.random() * 175), int(80 + rng.random() * 175), int(80 + rng.random() * 175))
            overlay[mask > 0] = (0.62 * overlay[mask > 0] + 0.38 * np.array(color)).astype(np.uint8)
            fit_entry = surface_fits[element_idx] if element_idx < len(surface_fits) else {}
            curves = fit_curve_polylines(fit_entry["fit"]) if fit_entry.get("used_refined") and fit_entry.get("fit") else None
            if curves:
                for line in curves.values():
                    pts = np.round(line).astype(np.int32).reshape((-1, 1, 2))
                    cv2.polylines(overlay, [pts], False, color, 1, cv2.LINE_AA)
            else:
                cs, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                cv2.drawContours(overlay, cs, -1, color, 1, cv2.LINE_AA)
            moments = cv2.moments(mask)
            if moments["m00"] > 0:
                cx = int(moments["m10"] / moments["m00"])
                cy = int(moments["m01"] / moments["m00"])
                cv2.putText(overlay, str(element_idx + 1), (cx - 4, cy + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 2, cv2.LINE_AA)
                cv2.putText(overlay, str(element_idx + 1), (cx - 4, cy + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1, cv2.LINE_AA)
        qa_path = qa_dir / (Path(filename).stem + "_qa.jpg")
        cv2.imwrite(str(qa_path), overlay, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
        record["qa_overlay"] = str(qa_path.relative_to(qa_dir.parent))
    return record


# ---------------------------------------------------------------- splitting


def patent_key(filename: str) -> str:
    stem = Path(filename).stem
    for marker in ("_Example", "_Fig", "_Tale"):
        if marker in stem:
            return stem.split(marker)[0]
    return stem


def assign_splits(patents: list[str], seed: int, fractions: tuple[float, float, float] = (0.7, 0.15, 0.15)) -> dict[str, list[str]]:
    patents = list(patents)
    random.Random(seed).shuffle(patents)
    n = len(patents)
    splits: dict[str, list[str]] = {"train": [], "valid": [], "test": []}
    if n == 0:
        return splits
    if n == 1:
        splits["train"] = patents
        return splits
    if n == 2:
        splits["train"] = patents[:1]
        splits["valid"] = patents[1:]
        return splits
    n_valid = max(1, int(round(n * fractions[1])))
    n_test = max(1, int(round(n * fractions[2])))
    if n_valid + n_test >= n:
        n_valid, n_test = 1, 1
    n_train = n - n_valid - n_test
    splits["train"] = patents[:n_train]
    splits["valid"] = patents[n_train : n_train + n_valid]
    splits["test"] = patents[n_train + n_valid :]
    return splits


def write_coco_split(
    dataset_root: Path,
    split: str,
    records: list[dict[str, Any]],
    raw_dir: Path,
) -> dict[str, int]:
    split_dir = dataset_root / split
    if split_dir.exists():
        shutil.rmtree(split_dir)
    split_dir.mkdir(parents=True, exist_ok=True)
    images: list[dict[str, Any]] = []
    annotations: list[dict[str, Any]] = []
    ann_id = 1
    for image_id, record in enumerate(records, start=1):
        src = raw_dir / record["image_file"]
        dst = split_dir / record["image_file"]
        try:
            os.link(src, dst)
        except OSError:
            shutil.copy2(src, dst)
        images.append(
            {
                "id": image_id,
                "file_name": record["image_file"],
                "width": int(record["image_width"]),
                "height": int(record["image_height"]),
            }
        )
        for ann in record.get("annotations") or []:
            annotations.append(
                {
                    "id": ann_id,
                    "image_id": image_id,
                    "category_id": CATEGORY_ID,
                    "segmentation": deepcopy(ann["segmentation"]),
                    "area": float(ann["area"]),
                    "bbox": deepcopy(ann["bbox"]),
                    "iscrowd": 0,
                    "attributes": {"element_index": int(ann["element_index"])},
                }
            )
            ann_id += 1
    payload = {
        "info": {
            "description": "FlareGen auto-labeled lens-element masks from OpticalBench patent figures",
            "version": "1.0",
            "source": "OpticalBench (photonstophotos.net) · auto-projected by FlareGen",
        },
        "licenses": [],
        "categories": [{"id": CATEGORY_ID, "name": CLASS_NAME, "supercategory": "lens"}],
        "images": images,
        "annotations": annotations,
    }
    (split_dir / "_annotations.coco.json").write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    return {"images": len(images), "annotations": len(annotations)}


# --------------------------------------------------------------------- CLI


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dataset", default=str(ROOT / "data" / "dataset"), help="output dataset directory")
    parser.add_argument("--source-dir", default="", help="local folder holding OpticalBench .txt files")
    parser.add_argument("--limit", type=int, default=80, help="target number of accepted labeled images")
    parser.add_argument("--max-attempts", type=int, default=260, help="maximum entries inspected")
    parser.add_argument("--min-edge-hit", type=float, default=0.55, help="minimum fraction of predicted outline within 2.5 px of ink")
    parser.add_argument("--max-ink-inside", type=float, default=0.45, help="maximum ink coverage inside the predicted mask")
    parser.add_argument("--seed", type=int, default=42, help="deterministic shuffle / split seed")
    parser.add_argument("--keep-rejected", action="store_true", help="include rejected entries in manifest")
    parser.add_argument("--overwrite", action="store_true", help="clear existing accepted images and QA output")
    return parser.parse_args(argv)


def eligible_entries(source_dir: Path | None) -> list[dict[str, str]]:
    entries = index_entries()
    out: list[dict[str, str]] = []
    for entry in entries:
        path = (source_dir / entry["file"]) if source_dir else None
        if path is not None and not path.exists():
            continue
        out.append(entry)
    return out


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.source_dir:
        os.environ["FLAREGEN_OPTICALBENCH_DIR"] = args.source_dir
    dataset_root = Path(args.dataset).expanduser().resolve()
    raw_dir = dataset_root / "source_images"
    qa_dir = dataset_root / "qa"
    if args.overwrite:
        for folder in (raw_dir, qa_dir, dataset_root / "train", dataset_root / "valid", dataset_root / "test", dataset_root / "images"):
            if folder.exists():
                shutil.rmtree(folder)
    raw_dir.mkdir(parents=True, exist_ok=True)
    dataset_root.mkdir(parents=True, exist_ok=True)

    from flaregen.opticalbench import fetch_text

    entries = index_entries()
    if not entries:
        print("No OpticalBench index available.", file=sys.stderr)
        return 2
    rng = random.Random(args.seed)
    candidates = list(entries)
    rng.shuffle(candidates)

    records: list[dict[str, Any]] = []
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    skip_reasons: dict[str, int] = defaultdict(int)
    attempted = 0
    labels_downloaded = 0

    for entry in candidates:
        if len(accepted) >= args.limit or attempted >= args.max_attempts:
            break
        source_path = (Path(args.source_dir) / entry["file"]) if args.source_dir else None
        if source_path is not None and not source_path.exists():
            continue
        attempted += 1
        try:
            if source_path is not None:
                text = source_path.read_text(encoding="utf-8", errors="replace")
            else:
                text = fetch_text(entry["file"])
            # Cheap pre-check avoids downloading figures for unsupported entries.
            probe = parse_text(text, entry["file"])
            if probe.get("has_asphere"):
                raise OpticalBenchError("aspheric prescription (skipped for spherical mask geometry)")
            convert_parsed(probe, filename=entry["file"], source_title=entry["title"])
            record = build_entry(
                entry["file"],
                entry["title"],
                text,
                raw_dir,
                qa_dir,
                args.min_edge_hit,
                args.max_ink_inside,
            )
            labels_downloaded += 1
            records.append(record)
            if record["accepted"]:
                accepted.append(record)
                print(
                    f"[{len(accepted):3d}/{args.limit}] {entry['file']}  edge={record['qa']['edge_hit_2_5px']:.2f} "
                    f"ink={record['qa']['ink_inside']:.2f} elements={record['element_count']}",
                    flush=True,
                )
            else:
                rejected.append(record)
        except Exception as exc:  # noqa: BLE001
            reason = str(exc) or exc.__class__.__name__
            skip_reasons[reason.split(":")[0][:80]] += 1
            if args.keep_rejected:
                rejected.append({"file": entry["file"], "title": entry["title"], "accepted": False, "error": reason})

    if not accepted:
        print("No accepted labels were produced. Try lowering --min-edge-hit.", file=sys.stderr)
        return 1

    # Copy accepted images to a canonical images/ folder and split by patent family.
    images_dir = dataset_root / "images"
    if images_dir.exists():
        shutil.rmtree(images_dir)
    images_dir.mkdir(parents=True, exist_ok=True)
    for record in accepted:
        src = raw_dir / record["image_file"]
        dst = images_dir / record["image_file"]
        try:
            os.link(src, dst)
        except OSError:
            shutil.copy2(src, dst)

    by_patent: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in accepted:
        by_patent[patent_key(record["file"])].append(record)
    splits = assign_splits(sorted(by_patent), seed=args.seed)
    split_stats: dict[str, Any] = {}
    for split, patents in splits.items():
        split_records = [record for patent in patents for record in by_patent[patent]]
        stats = write_coco_split(dataset_root, split, split_records, raw_dir)
        stats["patents"] = len(patents)
        split_stats[split] = stats

    # Remove predecessor QA/manifest artifacts from older runs.
    old_manifest = dataset_root / "dataset_manifest.json"
    if old_manifest.exists():
        old_manifest.unlink()

    manifest = {
        "generator": "scripts/build_dataset.py",
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "class_name": CLASS_NAME,
        "category_id": CATEGORY_ID,
        "source": "OpticalBench (https://photonstophotos.net/GeneralTopics/Lenses/OpticalBench/)",
        "license_note": "Auto-labeled derivative of third-party patent figures; confirm OpticalBench/patent-figure reuse terms before redistribution.",
        "selection": {
            "seed": args.seed,
            "target": args.limit,
            "attempted": attempted,
            "figures_downloaded_this_run": labels_downloaded,
            "accepted": len(accepted),
            "rejected": len(rejected),
            "min_edge_hit": args.min_edge_hit,
            "max_ink_inside": args.max_ink_inside,
            "aspherics": "excluded (spherical-base mask geometry only)",
            "surface_fit": "subpixel edge centroiding + RANSAC/least-squares circle on the optical axis; masks rebuilt from fitted curves when IoU >= 0.50",
            "cover_glass": "flat plane-parallel groups excluded; curved elements only",
            "cemented_groups": "contiguous glass surface runs are labeled as one element",
            "splits": "grouped by patent family",
        },
        "split_stats": split_stats,
        "skip_reasons": dict(sorted(skip_reasons.items(), key=lambda kv: (-kv[1], kv[0]))),
        "accepted": [
            {
                key: value
                for key, value in record.items()
                if key not in ("lens", "annotations")
            }
            for record in accepted
        ],
        "rejected": rejected if args.keep_rejected else [],
    }
    manifest_path = dataset_root / "dataset_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    print("\nAccepted:", len(accepted), "across", len(by_patent), "patents")
    print("Splits:", json.dumps(split_stats))
    print("Skipped:", dict(manifest["skip_reasons"]))
    print("Dataset:", dataset_root)
    print("COCO splits: train/valid/test each contain _annotations.coco.json")
    print(f"Manifest: {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
