"""Built-in lens presets."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from .optics import SCHOTT_GLASSES, SCHOTT_CATALOG

DOUBLE_GAUSS_NAME = "Double Gauss 100 mm"
DOUBLE_GAUSS_GLASSES: dict[str, dict[str, float]] = {
    "DG-A": {"nd": 1.62286, "vd": 60.08},
    "DG-B": {"nd": 1.58565, "vd": 46.17},
    "DG-C": {"nd": 1.67764, "vd": 31.97},
    "DG-D": {"nd": 1.57046, "vd": 42.56},
    "DG-E": {"nd": 1.64128, "vd": 55.15},
}

DOUBLE_GAUSS_LENS: dict[str, Any] = {
    "name": DOUBLE_GAUSS_NAME,
    "glasses": deepcopy(DOUBLE_GAUSS_GLASSES),
    "surfaces": [
        {"radius": 48.88, "thickness": 8.89, "glass": "DG-A", "semi_diameter": 27.0, "is_stop": False, "coating": ""},
        {"radius": 182.96, "thickness": 0.38, "glass": "AIR", "semi_diameter": 26.0, "is_stop": False, "coating": ""},
        {"radius": 36.92, "thickness": 15.11, "glass": "DG-B", "semi_diameter": 24.0, "is_stop": False, "coating": ""},
        {"radius": None, "thickness": 2.31, "glass": "DG-C", "semi_diameter": 23.0, "is_stop": False, "coating": ""},
        {"radius": 23.06, "thickness": 9.14, "glass": "AIR", "semi_diameter": 20.0, "is_stop": False, "coating": ""},
        {"radius": None, "thickness": 13.36, "glass": "", "semi_diameter": 0.0, "is_stop": True, "coating": ""},
        {"radius": -23.91, "thickness": 1.92, "glass": "DG-D", "semi_diameter": 18.0, "is_stop": False, "coating": ""},
        {"radius": None, "thickness": 7.77, "glass": "DG-E", "semi_diameter": 18.0, "is_stop": False, "coating": ""},
        {"radius": -36.92, "thickness": 0.38, "glass": "AIR", "semi_diameter": 18.0, "is_stop": False, "coating": ""},
        {"radius": 1063.24, "thickness": 6.73, "glass": "DG-A", "semi_diameter": 18.0, "is_stop": False, "coating": ""},
        {"radius": -48.88, "thickness": 59.21, "glass": "AIR", "semi_diameter": 17.0, "is_stop": False, "coating": ""},
    ],
}

BASE_CONFIG: dict[str, Any] = {
    "f_number": 5.0,
    "field_angle_deg": 3.0,
    "wavelength_min_nm": 380.0,
    "wavelength_max_nm": 780.0,
    "wavelength_samples": 49,
    "iris": {"blades": 6, "rotation_deg": 0.0, "roundness": 0.35, "edge_softness": 0.04},
    "default_coating": "uncoated",
    "custom_coating": [],
    "absorption": 0.3,
    "tint_saturation": 0.75,
    "sprite_size": 256,
    "max_ghosts": 24,
    "chromatic_aberration": True,
}

PRESETS: list[dict[str, Any]] = [
    {
        "id": "double-gauss-f5",
        "name": "Double Gauss 100 mm · f/5",
        "description": "Reference 11-surface Double Gauss, uncoated, six-blade iris.",
        "lens": DOUBLE_GAUSS_LENS,
        "config": BASE_CONFIG,
    },
    {
        "id": "double-gauss-f2",
        "name": "Double Gauss 100 mm · f/2",
        "description": "Wide-open Double Gauss with crisp aperture shape and more off-axis ghosts.",
        "lens": DOUBLE_GAUSS_LENS,
        "config": {
            **BASE_CONFIG,
            "f_number": 2.0,
            "field_angle_deg": 2.5,
            "iris": {"blades": 9, "rotation_deg": 0.0, "roundness": 0.18, "edge_softness": 0.035},
            "absorption": 0.35,
        },
    },
    {
        "id": "double-gauss-f5-ar",
        "name": "Double Gauss 100 mm · f/5 · AR",
        "description": "Same optical prescription with a TiO₂/MgF₂ multilayer on every air-glass surface.",
        "lens": {
            **DOUBLE_GAUSS_LENS,
            "name": "Double Gauss 100 mm · AR",
            "surfaces": [
                {**s, "coating": "ar_stack" if not s["is_stop"] else ""}
                for s in DOUBLE_GAUSS_LENS["surfaces"]
            ],
        },
        "config": {**BASE_CONFIG, "absorption": 0.15, "tint_saturation": 0.9},
    },
]


def get_presets() -> list[dict[str, Any]]:
    return deepcopy(PRESETS)


def get_preset(preset_id: str) -> dict[str, Any]:
    for preset in PRESETS:
        if preset["id"] == preset_id:
            return deepcopy(preset)
    raise KeyError(preset_id)


def catalog_payload() -> dict[str, Any]:
    from .coatings import COATING_PRESETS

    return {
        "schott": [{"name": name, "nd": nd, "vd": vd} for name, (nd, vd) in sorted(SCHOTT_CATALOG.items())],
        "coating_presets": [
            {"id": key, "label": value["label"], "layers": deepcopy(value["layers"])}
            for key, value in COATING_PRESETS.items()
        ],
        "schott_glasses": list(SCHOTT_GLASSES.keys()),
    }
