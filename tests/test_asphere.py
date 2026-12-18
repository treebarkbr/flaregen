import math
import unittest
from pathlib import Path

import numpy as np

from flaregen.opticalbench import convert_parsed, parse_text
from flaregen.optics import OpticalSystem, Surface, normalize_config, normalize_lens

SAMPLE_ASPHERE = """""" + """[descriptive data]
title\tAspheric singlet
[variable distances]
Focal Length\t50
F-Number\t4
Bf\t40
[lens data]
1\t50\t6\t1.5\t25\t60
2\tINF\t40\t\t25
[aspherical data]
1\t50\t-0.5\t1e-5\t-2e-8
"""


class AsphereTests(unittest.TestCase):
    def test_sag_and_gradient_follow_asphere_formula(self):
        surface = Surface(
            index=1,
            radius=100.0,
            glass_name="N-BK7",
            thickness=5.0,
            semi_diameter=10.0,
            is_stop=False,
            coating="",
            n_before=1.0,
            n_after=1.5,
            z=2.0,
            conic_constant=-0.5,
            asphere=(1e-5, -2e-8),
        )
        rho = 6.0
        c = 1.0 / 100.0
        expected = c * rho * rho / (1.0 + math.sqrt(1.0 - (1.0 - 0.5) * c * c * rho * rho))
        expected += 1e-5 * rho**4 - 2e-8 * rho**6
        self.assertAlmostEqual(surface.sag(rho), expected, places=12)
        self.assertFalse(surface.is_plane)

        x, y = 3.0, 4.0
        h = 1e-6
        gx, gy = surface.sag_gradient(x, y)
        numeric_x = (surface.sag(math.hypot(x + h, y)) - surface.sag(math.hypot(x - h, y))) / (2 * h)
        numeric_y = (surface.sag(math.hypot(x, y + h)) - surface.sag(math.hypot(x, y - h))) / (2 * h)
        self.assertAlmostEqual(gx, numeric_x, places=8)
        self.assertAlmostEqual(gy, numeric_y, places=8)

    def test_ray_intersects_asphere_at_sag_height(self):
        raw_lens = {
            "name": "test",
            "surfaces": [
                {
                    "radius": 100.0,
                    "thickness": 5.0,
                    "glass": "N-BK7",
                    "semi_diameter": 10.0,
                    "is_stop": False,
                    "conic_constant": -0.5,
                    "asphere": [1e-5, -2e-8],
                },
                {"radius": None, "thickness": 20.0, "glass": "AIR", "semi_diameter": 10.0, "is_stop": True},
            ],
        }
        system = OpticalSystem(raw_lens, normalize_config({"f_number": 8.0}))
        front = system.surfaces[0]
        height = 5.0
        origin = np.array([height, 0.0, -2.0])
        direction = np.array([0.0, 0.0, 1.0])
        hit = system.intersect(origin, direction, front)
        self.assertIsNotNone(hit)
        assert hit is not None
        _, point, normal = hit
        self.assertAlmostEqual(float(point[2]), float(front.sag(height)), places=9)
        gx, _ = front.sag_gradient(height, 0.0)
        self.assertGreater(gx, 0.0)
        self.assertLess(float(normal[2]), 0.0)

    def test_opticalbench_imports_aspheric_coefficients_and_traces(self):
        parsed = parse_text(SAMPLE_ASPHERE, "asphere-test.txt")
        converted = convert_parsed(parsed, filename=parsed["file"])
        lens = converted["lens"]
        self.assertTrue(converted["meta"]["has_asphere"])
        first = next(s for s in lens["surfaces"] if "asphere" in s)
        self.assertAlmostEqual(first["conic_constant"], -0.5)
        self.assertEqual(first["asphere"], [1e-5, -2e-8])
        self.assertTrue(any("aspheric coefficients" in warning for warning in converted["warnings"]))

        system = OpticalSystem(normalize_lens(lens), normalize_config(converted["config"]))
        self.assertTrue(any(surface.has_asphere for surface in system.surfaces))
        result = system.trace_direct(field_angle_deg=0.0)
        self.assertIsNotNone(result)

    def test_real_canon_asphere_prescription_traces(self):
        source = Path.home() / ".cache/flaregen/opticalbench/US005710669_Example11P.txt"
        if not source.exists():
            self.skipTest("Canon OpticalBench sample is not cached")
        parsed = parse_text(source.read_text(errors="replace"), source.name)
        converted = convert_parsed(parsed, filename=source.name)
        aspheric = [s for s in converted["lens"]["surfaces"] if s.get("asphere")]
        self.assertGreaterEqual(len(aspheric), 2)
        system = OpticalSystem(normalize_lens(converted["lens"]), normalize_config(converted["config"]))
        direct = system.trace_direct(field_angle_deg=6.0)
        self.assertIsNotNone(direct)
        self.assertTrue(np.all(np.isfinite(direct.image)))


if __name__ == "__main__":
    unittest.main()
