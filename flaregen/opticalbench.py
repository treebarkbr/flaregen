"""OpticalBench lens catalog import.

OpticalBench (https://photonstophotos.net) publishes patent lens prescriptions
as small tab-separated text files.  This module keeps a bundled title index,
fetches individual entries lazily into a local cache, and converts spherical
prescriptions into FlareGen's lens schema.
"""

from __future__ import annotations

import html
import json
import os
import re
import statistics
import urllib.error
import urllib.request
from copy import deepcopy
from pathlib import Path
from typing import Any

from .presets import BASE_CONFIG

SITE_URL = "https://photonstophotos.net/GeneralTopics/Lenses/OpticalBench"
INDEX_URL = f"{SITE_URL}/OpticalBench.htm"
DATA_URL = f"{SITE_URL}/Data/"
USER_AGENT = "FlareGen/0.1 (lens library; +https://github.com/treebarkbr/flaregen)"
_INDEX_FILE = Path(__file__).resolve().parent / "data" / "opticalbench_index.json"
_NUM_RE = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$")


class OpticalBenchError(RuntimeError):
    """Raised when an OpticalBench entry cannot be fetched or converted."""


def cache_dir() -> Path:
    override = os.environ.get("FLAREGEN_OPTICALBENCH_DIR")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".cache" / "flaregen" / "opticalbench"


def index_entries() -> list[dict[str, str]]:
    try:
        data = json.loads(_INDEX_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    entries: list[dict[str, str]] = []
    seen: set[str] = set()
    for row in data if isinstance(data, list) else []:
        if not isinstance(row, dict):
            continue
        name = str(row.get("file") or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        entries.append({"file": name, "title": str(row.get("title") or name).strip()})
    return entries


def search_entries(query: str, limit: int | None = None) -> list[dict[str, str]]:
    entries = index_entries()
    terms = [part for part in re.split(r"\s+", query.casefold().strip()) if part]
    if terms:
        def matches(entry: dict[str, str]) -> bool:
            haystack = f"{entry['title']} {entry['file']}".casefold()
            return all(term in haystack for term in terms)

        entries = [entry for entry in entries if matches(entry)]
        if terms:
            def rank(entry: dict[str, str]) -> tuple[int, str]:
                title = entry["title"].casefold()
                return (0 if title.startswith(terms[0]) else 1, title)

            entries.sort(key=rank)
    return entries if limit is None else entries[:limit]


def entry_path(filename: str) -> Path:
    return cache_dir() / Path(str(filename)).name


def _looks_like_html(payload: bytes) -> bool:
    head = payload[:256].lstrip().lower()
    return head.startswith(b"<!doctype") or head.startswith(b"<html")


def fetch_text(filename: str, timeout: float = 20.0) -> str:
    name = Path(str(filename)).name
    if not name or not name.lower().endswith(".txt"):
        raise OpticalBenchError("Invalid OpticalBench entry name.")
    path = entry_path(name)
    if path.exists():
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
            if "[lens data]" in text:
                return text
        except OSError:
            pass
    url = DATA_URL + urllib.request.quote(name)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = response.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise OpticalBenchError("This entry is not available on the OpticalBench server (404).") from exc
        raise OpticalBenchError(f"OpticalBench returned HTTP {exc.code}.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise OpticalBenchError(f"Could not reach OpticalBench: {exc}") from exc
    if _looks_like_html(payload):
        raise OpticalBenchError("OpticalBench returned an unexpected HTML page instead of a prescription.")
    text = payload.decode("utf-8", errors="replace")
    if "[lens data]" not in text:
        raise OpticalBenchError("The downloaded file does not contain OpticalBench lens data.")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass
    return text


def _split_sections(text: str) -> dict[str, list[list[str]]]:
    sections: dict[str, list[list[str]]] = {}
    current: list[str] | None = None
    for raw in text.splitlines():
        line = raw.rstrip("\r\n")
        match = re.match(r"^\s*\[([^\]]+)\]\s*$", line)
        if match:
            name = match.group(1).strip().lstrip("!").strip().casefold()
            current = []
            sections.setdefault(name, []).append(current)
            continue
        if current is not None:
            current.append(line)
    return sections


def _parse_kv(lines: list[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for line in lines:
        if not line.strip():
            continue
        if "\t" in line:
            parts = line.split("\t")
        else:
            parts = re.split(r"\s{2,}", line.strip())
        key = parts[0].strip()
        if not key:
            continue
        out[key] = [part.strip() for part in parts[1:]]
    return out


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip().replace(",", ".")
    if not text or not _NUM_RE.match(text):
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    return number if number == number and abs(number) != float("inf") else None


def _first_float(values: list[str] | None) -> float | None:
    if not values:
        return None
    for value in values:
        number = _to_float(value)
        if number is not None:
            return number
    return None


def parse_text(text: str, filename: str = "") -> dict[str, Any]:
    """Parse an OpticalBench prescription text into raw metadata and blocks."""
    sections = _split_sections(text)
    desc = _parse_kv(sections.get("descriptive data", [[]])[0])
    variables = _parse_kv(sections.get("variable distances", [[]])[0])
    constants = _parse_kv(sections.get("constants", [[]])[0]) if sections.get("constants") else {}

    title_parts = desc.get("title") or desc.get("Title") or []
    title = " ".join(part for part in title_parts if part).strip()
    if not title:
        title = Path(filename).stem if filename else "OpticalBench lens"

    lens_lines = sections.get("lens data", [[]])[0]
    rows: list[list[str]] = []
    for line in lens_lines:
        if not line.strip():
            continue
        rows.append([part.strip() for part in line.split("\t")])

    figures: list[dict[str, Any]] = []
    for block in sections.get("figure", []):
        kv = _parse_kv(block)
        source = (kv.get("source") or [""])[0]
        if not source:
            continue
        figures.append(
            {
                "source": source,
                "origin_x": _first_float(kv.get("originX")),
                "origin_y": _first_float(kv.get("originY")),
                "ppmm": _first_float(kv.get("ppmm")),
            }
        )

    asphere_lines = [line for block in sections.get("aspherical data", []) for line in block if line.strip()]
    asphere_surfaces = sorted(
        {
            (line.split("\t")[0].strip())
            for line in asphere_lines
            if line.split("\t") and line.split("\t")[0].strip()
        }
    )
    aspheres: dict[str, dict[str, Any]] = {}
    for line in asphere_lines:
        parts = line.split("\t") if "\t" in line else line.split()
        if len(parts) < 4:
            continue
        key = parts[0].strip()
        try:
            numbers = [float(part.strip()) for part in parts[1:] if part.strip()]
        except ValueError:
            continue
        if len(numbers) < 2 or not key:
            continue
        aspheres[key] = {
            "radius": numbers[0],
            "conic_constant": numbers[1],
            "coefficients": numbers[2:],
        }

    return {
        "file": Path(filename).name if filename else "",
        "title": title,
        "variables": variables,
        "constants": constants,
        "lens_rows": rows,
        "figures": figures,
        "asphere_lines": asphere_lines,
        "asphere_surfaces": asphere_surfaces,
        "aspheres": aspheres,
        "has_asphere": bool(asphere_lines),
        "focal_length": _first_float(variables.get("Focal Length")),
        "f_number": _first_float(variables.get("F-Number")),
        "angle_of_view": _first_float(variables.get("Angle of View")),
        "image_height": _first_float(variables.get("Image Height")),
        "total_length": _first_float(variables.get("Total Length")),
    }


def _variable_value(variables: dict[str, list[str]], key: str, warnings: list[str]) -> float | None:
    values = variables.get(key)
    if not values:
        folded = {name.casefold(): val for name, val in variables.items()}
        values = folded.get(key.casefold())
    if not values:
        return None
    value = _first_float(values)
    if value is None and values[0].strip().casefold() not in ("", "infinity", "undefined", "na"):
        warnings.append(f"Could not parse a numeric value for '{key}'.")
    return value


def _thickness_for(token: str, parsed: dict[str, Any], bf: float | None, warnings: list[str]) -> float:
    text = token.strip()
    if not text:
        return 0.0
    low = text.casefold()
    variables = parsed["variables"]
    if low == "infinity" or low == "inf":
        return 0.0
    if low.startswith("bf"):
        value = _variable_value(variables, text, warnings)
        if value is None:
            value = bf
        if value is None:
            warnings.append("A back-focus value was missing; using 0 mm.")
            return 0.0
        return max(0.0, value)
    if re.match(r"^d\d+", low):
        value = _variable_value(variables, text, warnings)
        if value is None:
            warnings.append(f"Variable distance '{text}' was missing; using 0 mm.")
            return 0.0
        return max(0.0, value)
    number = _to_float(text)
    if number is None:
        warnings.append(f"Unrecognized thickness '{text}'; using 0 mm.")
        return 0.0
    return number


def _is_special_plane(radius_token: str) -> bool:
    return radius_token.strip().upper() in ("CG", "FS", "OS", "AS", "INFINITY", "INF")


def _glass_key(
    name: str,
    nd: float,
    vd: float,
    glasses: dict[str, dict[str, float]],
) -> str:
    base = name.strip() or f"OB-{nd:.5f}-{vd:.2f}"
    if base.upper() in ("AIR", "STOP"):
        base = f"OB-{nd:.5f}-{vd:.2f}"
    key = base
    suffix = 2
    while key in glasses:
        existing = glasses[key]
        if abs(existing["nd"] - nd) < 1e-9 and abs(existing["vd"] - vd) < 1e-9:
            return key
        key = f"{base}#{suffix}"
        suffix += 1
    glasses[key] = {"nd": nd, "vd": vd}
    return key


def convert_parsed(
    parsed: dict[str, Any],
    *,
    filename: str = "",
    source_title: str | None = None,
) -> dict[str, Any]:
    """Convert parsed OpticalBench data to a normalized FlareGen lens + config."""
    from .optics import OpticalSystem  # local import avoids a module cycle at import time

    warnings: list[str] = []
    rows_raw = parsed.get("lens_rows") or []
    if not rows_raw:
        raise OpticalBenchError("The entry has no [lens data] rows.")

    variables = parsed.get("variables") or {}
    bf = _variable_value(variables, "Bf", warnings)

    parsed_rows: list[dict[str, Any]] = []
    for fields in rows_raw:
        t = list(fields) + [""] * max(0, 8 - len(fields))
        idx, radius_token, thick_token = t[0].strip(), t[1].strip(), t[2].strip()
        if not idx and not radius_token and not thick_token:
            continue
        nd = _to_float(t[3])
        dia = _to_float(t[4])
        vd = _to_float(t[5])
        glass_name = t[6].strip()
        radius_upper = radius_token.upper()
        idx_upper = idx.upper()
        is_as = radius_upper == "AS" or idx_upper.endswith("AS")
        is_os = radius_upper == "OS" or idx_upper.endswith("OS")
        is_stop_like = is_as or is_os
        if radius_upper in ("INFINITY", "INF") or radius_token.casefold() == "infinity":
            radius: float | None = None
        elif _is_special_plane(radius_token):
            radius = None
        else:
            radius = _to_float(radius_token)
            if radius is not None and radius == 0.0:
                radius = None
        thickness = _thickness_for(thick_token, parsed, bf, warnings)
        parsed_rows.append(
            {
                "index": idx,
                "source_key": idx,
                "radius_token": radius_token,
                "thickness": thickness,
                "nd": nd,
                "diameter": dia,
                "vd": vd,
                "glass_name": glass_name,
                "is_as": is_as,
                "is_os": is_os,
                "is_stop_like": is_stop_like,
                "radius": radius,
            }
        )
    if len(parsed_rows) < 2:
        raise OpticalBenchError("The entry has fewer than two optical surfaces.")

    has_as = any(row["is_as"] for row in parsed_rows)
    if has_as:
        stop_row = next(row for row in parsed_rows if row["is_as"])
    else:
        os_rows = [row for row in parsed_rows if row["is_os"]]
        stop_row = os_rows[0] if os_rows else None

    if stop_row is None:
        source = "F-number"
        fnum = parsed.get("f_number") or 5.0
        stop_row = {
            "index": "AS",
            "radius_token": "AS",
            "thickness": 0.0,
            "nd": None,
            "diameter": None,
            "vd": None,
            "glass_name": "",
            "is_as": True,
            "is_os": False,
            "is_stop_like": True,
            "radius": None,
            "synthetic": True,
        }
        parsed_rows.insert(0, stop_row)
        warnings.append(
            f"No aperture stop was listed; inserted a synthetic front stop from the stated F-number (~f/{fnum:g})."
        )
    else:
        source = "AS" if has_as else "OS"
        extra_stops = [row for row in parsed_rows if row is not stop_row and row["is_stop_like"]]
        if extra_stops:
            warnings.append("Multiple stop-like rows were listed; kept the first and treated the others as plane surfaces.")

    diameters = [row["diameter"] for row in parsed_rows if row["diameter"] and row["diameter"] > 0.0]
    fallback_dia = statistics.median(diameters) if diameters else 20.0
    glasses: dict[str, dict[str, float]] = {}
    surfaces: list[dict[str, Any]] = []
    glass_runs = 0
    in_glass = False
    asphere_data = parsed.get("aspheres") or {}
    asphere_by_key: dict[str, dict[str, Any]] = {}
    for key, entry in asphere_data.items():
        text = str(key).strip()
        asphere_by_key[text] = entry
        try:
            asphere_by_key[str(int(float(text)))] = entry
        except ValueError:
            pass

    for row in parsed_rows:
        thickness = float(row["thickness"])
        if row is stop_row:
            surfaces.append(
                {
                    "radius": None,
                    "thickness": thickness,
                    "glass": "",
                    "semi_diameter": 0.0,
                    "is_stop": True,
                    "coating": "",
                }
            )
            in_glass = False
            continue
        nd = row["nd"]
        vd = row["vd"]
        is_glass = bool(nd is not None and 1.0005 < nd < 3.0)
        if is_glass:
            vd_value = vd if vd is not None and vd > 0.0 else 50.0
            glass_key = _glass_key(str(row["glass_name"] or ""), float(nd), float(vd_value), glasses)
            if not in_glass:
                glass_runs += 1
                in_glass = True
        else:
            glass_key = "AIR"
            in_glass = False
        dia = row["diameter"] if row["diameter"] and row["diameter"] > 0.0 else fallback_dia
        semi = float(dia) / 2.0
        radius = row["radius"]
        source_key = str(row.get("source_key") or "").strip()
        asphere_entry = asphere_by_key.get(source_key)
        conic = float(asphere_entry.get("conic_constant", 0.0)) if asphere_entry else 0.0
        coefficients = [float(value) for value in asphere_entry.get("coefficients", [])] if asphere_entry else []
        if radius is not None and semi > 0.0:
            if asphere_entry is not None:
                if 1.0 + conic > 1e-12:
                    domain = abs(radius) / ((1.0 + conic) ** 0.5)
                    if semi >= domain:
                        semi = domain * 0.96
                        warnings.append("A clear semi-diameter exceeded its base conic domain and was clamped.")
            elif semi >= abs(radius):
                semi = abs(radius) * 0.96
                warnings.append("A clear semi-diameter exceeded its surface radius and was clamped.")
        if semi <= 0.0:
            semi = 0.1
        surface_entry: dict[str, Any] = {
            "radius": radius,
            "thickness": thickness,
            "glass": glass_key,
            "semi_diameter": round(semi, 5),
            "is_stop": False,
            "coating": "",
        }
        if asphere_entry is not None:
            surface_entry["surface_number"] = source_key
            surface_entry["conic_constant"] = conic
            surface_entry["asphere"] = coefficients
        surfaces.append(surface_entry)

    if surfaces[-1]["is_stop"]:
        raise OpticalBenchError("The prescription ends at the aperture stop.")
    if surfaces[-1]["thickness"] <= 0.0:
        surfaces[-1]["thickness"] = max(0.1, bf or 0.1)
        warnings.append("The final image distance was missing or zero; using a small positive value.")

    # A zero-thickness dummy plane sharing the previous surface vertex (for
    # example the "FS" row after the last element) has no optical power. Fold
    # its following distance into the previous surface so tracing can cross.
    cleaned_surfaces: list[dict[str, Any]] = []
    for entry in surfaces:
        if (
            cleaned_surfaces
            and entry["radius"] is None
            and not entry["is_stop"]
            and entry["thickness"] > 0.0
            and abs(float(cleaned_surfaces[-1]["thickness"])) <= 1e-12
        ):
            cleaned_surfaces[-1]["thickness"] = entry["thickness"]
            continue
        cleaned_surfaces.append(entry)
    surfaces = cleaned_surfaces

    title = str(parsed.get("title") or "OpticalBench lens").strip()
    if source_title:
        title = source_title.strip() or title
    lens: dict[str, Any] = {
        "name": title,
        "surfaces": surfaces,
        "glasses": glasses,
    }

    f_number = parsed.get("f_number")
    if f_number is None or f_number <= 0.0:
        f_number = 5.0
        warnings.append("F-number was missing; using f/5.")
    f_number = float(max(0.7, min(32.0, f_number)))
    aov = parsed.get("angle_of_view")
    field_angle = 0.0
    config = deepcopy(BASE_CONFIG)
    config["f_number"] = f_number
    config["field_angle_deg"] = field_angle

    try:
        system = OpticalSystem(lens, config)
        efl = float(system.metrics.get("efl_mm", 0.0))
        stop_radius = float(system.metrics.get("stop_radius_mm", 0.0))
        if not (efl > 0.0) or not (stop_radius > 0.0):
            raise OpticalBenchError("The converted prescription did not produce a valid positive-focusing system.")
    except OpticalBenchError:
        raise
    except Exception as exc:
        raise OpticalBenchError(f"The converted prescription could not be traced: {exc}") from exc

    stated_efl = parsed.get("focal_length")
    efl_error = None
    if stated_efl and stated_efl > 0.0:
        efl_error = (efl - stated_efl) / stated_efl
        if abs(efl_error) > 0.08:
            warnings.append(
                f"Traced EFL {efl:.3f} mm differs from the stated {stated_efl:.3f} mm by {efl_error * 100:+.1f}%."
            )
    if parsed.get("has_asphere"):
        imported_aspheres = sorted(
            {
                str(s.get("surface_number", ""))
                for s in surfaces
                if "asphere" in s
            }
        )
        if imported_aspheres:
            warnings.append(
                "Imported aspheric coefficients for surface(s) "
                + ", ".join(imported_aspheres)
                + "; paraxial power uses the base curvature."
            )
        else:
            warnings.append("The prescription flags aspheric data, but no numeric surface coefficients could be matched.")

    return {
        "file": filename or parsed.get("file", ""),
        "title": title,
        "lens": lens,
        "config": config,
        "warnings": warnings,
        "meta": {
            "focal_length": stated_efl,
            "traced_efl": efl,
            "f_number": f_number,
            "angle_of_view": aov,
            "image_height": parsed.get("image_height"),
            "surface_count": len(surfaces),
            "element_count": glass_runs,
            "glass_count": len(glasses),
            "has_asphere": bool(parsed.get("has_asphere")),
            "stop_source": source,
            "stop_radius": stop_radius,
        },
    }


def parse_and_convert(text: str, filename: str = "", title: str | None = None) -> dict[str, Any]:
    return convert_parsed(parse_text(text, filename), filename=filename, source_title=title)


def load_entry(filename: str, title: str | None = None) -> dict[str, Any]:
    """Fetch (if needed), convert, and validate one OpticalBench entry."""
    return parse_and_convert(fetch_text(filename), filename=filename, title=title)


def write_index_from_html(html_text: str, destination: Path | None = None) -> int:
    """Build the bundled title index from a saved OpticalBench.htm page."""
    entries: list[dict[str, str]] = []
    seen: set[str] = set()
    for value, raw_title in re.findall(
        r'<option[^>]*value="([^"]+)"[^>]*>(.*?)</option>', html_text, re.S | re.I
    ):
        value = html.unescape(value).strip()
        if not value.startswith("Data/") or not value.endswith(".txt"):
            continue
        name = value.split("/")[-1]
        if name in seen:
            continue
        seen.add(name)
        title = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", raw_title))).strip()
        entries.append({"file": name, "title": title or name})
    destination = destination or _INDEX_FILE
    destination.write_text(json.dumps(entries, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return len(entries)
