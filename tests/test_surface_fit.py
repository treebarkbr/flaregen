import unittest

import cv2
import numpy as np

from flaregen.surface_fit import (
    estimate_axis_y,
    estimate_axis_y_from_surfaces,
    extract_edge_points,
    fit_circle_axis,
    fit_element_surfaces,
    fit_surface,
    fitted_element_polygon,
    rasterize_fitted_element,
    surface_x,
)


def _circle_left(y, y_axis, x_c, radius):
    return x_c - np.sqrt(np.maximum(radius * radius - (y - y_axis) ** 2, 0.0))


def _circle_right(y, y_axis, x_c, radius):
    return x_c + np.sqrt(np.maximum(radius * radius - (y - y_axis) ** 2, 0.0))


def _synthetic_element(
    height=200,
    width=420,
    y_axis=100.0,
    left=(190.0, 150.0),
    right=(210.0, 135.0),
    y0=35,
    y1=165,
    supersample=4,
    offset=0.0,
):
    scale = supersample
    big = np.full((height * scale, width * scale), 255, dtype=np.uint8)
    ys = np.arange(float(y0), float(y1) + 0.001, 0.25)
    left_x = _circle_left(ys, y_axis, *left) + offset
    right_x = _circle_right(ys, y_axis, *right) + offset
    for xs in (left_x, right_x):
        pts = np.column_stack([xs * scale, ys * scale]).astype(np.int32).reshape((-1, 1, 2))
        cv2.polylines(big, [pts], False, 0, thickness=int(2 * scale), lineType=cv2.LINE_AA)
    gray = cv2.resize(big, (width, height), interpolation=cv2.INTER_AREA)
    mask = np.zeros((height, width), dtype=np.uint8)
    for y in range(int(y0), int(y1) + 1):
        xl = float(_circle_left(np.array([float(y)]), y_axis, *left)[0] + offset)
        xr = float(_circle_right(np.array([float(y)]), y_axis, *right)[0] + offset)
        mask[y, max(0, int(round(xl)) + 1) : min(width, int(round(xr)) - 1)] = 1
    return gray, mask, (left_x, right_x, ys)


class SurfaceExtractionTests(unittest.TestCase):
    def test_subpixel_centroid_tracks_a_subpixel_edge_shift(self):
        gray0, mask0, _ = _synthetic_element(offset=0.0)
        gray1, mask1, _ = _synthetic_element(offset=0.35)
        points0 = extract_edge_points(gray0, mask0, search_radius=3.0)
        points1 = extract_edge_points(gray1, mask1, search_radius=3.0)
        self.assertGreater(len(points0["left"]), 80)
        self.assertEqual(len(points0["left"]), len(points1["left"]))
        self.assertEqual(len(points0["right"]), len(points1["right"]))
        shift_left = float(np.median(points1["left"][:, 0] - points0["left"][:, 0]))
        shift_right = float(np.median(points1["right"][:, 0] - points0["right"][:, 0]))
        self.assertAlmostEqual(shift_left, 0.35, delta=0.1)
        self.assertAlmostEqual(shift_right, 0.35, delta=0.1)

    def test_empty_mask_or_flat_image_returns_no_points(self):
        gray = np.full((50, 60), 255, dtype=np.uint8)
        mask = np.zeros_like(gray, dtype=bool)
        self.assertEqual(len(extract_edge_points(gray, mask)["left"]), 0)
        mask[10:40, 20:40] = True
        self.assertEqual(len(extract_edge_points(gray, mask)["left"]), 0)

    def test_axis_estimate_uses_mask_centres(self):
        masks = []
        for top, height in ((20, 80), (30, 60), (40, 40)):
            m = np.zeros((120, 80), dtype=bool)
            m[top : top + height, 10:30] = True
            masks.append(m)
        self.assertAlmostEqual(estimate_axis_y(masks), 59.5)

    def test_circle_fit_recovers_center_on_axis_despite_outliers(self):
        y_axis = 100.0
        y = np.linspace(35.0, 165.0, 131)
        x = _circle_left(y, y_axis, 190.0, 150.0)
        rng = np.random.default_rng(3)
        outliers_y = rng.uniform(35.0, 165.0, 28)
        outliers_x = rng.uniform(80.0, 300.0, 28)
        points = np.vstack([np.column_stack([x, y]), np.column_stack([outliers_x, outliers_y])])
        fit = fit_circle_axis(points, y_axis, side="left", seed=7)
        self.assertTrue(fit["valid"], fit["reason"])
        self.assertEqual(fit["model"], "circle")
        self.assertAlmostEqual(fit["x_c_px"], 190.0, delta=0.5)
        self.assertAlmostEqual(fit["radius_px"], 150.0, delta=0.5)
        self.assertEqual(fit["branch"], "left")
        self.assertEqual(fit["n_points"], len(points))
        self.assertGreater(fit["inlier_ratio"], 0.75)
        self.assertLess(fit["rms_px"], 0.1)

    def test_aspherical_fit_adds_conic_and_r4_terms(self):
        y_axis = 100.0
        h = np.linspace(-60.0, 60.0, 121)
        y = h + y_axis
        x_c, radius, conic_k, a4 = 190.0, 150.0, -1.0, 1.0e-7
        c = 1.0 / radius
        q = np.maximum(1.0 - (1.0 + conic_k) * (c * h) ** 2, 1e-12)
        x = (x_c - radius) + c * h * h / (1.0 + np.sqrt(q)) + a4 * h ** 4
        points = np.column_stack([x, y])
        circle = fit_surface(points, y_axis, side="left", aspherical=False)
        asphere = fit_surface(points, y_axis, side="left", aspherical=True)
        self.assertTrue(circle["valid"])
        self.assertTrue(asphere["valid"], asphere["reason"])
        self.assertEqual(asphere["model"], "asphere")
        self.assertGreater(circle["rms_px"], 1e-3)
        self.assertLess(asphere["rms_px"], circle["rms_px"])
        self.assertLess(asphere["rms_px"], 0.05)
        self.assertAlmostEqual(asphere["conic_k"], conic_k, delta=0.05)
        self.assertAlmostEqual(asphere["r4_coefficient_px_inv3"], a4, delta=2e-9)

    def test_element_fit_rebuilds_clean_mask_and_polygon(self):
        gray, mask, _ = _synthetic_element()
        fit = fit_element_surfaces(gray, mask, y_axis=100.0)
        self.assertTrue(fit["valid"])
        self.assertEqual(fit["left"]["branch"], "left")
        self.assertEqual(fit["right"]["branch"], "right")
        self.assertAlmostEqual(fit["left"]["x_c_px"], 190.0, delta=1.0)
        self.assertAlmostEqual(fit["left"]["radius_px"], 150.0, delta=1.0)
        self.assertAlmostEqual(fit["right"]["x_c_px"], 210.0, delta=1.0)
        self.assertAlmostEqual(fit["right"]["radius_px"], 135.0, delta=1.0)
        polygon = fitted_element_polygon(fit)
        self.assertIsNotNone(polygon)
        assert polygon is not None
        self.assertGreater(len(polygon), 100)
        rebuilt = rasterize_fitted_element(fit, gray.shape)
        self.assertIsNotNone(rebuilt)
        assert rebuilt is not None
        iou = float((mask.astype(bool) & rebuilt.astype(bool)).sum()) / float(
            (mask.astype(bool) | rebuilt.astype(bool)).sum()
        )
        self.assertGreater(iou, 0.95)
        xs_left = surface_x(fit["left"], np.array([100.0]))
        xs_right = surface_x(fit["right"], np.array([100.0]))
        self.assertAlmostEqual(float(xs_left[0]), 190.0 - 150.0, delta=1.0)
        self.assertAlmostEqual(float(xs_right[0]), 210.0 + 135.0, delta=1.0)

    def test_invalid_when_mask_has_no_ink(self):
        gray = np.full((80, 100), 255, dtype=np.uint8)
        mask = np.zeros((80, 100), dtype=np.uint8)
        mask[20:60, 30:70] = 1
        fit = fit_element_surfaces(gray, mask, y_axis=40.0)
        self.assertFalse(fit["valid"])
        self.assertFalse(fit["left"]["valid"])
        self.assertIsNone(fitted_element_polygon(fit))
        self.assertIsNone(rasterize_fitted_element(fit, gray.shape))

    def test_surface_arc_axis_estimate_beats_biased_mask_boxes(self):
        gray, mask, _ = _synthetic_element()
        biased = mask.copy()
        h, w = biased.shape
        biased[0:16, 130:260] = 1
        biased[0:120, 130:132] = 1
        biased[0:120, 258:260] = 1
        bbox_axis = estimate_axis_y([biased.astype(bool)], image_shape=gray.shape)
        self.assertLess(bbox_axis, 95.0)
        axis, info = estimate_axis_y_from_surfaces(gray, [biased.astype(bool)])
        self.assertEqual(info["method"], "surface_arc_fits")
        self.assertAlmostEqual(axis, 100.0, delta=0.5)

    def test_surface_arc_axis_estimate_falls_back_without_ink(self):
        gray = np.full((120, 200), 255, dtype=np.uint8)
        mask = np.zeros((120, 200), dtype=np.uint8)
        mask[30:90, 60:140] = 1
        axis, info = estimate_axis_y_from_surfaces(gray, [mask.astype(bool)])
        self.assertEqual(info["method"], "mask_bbox")
        self.assertAlmostEqual(axis, 59.5, delta=0.01)


if __name__ == "__main__":
    unittest.main()
