"""Optional RF-DETR-Seg inference for lens-element diagrams.

The trained checkpoint and rfdetr dependency are optional: importing this
module never imports rfdetr, so the desktop app keeps working without the
segmentation environment installed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional, Sequence

import numpy as np
from PIL import Image, ImageDraw

from .surface_fit import (
    estimate_axis_y_from_surfaces,
    fit_curve_polylines,
    fit_element_surfaces,
    rasterize_fitted_element,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CHECKPOINT = (
    REPO_ROOT
    / "data"
    / "models"
    / "lens-element-seg-rfdetr-small-576"
    / "flaregen_lens_seg_rfdetr_small_576_best.pth"
)
CLASS_NAMES = ["lens_element"]
PALETTE = [
    (255, 179, 92),
    (95, 212, 255),
    (181, 140, 255),
    (91, 214, 160),
    (255, 107, 107),
    (244, 211, 94),
    (126, 217, 87),
    (255, 145, 200),
]


class SegmentationError(RuntimeError):
    """The optional segmentation model could not be loaded or run."""


def _require_rfdetr():
    try:
        from rfdetr import RFDETR
    except ImportError as exc:  # pragma: no cover - depends on optional env
        raise SegmentationError(
            "RF-DETR is not installed in this Python environment. "
            "Install requirements-segmentation.txt (for example in a separate venv) "
            "to run lens-element segmentation."
        ) from exc
    return RFDETR


def default_checkpoint() -> Path:
    return DEFAULT_CHECKPOINT


def load_segmenter(checkpoint: Optional[str | Path] = None):
    """Load a fine-tuned RF-DETR-Seg checkpoint and return the model."""
    path = Path(checkpoint) if checkpoint else DEFAULT_CHECKPOINT
    if not path.is_file():
        raise SegmentationError(
            f"Segmentation checkpoint not found: {path}. "
            "Place flaregen_lens_seg_rfdetr_small_576_best.pth there or pass --checkpoint."
        )
    RFDETR = _require_rfdetr()
    try:
        return RFDETR.from_checkpoint(str(path))
    except Exception as exc:  # pragma: no cover - model/runtime specific
        raise SegmentationError(f"Could not load segmentation checkpoint {path}: {exc}") from exc


def summarize_detections(
    detections: Any,
    *,
    image_path: str | Path,
    checkpoint: str | Path,
    width: int,
    height: int,
    threshold: float,
) -> dict[str, Any]:
    """Convert an RF-DETR/Supervision detections object into plain JSON data."""
    boxes = np.asarray(getattr(detections, "xyxy", np.zeros((0, 4), dtype=float)), dtype=float)
    if boxes.size == 0:
        boxes = np.zeros((0, 4), dtype=float)
    count = len(getattr(detections, "confidence", [])) if hasattr(detections, "confidence") else len(boxes)
    if count == 0 and len(boxes):
        count = len(boxes)
    confidences = np.asarray(getattr(detections, "confidence", np.zeros(count)), dtype=float)
    class_ids = np.asarray(getattr(detections, "class_id", np.zeros(count, dtype=int)), dtype=int)
    data = getattr(detections, "data", {}) or {}
    names = list(data.get("class_name", [])) if "class_name" in data else []
    areas = getattr(detections, "area", None)
    masks = getattr(detections, "mask", None)
    if areas is None and masks is not None:
        areas = [int(np.asarray(mask).sum()) for mask in masks]
    if areas is None:
        areas = [
            int(max(0.0, min(width, float(b[2])) - max(0.0, float(b[0]))) * max(0.0, min(height, float(b[3])) - max(0.0, float(b[1]))))
            for b in boxes[:count]
        ]
    rows = []
    for i in range(min(count, len(boxes))):
        class_name = names[i] if i < len(names) else (
            CLASS_NAMES[int(class_ids[i])] if 0 <= int(class_ids[i]) < len(CLASS_NAMES) else "lens_element"
        )
        rows.append(
            {
                "bbox_xyxy": [round(float(v), 2) for v in boxes[i][:4]],
                "confidence": round(float(confidences[i]), 4) if i < len(confidences) else 0.0,
                "class_id": int(class_ids[i]) if i < len(class_ids) else 0,
                "class_name": str(class_name),
                "area_px": int(areas[i]) if i < len(areas) else 0,
            }
        )
    return {
        "image": str(image_path),
        "checkpoint": str(checkpoint),
        "width": int(width),
        "height": int(height),
        "threshold": float(threshold),
        "count": len(rows),
        "detections": rows,
    }


def _grayscale_for_fit(image_path: str | Path) -> np.ndarray:
    with Image.open(image_path) as img:
        return np.asarray(img.convert("L"), dtype=np.uint8)


def refine_element_masks(
    image_path: str | Path,
    masks: Any,
    *,
    y_axis: float | None = None,
    aspherical: bool | Sequence[bool] = False,
    search_radius: float = 3.0,
    ransac_threshold: float = 0.75,
    min_iou: float = 0.35,
) -> tuple[list[np.ndarray], dict[str, Any]]:
    """Clean each predicted element mask with subpixel edge-centroid fits.

    For every predicted instance mask we locate the left/right bounds on each
    row, centroid the dark anti-aliased ink in the original grayscale image,
    fit a circle centred on the optical axis (plus conic k and r^4 terms when
    the element is marked aspherical), and rasterize the fitted curves.  If a
    fit fails or departs too far from the predicted mask, the original mask is
    kept and the reason is recorded in the returned refinement report.
    """
    if isinstance(masks, np.ndarray) and masks.ndim == 2:
        mask_list = [np.asarray(masks, dtype=bool)]
    elif masks is None:
        mask_list = []
    else:
        mask_list = [np.asarray(mask, dtype=bool) for mask in masks]
    gray = _grayscale_for_fit(image_path)
    height, width = gray.shape
    valid_inputs = [m for m in mask_list if m.shape == (height, width) and m.any()]
    axis_estimated = y_axis is None
    if axis_estimated:
        axis, axis_estimation = estimate_axis_y_from_surfaces(
            gray,
            valid_inputs,
            search_radius=search_radius,
            ransac_threshold=ransac_threshold,
        )
        axis = float(axis)
    else:
        axis = float(y_axis)
        axis_estimation = {"method": "manual", "axis_y_px": axis}
    if isinstance(aspherical, (bool, np.bool_)):
        aspherical_flags = [bool(aspherical)] * len(mask_list)
    else:
        flags = [bool(v) for v in aspherical]
        aspherical_flags = [
            flags[i] if i < len(flags) else False
            for i in range(len(mask_list))
        ]

    refined_masks: list[np.ndarray] = []
    elements: list[dict[str, Any]] = []
    for index, mask in enumerate(mask_list):
        original = mask
        entry: dict[str, Any] = {
            "element_index": index,
            "aspherical": bool(aspherical_flags[index]),
            "used_refined": False,
            "iou_with_input": None,
            "fallback_reason": "",
            "fit": None,
        }
        if mask.shape != (height, width):
            refined_masks.append(original)
            entry["fallback_reason"] = "mask shape does not match image"
            elements.append(entry)
            continue
        if not mask.any():
            refined_masks.append(original)
            entry["fallback_reason"] = "empty mask"
            elements.append(entry)
            continue
        try:
            fit = fit_element_surfaces(
                gray,
                original,
                y_axis=axis,
                aspherical=bool(aspherical_flags[index]),
                search_radius=search_radius,
                ransac_threshold=ransac_threshold,
            )
        except Exception as exc:  # noqa: BLE001 - keep the prediction usable
            refined_masks.append(original)
            entry["fallback_reason"] = f"fit error: {exc}"
            elements.append(entry)
            continue
        entry["fit"] = fit
        if not fit.get("valid"):
            refined_masks.append(original)
            entry["fallback_reason"] = "surface fit failed"
            elements.append(entry)
            continue
        rms_values = [
            float(fit["left"].get("rms_px") or 0.0),
            float(fit["right"].get("rms_px") or 0.0),
        ]
        if any(value > 1.0 for value in rms_values):
            refined_masks.append(original)
            entry["fallback_reason"] = "surface fit RMS above 1 px"
            elements.append(entry)
            continue
        rebuilt = rasterize_fitted_element(fit, (height, width))
        if rebuilt is None:
            refined_masks.append(original)
            entry["fallback_reason"] = "could not rasterize fitted curves"
            elements.append(entry)
            continue
        rebuilt_bool = rebuilt.astype(bool)
        union = float((original | rebuilt_bool).sum())
        iou = float((original & rebuilt_bool).sum()) / union if union > 0 else 0.0
        entry["iou_with_input"] = round(iou, 4)
        if iou < float(min_iou):
            refined_masks.append(original)
            entry["fallback_reason"] = f"fitted mask IoU {iou:.3f} below {min_iou:.2f}"
            elements.append(entry)
            continue
        refined_masks.append(rebuilt_bool)
        entry["used_refined"] = True
        elements.append(entry)

    report = {
        "axis_y_px": axis,
        "axis_estimated": bool(axis_estimated),
        "axis_estimation": axis_estimation,
        "aspherical": [bool(flag) for flag in aspherical_flags],
        "model": "circle_conic_k_r4" if any(aspherical_flags) else "circle",
        "elements": elements,
    }
    return refined_masks, report


def render_overlay(
    image_path: str | Path,
    masks: Any,
    summary: dict[str, Any],
    out_path: str | Path,
    *,
    fits: Sequence[dict[str, Any]] | None = None,
) -> Path:
    """Write a filled-mask + box/confidence overlay with clean fitted curves."""
    base = Image.open(image_path).convert("RGB")
    width, height = base.size
    if masks is not None and len(masks):
        arr = np.asarray(base, dtype=np.float32)
        for i, mask in enumerate(masks):
            m = np.asarray(mask, dtype=bool)
            if m.shape != (height, width):
                continue
            color = PALETTE[i % len(PALETTE)]
            region = arr[m]
            if region.size:
                arr[m] = region * 0.52 + np.asarray(color, dtype=np.float32) * 0.48
        base = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    if fits:
        scale = 2
        layer = Image.new("RGBA", (width * scale, height * scale), (0, 0, 0, 0))
        layer_draw = ImageDraw.Draw(layer)
        for i, entry in enumerate(fits):
            fit = entry.get("fit") if isinstance(entry, dict) else entry
            if not isinstance(fit, dict) or not fit.get("valid"):
                continue
            polylines = fit_curve_polylines(fit)
            if not polylines:
                continue
            color = PALETTE[i % len(PALETTE)]
            for points in polylines.values():
                if len(points) < 2:
                    continue
                xy = [(float(x) * scale, float(y) * scale) for x, y in points]
                layer_draw.line(xy, fill=(*color, 255), width=scale, joint="curve")
        layer = layer.resize((width, height), Image.Resampling.LANCZOS)
        base = Image.alpha_composite(base.convert("RGBA"), layer).convert("RGB")
    draw = ImageDraw.Draw(base)
    for i, det in enumerate(summary.get("detections", [])):
        x1, y1, x2, y2 = det["bbox_xyxy"]
        color = PALETTE[i % len(PALETTE)]
        draw.rectangle([x1, y1, x2, y2], outline=color, width=2)
        label = f"{det['class_name']} {det['confidence']:.2f}"
        tx, ty = x1 + 2, max(0.0, y1 - 14)
        try:
            box = draw.textbbox((tx, ty), label)
            draw.rectangle(box, fill=(8, 9, 10))
        except Exception:
            pass
        draw.text((tx, ty), label, fill=color)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.suffix.lower() in (".jpg", ".jpeg"):
        base.save(out, quality=92)
    else:
        base.save(out)
    return out


def predict_image(
    model: Any,
    image_path: str | Path,
    *,
    checkpoint: str | Path,
    threshold: float = 0.3,
):
    """Run prediction and return (summary, masks)."""
    path = Path(image_path)
    if not path.is_file():
        raise SegmentationError(f"Image not found: {path}")
    with Image.open(path) as img:
        width, height = img.size
    detections = model.predict(str(path), threshold=float(threshold))
    summary = summarize_detections(
        detections,
        image_path=path,
        checkpoint=checkpoint,
        width=width,
        height=height,
        threshold=threshold,
    )
    masks = getattr(detections, "mask", None)
    return summary, masks
