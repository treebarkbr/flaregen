import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from flaregen.segmentation_dialog import SegmentationDialog  # noqa: E402


DENIED = "RF-DETR is not installed in this Python environment."


class SegmentationDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.image = Path(self.temp.name) / "diagram.png"
        Image.new("RGB", (160, 100), (24, 24, 24)).save(self.image)
        self.out_dir = Path(self.temp.name) / "out"

    def tearDown(self):
        self.temp.cleanup()

    def _wait(self, dialog, timeout=5.0):
        deadline = time.time() + timeout
        while dialog._worker is not None and time.time() < deadline:
            self.app.processEvents()
            time.sleep(0.01)
        self.app.processEvents()

    def test_successful_fake_run_updates_preview_and_details(self):
        def fake_runner(image_path, threshold, out_dir, checkpoint):
            out_dir.mkdir(parents=True, exist_ok=True)
            overlay = out_dir / f"{image_path.stem}_elements.jpg"
            Image.new("RGB", (160, 100), (120, 80, 30)).save(overlay)
            json_path = out_dir / f"{image_path.stem}_elements.json"
            json_path.write_text("{}", encoding="utf-8")
            return {
                "summary": {
                    "count": 2,
                    "detections": [
                        {"confidence": 0.9, "bbox_xyxy": [1.2, 2.4, 30.6, 40.1]},
                        {"confidence": 0.7, "bbox_xyxy": [10, 20, 50, 60]},
                    ],
                },
                "overlay_path": str(overlay),
                "json_path": str(json_path),
                "out_dir": str(out_dir),
            }

        dialog = SegmentationDialog(
            self.image,
            auto_start=False,
            runner=fake_runner,
            out_dir=self.out_dir,
            checkpoint=Path(self.temp.name) / "fake.pth",
        )
        dialog.threshold_combo.setCurrentText("0.40")
        dialog.start_segmentation()
        self._wait(dialog)
        self.assertEqual(dialog.threshold(), 0.4)
        self.assertIn("2 lens elements found", dialog.result_label.text())
        self.assertIn("avg confidence 0.80", dialog.result_label.text())
        self.assertIn("#1", dialog.detections_label.text())
        self.assertIsNotNone(dialog._pixmap)
        self.assertFalse(dialog._pixmap.isNull())
        self.assertTrue(dialog.open_btn.isEnabled())
        self.assertTrue(dialog.run_btn.isEnabled())
        self.assertTrue(dialog.threshold_combo.isEnabled())
        dialog.close()

    def test_error_runner_surfaces_message_and_reenables_controls(self):
        def failing_runner(image_path, threshold, out_dir, checkpoint):
            raise RuntimeError(DENIED)

        dialog = SegmentationDialog(
            self.image,
            auto_start=False,
            runner=failing_runner,
            out_dir=self.out_dir,
            checkpoint=Path(self.temp.name) / "missing.pth",
        )
        dialog.start_segmentation()
        self._wait(dialog)
        self.assertEqual(dialog.result_label.text(), "Segmentation did not run")
        self.assertIn("RF-DETR is not installed", dialog.detections_label.text())
        self.assertFalse(dialog.open_btn.isEnabled())
        self.assertTrue(dialog.run_btn.isEnabled())
        self.assertFalse(dialog.run_btn.busy)
        dialog.close()

    def test_aspherical_option_is_sent_to_runner_and_reenabled(self):
        seen = {}

        def aspherical_runner(image_path, threshold, out_dir, checkpoint, *, aspherical=False):
            seen["aspherical"] = aspherical
            out_dir.mkdir(parents=True, exist_ok=True)
            overlay = out_dir / f"{image_path.stem}_elements.jpg"
            Image.new("RGB", (160, 100), (120, 80, 30)).save(overlay)
            return {
                "summary": {
                    "count": 1,
                    "detections": [{"confidence": 0.9, "bbox_xyxy": [1, 2, 30, 40]}],
                },
                "overlay_path": str(overlay),
                "json_path": str(out_dir / "x.json"),
                "out_dir": str(out_dir),
            }

        dialog = SegmentationDialog(
            self.image,
            auto_start=False,
            runner=aspherical_runner,
            out_dir=self.out_dir,
            checkpoint=Path(self.temp.name) / "fake.pth",
        )
        dialog.aspherical_check.setChecked(True)
        dialog.start_segmentation()
        self._wait(dialog)
        self.assertTrue(seen.get("aspherical"))
        self.assertTrue(dialog.aspherical_check.isEnabled())
        self.assertIn("1 lens element found", dialog.result_label.text())
        dialog.close()

    def test_empty_detection_message(self):
        def empty_runner(image_path, threshold, out_dir, checkpoint):
            out_dir.mkdir(parents=True, exist_ok=True)
            overlay = out_dir / "empty.jpg"
            Image.new("RGB", (160, 100), (40, 40, 40)).save(overlay)
            return {
                "summary": {"count": 0, "detections": []},
                "overlay_path": str(overlay),
                "json_path": str(out_dir / "empty.json"),
                "out_dir": str(out_dir),
            }

        dialog = SegmentationDialog(
            self.image,
            auto_start=False,
            runner=empty_runner,
            out_dir=self.out_dir,
            checkpoint=Path(self.temp.name) / "fake.pth",
        )
        dialog.start_segmentation()
        self._wait(dialog)
        self.assertEqual(dialog.result_label.text(), "0 lens elements found")
        self.assertIn("No elements above the confidence threshold", dialog.detections_label.text())
        self.assertTrue(dialog.run_btn.isEnabled())
        dialog.close()


if __name__ == "__main__":
    unittest.main()
