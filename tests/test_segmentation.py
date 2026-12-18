import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image

from flaregen.segmentation import render_overlay, summarize_detections
from tests.test_opticalbench import SAMPLE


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


if __name__ == "__main__":
    unittest.main()
