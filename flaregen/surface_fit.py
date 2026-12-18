"""Subpixel surface-edge extraction and robust optical surface fitting.

Each lens-element mask contributes two surfaces: the left and right mask bounds.
On every row we locate those bounds, search the original grayscale image in a
small band around each bound, and compute the darkness-weighted centroid of the
anti-aliased ink.  The resulting subpixel ``(x, y)`` points are fitted with a
RANSAC-seeded circle whose centre is constrained to the optical axis
``y = y_axis``::

    (x - x_c)^2 + (y - y_axis)^2 = R^2

For elements marked aspherical the model is extended with a conic constant
``k`` and a fourth-order radial term (``a4 * h^4``), using the standard
aspheric sag measured from the vertex ``x_v = x_c - R_signed``::

    x = x_v + c*h^2 / (1 + sqrt(1 - (1+k)*c^2*h^2)) + a4*h^4
    h = y - y_axis, c = 1 / R_signed

The initial circle is fitted with least_squares on orthogonal radial residuals;
the aspheric refinement uses least_squares on horizontal (x) residuals.
"""

from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np
from scipy.optimize import least_squares

DEFAULT_SEARCH_RADIUS_PX = 3.0
DEFAULT_RANSAC_THRESHOLD_PX = 0.75
DEFAULT_RANSAC_ITERATIONS = 400
DEFAULT_MIN_INLIERS = 8
DEFAULT_MIN_INLIER_RATIO = 0.25


def _empty_points() -> dict[str, np.ndarray]:
    return {
        "left": np.zeros((0, 2), dtype=float),
        "right": np.zeros((0, 2), dtype=float),
    }


def _grayscale_array(gray: np.ndarray) -> np.ndarray:
    arr = np.asarray(gray)
    if arr.ndim == 3:
        if arr.shape[2] >= 3:
            arr = 0.114 * arr[..., 0] + 0.587 * arr[..., 1] + 0.299 * arr[..., 2]
        elif arr.shape[2] == 1:
            arr = arr[..., 0]
        else:
            raise ValueError("grayscale image must have 1, 3 or 4 channels")
    if arr.ndim != 2:
        raise ValueError("grayscale image must be a 2-D array")
    return arr.astype(np.float32, copy=False)


def estimate_axis_y(masks: Sequence[np.ndarray] | np.ndarray, image_shape: tuple[int, int] | None = None) -> float:
    """Estimate the horizontal optical-axis row from element masks.

    Lens elements are centred on the optical axis, so the median of the mask
    vertical bounding-box centres is a robust estimate.  ``image_shape`` is
    used only as the fallback when no non-empty mask is available.
    """
    if isinstance(masks, np.ndarray) and masks.ndim == 2:
        mask_list = [masks]
    else:
        mask_list = list(masks)
    centres: list[float] = []
    weights: list[float] = []
    for mask in mask_list:
        m = np.asarray(mask, dtype=bool)
        if m.ndim != 2 or not m.any():
            continue
        rows = np.flatnonzero(m.any(axis=1))
        if rows.size == 0:
            continue
        top, bottom = float(rows[0]), float(rows[-1])
        centres.append((top + bottom) / 2.0)
        weights.append(bottom - top + 1.0)
    if not centres:
        return float(image_shape[0]) / 2.0 if image_shape is not None else 0.0
    order = np.argsort(centres)
    sorted_c = np.asarray(centres, dtype=float)[order]
    sorted_w = np.asarray(weights, dtype=float)[order]
    cumulative = np.cumsum(sorted_w)
    cutoff = cumulative[-1] / 2.0
    idx = int(np.searchsorted(cumulative, cutoff, side="left"))
    idx = min(idx, len(sorted_c) - 1)
    return float(sorted_c[idx])


def _fit_free_circle(
    points: np.ndarray,
    *,
    ransac_threshold: float = DEFAULT_RANSAC_THRESHOLD_PX,
    iterations: int = DEFAULT_RANSAC_ITERATIONS,
    min_inliers: int = DEFAULT_MIN_INLIERS,
    seed: int = 0,
) -> dict[str, Any]:
    """Preliminary unconstrained circle fit used only to estimate the axis row."""
    pts = np.asarray(points, dtype=float).reshape((-1, 2))
    n_points = int(len(pts))
    empty = {"valid": False, "x_c_px": None, "y_axis_px": None, "radius_px": None, "rms_px": None, "n_inliers": 0, "inlier_ratio": 0.0}
    if n_points < max(6, int(min_inliers)) or not np.isfinite(pts).all():
        return empty
    x = pts[:, 0]
    y = pts[:, 1]
    threshold = float(ransac_threshold)
    rng = np.random.default_rng(int(seed) + 104729)
    triples = rng.integers(0, n_points, size=(max(1, int(iterations)), 3))
    i, j, k = triples[:, 0], triples[:, 1], triples[:, 2]
    x1, y1 = x[i], y[i]
    x2, y2 = x[j], y[j]
    x3, y3 = x[k], y[k]
    d = 2.0 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    usable = np.abs(d) > 1e-6
    if not usable.any():
        return empty
    x1, y1, x2, y2, x3, y3, d = (arr[usable] for arr in (x1, y1, x2, y2, x3, y3, d))
    s1, s2, s3 = x1 * x1 + y1 * y1, x2 * x2 + y2 * y2, x3 * x3 + y3 * y3
    ux = (s1 * (y2 - y3) + s2 * (y3 - y1) + s3 * (y1 - y2)) / d
    uy = (s1 * (x3 - x2) + s2 * (x1 - x3) + s3 * (x2 - x1)) / d
    r = np.hypot(x1 - ux, y1 - uy)
    finite = np.isfinite(ux) & np.isfinite(uy) & np.isfinite(r) & (r > 1e-6) & (r < 1e12)
    if not finite.any():
        return empty
    ux, uy, r = ux[finite], uy[finite], r[finite]
    residuals = np.abs(np.hypot(x[None, :] - ux[:, None], y[None, :] - uy[:, None]) - r[:, None])
    counts = (residuals <= threshold).sum(axis=1)
    clipped = np.minimum(residuals, threshold).mean(axis=1)
    best = int(np.lexsort((clipped, -counts))[0])
    if int(counts[best]) < int(min_inliers):
        return empty
    mask = residuals[best] <= threshold
    x_c, y_c, radius = float(ux[best]), float(uy[best]), float(r[best])
    for _ in range(2):
        px, py = x[mask], y[mask]
        try:
            result = least_squares(
                lambda q: np.hypot(px - q[0], py - q[1]) - q[2],
                x0=np.array([x_c, y_c, radius]),
                bounds=([-np.inf, -np.inf, 1e-6], [np.inf, np.inf, np.inf]),
                loss="soft_l1",
                f_scale=max(threshold * 0.5, 0.1),
                max_nfev=300,
            )
        except Exception:  # noqa: BLE001
            return empty
        x_c, y_c, radius = (float(v) for v in result.x)
        new_mask = np.abs(np.hypot(x - x_c, y - y_c) - radius) <= threshold
        if int(new_mask.sum()) < int(min_inliers):
            return empty
        if np.array_equal(new_mask, mask):
            mask = new_mask
            break
        mask = new_mask
    res = np.hypot(x[mask] - x_c, y[mask] - y_c) - radius
    return {
        "valid": True,
        "x_c_px": x_c,
        "y_axis_px": y_c,
        "radius_px": radius,
        "rms_px": float(np.sqrt(np.mean(res * res))),
        "n_inliers": int(mask.sum()),
        "inlier_ratio": float(mask.mean()),
    }


def estimate_axis_y_from_surfaces(
    gray: np.ndarray,
    masks: Sequence[np.ndarray] | np.ndarray,
    *,
    search_radius: float = DEFAULT_SEARCH_RADIUS_PX,
    ransac_threshold: float = DEFAULT_RANSAC_THRESHOLD_PX,
    iterations: int = DEFAULT_RANSAC_ITERATIONS,
    min_inliers: int = DEFAULT_MIN_INLIERS,
    seed: int = 0,
) -> tuple[float, dict[str, Any]]:
    """Estimate the optical-axis row using preliminary unconstrained arc fits.

    Mask bounding boxes can be skewed when a predicted mask is clipped or
    over-extended at one end.  The centre row of a circular arc is unaffected
    by that bias, so robustly pooling the y-centres of free circle fits over
    all element surfaces gives a better axis estimate.  Falls back to the mask
    bounding-box estimate when no arc is usable.
    """
    g = _grayscale_array(gray)
    if isinstance(masks, np.ndarray) and masks.ndim == 2:
        mask_list = [masks]
    else:
        mask_list = list(masks)
    height = g.shape[0]
    candidates: list[tuple[float, float, str]] = []
    for idx, mask in enumerate(mask_list):
        m = np.asarray(mask, dtype=bool)
        if m.shape != g.shape or not m.any():
            continue
        pts = extract_edge_points(g, m, search_radius=search_radius)
        for side in ("left", "right"):
            side_pts = pts[side]
            if len(side_pts) < max(6, int(min_inliers)):
                continue
            y_span = float(side_pts[:, 1].max() - side_pts[:, 1].min()) if len(side_pts) else 0.0
            fit = _fit_free_circle(
                side_pts,
                ransac_threshold=ransac_threshold,
                iterations=iterations,
                min_inliers=min_inliers,
                seed=seed + idx * 2,
            )
            if not fit["valid"] or fit["rms_px"] is None or float(fit["rms_px"]) > 1.0:
                continue
            if float(fit["inlier_ratio"]) < 0.25:
                continue
            if float(fit["radius_px"]) > max(100.0 * max(y_span, 1.0), 100.0 * height):
                continue
            y_c = float(fit["y_axis_px"])
            if not (0.0 <= y_c <= height - 1.0):
                continue
            candidates.append((y_c, float(fit["n_inliers"]), f"element_{idx}_{side}"))

    fallback = float(estimate_axis_y(mask_list, image_shape=g.shape))
    info: dict[str, Any] = {
        "method": "mask_bbox",
        "candidates": [{"source": source, "y_px": value, "weight": weight} for value, weight, source in candidates],
    }
    if len(candidates) < 2:
        info["axis_y_px"] = fallback
        return fallback, info

    values = np.asarray([c[0] for c in candidates], dtype=float)
    weights = np.asarray([c[1] for c in candidates], dtype=float)
    median = float(np.median(values))
    mad = float(np.median(np.abs(values - median)))
    cutoff = max(6.0, 3.0 * 1.4826 * mad)
    keep = np.abs(values - median) <= cutoff
    if not keep.any():
        info["axis_y_px"] = fallback
        return fallback, info
    values = values[keep]
    weights = weights[keep]
    order = np.argsort(values)
    values = values[order]
    weights = weights[order]
    cumulative = np.cumsum(weights)
    idx = int(np.searchsorted(cumulative, cumulative[-1] / 2.0, side="left"))
    axis = float(values[min(idx, len(values) - 1)])
    info["method"] = "surface_arc_fits"
    info["axis_y_px"] = axis
    info["used_candidates"] = int(len(values))
    return axis, info


def extract_edge_points(
    gray: np.ndarray,
    mask: np.ndarray,
    *,
    search_radius: float = DEFAULT_SEARCH_RADIUS_PX,
    min_row_width: int = 3,
    min_alpha: float = 0.05,
) -> dict[str, np.ndarray]:
    """Return left/right subpixel edge-point arrays ``Nx2`` as ``(x, y)``.

    For each row crossing the mask, the darkness alpha of pixels within
    ``search_radius`` pixels of the left/right mask bound is computed against
    the image paper level and ink level.  The row's edge is the alpha-weighted
    centre of mass, which resolves anti-aliased edges to subpixel precision.
    Rows with no dark pixels are skipped.
    """
    g = _grayscale_array(gray)
    m = np.asarray(mask, dtype=bool)
    if m.shape != g.shape:
        raise ValueError(f"mask shape {m.shape} does not match grayscale shape {g.shape}")
    if search_radius < 0 or not np.isfinite(search_radius):
        raise ValueError("search_radius must be a finite non-negative number")
    if not m.any():
        return _empty_points()

    paper = float(np.percentile(g, 95.0))
    dark = g[g < paper - 10.0]
    if dark.size < 8 or paper <= 0.0:
        return _empty_points()
    ink_level = float(np.percentile(dark, 2.0))
    contrast = max(paper - ink_level, 0.0)
    if contrast < 20.0:
        return _empty_points()
    alpha = np.clip((paper - g) / contrast, 0.0, 1.0)
    alpha[alpha < float(min_alpha)] = 0.0

    height, width = g.shape
    radius_int = int(math.ceil(float(search_radius)))
    left_pts: list[tuple[float, float]] = []
    right_pts: list[tuple[float, float]] = []

    for y in np.flatnonzero(m.any(axis=1)):
        cols = np.flatnonzero(m[y])
        if cols.size == 0:
            continue
        left_bound = int(cols[0])
        right_bound = int(cols[-1])
        if right_bound - left_bound + 1 < int(min_row_width):
            continue

        for bound, bucket in ((left_bound, left_pts), (right_bound, right_pts)):
            lo = max(0, bound - radius_int)
            hi = min(width, bound + radius_int + 1)
            weights = alpha[y, lo:hi]
            total = float(weights.sum())
            if total <= 1e-6:
                continue
            xs = np.arange(lo, hi, dtype=float)
            x_centroid = float(np.dot(weights, xs) / total)
            bucket.append((x_centroid, float(y)))

    return {
        "left": np.asarray(left_pts, dtype=float).reshape((-1, 2)),
        "right": np.asarray(right_pts, dtype=float).reshape((-1, 2)),
    }


def _invalid_fit(
    side: str,
    y_axis: float,
    model: str,
    reason: str,
    n_points: int,
) -> dict[str, Any]:
    return {
        "valid": False,
        "reason": reason,
        "side": side,
        "model": model,
        "x_c_px": None,
        "radius_px": None,
        "signed_radius_px": None,
        "vertex_x_px": None,
        "branch": None,
        "y_axis_px": float(y_axis),
        "conic_k": 0.0,
        "r4_coefficient_px_inv3": 0.0,
        "n_points": int(n_points),
        "n_inliers": 0,
        "inlier_ratio": 0.0,
        "rms_px": None,
        "median_abs_px": None,
        "max_abs_px": None,
        "ransac_threshold_px": DEFAULT_RANSAC_THRESHOLD_PX,
    }


def _fit_metrics(residual: np.ndarray) -> dict[str, float | None]:
    res = np.asarray(residual, dtype=float)
    if res.size == 0 or not np.isfinite(res).all():
        return {"rms_px": None, "median_abs_px": None, "max_abs_px": None}
    return {
        "rms_px": float(np.sqrt(np.mean(res * res))),
        "median_abs_px": float(np.median(np.abs(res))),
        "max_abs_px": float(np.max(np.abs(res))),
    }


def _circle_residual(x: np.ndarray, dy: np.ndarray, x_c: float, radius: float) -> np.ndarray:
    return np.hypot(x - x_c, dy) - radius


def fit_circle_axis(
    points: np.ndarray,
    y_axis: float,
    *,
    side: str = "left",
    ransac_threshold: float = DEFAULT_RANSAC_THRESHOLD_PX,
    iterations: int = DEFAULT_RANSAC_ITERATIONS,
    min_inliers: int = DEFAULT_MIN_INLIERS,
    min_inlier_ratio: float = DEFAULT_MIN_INLIER_RATIO,
    seed: int = 0,
) -> dict[str, Any]:
    """Fit ``(x - x_c)^2 + (y - y_axis)^2 = R^2`` with RANSAC + least_squares.

    Parameters are only ``x_c`` and the (positive) radius ``R``; the centre is
    fixed to the horizontal optical axis ``y = y_axis``.  A two-point minimal
    solver supplies RANSAC hypotheses, then ``scipy.optimize.least_squares``
    refines the inliers using orthogonal radial residuals.
    """
    pts = np.asarray(points, dtype=float).reshape((-1, 2))
    n_points = int(len(pts))
    invalid = _invalid_fit(side, y_axis, "circle", "not enough points", n_points)
    invalid["ransac_threshold_px"] = float(ransac_threshold)
    if n_points < max(3, int(min_inliers)):
        return invalid
    if not np.isfinite(pts).all():
        pts = pts[np.isfinite(pts).all(axis=1)]
        n_points = int(len(pts))
        invalid = _invalid_fit(side, y_axis, "circle", "not enough finite points", n_points)
        invalid["ransac_threshold_px"] = float(ransac_threshold)
        if n_points < max(3, int(min_inliers)):
            return invalid
    threshold = float(ransac_threshold)
    if not np.isfinite(threshold) or threshold <= 0.0:
        raise ValueError("ransac_threshold must be positive")
    iterations = max(1, int(iterations))
    y_axis = float(y_axis)
    x = pts[:, 0]
    dy = pts[:, 1] - y_axis
    required = max(int(min_inliers), int(math.ceil(float(min_inlier_ratio) * n_points)))

    rng = np.random.default_rng(int(seed))
    i_idx = rng.integers(0, n_points, size=iterations)
    j_idx = rng.integers(0, n_points, size=iterations)
    x_i, x_j = x[i_idx], x[j_idx]
    dy_i, dy_j = dy[i_idx], dy[j_idx]
    dx = x_i - x_j
    usable = np.abs(dx) > 1e-7
    if not usable.any():
        return _invalid_fit(side, y_axis, "circle", "degenerate RANSAC samples", n_points)

    x_i, x_j = x_i[usable], x_j[usable]
    dy_i, dy_j = dy_i[usable], dy_j[usable]
    dx = dx[usable]
    x_c_candidates = ((x_i * x_i - x_j * x_j) + (dy_i * dy_i - dy_j * dy_j)) / (2.0 * dx)
    b_candidates = 2.0 * x_i * x_c_candidates - (x_i * x_i + dy_i * dy_i)
    r2_candidates = x_c_candidates * x_c_candidates - b_candidates
    good = np.isfinite(r2_candidates) & (r2_candidates > 1e-9)
    if not good.any():
        return _invalid_fit(side, y_axis, "circle", "no valid RANSAC hypotheses", n_points)
    x_c_candidates = x_c_candidates[good]
    r_candidates = np.sqrt(r2_candidates[good])
    finite = np.isfinite(r_candidates) & (r_candidates < 1e12) & (np.abs(x_c_candidates) < 1e12)
    if not finite.any():
        return _invalid_fit(side, y_axis, "circle", "no finite RANSAC hypotheses", n_points)
    x_c_candidates = x_c_candidates[finite]
    r_candidates = r_candidates[finite]

    residuals = np.abs(np.hypot(x[None, :] - x_c_candidates[:, None], dy[None, :]) - r_candidates[:, None])
    inlier_counts = (residuals <= threshold).sum(axis=1)
    clipped_loss = np.minimum(residuals, threshold).mean(axis=1)
    best = int(np.lexsort((clipped_loss, -inlier_counts))[0])
    if int(inlier_counts[best]) < required:
        return _invalid_fit(
            side,
            y_axis,
            "circle",
            f"too few RANSAC inliers ({int(inlier_counts[best])} < {required})",
            n_points,
        )

    x_c = float(x_c_candidates[best])
    radius = float(r_candidates[best])
    mask = residuals[best] <= threshold

    def refine(fit_mask: np.ndarray, start: tuple[float, float]) -> tuple[float, float, np.ndarray]:
        px = x[fit_mask]
        pdy = dy[fit_mask]
        result = least_squares(
            lambda p: _circle_residual(px, pdy, float(p[0]), float(p[1])),
            x0=np.asarray(start, dtype=float),
            bounds=([-np.inf, 1e-6], [np.inf, np.inf]),
            loss="linear",
            xtol=1e-12,
            ftol=1e-12,
            gtol=1e-12,
            max_nfev=400,
        )
        return float(result.x[0]), float(result.x[1]), result

    x_c, radius, _result = refine(mask, (x_c, radius))
    new_mask = np.abs(_circle_residual(x, dy, x_c, radius)) <= threshold
    if int(new_mask.sum()) >= required and not np.array_equal(new_mask, mask):
        x_c, radius, _result = refine(new_mask, (x_c, radius))
        mask = new_mask
    if not (math.isfinite(x_c) and math.isfinite(radius) and radius > 0.0):
        return _invalid_fit(side, y_axis, "circle", "non-finite least-squares result", n_points)

    signed_radius = radius if float(np.median(x[mask] - x_c)) <= 0.0 else -radius
    branch = "left" if signed_radius > 0.0 else "right"
    vertex_x = x_c - signed_radius
    final_residual = _circle_residual(x[mask], dy[mask], x_c, radius)
    fit = {
        "valid": True,
        "reason": "",
        "side": side,
        "model": "circle",
        "x_c_px": x_c,
        "radius_px": radius,
        "signed_radius_px": signed_radius,
        "vertex_x_px": vertex_x,
        "branch": branch,
        "y_axis_px": y_axis,
        "conic_k": 0.0,
        "r4_coefficient_px_inv3": 0.0,
        "n_points": n_points,
        "n_inliers": int(mask.sum()),
        "inlier_ratio": float(mask.mean()),
        "ransac_threshold_px": threshold,
    }
    fit.update(_fit_metrics(final_residual))
    return fit


def _asphere_x(
    p: np.ndarray,
    h: np.ndarray,
    y_axis: float,
    branch: str,
    h_scale: float,
) -> np.ndarray:
    x_c, radius, conic_k, b4 = (float(p[0]), float(p[1]), float(p[2]), float(p[3]))
    signed_radius = radius if branch == "left" else -radius
    x_vertex = x_c - signed_radius
    c = 1.0 / signed_radius
    ch = c * h
    radicand = 1.0 - (1.0 + conic_k) * ch * ch
    sag = (c * h * h) / (1.0 + np.sqrt(np.maximum(radicand, 1e-12)))
    a4 = b4 / (h_scale ** 4)
    return x_vertex + sag + a4 * (h ** 4)


def fit_asphere_axis(
    points: np.ndarray,
    y_axis: float,
    initial_circle: dict[str, Any],
    *,
    side: str = "left",
    ransac_threshold: float = DEFAULT_RANSAC_THRESHOLD_PX,
    min_inliers: int = DEFAULT_MIN_INLIERS,
) -> dict[str, Any]:
    """Fit conic ``k`` and ``a4*h^4`` starting from a valid circle fit."""
    pts = np.asarray(points, dtype=float).reshape((-1, 2))
    n_points = int(len(pts))
    if not initial_circle.get("valid"):
        return _invalid_fit(side, y_axis, "asphere", "initial circle fit failed", n_points)
    x = pts[:, 0]
    h = pts[:, 1] - float(y_axis)
    x_c0 = float(initial_circle["x_c_px"])
    radius0 = float(initial_circle["radius_px"])
    branch = str(initial_circle["branch"])
    threshold = float(ransac_threshold)

    circle_mask = np.abs(_circle_residual(x, h, x_c0, radius0)) <= threshold
    if int(circle_mask.sum()) < max(3, int(min_inliers)):
        invalid = _invalid_fit(side, y_axis, "asphere", "too few circle inliers for aspheric fit", n_points)
        invalid["ransac_threshold_px"] = threshold
        return invalid

    h_scale = max(float(np.max(np.abs(h[circle_mask]))), 1.0)
    x_fit = x[circle_mask]
    h_fit = h[circle_mask]
    span = max(h_scale, 1.0)
    lower = np.array([
        x_c0 - max(10.0 * span, radius0),
        max(1e-3, 0.1 * radius0),
        -50.0,
        -100.0,
    ])
    upper = np.array([
        x_c0 + max(10.0 * span, radius0),
        max(radius0 * 10.0, 10.0),
        50.0,
        100.0,
    ])
    x0 = np.array([x_c0, radius0, 0.0, 0.0], dtype=float)
    x0 = np.clip(x0, lower + 1e-9, upper - 1e-9)

    def residual(p: np.ndarray) -> np.ndarray:
        return _asphere_x(p, h_fit, y_axis, branch, h_scale) - x_fit

    try:
        result = least_squares(
            residual,
            x0=x0,
            bounds=(lower, upper),
            loss="soft_l1",
            f_scale=max(threshold * 0.5, 0.1),
            x_scale="jac",
            xtol=1e-11,
            ftol=1e-11,
            gtol=1e-11,
            max_nfev=3000,
        )
    except Exception as exc:  # noqa: BLE001 - optional numerical fit
        invalid = _invalid_fit(side, y_axis, "asphere", f"least-squares error: {exc}", n_points)
        invalid["ransac_threshold_px"] = threshold
        return invalid
    p = np.asarray(result.x, dtype=float)
    if not np.isfinite(p).all():
        invalid = _invalid_fit(side, y_axis, "asphere", "non-finite least-squares result", n_points)
        invalid["ransac_threshold_px"] = threshold
        return invalid

    x_c, radius, conic_k, b4 = (float(p[0]), float(p[1]), float(p[2]), float(p[3]))
    a4 = b4 / (h_scale ** 4)
    signed_radius = radius if branch == "left" else -radius
    vertex_x = x_c - signed_radius
    final_residual = residual(p)
    fit = {
        "valid": True,
        "reason": "",
        "side": side,
        "model": "asphere",
        "x_c_px": x_c,
        "radius_px": radius,
        "signed_radius_px": signed_radius,
        "vertex_x_px": vertex_x,
        "branch": branch,
        "y_axis_px": float(y_axis),
        "conic_k": conic_k,
        "r4_coefficient_px_inv3": float(a4),
        "n_points": n_points,
        "n_inliers": int(circle_mask.sum()),
        "inlier_ratio": float(circle_mask.mean()),
        "ransac_threshold_px": threshold,
    }
    fit.update(_fit_metrics(final_residual))
    return fit


def fit_surface(
    points: np.ndarray,
    y_axis: float,
    *,
    side: str = "left",
    aspherical: bool = False,
    ransac_threshold: float = DEFAULT_RANSAC_THRESHOLD_PX,
    iterations: int = DEFAULT_RANSAC_ITERATIONS,
    min_inliers: int = DEFAULT_MIN_INLIERS,
    min_inlier_ratio: float = DEFAULT_MIN_INLIER_RATIO,
    seed: int = 0,
) -> dict[str, Any]:
    """Fit one surface; add conic k and r^4 terms when ``aspherical`` is true."""
    circle = fit_circle_axis(
        points,
        y_axis,
        side=side,
        ransac_threshold=ransac_threshold,
        iterations=iterations,
        min_inliers=min_inliers,
        min_inlier_ratio=min_inlier_ratio,
        seed=seed + (0 if side == "left" else 1),
    )
    if not aspherical:
        return circle
    if not circle.get("valid"):
        invalid = _invalid_fit(side, y_axis, "asphere", "initial circle fit failed", int(len(points)))
        invalid["ransac_threshold_px"] = float(ransac_threshold)
        return invalid
    return fit_asphere_axis(
        points,
        y_axis,
        circle,
        side=side,
        ransac_threshold=ransac_threshold,
        min_inliers=min_inliers,
    )


def fit_element_surfaces(
    gray: np.ndarray,
    mask: np.ndarray,
    *,
    y_axis: float | None = None,
    aspherical: bool = False,
    search_radius: float = DEFAULT_SEARCH_RADIUS_PX,
    ransac_threshold: float = DEFAULT_RANSAC_THRESHOLD_PX,
    iterations: int = DEFAULT_RANSAC_ITERATIONS,
    min_inliers: int = DEFAULT_MIN_INLIERS,
    min_inlier_ratio: float = DEFAULT_MIN_INLIER_RATIO,
    seed: int = 0,
) -> dict[str, Any]:
    """Extract both surfaces of one element and fit them.

    Set ``aspherical=True`` for an element marked aspherical; both surfaces then
    receive conic ``k`` and ``r^4`` terms in addition to the base circle.
    """
    g = _grayscale_array(gray)
    m = np.asarray(mask, dtype=bool)
    if m.shape != g.shape:
        raise ValueError(f"mask shape {m.shape} does not match grayscale shape {g.shape}")
    if y_axis is None:
        axis, _axis_info = estimate_axis_y_from_surfaces(
            g,
            [m],
            search_radius=search_radius,
            ransac_threshold=ransac_threshold,
            iterations=iterations,
            min_inliers=min_inliers,
            seed=seed,
        )
    else:
        axis = float(y_axis)
    points = extract_edge_points(g, m, search_radius=search_radius)

    left = fit_surface(
        points["left"],
        axis,
        side="left",
        aspherical=aspherical,
        ransac_threshold=ransac_threshold,
        iterations=iterations,
        min_inliers=min_inliers,
        min_inlier_ratio=min_inlier_ratio,
        seed=seed,
    )
    right = fit_surface(
        points["right"],
        axis,
        side="right",
        aspherical=aspherical,
        ransac_threshold=ransac_threshold,
        iterations=iterations,
        min_inliers=min_inliers,
        min_inlier_ratio=min_inlier_ratio,
        seed=seed,
    )
    all_y = np.concatenate([points["left"][:, 1], points["right"][:, 1]]) if len(points["left"]) + len(points["right"]) else np.zeros(0)
    y_range = None if all_y.size == 0 else [float(all_y.min()), float(all_y.max())]
    return {
        "valid": bool(left["valid"] and right["valid"]),
        "model": "asphere" if aspherical else "circle",
        "aspherical": bool(aspherical),
        "y_axis_px": axis,
        "y_range_px": y_range,
        "point_counts": {"left": int(len(points["left"])), "right": int(len(points["right"]))},
        "left": left,
        "right": right,
    }


def surface_x(fit: dict[str, Any], y: np.ndarray | float) -> np.ndarray:
    """Evaluate a fitted surface's pixel x coordinate at pixel row(s) y."""
    ys = np.asarray(y, dtype=float)
    if not fit.get("valid"):
        raise ValueError("cannot evaluate an invalid surface fit")
    y_axis = float(fit["y_axis_px"])
    dy = ys - y_axis
    if fit.get("model") == "asphere":
        h_scale = max(float(np.max(np.abs(dy))) if dy.size else 1.0, 1.0)
        h_scale = max(h_scale, 1.0)
        a4 = float(fit.get("r4_coefficient_px_inv3") or 0.0)
        p = np.array([fit["x_c_px"], fit["radius_px"], fit["conic_k"], a4 * (h_scale ** 4)], dtype=float)
        return _asphere_x(p, dy, y_axis, str(fit["branch"]), h_scale)
    radius = float(fit["radius_px"])
    radicand = np.maximum(radius * radius - dy * dy, 0.0)
    root = np.sqrt(radicand)
    if fit["branch"] == "left":
        return float(fit["x_c_px"]) - root
    return float(fit["x_c_px"]) + root


def fitted_element_polygon(fit: dict[str, Any], *, samples: int = 96) -> np.ndarray | None:
    """Return a clean closed polygon from the fitted left/right surface curves."""
    if not fit.get("valid"):
        return None
    y_range = fit.get("y_range_px")
    if not y_range or len(y_range) != 2:
        return None
    y0, y1 = float(y_range[0]), float(y_range[1])
    if not (math.isfinite(y0) and math.isfinite(y1)) or y1 <= y0:
        return None
    ys = np.linspace(y0, y1, max(8, int(samples)))
    left_x = surface_x(fit["left"], ys)
    right_x = surface_x(fit["right"], ys)
    left = np.column_stack([left_x, ys])
    right = np.column_stack([right_x[::-1], ys[::-1]])
    return np.vstack([left, right])


def rasterize_fitted_element(fit: dict[str, Any], shape: tuple[int, int], *, samples: int = 96, shift: int = 4) -> np.ndarray | None:
    """Rasterize a fitted element into a uint8 binary mask."""
    polygon = fitted_element_polygon(fit, samples=samples)
    if polygon is None or not np.isfinite(polygon).all():
        return None
    scale = float(1 << int(shift))
    pts = np.round(polygon * scale).astype(np.int32).reshape((-1, 1, 2))
    mask = np.zeros(shape, dtype=np.uint8)
    import cv2

    cv2.fillPoly(mask, [pts], 1, lineType=cv2.LINE_8, shift=int(shift))
    return mask


def fit_curve_polylines(fit: dict[str, Any], *, samples: int = 96) -> dict[str, np.ndarray] | None:
    """Return left/right sampled curves for overlay drawing."""
    if not fit.get("valid"):
        return None
    y_range = fit.get("y_range_px")
    if not y_range or len(y_range) != 2:
        return None
    y0, y1 = float(y_range[0]), float(y_range[1])
    if not (math.isfinite(y0) and math.isfinite(y1)) or y1 <= y0:
        return None
    ys = np.linspace(y0, y1, max(8, int(samples)))
    return {
        "left": np.column_stack([surface_x(fit["left"], ys), ys]),
        "right": np.column_stack([surface_x(fit["right"], ys), ys]),
    }
