"""Sequential paraxial and exact spherical ray tracing for lens ghosts."""

from __future__ import annotations

from dataclasses import dataclass
from math import cos, hypot, pi, radians, sin, sqrt, tan
from typing import Any, Iterable, Optional

import numpy as np


class LensError(ValueError):
    """Invalid or untraceable lens prescription."""


@dataclass(frozen=True)
class Glass:
    name: str
    nd: float
    vd: float

    def __post_init__(self) -> None:
        if not (1.0 <= float(self.nd) <= 3.5):
            raise LensError(f"Glass {self.name}: refractive index nd out of range ({self.nd}).")
        if not (5.0 <= float(self.vd) <= 140.0):
            raise LensError(f"Glass {self.name}: Abbe number Vd out of range ({self.vd}).")

    @property
    def cauchy(self) -> tuple[float, float]:
        lam_d = 0.58756
        lam_f = 0.48613
        lam_c = 0.65627
        disp = (self.nd - 1.0) / self.vd
        b = disp / (1.0 / lam_f**2 - 1.0 / lam_c**2)
        a = self.nd - b / lam_d**2
        return a, b

    def n(self, wavelength_nm: float | np.ndarray = 587.56) -> float | np.ndarray:
        a, b = self.cauchy
        lam_um = np.asarray(wavelength_nm, dtype=float) / 1000.0
        value = a + b / lam_um**2
        if np.ndim(wavelength_nm) == 0:
            return float(value)
        return value


SCHOTT_CATALOG: dict[str, tuple[float, float]] = {
    "N-BK7": (1.51680, 64.17),
    "N-K5": (1.52249, 59.48),
    "N-KF9": (1.52346, 51.54),
    "N-PK52A": (1.49700, 81.54),
    "N-PSK3": (1.55232, 63.46),
    "N-BAK1": (1.57250, 57.55),
    "N-BAK4": (1.56883, 56.00),
    "N-BAF4": (1.60562, 43.91),
    "N-BAF10": (1.67003, 47.11),
    "N-BASF2": (1.66446, 35.83),
    "N-F2": (1.62004, 36.37),
    "N-KZFS2": (1.55836, 54.01),
    "N-KZFS4": (1.61336, 44.49),
    "N-KZFS5": (1.65425, 33.51),
    "N-KZFS8": (1.72003, 34.71),
    "N-KZFS11": (1.63775, 42.41),
    "N-SK2": (1.60738, 56.65),
    "N-SK4": (1.61272, 58.63),
    "N-SK5": (1.58913, 61.27),
    "N-SK11": (1.56384, 60.80),
    "N-SK14": (1.60311, 60.60),
    "N-SK15": (1.62299, 58.12),
    "N-SK16": (1.62041, 60.32),
    "N-SSK2": (1.62229, 53.27),
    "N-SSK5": (1.65844, 50.88),
    "N-SSK8": (1.61773, 49.83),
    "N-SF1": (1.71736, 29.51),
    "N-SF2": (1.64769, 33.82),
    "N-SF4": (1.75520, 27.58),
    "N-SF5": (1.67270, 32.25),
    "N-SF6": (1.80518, 25.36),
    "N-SF8": (1.68893, 31.16),
    "N-SF10": (1.72825, 28.53),
    "N-SF11": (1.78472, 25.68),
    "N-SF14": (1.76182, 26.61),
    "N-SF15": (1.69892, 30.20),
    "N-SF57": (1.84666, 23.78),
    "N-SF66": (1.92286, 20.88),
    "N-LAF2": (1.74400, 44.72),
    "N-LAK9": (1.69100, 54.71),
    "N-LAK10": (1.72000, 50.62),
    "N-LAK22": (1.65113, 55.89),
    "N-LAK34": (1.75500, 52.30),
    "N-LASF9": (1.85025, 32.17),
    "N-LASF31A": (1.88300, 40.76),
    "N-LASF44": (1.80420, 46.50),
}

SCHOTT_GLASSES: dict[str, Glass] = {
    name: Glass(name, nd, vd) for name, (nd, vd) in SCHOTT_CATALOG.items()
}


def nearest_catalog_glass(nd: float, vd: Optional[float] = None, tolerance: bool = True) -> Optional[Glass]:
    best: Optional[Glass] = None
    best_score = float("inf")
    for glass in SCHOTT_GLASSES.values():
        if vd is None:
            score = abs(glass.nd - nd) / 0.01
            ok = abs(glass.nd - nd) <= 0.002
        else:
            score = ((glass.nd - nd) / 0.01) ** 2 + ((glass.vd - vd) / 5.0) ** 2
            ok = abs(glass.nd - nd) <= 0.003 and abs(glass.vd - vd) <= 1.5
        if ok and score < best_score:
            best, best_score = glass, score
    return best if tolerance and best is not None else (None if tolerance else best)


def synthetic_glass_name(nd: float, vd: float) -> str:
    return f"SYN-{nd:.5f}-{vd:.2f}"


def make_glass(name: str, nd: float, vd: float) -> Glass:
    return Glass(name, float(nd), float(vd))


def glass_from_entry(name: str, entry: Any) -> Glass:
    if isinstance(entry, Glass):
        return entry
    if isinstance(entry, dict):
        nd = entry.get("nd")
        vd = entry.get("vd")
    elif isinstance(entry, (list, tuple)) and len(entry) >= 2:
        nd, vd = entry[0], entry[1]
    else:
        raise LensError(f"Glass definition for {name} must contain nd and vd.")
    if nd is None or vd is None:
        raise LensError(f"Glass definition for {name} needs both nd and vd.")
    return Glass(name, float(nd), float(vd))


DEFAULT_CONFIG: dict[str, Any] = {
    "f_number": 5.0,
    "field_angle_deg": 3.0,
    "wavelength_min_nm": 380.0,
    "wavelength_max_nm": 780.0,
    "wavelength_samples": 49,
    "iris": {
        "blades": 6,
        "rotation_deg": 0.0,
        "roundness": 0.35,
        "edge_softness": 0.04,
    },
    "default_coating": "uncoated",
    "custom_coating": [],
    "absorption": 0.3,
    "tint_saturation": 0.75,
    "sprite_size": 256,
    "max_ghosts": 24,
    "chromatic_aberration": True,
}


def _as_float(value: Any, field: str, default: Optional[float] = None) -> float:
    if value is None or value == "":
        if default is None:
            raise LensError(f"Missing numeric value for {field}.")
        return float(default)
    if isinstance(value, str):
        text = value.strip().lower().replace("∞", "inf").replace("−", "-")
        if text in {"inf", "+inf", "infinity", "oo", "co", "plano", "flat", "plane"}:
            return float("inf")
        if text in {"none", "null", "na", "—", "-"}:
            if default is None:
                raise LensError(f"Missing numeric value for {field}.")
            return float(default)
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise LensError(f"Invalid number for {field}: {value!r}") from exc


def normalize_radius(value: Any, field: str = "radius") -> Optional[float]:
    if value is None or value == "":
        return None
    if isinstance(value, str) and value.strip().lower() in {"", "inf", "+inf", "infinity", "oo", "∞", "plano", "flat", "plane", "none", "null", "na", "—"}:
        return None
    r = _as_float(value, field)
    if r == 0.0 or not np.isfinite(r):
        return None
    return r


def normalize_asphere_coeffs(value: Any, field: str) -> list[float]:
    if value is None or value == "":
        return []
    if isinstance(value, dict):
        pairs: list[tuple[int, float]] = []
        for key, raw in value.items():
            token = str(key).strip().lower().lstrip("a").replace("^", "").replace("r", "")
            try:
                exponent = int(token)
            except ValueError as exc:
                raise LensError(f"{field}: invalid aspheric power {key!r}.") from exc
            if exponent < 4 or exponent % 2:
                raise LensError(f"{field}: aspheric powers must be even and at least 4 (got {exponent}).")
            pairs.append((exponent, float(raw)))
        if not pairs:
            return []
        top = max(exponent for exponent, _ in pairs)
        coeffs = [0.0] * ((top - 2) // 2)
        for exponent, raw in pairs:
            if not np.isfinite(raw):
                raise LensError(f"{field}: aspheric coefficients must be finite.")
            coeffs[(exponent - 4) // 2] = raw
    elif isinstance(value, (list, tuple)):
        try:
            coeffs = [float(item) for item in value]
        except (TypeError, ValueError) as exc:
            raise LensError(f"{field}: aspheric coefficients must be numbers.") from exc
        if any(not np.isfinite(item) for item in coeffs):
            raise LensError(f"{field}: aspheric coefficients must be finite.")
    else:
        raise LensError(f"{field}: asphere must be a list of coefficients or an {{exponent: value}} object.")
    while coeffs and abs(coeffs[-1]) <= 1e-15:
        coeffs.pop()
    return coeffs


def normalize_coating_stack(value: Any) -> list[dict[str, float]]:
    if value is None:
        return []
    if isinstance(value, str):
        lines = value.splitlines()
    elif isinstance(value, list):
        lines = value
    else:
        raise LensError("Custom coating must be a list of layers or multiline text.")
    layers: list[dict[str, float]] = []
    for item in lines:
        if isinstance(item, str):
            text = item.strip()
            if not text or text.startswith("#"):
                continue
            parts = [p for p in text.replace(",", " ").split() if p]
            if len(parts) < 2:
                raise LensError(f"Custom coating line needs 'index thickness_nm': {item!r}")
            n_layer, thickness = float(parts[0]), float(parts[1])
        elif isinstance(item, dict):
            n_layer = float(item.get("n", item.get("index", 0)))
            thickness = float(item.get("thickness_nm", item.get("thickness", 0)))
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            n_layer, thickness = float(item[0]), float(item[1])
        else:
            raise LensError(f"Invalid custom coating layer: {item!r}")
        if not (1.0 <= n_layer <= 4.0) or not (0.0 < thickness <= 5000.0):
            raise LensError("Custom coating layers need 1.0 ≤ n ≤ 4.0 and 0 < thickness_nm ≤ 5000.")
        layers.append({"n": n_layer, "thickness_nm": thickness})
    return layers


def normalize_config(config: Optional[dict[str, Any]]) -> dict[str, Any]:
    raw = dict(config or {})
    merged = dict(DEFAULT_CONFIG)
    merged.update({k: v for k, v in raw.items() if k != "iris"})
    iris_raw = raw.get("iris") or {}
    if not isinstance(iris_raw, dict):
        raise LensError("config.iris must be an object.")
    iris = dict(DEFAULT_CONFIG["iris"])
    iris.update(iris_raw)
    merged["iris"] = iris

    def num(key: str, lo: float, hi: float, integer: bool = False) -> Any:
        value = _as_float(merged.get(key), key)
        if not np.isfinite(value):
            raise LensError(f"{key} must be finite.")
        value = min(hi, max(lo, value))
        return int(round(value)) if integer else float(value)

    merged["f_number"] = num("f_number", 0.7, 64.0)
    merged["field_angle_deg"] = num("field_angle_deg", 0.0, 25.0)
    merged["wavelength_min_nm"] = num("wavelength_min_nm", 320.0, 1050.0)
    merged["wavelength_max_nm"] = num("wavelength_max_nm", 320.0, 1050.0)
    if merged["wavelength_max_nm"] <= merged["wavelength_min_nm"] + 5.0:
        raise LensError("Maximum wavelength must exceed minimum wavelength by at least 5 nm.")
    merged["wavelength_samples"] = num("wavelength_samples", 9, 161, integer=True)
    merged["absorption"] = num("absorption", 0.0, 5.0)
    merged["tint_saturation"] = num("tint_saturation", 0.0, 2.0)
    merged["sprite_size"] = num("sprite_size", 64, 1024, integer=True)
    merged["max_ghosts"] = num("max_ghosts", 1, 120, integer=True)
    merged["default_coating"] = str(merged.get("default_coating") or "uncoated").strip() or "uncoated"
    merged["custom_coating"] = normalize_coating_stack(merged.get("custom_coating"))
    chroma_raw = merged.get("chromatic_aberration", True)
    if isinstance(chroma_raw, str):
        chroma_raw = chroma_raw.strip().lower() not in {"0", "false", "off", "no", "none", ""}
    merged["chromatic_aberration"] = True if chroma_raw is None else bool(chroma_raw)

    iris["blades"] = int(round(min(24.0, max(0.0, _as_float(iris.get("blades"), "iris.blades", 6)))))
    iris["rotation_deg"] = float(_as_float(iris.get("rotation_deg"), "iris.rotation_deg", 0.0))
    iris["roundness"] = float(min(1.0, max(0.0, _as_float(iris.get("roundness"), "iris.roundness", 0.35))))
    iris["edge_softness"] = float(min(0.3, max(0.005, _as_float(iris.get("edge_softness"), "iris.edge_softness", 0.04))))
    return merged


def normalize_lens(lens: Optional[dict[str, Any]]) -> dict[str, Any]:
    if not isinstance(lens, dict):
        raise LensError("Lens must be a JSON object.")
    raw_surfaces = lens.get("surfaces")
    if not isinstance(raw_surfaces, list) or len(raw_surfaces) < 2:
        raise LensError("A lens needs at least two surfaces.")
    surfaces: list[dict[str, Any]] = []
    for idx, raw in enumerate(raw_surfaces, start=1):
        if not isinstance(raw, dict):
            raise LensError(f"Surface {idx} must be an object.")
        radius = normalize_radius(raw.get("radius"), f"surface {idx} radius")
        thickness = _as_float(raw.get("thickness", raw.get("t")), f"surface {idx} thickness")
        if thickness < 0.0:
            raise LensError(f"Surface {idx}: thickness cannot be negative.")
        is_stop = bool(raw.get("is_stop", raw.get("stop", False)))
        glass = str(raw.get("glass") or ("AIR" if not is_stop else "")).strip()
        semi = _as_float(raw.get("semi_diameter", raw.get("semi")), f"surface {idx} semi-diameter")
        if not is_stop and semi <= 0.0:
            raise LensError(f"Surface {idx}: semi-diameter must be positive.")
        if is_stop:
            semi = 0.0
        coating = str(raw.get("coating") or "").strip().lower()
        conic_raw = raw.get("conic_constant", raw.get("conic", raw.get("k", 0.0)))
        conic = _as_float(conic_raw, f"surface {idx} conic constant", 0.0)
        if not np.isfinite(conic):
            raise LensError(f"Surface {idx}: conic constant must be finite.")
        asphere_raw = raw.get("asphere")
        if asphere_raw is None:
            asphere_raw = raw.get("aspheric_coefficients", raw.get("aspheric"))
        asphere = normalize_asphere_coeffs(asphere_raw, f"surface {idx} asphere")
        surfaces.append(
            {
                "radius": radius,
                "thickness": thickness,
                "glass": glass,
                "semi_diameter": semi,
                "is_stop": is_stop,
                "coating": coating,
                "conic_constant": conic,
                "asphere": asphere,
            }
        )
    if surfaces[-1]["thickness"] <= 0.0:
        raise LensError("The last surface thickness is the distance to the image plane and must be positive.")
    stops = [i for i, s in enumerate(surfaces) if s["is_stop"]]
    if len(stops) != 1:
        raise LensError("Mark exactly one surface as the aperture stop.")
    glasses: dict[str, Glass] = {}
    raw_glasses = lens.get("glasses") or {}
    if not isinstance(raw_glasses, dict):
        raise LensError("lens.glasses must be an object of {name: {nd, vd}}.")
    for name, entry in raw_glasses.items():
        glasses[str(name)] = glass_from_entry(str(name), entry)
    return {
        "name": str(lens.get("name") or "Untitled lens"),
        "surfaces": surfaces,
        "glasses": glasses,
    }


@dataclass
class Iris:
    blades: int = 6
    rotation_deg: float = 0.0
    roundness: float = 0.35
    edge_softness: float = 0.04

    @property
    def rotation_rad(self) -> float:
        return radians(self.rotation_deg)

    @property
    def active(self) -> bool:
        return self.blades >= 3 and self.roundness < 0.999

    @property
    def max_extent(self) -> float:
        if not self.active:
            return 1.0
        return (1.0 - self.roundness) * (1.0 / cos(pi / self.blades)) + self.roundness

    def radius_factor(self, theta: float) -> float:
        if not self.active:
            return 1.0
        seg = 2.0 * pi / self.blades
        a = ((theta - self.rotation_rad + seg / 2.0) % seg) - seg / 2.0
        poly = 1.0 / cos(a)
        return (1.0 - self.roundness) * poly + self.roundness


@dataclass
class Surface:
    index: int
    radius: Optional[float]
    thickness: float
    glass_name: str
    semi_diameter: float
    is_stop: bool
    coating: str
    n_before: float
    n_after: float
    z: float
    stop_radius: float = 0.0
    conic_constant: float = 0.0
    asphere: tuple[float, ...] = ()

    @property
    def has_asphere(self) -> bool:
        return abs(float(self.conic_constant)) > 1e-12 or bool(self.asphere)

    @property
    def is_plane(self) -> bool:
        return self.radius is None and not self.has_asphere

    def sag(self, rho: Any) -> Any:
        rho_arr = np.asarray(rho, dtype=float)
        c = 0.0 if self.radius is None else 1.0 / float(self.radius)
        r2 = rho_arr * rho_arr
        if abs(c) < 1e-15:
            z = np.zeros_like(rho_arr)
        else:
            arg = 1.0 - (1.0 + float(self.conic_constant)) * c * c * r2
            z = np.where(arg >= 0.0, c * r2 / (1.0 + np.sqrt(np.maximum(0.0, arg))), np.nan)
        if self.asphere:
            rpow = r2 * r2
            for coeff in self.asphere:
                z = z + float(coeff) * rpow
                rpow = rpow * r2
        if np.ndim(rho) == 0:
            return float(z)
        return z

    def sag_gradient(self, x: float, y: float) -> tuple[float, float]:
        rho2 = x * x + y * y
        if rho2 <= 1e-24:
            return 0.0, 0.0
        rho = sqrt(rho2)
        c = 0.0 if self.radius is None else 1.0 / float(self.radius)
        dsag = 0.0
        if abs(c) > 1e-15:
            arg = 1.0 - (1.0 + float(self.conic_constant)) * c * c * rho2
            if arg <= 1e-15:
                raise LensError(f"Surface {self.index}: ray leaves the base conic domain.")
            dsag += c * rho / sqrt(arg)
        if self.asphere:
            rho_pow = rho ** 3
            for n, coeff in enumerate(self.asphere, start=2):
                if n > 2:
                    rho_pow *= rho2
                dsag += 2.0 * n * float(coeff) * rho_pow
        scale = dsag / rho
        return scale * x, scale * y

    @property
    def is_air_glass(self) -> bool:
        return (self.n_before <= 1.001) != (self.n_after <= 1.001)

    @property
    def is_glass_glass(self) -> bool:
        return self.n_before > 1.001 and self.n_after > 1.001

    def glass_after(self) -> Optional[Glass]:
        if self.is_stop or self.n_after <= 1.001:
            return None
        return SCHOTT_GLASSES.get(self.glass_name) or Glass(self.glass_name, self.n_after, 50.0)

    def display_glass(self) -> str:
        if self.is_stop:
            return "STOP"
        if self.n_after <= 1.001:
            return "AIR"
        return self.glass_name or "GLASS"


@dataclass
class RayResult:
    image: np.ndarray
    glass_path_mm: float
    hits: list[np.ndarray]


def _unit(v: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(v))
    if norm == 0.0:
        return v
    return v / norm


def refract(direction: np.ndarray, normal: np.ndarray, n1: float, n2: float) -> Optional[np.ndarray]:
    d = direction
    n_face = normal
    cos_i = -float(np.dot(n_face, d))
    if cos_i < 0.0:
        cos_i = -cos_i
        n_face = -n_face
    eta = n1 / n2
    k = 1.0 - eta * eta * (1.0 - cos_i * cos_i)
    if k < 0.0:
        return None
    return _unit(eta * d + (eta * cos_i - sqrt(k)) * n_face)


def reflect(direction: np.ndarray, normal: np.ndarray) -> np.ndarray:
    return _unit(direction - 2.0 * float(np.dot(direction, normal)) * normal)


class OpticalSystem:
    def __init__(self, lens: Optional[dict[str, Any]], config: Optional[dict[str, Any]] = None):
        self.lens = normalize_lens(lens)
        self.config = normalize_config(config)
        self.warnings: list[str] = []
        self.glasses: dict[str, Glass] = dict(SCHOTT_GLASSES)
        self.glasses.update(self.lens["glasses"])
        self.iris = Iris(
            blades=int(self.config["iris"]["blades"]),
            rotation_deg=float(self.config["iris"]["rotation_deg"]),
            roundness=float(self.config["iris"]["roundness"]),
            edge_softness=float(self.config["iris"]["edge_softness"]),
        )
        self.wavelengths = np.linspace(
            self.config["wavelength_min_nm"], self.config["wavelength_max_nm"], self.config["wavelength_samples"]
        )
        self._build_surfaces()
        self.metrics = self._paraxial_metrics()
        self._apply_stop_radius()
        self._validate_geometry()

    def _coating_for(self, raw: dict[str, Any]) -> str:
        coating = raw.get("coating") or self.config["default_coating"]
        return str(coating).strip().lower() or "uncoated"

    def _glass_n(self, name: str, wavelength_nm: float = 587.56) -> float:
        if name is None or str(name).strip().upper() in {"", "AIR", "VACUUM"}:
            return 1.0
        key = str(name).strip()
        if key not in self.glasses:
            raise LensError(f"Unknown glass '{name}'. Add it to lens.glasses or choose a catalog glass.")
        return float(self.glasses[key].n(wavelength_nm))

    def _build_surfaces(self) -> None:
        surfaces: list[Surface] = []
        z = 0.0
        n_prev = 1.0
        for idx, raw in enumerate(self.lens["surfaces"], start=1):
            is_stop = bool(raw["is_stop"])
            if is_stop:
                n_after = n_prev
                glass_name = "STOP"
            else:
                name = str(raw["glass"] or "AIR").strip()
                if name.upper() == "AIR":
                    name = "AIR"
                n_after = self._glass_n(name)
                glass_name = name
            surfaces.append(
                Surface(
                    index=idx,
                    radius=raw["radius"],
                    thickness=float(raw["thickness"]),
                    glass_name=glass_name,
                    semi_diameter=float(raw["semi_diameter"]),
                    is_stop=is_stop,
                    coating="uncoated" if is_stop else self._coating_for(raw),
                    n_before=n_prev,
                    n_after=n_after,
                    z=z,
                    conic_constant=float(raw.get("conic_constant", 0.0)),
                    asphere=tuple(float(v) for v in raw.get("asphere", ())),
                )
            )
            n_prev = n_after
            z += float(raw["thickness"])
        self.surfaces = surfaces
        self.stop_surface = next(s for s in surfaces if s.is_stop)
        self.z_image = surfaces[-1].z + surfaces[-1].thickness

    def _paraxial_metrics(self) -> dict[str, float]:
        y, u, n = 1.0, 0.0, 1.0
        stop_height: Optional[float] = None
        for k, s in enumerate(self.surfaces):
            if s.is_stop:
                stop_height = y
            phi = 0.0 if s.radius is None else (s.n_after - n) / s.radius
            u = (n * u - y * phi) / s.n_after
            n = s.n_after
            if k < len(self.surfaces) - 1:
                y += s.thickness * u
        if stop_height is None:
            raise LensError("No aperture stop surface found.")
        if abs(u) < 1e-12:
            raise LensError("Paraxial power is zero; cannot compute EFL.")
        efl = -1.0 / u
        bfl = -y / u
        if efl <= 0.0:
            raise LensError(f"Expected a converging lens with positive EFL, got EFL={efl:.2f} mm.")
        last = self.surfaces[-1]
        paraxial_focus_z = last.z + bfl
        image_plane_z = self.z_image
        fno = float(self.config["f_number"])
        entrance_radius = efl / (2.0 * fno)
        stop_radius = abs(stop_height) * entrance_radius
        return {
            "efl_mm": float(efl),
            "bfl_mm": float(bfl),
            "stop_height_factor": float(stop_height),
            "entrance_pupil_radius_mm": float(entrance_radius),
            "entrance_pupil_diameter_mm": float(2.0 * entrance_radius),
            "stop_radius_mm": float(stop_radius),
            "f_number": fno,
            "paraxial_focus_z_mm": float(paraxial_focus_z),
            "image_plane_z_mm": float(image_plane_z),
            "focus_shift_mm": float(image_plane_z - paraxial_focus_z),
            "total_track_mm": float(image_plane_z),
            "last_vertex_z_mm": float(last.z),
        }

    def _apply_stop_radius(self) -> None:
        radius = self.metrics["stop_radius_mm"]
        if radius <= 0.0 or not np.isfinite(radius):
            raise LensError("Computed stop radius is invalid.")
        self.stop_surface.stop_radius = radius

    def _validate_geometry(self) -> None:
        for s in self.surfaces:
            if s.is_plane:
                continue
            if s.is_stop:
                continue
            if s.has_asphere:
                if s.radius is not None:
                    c = 1.0 / abs(float(s.radius))
                    arg = 1.0 - (1.0 + float(s.conic_constant)) * (c * s.semi_diameter) ** 2
                    if arg <= 1e-6:
                        raise LensError(
                            f"Surface {s.index}: semi-diameter {s.semi_diameter:g} mm is outside the domain of its base conic."
                        )
                continue
            if s.semi_diameter >= abs(s.radius) * 0.999:
                raise LensError(
                    f"Surface {s.index}: semi-diameter {s.semi_diameter:g} mm must be smaller than |R| = {abs(s.radius):g} mm."
                )
        first = self.surfaces[0]
        ep_radius = self.metrics["entrance_pupil_radius_mm"]
        if ep_radius > first.semi_diameter * 1.02:
            self.warnings.append(
                f"Entrance pupil radius {ep_radius:.2f} mm exceeds the first surface semi-diameter {first.semi_diameter:.2f} mm; edge rays will be clipped."
            )

    def paraxial_ray(self, y0: float, u0: float, until_stop: bool = False, glass_index: float = 587.56) -> tuple[float, float, list[tuple[float, float, float]]]:
        y, u, n, z = float(y0), float(u0), 1.0, 0.0
        points: list[tuple[float, float, float]] = []
        for k, s in enumerate(self.surfaces):
            if until_stop and s.is_stop:
                points.append((z, y, 1.0))
                return y, u, points
            n_after = self._glass_n(s.glass_name, glass_index) if not s.is_stop else n
            phi = 0.0 if (s.is_stop or s.radius is None) else (n_after - n) / s.radius
            u = (n * u - y * phi) / n_after
            n = n_after
            points.append((s.z, y, n))
            if k < len(self.surfaces) - 1:
                y += s.thickness * u
                z = s.z + s.thickness
        return y, u, points

    def stop_paraxial_slope(self, u0: float, until_stop: bool = True) -> tuple[float, float]:
        y, u = 0.0, float(u0)
        n = 1.0
        for s in self.surfaces:
            if until_stop and s.is_stop:
                break
            n_after = s.n_after
            phi = 0.0 if s.radius is None else (n_after - n) / s.radius
            u = (n * u - y * phi) / n_after
            n = n_after
            y += s.thickness * u
        return y, u

    def front_ray(self, theta_rad: float, xs: float = 0.0, ys: float = 0.0, lead_mm: float = 10.0) -> tuple[np.ndarray, np.ndarray]:
        ux = tan(theta_rad)
        height_at_stop, _ = self.stop_paraxial_slope(ux)
        stop_a = self.metrics["stop_height_factor"]
        chief_height = -height_at_stop / stop_a
        x1 = chief_height + xs / stop_a
        y1 = ys / stop_a
        z0 = self.surfaces[0].z - lead_mm
        origin = np.array([x1 - lead_mm * ux, y1, z0], dtype=float)
        direction = np.array([sin(theta_rad), 0.0, cos(theta_rad)], dtype=float)
        return origin, _unit(direction)

    def intersect(self, origin: np.ndarray, direction: np.ndarray, surface: Surface) -> Optional[tuple[float, np.ndarray, np.ndarray]]:
        semi = surface.stop_radius if surface.is_stop else surface.semi_diameter
        zi = surface.z
        if surface.has_asphere:
            return self._intersect_asphere(origin, direction, surface, semi)
        if surface.radius is None:
            if abs(direction[2]) < 1e-14:
                return None
            t = (zi - origin[2]) / direction[2]
            if t < -1e-7:
                return None
            t = max(0.0, t)
            p = origin + t * direction
            if hypot(float(p[0]), float(p[1])) > semi + 1e-4:
                return None
            normal = np.array([0.0, 0.0, -1.0 if direction[2] > 0.0 else 1.0])
            return float(t), p, normal
        r = surface.radius
        center = np.array([0.0, 0.0, zi + r], dtype=float)
        oc = origin - center
        b = float(np.dot(oc, direction))
        c = float(np.dot(oc, oc) - r * r)
        disc = b * b - c
        if disc < 0.0:
            return None
        root = sqrt(disc)
        sag_limit = abs(r) - sqrt(max(0.0, r * r - semi * semi))
        for raw_t in (-b - root, -b + root):
            if raw_t < -1e-7:
                continue
            t = max(0.0, raw_t)
            p = origin + t * direction
            if abs(float(p[2]) - zi) > sag_limit + 1e-4:
                continue
            if hypot(float(p[0]), float(p[1])) > semi + 1e-4:
                continue
            normal = _unit((p - center) / r)
            if float(np.dot(normal, direction)) > 0.0:
                normal = -normal
            return float(t), p, normal
        return None

    def _intersect_asphere(
        self,
        origin: np.ndarray,
        direction: np.ndarray,
        surface: Surface,
        semi: float,
    ) -> Optional[tuple[float, np.ndarray, np.ndarray]]:
        zi = surface.z
        radial_samples = np.linspace(0.0, semi, 65)
        sags = np.asarray(surface.sag(radial_samples), dtype=float)
        if not np.all(np.isfinite(sags)):
            return None
        sag_min = float(np.min(sags))
        sag_max = float(np.max(sags))
        zc = zi + 0.5 * (sag_min + sag_max)
        half_span = 0.5 * (sag_max - sag_min)
        bound_radius = sqrt(semi * semi + (half_span + 0.25) ** 2)
        center = np.array([0.0, 0.0, zc], dtype=float)
        oc = origin - center
        b = float(np.dot(oc, direction))
        cval = float(np.dot(oc, oc) - bound_radius * bound_radius)
        disc = b * b - cval
        if disc < 0.0:
            return None
        root = sqrt(disc)
        lo = max(-b - root, -1e-7)
        hi = -b + root
        if hi <= lo:
            return None

        def equation(t: float) -> Optional[float]:
            px = float(origin[0] + t * direction[0])
            py = float(origin[1] + t * direction[1])
            pz = float(origin[2] + t * direction[2])
            rho = hypot(px, py)
            if rho > semi + 1e-4:
                return None
            sag = surface.sag(rho)
            if not np.isfinite(sag):
                return None
            return pz - zi - float(sag)

        def make_hit(t: float) -> Optional[tuple[float, np.ndarray, np.ndarray]]:
            t = max(0.0, float(t))
            p = origin + t * direction
            if hypot(float(p[0]), float(p[1])) > semi + 1e-4:
                return None
            gx, gy = surface.sag_gradient(float(p[0]), float(p[1]))
            normal = _unit(np.array([gx, gy, -1.0], dtype=float))
            if float(np.dot(normal, direction)) > 0.0:
                normal = -normal
            return float(t), p, normal

        samples = 64
        ts = np.linspace(lo, hi, samples + 1)
        values: list[Optional[float]] = [equation(float(t)) for t in ts]
        for idx in range(samples):
            va = values[idx]
            vb = values[idx + 1]
            if va is None and vb is None:
                continue
            ta = float(ts[idx])
            tb = float(ts[idx + 1])
            if va is not None and abs(va) < 1e-9:
                hit = make_hit(ta)
                if hit is not None:
                    return hit
            if vb is not None and abs(vb) < 1e-9:
                hit = make_hit(tb)
                if hit is not None:
                    return hit
            if va is None or vb is None or va * vb > 0.0:
                continue
            a_t, b_t, a_v = ta, tb, va
            for _ in range(48):
                mid = 0.5 * (a_t + b_t)
                mv = equation(mid)
                if mv is None:
                    break
                if abs(mv) < 1e-11 or (b_t - a_t) < 1e-10:
                    a_t = mid
                    break
                if a_v * mv <= 0.0:
                    b_t = mid
                else:
                    a_t, a_v = mid, mv
            hit = make_hit(0.5 * (a_t + b_t))
            if hit is not None:
                return hit

        # Fallback Newton seeds for near-tangent or straddling-sample cases.
        for fraction in (0.5, 0.25, 0.75, 0.1, 0.9):
            t = lo + fraction * (hi - lo)
            for _ in range(24):
                gv = equation(t)
                if gv is None:
                    break
                if abs(gv) < 1e-9:
                    hit = make_hit(t)
                    if hit is not None:
                        return hit
                    break
                px = float(origin[0] + t * direction[0])
                py = float(origin[1] + t * direction[1])
                rho = hypot(px, py)
                if rho <= 1e-12:
                    gx = gy = 0.0
                else:
                    try:
                        gx, gy = surface.sag_gradient(px, py)
                    except LensError:
                        break
                deriv = float(direction[2] - gx * direction[0] - gy * direction[1])
                if abs(deriv) < 1e-12:
                    break
                t_new = t - gv / deriv
                if t_new <= lo - 1e-6 or t_new >= hi + 1e-6:
                    break
                t = min(hi, max(lo, t_new))
        return None

    def inside_stop(self, point: np.ndarray) -> bool:
        radius = float(point[0] ** 2 + point[1] ** 2) ** 0.5
        rho = radius / self.stop_surface.stop_radius
        tol = 1e-7
        if rho > self.iris.max_extent + tol:
            return False
        theta = float(np.arctan2(point[1], point[0]))
        return rho <= self.iris.radius_factor(theta) + tol

    def hit(self, origin: np.ndarray, direction: np.ndarray, surface: Surface) -> Optional[tuple[float, np.ndarray, np.ndarray]]:
        result = self.intersect(origin, direction, surface)
        if result is None:
            return None
        if surface.is_stop and not self.inside_stop(result[1]):
            return None
        return result

    def trace_direct(
        self,
        field_angle_deg: Optional[float] = None,
        xs: float = 0.0,
        ys: float = 0.0,
        include_hits: bool = True,
    ) -> Optional[RayResult]:
        theta = radians(float(self.config["field_angle_deg"] if field_angle_deg is None else field_angle_deg))
        origin, direction = self.front_ray(theta, xs, ys)
        n = 1.0
        glass_path = 0.0
        hits: list[np.ndarray] = []
        for surface in self.surfaces:
            hit = self.hit(origin, direction, surface)
            if hit is None:
                return None
            segment, point, normal = hit
            if n > 1.001:
                glass_path += segment
            if include_hits:
                hits.append(point.copy())
            if not surface.is_stop:
                n_after = surface.n_after
                if abs(n_after - n) > 1e-12:
                    new_direction = refract(direction, normal, n, n_after)
                    if new_direction is None:
                        return None
                    direction = new_direction
                n = n_after
            origin = point
        if direction[2] <= 1e-9:
            return None
        segment = (self.z_image - origin[2]) / direction[2]
        if segment <= 0.0:
            return None
        if n > 1.001:
            glass_path += segment
        image = origin + segment * direction
        return RayResult(image=np.array([float(image[0]), float(image[1])]), glass_path_mm=float(glass_path), hits=hits)

    def trace_ghost(
        self,
        j: int,
        i: int,
        field_angle_deg: Optional[float] = None,
        xs: float = 0.0,
        ys: float = 0.0,
        include_hits: bool = False,
    ) -> Optional[RayResult]:
        if not (0 <= j < i < len(self.surfaces)):
            raise ValueError("Ghost surfaces require 0 <= j < i.")
        theta = radians(float(self.config["field_angle_deg"] if field_angle_deg is None else field_angle_deg))
        origin, direction = self.front_ray(theta, xs, ys)
        n = 1.0
        glass_path = 0.0
        hits: list[np.ndarray] = []

        for k in range(0, i):
            surface = self.surfaces[k]
            hit = self.hit(origin, direction, surface)
            if hit is None:
                return None
            segment, point, normal = hit
            if n > 1.001:
                glass_path += segment
            if include_hits:
                hits.append(point.copy())
            if not surface.is_stop:
                n_after = surface.n_after
                if abs(n_after - n) > 1e-12:
                    new_direction = refract(direction, normal, n, n_after)
                    if new_direction is None:
                        return None
                    direction = new_direction
                n = n_after
            origin = point

        surface = self.surfaces[i]
        hit = self.hit(origin, direction, surface)
        if hit is None:
            return None
        segment, point, normal = hit
        if n > 1.001:
            glass_path += segment
        if include_hits:
            hits.append(point.copy())
        direction = reflect(direction, normal)
        origin = point

        for k in range(i - 1, j, -1):
            surface = self.surfaces[k]
            hit = self.hit(origin, direction, surface)
            if hit is None:
                return None
            segment, point, normal = hit
            if n > 1.001:
                glass_path += segment
            if include_hits:
                hits.append(point.copy())
            if not surface.is_stop:
                n_next = surface.n_before
                if abs(n_next - n) > 1e-12:
                    new_direction = refract(direction, normal, n, n_next)
                    if new_direction is None:
                        return None
                    direction = new_direction
                n = n_next
            origin = point

        surface = self.surfaces[j]
        hit = self.hit(origin, direction, surface)
        if hit is None:
            return None
        segment, point, normal = hit
        if n > 1.001:
            glass_path += segment
        if include_hits:
            hits.append(point.copy())
        direction = reflect(direction, normal)
        origin = point

        for k in range(j + 1, len(self.surfaces)):
            surface = self.surfaces[k]
            hit = self.hit(origin, direction, surface)
            if hit is None:
                return None
            segment, point, normal = hit
            if n > 1.001:
                glass_path += segment
            if include_hits:
                hits.append(point.copy())
            if not surface.is_stop:
                n_next = surface.n_after
                if abs(n_next - n) > 1e-12:
                    new_direction = refract(direction, normal, n, n_next)
                    if new_direction is None:
                        return None
                    direction = new_direction
                n = n_next
            origin = point

        if direction[2] <= 1e-9:
            return None
        segment = (self.z_image - origin[2]) / direction[2]
        if segment <= 0.0:
            return None
        if n > 1.001:
            glass_path += segment
        image = origin + segment * direction
        return RayResult(image=np.array([float(image[0]), float(image[1])]), glass_path_mm=float(glass_path), hits=hits)


    def trace_ghost_patch(
        self,
        j: int,
        i: int,
        xs: np.ndarray,
        ys: np.ndarray,
        field_angle_deg: Optional[float] = None,
        glass_index: float = 587.56,
    ) -> dict[str, Any]:
        """Trace a coherent pupil patch through one ghost path.

        The patch is a grid of rays launched so they cross the aperture stop at
        ``(xs, ys)`` (millimetres).  All rays follow the same surface sequence,
        which lets the spherical intersections and refractions run as vectorised
        numpy operations.  Returns sensor-plane coordinates and a validity mask;
        invalid samples are those clipped by a clear aperture or iris blade or
        lost to total internal reflection.
        """
        if not (0 <= j < i < len(self.surfaces)):
            raise ValueError("Ghost surfaces require 0 <= j < i.")
        xs_arr = np.asarray(xs, dtype=float)
        ys_arr = np.asarray(ys, dtype=float)
        if xs_arr.shape != ys_arr.shape:
            raise ValueError("xs and ys must have matching shapes.")
        shape = xs_arr.shape
        X = xs_arr.reshape(-1)
        Y = ys_arr.reshape(-1)
        count = X.size
        if count == 0:
            return {
                "image": np.zeros(shape + (2,), dtype=float),
                "valid": np.zeros(shape, dtype=bool),
                "count": 0,
            }

        theta = radians(float(self.config["field_angle_deg"] if field_angle_deg is None else field_angle_deg))
        lead_mm = 10.0
        ux = tan(theta)
        height_at_stop, _ = self.stop_paraxial_slope(ux)
        stop_a = self.metrics["stop_height_factor"]
        chief_height = -height_at_stop / stop_a
        x1 = chief_height + X / stop_a
        y1 = Y / stop_a
        z0 = self.surfaces[0].z - lead_mm
        points = np.column_stack((x1 - lead_mm * ux, y1, np.full(count, z0, dtype=float)))
        directions = np.tile(
            np.array([sin(theta), 0.0, cos(theta)], dtype=float), (count, 1)
        )
        valid = np.ones(count, dtype=bool)
        stop_surface = self.stop_surface
        stop_radius = float(stop_surface.stop_radius)
        iris = self.iris
        tol = 1e-7

        glass_air = {"", "AIR", "VACUUM"}

        def refract_batch(d: np.ndarray, normal: np.ndarray, n1: float, n2: float):
            n_face = normal
            cos_i = -np.einsum("ij,ij->i", n_face, d)
            flip = cos_i < 0.0
            cos_i = np.where(flip, -cos_i, cos_i)
            n_face = np.where(flip[:, None], -n_face, n_face)
            eta = n1 / n2
            k = 1.0 - eta * eta * (1.0 - cos_i * cos_i)
            ok = k >= 0.0
            kk = np.sqrt(np.maximum(0.0, k))
            out = eta * d + (eta * cos_i - kk)[:, None] * n_face
            norm = np.sqrt(np.einsum("ij,ij->i", out, out))
            ok &= norm > 1e-15
            out = out / np.maximum(norm, 1e-30)[:, None]
            return out, ok

        def reflect_batch(d: np.ndarray, normal: np.ndarray) -> np.ndarray:
            dot = np.einsum("ij,ij->i", d, normal)
            out = d - 2.0 * dot[:, None] * normal
            norm = np.sqrt(np.einsum("ij,ij->i", out, out))
            return out / np.maximum(norm, 1e-30)[:, None]

        def intersect_batch(surface: Surface):
            semi = float(surface.stop_radius if surface.is_stop else surface.semi_diameter)
            zi = float(surface.z)
            hit = np.zeros(count, dtype=bool)
            t_best = np.zeros(count, dtype=float)
            p_best = np.zeros((count, 3), dtype=float)
            n_best = np.zeros((count, 3), dtype=float)
            if surface.radius is None:
                dz = directions[:, 2]
                ok = valid & (np.abs(dz) > 1e-14)
                t = np.zeros(count, dtype=float)
                t[ok] = (zi - points[ok, 2]) / dz[ok]
                ok &= t > 1e-8
                p = points + t[:, None] * directions
                ok &= np.hypot(p[:, 0], p[:, 1]) <= semi + 1e-4
                nz = np.where(dz > 0.0, -1.0, 1.0)
                normal = np.column_stack((np.zeros(count), np.zeros(count), nz))
                hit = ok
                t_best = np.where(ok, t, 0.0)
                p_best = np.where(ok[:, None], p, 0.0)
                n_best = np.where(ok[:, None], normal, 0.0)
            else:
                r = float(surface.radius)
                center = np.array([0.0, 0.0, zi + r], dtype=float)
                oc = points - center
                b = np.einsum("ij,ij->i", oc, directions)
                c = np.einsum("ij,ij->i", oc, oc) - r * r
                disc = b * b - c
                ok = valid & (disc >= 0.0)
                root = np.sqrt(np.maximum(0.0, disc))
                sag_limit = abs(r) - sqrt(max(0.0, r * r - semi * semi))
                for t_candidate in (-b - root, -b + root):
                    cand = ok & ~hit & (t_candidate > 1e-8)
                    p = points + t_candidate[:, None] * directions
                    cand &= np.abs(p[:, 2] - zi) <= sag_limit + 1e-4
                    cand &= np.hypot(p[:, 0], p[:, 1]) <= semi + 1e-4
                    if surface.is_stop and np.any(cand):
                        idx = np.nonzero(cand)[0]
                        px = p[idx, 0]
                        py = p[idx, 1]
                        rho = np.hypot(px, py) / stop_radius
                        acceptable = rho <= iris.max_extent + tol
                        if iris.active:
                            ang = np.arctan2(py, px)
                            seg = 2.0 * pi / iris.blades
                            diff = ((ang - iris.rotation_rad + seg / 2.0) % seg) - seg / 2.0
                            factor = (1.0 - iris.roundness) / np.cos(diff) + iris.roundness
                            acceptable &= rho <= factor + tol
                        cand[idx] &= acceptable
                    if not np.any(cand):
                        continue
                    normal = (p - center) / r
                    flip = np.einsum("ij,ij->i", normal, directions) > 0.0
                    normal = np.where(flip[:, None], -normal, normal)
                    take = cand & ~hit
                    hit |= take
                    t_best = np.where(take, t_candidate, t_best)
                    p_best = np.where(take[:, None], p, p_best)
                    n_best = np.where(take[:, None], normal, n_best)
            return hit, t_best, p_best, n_best

        def n_of(glass_name: str) -> float:
            key = str(glass_name or "").strip().upper()
            if key in glass_air or key == "STOP":
                return 1.0
            return float(self._glass_n(str(glass_name), float(glass_index)))

        current_medium = "AIR"
        n_before = []
        n_after = []
        for surface in self.surfaces:
            if surface.is_stop:
                n_before.append(n_of(current_medium))
                n_after.append(n_of(current_medium))
                continue
            left = n_of(current_medium)
            right = n_of(surface.glass_name) if surface.n_after > 1.001 else 1.0
            n_before.append(left)
            n_after.append(right)
            current_medium = surface.glass_name if surface.n_after > 1.001 else "AIR"

        n_current = n_before[0]
        # forward to i
        for k in range(0, i):
            surface = self.surfaces[k]
            if surface.is_stop:
                hit, _, p_hit, _ = intersect_batch(surface)
                valid &= hit
                points = np.where(hit[:, None], p_hit, points)
                continue
            hit, _, p_hit, normal = intersect_batch(surface)
            valid &= hit
            points = np.where(hit[:, None], p_hit, points)
            new_d, ok = refract_batch(directions, normal, n_current, n_after[k])
            valid &= ok
            directions = np.where(valid[:, None], new_d, directions)
            n_current = n_after[k]

        # reflect at i
        surface_i = self.surfaces[i]
        hit, _, p_hit, normal = intersect_batch(surface_i)
        valid &= hit
        points = np.where(hit[:, None], p_hit, points)
        new_d = reflect_batch(directions, normal)
        directions = np.where(valid[:, None], new_d, directions)

        # backward from i-1 down to j+1
        for k in range(i - 1, j, -1):
            surface = self.surfaces[k]
            if surface.is_stop:
                hit, _, p_hit, _ = intersect_batch(surface)
                valid &= hit
                points = np.where(hit[:, None], p_hit, points)
                continue
            hit, _, p_hit, normal = intersect_batch(surface)
            valid &= hit
            points = np.where(hit[:, None], p_hit, points)
            new_d, ok = refract_batch(directions, normal, n_current, n_before[k])
            valid &= ok
            directions = np.where(valid[:, None], new_d, directions)
            n_current = n_before[k]

        # reflect at j
        surface_j = self.surfaces[j]
        hit, _, p_hit, normal = intersect_batch(surface_j)
        valid &= hit
        points = np.where(hit[:, None], p_hit, points)
        new_d = reflect_batch(directions, normal)
        directions = np.where(valid[:, None], new_d, directions)

        # forward from j+1 to end
        for k in range(j + 1, len(self.surfaces)):
            surface = self.surfaces[k]
            if surface.is_stop:
                hit, _, p_hit, _ = intersect_batch(surface)
                valid &= hit
                points = np.where(hit[:, None], p_hit, points)
                continue
            hit, _, p_hit, normal = intersect_batch(surface)
            valid &= hit
            points = np.where(hit[:, None], p_hit, points)
            new_d, ok = refract_batch(directions, normal, n_current, n_after[k])
            valid &= ok
            directions = np.where(valid[:, None], new_d, directions)
            n_current = n_after[k]

        dz = directions[:, 2]
        ok = valid & (dz > 1e-9)
        segment = np.zeros(count, dtype=float)
        segment[ok] = (self.z_image - points[ok, 2]) / dz[ok]
        ok &= segment > 0.0
        images = points + segment[:, None] * directions
        images = np.where(ok[:, None], images, 0.0)
        return {
            "image": images[:, :2].reshape(shape + (2,)),
            "valid": ok.reshape(shape),
            "count": count,
        }


    def ghost_surface_indices(self) -> list[int]:
        return [
            k
            for k, s in enumerate(self.surfaces)
            if (not s.is_stop) and (abs(s.n_after - s.n_before) > 1e-6)
        ]

    def marginal_direct_rays(self, count: int = 7) -> list[RayResult]:
        results: list[RayResult] = []
        for value in np.linspace(-1.0, 1.0, count):
            ys = value * self.stop_surface.stop_radius * 0.985
            result = self.trace_direct(xs=0.0, ys=ys)
            if result is not None:
                results.append(result)
        return results
