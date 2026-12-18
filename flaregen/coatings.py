"""Thin-film coatings, Fresnel spectra, and spectral-to-sRGB ghost colouring."""

from __future__ import annotations

from math import cos, pi, sin
from typing import Any, Optional

import numpy as np

from .optics import LensError, OpticalSystem, normalize_coating_stack


COATING_PRESETS: dict[str, dict[str, Any]] = {
    "uncoated": {"label": "Uncoated", "layers": []},
    "mgf2": {
        "label": "MgF₂ · single layer",
        "layers": [{"name": "MgF₂", "n": 1.38, "thickness_nm": 99.6}],
    },
    "sio2": {
        "label": "SiO₂ · single layer",
        "layers": [{"name": "SiO₂", "n": 1.46, "thickness_nm": 94.2}],
    },
    "ar_stack": {
        "label": "Broadband AR · 4-layer",
        "layers": [
            {"name": "MgF₂", "n": 1.38, "thickness_nm": 102.3},
            {"name": "TiO₂", "n": 2.35, "thickness_nm": 116.7},
            {"name": "MgF₂", "n": 1.38, "thickness_nm": 193.5},
            {"name": "TiO₂", "n": 2.35, "thickness_nm": 113.3},
        ],
    },
    "custom": {"label": "Custom stack", "layers": []},
}

XYZ_TO_SRGB = np.array(
    [
        [3.2406, -1.5372, -0.4986],
        [-0.9689, 1.8758, 0.0415],
        [0.0557, -0.2040, 1.0570],
    ],
    dtype=float,
)


def coating_layers(name: str, custom_layers: Any = None) -> list[dict[str, float]]:
    key = (name or "uncoated").strip().lower()
    if key == "custom":
        layers = normalize_coating_stack(custom_layers)
    elif key in COATING_PRESETS:
        layers = [dict(layer) for layer in COATING_PRESETS[key]["layers"]]
    else:
        raise LensError(f"Unknown coating '{name}'. Choose one of: {', '.join(COATING_PRESETS)}.")
    return [{"n": float(l["n"]), "thickness_nm": float(l["thickness_nm"])} for l in layers]


def _g(lam: np.ndarray, mu: float, sigma_left: float, sigma_right: float) -> np.ndarray:
    sigma = np.where(lam < mu, sigma_left, sigma_right)
    t = (lam - mu) * sigma
    return np.exp(-0.5 * t * t)


def cie_xyz(wavelength_nm: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    lam = np.asarray(wavelength_nm, dtype=float)
    x = (
        1.056 * _g(lam, 599.8, 0.0264, 0.0323)
        + 0.362 * _g(lam, 442.0, 0.0624, 0.0374)
        - 0.065 * _g(lam, 501.1, 0.0490, 0.0382)
    )
    y = 0.821 * _g(lam, 568.8, 0.0213, 0.0247) + 0.286 * _g(lam, 530.9, 0.0613, 0.0322)
    z = 1.217 * _g(lam, 437.0, 0.0845, 0.0278) + 0.681 * _g(lam, 459.0, 0.0385, 0.0725)
    return np.clip(x, 0.0, None), np.clip(y, 0.0, None), np.clip(z, 0.0, None)


def fresnel_reflectance(n1: Any, n2: Any) -> np.ndarray:
    n1a = np.asarray(n1, dtype=float)
    n2a = np.asarray(n2, dtype=float)
    return np.clip(((n1a - n2a) / (n1a + n2a)) ** 2, 0.0, 1.0)


def tmm_reflectance(
    wavelengths_nm: np.ndarray,
    n_incident: Any,
    n_exit: Any,
    layers: list[dict[str, float]],
    reverse: bool = False,
) -> np.ndarray:
    lam = np.asarray(wavelengths_nm, dtype=float)
    n0 = np.broadcast_to(np.asarray(n_incident, dtype=float), lam.shape).astype(float)
    ns = np.broadcast_to(np.asarray(n_exit, dtype=float), lam.shape).astype(float)
    ordered = list(reversed(layers)) if reverse else list(layers)
    if not ordered:
        return fresnel_reflectance(n0, ns)
    m00 = np.ones(lam.shape, dtype=complex)
    m01 = np.zeros(lam.shape, dtype=complex)
    m10 = np.zeros(lam.shape, dtype=complex)
    m11 = np.ones(lam.shape, dtype=complex)
    for layer in ordered:
        n_l = float(layer["n"])
        thickness = float(layer["thickness_nm"])
        delta = 2.0 * pi * n_l * thickness / lam
        cd = np.cos(delta)
        sd = 1j * np.sin(delta)
        a = cd.astype(complex)
        b = sd / n_l
        c = n_l * sd
        d = cd.astype(complex)
        n00 = m00 * a + m01 * c
        n01 = m00 * b + m01 * d
        n10 = m10 * a + m11 * c
        n11 = m10 * b + m11 * d
        m00, m01, m10, m11 = n00, n01, n10, n11
    b_total = m00 + m01 * ns
    c_total = m10 + m11 * ns
    numerator = n0 * b_total - c_total
    denominator = n0 * b_total + c_total
    r = numerator / denominator
    return np.clip(np.abs(r) ** 2, 0.0, 1.0)


def srgb_encode(linear: np.ndarray) -> np.ndarray:
    x = np.clip(np.asarray(linear, dtype=float), 0.0, 1.0)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1.0 / 2.4) - 0.055)


def rgb_to_hex(rgb: list[float] | np.ndarray) -> str:
    vals = [int(round(float(min(1.0, max(0.0, c))) * 255.0)) for c in rgb]
    return "#{:02x}{:02x}{:02x}".format(*vals)


class SpectralModel:
    def __init__(self, system: OpticalSystem):
        self.system = system
        self.wavelengths = system.wavelengths
        self.cfg = system.config
        self.custom_layers = coating_layers("custom", self.cfg.get("custom_coating"))
        self.x_bar, self.y_bar, self.z_bar = cie_xyz(self.wavelengths)
        self.luminance_denom = float(np.trapezoid(self.y_bar, self.wavelengths))
        if abs(self.luminance_denom) < 1e-12:
            raise LensError("CIE luminosity weights are zero for this wavelength range.")
        self._media = self._resolve_media()
        self._spectra: dict[int, dict[str, Any]] = {}
        for surface in system.surfaces:
            self._spectra[surface.index] = self._surface_spectra(surface)

    def _resolve_media(self) -> dict[int, tuple[str, str]]:
        media: dict[int, tuple[str, str]] = {}
        current = "AIR"
        for surface in self.system.surfaces:
            if surface.is_stop:
                media[surface.index] = (current, current)
                continue
            right = surface.glass_name if surface.n_after > 1.001 else "AIR"
            media[surface.index] = (current, right)
            current = right
        return media

    def _spectral_n(self, glass_name: str) -> np.ndarray:
        if glass_name is None or str(glass_name).upper() in {"", "AIR", "VACUUM"}:
            return np.ones(self.wavelengths.shape, dtype=float)
        if glass_name not in self.system.glasses:
            raise LensError(f"Unknown glass '{glass_name}'.")
        return np.asarray(self.system.glasses[glass_name].n(self.wavelengths), dtype=float)

    def _surface_spectra(self, surface) -> dict[str, Any]:
        idx = surface.index
        left_name, right_name = self._media[idx]
        n_left = self._spectral_n(left_name)
        n_right = self._spectral_n(right_name)
        if surface.is_stop or abs(surface.n_after - surface.n_before) <= 1e-9:
            return {
                "R_left": np.zeros_like(self.wavelengths),
                "R_right": np.zeros_like(self.wavelengths),
                "T_left": np.ones_like(self.wavelengths),
                "T_right": np.ones_like(self.wavelengths),
                "coated": False,
                "layers": [],
            }
        left_is_air = surface.n_before <= 1.001
        right_is_air = surface.n_after <= 1.001
        if not left_is_air and not right_is_air:
            r = fresnel_reflectance(n_left, n_right)
            return {
                "R_left": r,
                "R_right": r,
                "T_left": 1.0 - r,
                "T_right": 1.0 - r,
                "coated": False,
                "layers": [],
            }
        layers = coating_layers(surface.coating, self.custom_layers)
        if not layers:
            n_air = np.ones_like(self.wavelengths)
            n_glass = n_right if left_is_air else n_left
            r = fresnel_reflectance(n_air, n_glass)
            return {
                "R_left": r,
                "R_right": r,
                "T_left": 1.0 - r,
                "T_right": 1.0 - r,
                "coated": False,
                "layers": [],
            }
        if left_is_air:
            n_air = np.ones_like(self.wavelengths)
            r_left = tmm_reflectance(self.wavelengths, n_air, n_right, layers, reverse=False)
            r_right = tmm_reflectance(self.wavelengths, n_right, n_air, layers, reverse=True)
        else:
            n_air = np.ones_like(self.wavelengths)
            r_left = tmm_reflectance(self.wavelengths, n_left, n_air, layers, reverse=True)
            r_right = tmm_reflectance(self.wavelengths, n_air, n_left, layers, reverse=False)
        return {
            "R_left": np.clip(r_left, 0.0, 1.0),
            "R_right": np.clip(r_right, 0.0, 1.0),
            "T_left": np.clip(1.0 - r_left, 0.0, 1.0),
            "T_right": np.clip(1.0 - r_right, 0.0, 1.0),
            "coated": True,
            "layers": layers,
        }

    def surface_spectra(self, index: int) -> dict[str, Any]:
        return self._spectra[int(index)]

    def _weighted_luminance_mean(self, values: np.ndarray) -> float:
        integral = float(np.trapezoid(values * self.y_bar, self.wavelengths))
        return integral / self.luminance_denom

    def ghost_spectrum(
        self, j: int, i: int, glass_path_mm: float, aperture_factor: float = 1.0
    ) -> dict[str, Any]:
        surfs = self.system.surfaces
        r_reflect_i = self._spectra[i + 1]["R_left"].copy()
        r_reflect_j = self._spectra[j + 1]["R_right"].copy()
        survival = np.ones_like(self.wavelengths)
        for k in range(len(surfs)):
            if k == i or k == j:
                continue
            spec = self._spectra[k + 1]
            if j < k < i:
                survival *= spec["T_left"] ** 2 * spec["T_right"]
            else:
                survival *= spec["T_left"]
        if not surfs[i].is_stop:
            survival *= self._spectra[i + 1]["T_left"]
        survival *= self._spectra[j + 1]["T_left"]
        r_total = r_reflect_i * r_reflect_j * survival
        absorption_strength = float(self.cfg.get("absorption", 0.0))
        if absorption_strength > 0.0 and glass_path_mm > 0.0:
            alpha_per_mm = absorption_strength * 0.004 * (550.0 / self.wavelengths) ** 3
            r_total = r_total * np.exp(-alpha_per_mm * float(glass_path_mm))
        r_total = r_total * float(np.clip(aperture_factor, 0.0, 1.0))
        luminance = self._weighted_luminance_mean(r_total)
        brightness = float(luminance / (0.04 * 0.04))
        xyz = np.array(
            [
                float(np.trapezoid(r_total * self.x_bar, self.wavelengths)),
                float(np.trapezoid(r_total * self.y_bar, self.wavelengths)),
                float(np.trapezoid(r_total * self.z_bar, self.wavelengths)),
            ]
        )
        rgb_linear = np.clip(XYZ_TO_SRGB @ xyz, 0.0, None)
        max_channel = float(np.max(rgb_linear))
        if max_channel <= 1e-18:
            chroma = np.ones(3)
        else:
            chroma = rgb_linear / max_channel
        saturation = float(self.cfg.get("tint_saturation", 0.75))
        tint_linear = np.clip(1.0 + saturation * (chroma - 1.0), 0.0, 1.0)
        tint_srgb = np.clip(srgb_encode(tint_linear), 0.0, 1.0)
        return {
            "brightness": brightness,
            "luminance": luminance,
            "tint": [float(v) for v in tint_srgb],
            "tint_linear": [float(v) for v in tint_linear],
            "tint_hex": rgb_to_hex(tint_srgb),
            "mean_reflectance": float(
                np.trapezoid(r_reflect_i * r_reflect_j, self.wavelengths)
                / max(1e-12, float(np.trapezoid(np.ones_like(self.wavelengths), self.wavelengths)))
            ),
        }

    def reflectance_curve(self, surface_index: int) -> dict[str, list[float]]:
        spec = self._spectra[int(surface_index)]
        return {
            "wavelength_nm": [float(v) for v in self.wavelengths],
            "left": [float(v) for v in spec["R_left"]],
            "right": [float(v) for v in spec["R_right"]],
            "coated": bool(spec["coated"]),
        }

    def coating_summary(self) -> list[dict[str, Any]]:
        rows = []
        for surface in self.system.surfaces:
            if surface.is_stop:
                continue
            spec = self._spectra[surface.index]
            rows.append(
                {
                    "surface": surface.index,
                    "coating": surface.coating,
                    "coated": spec["coated"],
                    "R_left_mean": float(np.mean(spec["R_left"])),
                    "R_right_mean": float(np.mean(spec["R_right"])),
                }
            )
        return rows
