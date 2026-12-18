import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from flaregen.lens_library_dialog import LensLibraryDialog  # noqa: E402
from tests.test_opticalbench import SAMPLE  # noqa: E402


class LensLibraryDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_env = os.environ.get("FLAREGEN_OPTICALBENCH_DIR")
        os.environ["FLAREGEN_OPTICALBENCH_DIR"] = self.temp.name

    def tearDown(self):
        if self.old_env is None:
            os.environ.pop("FLAREGEN_OPTICALBENCH_DIR", None)
        else:
            os.environ["FLAREGEN_OPTICALBENCH_DIR"] = self.old_env
        self.temp.cleanup()

    def test_initial_listing_is_capped(self):
        dialog = LensLibraryDialog()
        self.assertEqual(dialog.table.rowCount(), 300)
        self.assertIn("first 300", dialog.count_label.text())
        self.assertIsNotNone(dialog.selected_entry)
        dialog.close()

    def test_search_filters_and_selects_cached_sample(self):
        sample_path = Path(self.temp.name) / "US002896506_Example01_Tale03.txt"
        sample_path.write_text(SAMPLE, encoding="utf-8")
        dialog = LensLibraryDialog()
        dialog.search_edit.setText("US002896506")
        self.assertEqual(dialog.table.rowCount(), 1)
        self.assertEqual(dialog.selected_entry["file"], "US002896506_Example01_Tale03.txt")
        self.assertIn("5 elements", dialog.detail_meta.text())
        self.assertIn("f/1.8", dialog.detail_meta.text())
        self.assertTrue(dialog.load_btn.isEnabled())
        dialog.close()

    def test_no_match_message(self):
        dialog = LensLibraryDialog()
        dialog.search_edit.setText("zzzzzz-not-a-lens")
        self.assertEqual(dialog.table.rowCount(), 0)
        self.assertIn("No lenses match", dialog.count_label.text())
        self.assertIsNone(dialog.selected_entry)
        dialog.close()


if __name__ == "__main__":
    unittest.main()
