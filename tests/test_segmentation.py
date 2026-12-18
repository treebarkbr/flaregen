import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image

from flaregen.segmentation import refine_element_masks, render_overlay, summarize_detections
from tests.test_opticalbench import SAMPLE
from tests.test_surface_fit import _synthetic_element


class _FakeDetections:
    def __init__(self):
        self.xyxy = np.array([[10.0, 20.0, 50.0, 80.0], [60.0, 10.0, 90.0, 70.0]])
        self.confidence = np.array([0.91, 0.72])
        self.class_id = np.array([0, 0])
        self.data = {"class_name": ["lens_element", "lens_element"]}
        self.mask = np.zeros((2, 64, 100), dtype=bool)
        self.mask[0, 20:60, 10:50] = True
        self.mask[1, 10:60, 60:90] = True
        self.area = None

    def __len__(self):
        return 2


class SegmentationUtilityTests(unittest.TestCase):
    def test_summary_is_json_serializable_and_counts_areas(self):
        summary = summarize_detections(
            _FakeDetections(),
            image_path="diagram.png",
            checkpoint="model.pth",
            width=100,
            height=64,
            threshold=0.3,
        )
        json.dumps(summary)
        self.assertEqual(summary["count"], 2)
        self.assertEqual(summary["detections"][0]["class_name"], "lens_element")
        self.assertAlmostEqual(summary["detections"][0]["confidence"], 0.91)
        self.assertEqual(summary["detections"][0]["area_px"], 40 * 40)
        self.assertEqual(summary["detections"][0]["bbox_xyxy"], [10.0, 20.0, 50.0, 80.0])

    def test_empty_detection_summary(self):
        fake = SimpleNamespace(xyxy=np.zeros((0, 4)), confidence=np.array([]), class_id=np.array([]), data={}, mask=None, area=None)
        summary = summarize_detections(fake, image_path="a.png", checkpoint="m.pth", width=100, height=64, threshold=0.3)
        self.assertEqual(summary["count"], 0)
        self.assertEqual(summary["detections"], [])

    def test_overlay_dimensions_and_output(self):
        det = _FakeDetections()
        summary = summarize_detections(det, image_path="x.png", checkpoint="m.pth", width=100, height=64, threshold=0.3)
        with tempfile.TemporaryDirectory() as tmp:
            image_path = Path(tmp) / "diagram.png"
            Image.new("RGB", (100, 64), (20, 20, 20)).save(image_path)
            out = render_overlay(image_path, det.mask, summary, Path(tmp) / "overlay.jpg")
            self.assertTrue(out.is_file())
            with Image.open(out) as img:
                self.assertEqual(img.size, (100, 64))
                # masks tint the output away from the dark background
                self.assertGreater(np.asarray(img).max(), 40)

    def test_refine_element_masks_fits_surfaces_and_is_json_serializable(self):
        gray, mask, _ = _synthetic_element()
        with tempfile.TemporaryDirectory() as tmp:
            image_path = Path(tmp) / "diagram.png"
            Image.fromarray(gray).convert("RGB").save(image_path)
            refined, report = refine_element_masks(image_path, [mask.astype(bool)])
            self.assertEqual(len(refined), 1)
            self.assertEqual(refined[0].shape, gray.shape)
            self.assertTrue(report["axis_estimated"])
            self.assertAlmostEqual(report["axis_y_px"], 100.0, delta=0.5)
            entry = report["elements"][0]
            self.assertTrue(entry["used_refined"], entry["fallback_reason"])
            self.assertTrue(entry["fit"]["valid"])
            self.assertEqual(entry["fit"]["model"], "circle")
            self.assertAlmostEqual(entry["fit"]["left"]["x_c_px"], 190.0, delta=1.0)
            self.assertGreater(entry["iou_with_input"], 0.9)
            json.dumps(report)
            out = render_overlay(image_path, refined, {"detections": []}, Path(tmp) / "out.jpg", fits=report["elements"])
            self.assertTrue(out.is_file())

    def test_refine_element_masks_marks_aspherical_and_falls_back_without_ink(self):
        gray, mask, _ = _synthetic_element()
        with tempfile.TemporaryDirectory() as tmp:
            image_path = Path(tmp) / "diagram.png"
            Image.fromarray(gray).convert("RGB").save(image_path)
            refined, report = refine_element_masks(image_path, [mask.astype(bool)], y_axis=100.0, aspherical=True)
            self.assertEqual(report["aspherical"], [True])
            self.assertEqual(report["model"], "circle_conic_k_r4")
            self.assertTrue(report["elements"][0]["used_refined"])
            self.assertEqual(report["elements"][0]["fit"]["model"], "asphere")
            self.assertIn("conic_k", report["elements"][0]["fit"]["left"])
            self.assertIn("r4_coefficient_px_inv3", report["elements"][0]["fit"]["left"])

            flat = np.full(gray.shape, 255, dtype=np.uint8)
            blank_path = Path(tmp) / "blank.png"
            Image.fromarray(flat).convert("RGB").save(blank_path)
            refined_blank, report_blank = refine_element_masks(blank_path, [mask.astype(bool)], y_axis=100.0)
            self.assertTrue(np.array_equal(refined_blank[0], mask.astype(bool)))
            self.assertFalse(report_blank["elements"][0]["used_refined"])


if __name__ == "__main__":
    unittest.main()
