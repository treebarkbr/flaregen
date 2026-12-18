import os
import tempfile
import unittest
from pathlib import Path

from flaregen.opticalbench import (
    OpticalBenchError,
    convert_parsed,
    index_entries,
    parse_text,
    search_entries,
)

SAMPLE = """[descriptive data]
title\tNikon W-Nikkor 3.5cm f/1.8 (US 2,896,506 Example 1)
[variable distances]
Focal Length\t35
Angle of View\t63
F-Number\t1.8
Image Height\t43.2
Bf\t19.32
[lens data]
1\t21.084\t3.50\t1.7197\t24.95\t50.2
2\t48.930\t0.10\t\t24.95\t
3\t13.801\t4.76\t1.6620\t18.95\t57.7
4\t167.720\t0.88\t1.6206\t18.95\t38
5\t8.537\t4.04\t\t12.78\t
5AS\tAS\t4.51\t\t12.472
6\t-8.967\t1.50\t1.7850\t12.47\t25.9
7\t-12.051\t0.10\t\t14.34\t
8\t-53.060\t5.15\t1.7197\t19.44\t50.2
9\t-14.935\t0.10\t\t19.44\t
10\t68.040\t3.11\t1.6910\t25.49\t54.1
11\t-101.605\t1.7850\t1.7850\t25.49\t25.9
12\t204.925\tBf\t\t25.49\t
[figure]
source\tData/US002896506_Figure.png
originX\t58.36
originY\t487.65
ppmm\t23.875
[figure]
source\tData/US002896506_Example01_Tale03-Fig1.png
ppmm\t18.71837608
originX\t6
originY\t250
"""


class OpticalBenchTests(unittest.TestCase):
    def test_index_is_bundled(self):
        entries = index_entries()
        self.assertGreater(len(entries), 1000)
        matches = search_entries("nikkor 3.5cm", limit=5)
        self.assertTrue(any("3.5cm" in entry["title"].casefold() for entry in matches))

    def test_parse_and_convert_sample(self):
        parsed = parse_text(SAMPLE, "US002896506_Example01_Tale03.txt")
        self.assertEqual(parsed["focal_length"], 35.0)
        self.assertEqual(parsed["f_number"], 1.8)
        self.assertEqual(len(parsed["figures"]), 2)
        self.assertEqual(parsed["figures"][0]["ppmm"], 23.875)

        converted = convert_parsed(parsed, filename=parsed["file"])
        lens = converted["lens"]
        meta = converted["meta"]
        surfaces = lens["surfaces"]
        self.assertEqual(meta["focal_length"], 35.0)
        self.assertEqual(meta["f_number"], 1.8)
        self.assertEqual(meta["glass_count"], 5)
        self.assertEqual(meta["surface_count"], len(surfaces))
        stops = [s for s in surfaces if s.get("is_stop")]
        self.assertEqual(len(stops), 1)
        self.assertEqual(meta["stop_source"], "AS")
        self.assertGreater(meta["stop_radius"], 0.0)
        self.assertAlmostEqual(meta["stop_radius"], 6.34, places=2)
        # Column 4 is clear-aperture diameter; semi-diameter is half.
        self.assertAlmostEqual(surfaces[0]["semi_diameter"], 24.95 / 2, places=4)
        self.assertAlmostEqual(converted["config"]["f_number"], 1.8, places=4)
        self.assertGreater(converted["config"]["field_angle_deg"], 0.0)
        self.assertLessEqual(converted["config"]["field_angle_deg"], 8.0)
        self.assertGreater(meta["traced_efl"], 0.0)
        self.assertFalse(meta["has_asphere"])

    def test_synthetic_stop_warning(self):
        text = SAMPLE.replace("5AS\tAS\t4.51\t\t12.472\n", "")
        parsed = parse_text(text, "synthetic-stop.txt")
        converted = convert_parsed(parsed, filename=parsed["file"])
        self.assertEqual(converted["meta"]["stop_source"], "F-number")
        self.assertTrue(any("stop" in warning.casefold() for warning in converted["warnings"]))

    def test_asphere_is_flagged(self):
        text = SAMPLE + "\n[aspherical data]\n5AS\tK\t0\n"
        parsed = parse_text(text, "asphere.txt")
        self.assertTrue(parsed["has_asphere"])
        converted = convert_parsed(parsed, filename=parsed["file"])
        self.assertTrue(converted["meta"]["has_asphere"])
        self.assertTrue(any("aspher" in warning.casefold() for warning in converted["warnings"]))

    def test_invalid_prescription_raises(self):
        parsed = parse_text("[lens data]\n1\t-10\t1\t1.5\t10\t50\n", "bad.txt")
        with self.assertRaises(OpticalBenchError):
            convert_parsed(parsed, filename=parsed["file"])


if __name__ == "__main__":
    unittest.main()
