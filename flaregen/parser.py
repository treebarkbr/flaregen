"""Lens-diagram parsing: OCR table extraction plus an optional vision adapter."""

from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path
from typing import Any, Optional
from urllib import error as urlerror
from urllib import request as urlrequest

from PIL import Image, ImageOps

from .optics import SCHOTT_GLASSES, LensError, normalize_lens, synthetic_glass_name


class ParseError(LensError):
    """The diagram could not be converted into a usable prescription."""


STOP_RE = re.compile(r"\bSTOP\b|\bAPERTURE\b|\bA\.?S\.?\b|IRIS", re.IGNORECASE)
PLANE_RE = re.compile(r"(∞|\bINF(?:INITY)?\b|\bPLANO\b|\bFLAT\b)", re.IGNORECASE)
NUM_TOKEN_RE = re.compile(r"^[+\-−–]?(?:\d+(?:[.,]\d+)?|[.,]\d+)$")
NUM_FIND_RE = re.compile(r"[+\-−–]?(?:\d+(?:[.,]\d+)?|[.,]\d+)")


def _clean_token(token: str) -> str:
    return token.strip().strip(",;:()[]{}|").replace("−", "-").replace("–", "-")


def _to_float(token: str) -> Optional[float]:
    cleaned = _clean_token(token)
    if not NUM_TOKEN_RE.match(cleaned):
        return None
    cleaned = cleaned.replace(",", ".")
    try:
        return float(cleaned)
    except ValueError:
        return None


CONCAT_NUM_RE = re.compile(r"^[+\-−–]?\d+(?:[.,]\d+)?(?:[+\-−–]\d+(?:[.,]\d+)?)+$")


def _extract_numbers(line: str) -> list[float]:
    values: list[float] = []
    for token in line.split():
        cleaned = _clean_token(token)
        value = _to_float(cleaned)
        if value is not None:
            values.append(value)
            continue
        if cleaned.endswith("mm") and _to_float(cleaned[:-2]) is not None:
            values.append(float(_to_float(cleaned[:-2])))
            continue
        if CONCAT_NUM_RE.match(cleaned):
            # OCR often glues an index to a negative radius, e.g. "11-48.88".
            for match in NUM_FIND_RE.finditer(cleaned):
                part = _to_float(match.group(0))
                if part is not None:
                    values.append(part)
    return values


def parse_text_prescription(text: str, name: str = "Parsed prescription") -> dict[str, Any]:
    """Parse a whitespace/table-style prescription. Useful for tests and clipboard import."""
    warnings: list[str] = []
    raw_rows: list[dict[str, Any]] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        is_stop = bool(STOP_RE.search(stripped))
        nums = _extract_numbers(stripped)
        plane = bool(PLANE_RE.search(stripped))
        if not nums and not (is_stop and plane):
            continue
        raw_rows.append({"line": stripped, "nums": nums, "stop": is_stop, "plane": plane})
    if len(raw_rows) < 2:
        raise ParseError("No prescription rows found. Expected lines such as '48.88 8.89 1.62286 60.08'.")
    return _rows_to_lens(raw_rows, name, warnings)


def _rows_to_lens(raw_rows: list[dict[str, Any]], name: str, warnings: list[str]) -> dict[str, Any]:
    rows = [dict(row, nums=list(row["nums"])) for row in raw_rows]
    # Drop a leading surface-number column. OCR occasionally misreads one index
    # (for example 5 -> 9), so require only that most first values are small integers.
    with_values = [r for r in rows if r["nums"]]
    if len(with_values) >= 3:
        integer_like = sum(
            1 for r in with_values if len(r["nums"]) >= 2 and float(r["nums"][0]).is_integer() and 0 <= r["nums"][0] <= 15
        )
        if integer_like >= max(3, int(0.65 * len(with_values))):
            for row in rows:
                if row["nums"]:
                    row["nums"] = row["nums"][1:]
    glasses: dict[str, dict[str, float]] = {}
    surfaces: list[dict[str, Any]] = []
    for position, row in enumerate(rows, start=1):
        nums = row["nums"]
        line = row["line"]
        is_stop = bool(row["stop"])
        plane = bool(row["plane"])
        if is_stop:
            thickness = float(nums[-1]) if nums else None
            if thickness is None:
                raise ParseError(f"Stop row '{line}' has no thickness value.")
            surfaces.append(
                {
                    "radius": None,
                    "thickness": thickness,
                    "glass": "",
                    "semi_diameter": 0.0,
                    "is_stop": True,
                    "coating": "uncoated",
                }
            )
            continue
        radius: Optional[float]
        rest: list[float]
        if plane and (not nums or len(nums) <= 1):
            radius = None
            rest = list(nums)
        elif not nums:
            continue
        else:
            radius = float(nums[0])
            rest = list(nums[1:])
            if abs(radius) <= 1e-12:
                radius = None
        if not rest:
            raise ParseError(f"Row {position} ('{line}') is missing a thickness value.")
        thickness = float(rest[0])
        tail = rest[1:]
        nd: Optional[float] = None
        vd: Optional[float] = None
        semi: Optional[float] = None
        glass_name = "AIR"
        upper = line.upper()
        catalog_match = None
        for catalog_name in sorted(SCHOTT_GLASSES, key=len, reverse=True):
            if re.search(rf"(?<![A-Z0-9]){re.escape(catalog_name.upper())}(?![A-Z0-9])", upper):
                catalog_match = SCHOTT_GLASSES[catalog_name]
                break
        if catalog_match is not None:
            glass_name = catalog_match.name
            nd, vd = catalog_match.nd, catalog_match.vd
        cursor = 0
        while cursor < len(tail):
            value = tail[cursor]
            if nd is None and 1.05 < value < 2.6:
                nd = float(value)
                if cursor + 1 < len(tail) and 8.0 <= tail[cursor + 1] <= 120.0 and not (1.05 < tail[cursor + 1] < 2.6):
                    vd = float(tail[cursor + 1])
                    cursor += 2
                else:
                    cursor += 1
                continue
            if semi is None and value >= 2.6:
                semi = float(value)
            cursor += 1
        if glass_name == "AIR" and nd is not None and nd > 1.05:
            if vd is None:
                vd = 50.0
                warnings.append(f"Surface {position}: Abbe number missing; assumed Vd = {vd:g}.")
            key = synthetic_glass_name(nd, vd)
            glasses[key] = {"nd": float(nd), "vd": float(vd)}
            glass_name = key
        elif catalog_match is None and upper.find("AIR") >= 0:
            glass_name = "AIR"
        if semi is None:
            semi = 25.0 if radius is None else max(2.0, min(25.0, abs(radius) * 0.9))
        surfaces.append(
            {
                "radius": radius,
                "thickness": thickness,
                "glass": glass_name,
                "semi_diameter": float(semi),
                "is_stop": False,
                "coating": "uncoated",
            }
        )
    if len(surfaces) < 2:
        raise ParseError("OCR found fewer than two optical surfaces. Make the table region larger or enter the prescription manually.")
    if not any(s["is_stop"] for s in surfaces):
        raise ParseError("No aperture stop was identified. Include a row marked STOP (or choose a preset and edit it).")
    if not any(str(s["glass"]).upper() not in {"", "AIR"} for s in surfaces):
        raise ParseError("No glass was identified. Include nd/Vd columns or glass names such as N-BK7.")
    lens = {"name": name, "glasses": glasses, "surfaces": surfaces}
    try:
        normalized = normalize_lens(lens)
    except LensError as exc:
        raise ParseError(str(exc)) from exc
    public = dict(normalized)
    public["glasses"] = {k: {"nd": float(g.nd), "vd": float(g.vd)} for k, g in normalized["glasses"].items()}
    return {"lens": public, "warnings": warnings}


def _ocr_available() -> bool:
    try:
        import pytesseract

        pytesseract.get_tesseract_version()
        return True
    except Exception:
        return False


def _preprocess(image: Image.Image) -> Image.Image:
    gray = ImageOps.grayscale(image)
    gray = ImageOps.autocontrast(gray)
    width, height = gray.size
    if width < 1500:
        scale = min(2.2, 1500.0 / max(1, width))
        gray = gray.resize((int(width * scale), int(height * scale)), Image.Resampling.LANCZOS)
    return gray.convert("RGB")


def _ocr_lines(image: Image.Image, psm: int) -> list[str]:
    import pytesseract
    from pytesseract import Output

    tessdata_dir = os.environ.get("FLAREGEN_TESSDATA_DIR", "").strip()
    if not tessdata_dir:
        bundled = Path(__file__).resolve().parent / "data" / "tessdata"
        if (bundled / "eng.traineddata").exists():
            tessdata_dir = str(bundled)
    cmd = f"--psm {psm} -c preserve_interword_spaces=1"
    if tessdata_dir:
        cmd += f' --tessdata-dir "{tessdata_dir}"'
    data = pytesseract.image_to_data(image, config=cmd, output_type=Output.DICT)
    grouped: dict[tuple[int, int, int], list[tuple[int, str]]] = {}
    for i, text in enumerate(data["text"]):
        word = (text or "").strip()
        if not word:
            continue
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            conf = -1.0
        if conf < 25:
            continue
        key = (int(data["block_num"][i]), int(data["par_num"][i]), int(data["line_num"][i]))
        grouped.setdefault(key, []).append((int(data["left"][i]), word))
    lines = []
    for key in sorted(grouped):
        words = [w for _, w in sorted(grouped[key], key=lambda item: item[0])]
        if words:
            lines.append(" ".join(words))
    return lines


VISION_PROMPT = """You extract the optical prescription from a lens diagram or lens table image.
Return STRICT JSON only, with this shape:
{"surfaces":[{"radius_mm": number or null (null for plano/infinity), "thickness_mm": number (distance to the next surface, positive), "glass": "AIR" or glass label, "nd": number or null, "vd": number or null, "semi_diameter_mm": number or null, "is_stop": true/false}], "warnings": [string]}
Rules:
- Include every optical surface in order from the object side to the image side, including the aperture stop row.
- The stop row has radius_mm null, glass "AIR", is_stop true, and thickness_mm equal to the distance from the stop to the next surface.
- Radius, thickness, nd and vd must come from the image. Do not invent numbers; if a value is not visible set it to null and add a warning.
- If semi-diameters/clear apertures are not given, set semi_diameter_mm to null.
- Only output JSON."""


def vision_available() -> bool:
    return bool(os.environ.get("OPENAI_API_KEY", "").strip()) and not os.environ.get("FLAREGEN_DISABLE_VISION")


def _vision_parse(image_path: Path, warnings: list[str]) -> dict[str, Any]:
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise ParseError("OPENAI_API_KEY is not configured.")
    model = os.environ.get("FLAREGEN_VISION_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
    image = Image.open(image_path)
    suffix = image_path.suffix.lower()
    mime = "image/jpeg" if suffix in {".jpg", ".jpeg"} else "image/png"
    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    if suffix not in {".jpg", ".jpeg", ".png"}:
        from io import BytesIO

        buf = BytesIO()
        image.save(buf, format="PNG")
        raw = buf.getvalue()
        mime = "image/png"
    else:
        raw = image_path.read_bytes()
    data_url = f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"
    payload = {
        "model": model,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": VISION_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Extract the prescription from this lens diagram."},
                    {"type": "image_url", "image_url": {"url": data_url, "detail": "high"}},
                ],
            },
        ],
    }
    req = urlrequest.Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlrequest.urlopen(req, timeout=90) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urlerror.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise ParseError(f"Vision API error ({exc.code}): {detail}") from exc
    except Exception as exc:
        raise ParseError(f"Vision API request failed: {exc}") from exc
    try:
        content = body["choices"][0]["message"]["content"]
        document = json.loads(content)
    except Exception as exc:
        raise ParseError("Vision model did not return valid JSON.") from exc
    rows = document.get("surfaces") or []
    if not isinstance(rows, list):
        raise ParseError("Vision response has no surface list.")
    glasses: dict[str, dict[str, float]] = {}
    surfaces: list[dict[str, Any]] = []
    for index, item in enumerate(rows, start=1):
        if not isinstance(item, dict):
            continue
        is_stop = bool(item.get("is_stop"))
        thickness = item.get("thickness_mm")
        if thickness is None:
            warnings.append(f"Vision surface {index}: thickness missing; used 0.")
            thickness = 0.0
        try:
            thickness_f = float(thickness)
        except (TypeError, ValueError):
            warnings.append(f"Vision surface {index}: invalid thickness '{thickness}'; used 0.")
            thickness_f = 0.0
        semi_raw = item.get("semi_diameter_mm")
        try:
            semi = float(semi_raw) if semi_raw is not None else None
        except (TypeError, ValueError):
            semi = None
        if is_stop:
            surfaces.append(
                {
                    "radius": None,
                    "thickness": thickness_f,
                    "glass": "",
                    "semi_diameter": 0.0,
                    "is_stop": True,
                    "coating": "uncoated",
                }
            )
            continue
        radius_raw = item.get("radius_mm")
        radius: Optional[float]
        try:
            radius = None if radius_raw is None else float(radius_raw)
        except (TypeError, ValueError):
            radius = None
        nd_raw, vd_raw = item.get("nd"), item.get("vd")
        try:
            nd = None if nd_raw is None else float(nd_raw)
        except (TypeError, ValueError):
            nd = None
        try:
            vd = None if vd_raw is None else float(vd_raw)
        except (TypeError, ValueError):
            vd = None
        glass_name = "AIR"
        label = str(item.get("glass") or "").strip()
        if label.upper() in SCHOTT_GLASSES:
            catalog = SCHOTT_GLASSES[label.upper()]
            glass_name, nd, vd = catalog.name, float(catalog.nd), float(catalog.vd)
        elif nd is not None and nd > 1.05:
            if vd is None:
                vd = 50.0
                warnings.append(f"Surface {index}: Vd missing; assumed {vd:g}.")
            key = synthetic_glass_name(nd, vd)
            glasses[key] = {"nd": float(nd), "vd": float(vd)}
            glass_name = key
        if semi is None or semi <= 0:
            semi = 25.0 if radius is None else max(2.0, min(25.0, abs(radius) * 0.9))
        surfaces.append(
            {
                "radius": radius,
                "thickness": thickness_f,
                "glass": glass_name,
                "semi_diameter": float(semi),
                "is_stop": False,
                "coating": "uncoated",
            }
        )
    for warning in document.get("warnings") or []:
        if isinstance(warning, str) and warning.strip():
            warnings.append(warning.strip())
    if len(surfaces) < 2:
        raise ParseError("Vision response contained fewer than two surfaces.")
    if not any(s["is_stop"] for s in surfaces):
        raise ParseError("Vision response did not mark an aperture stop.")
    if not any(str(s["glass"]).upper() not in {"", "AIR"} for s in surfaces):
        raise ParseError("Vision response did not identify any glass.")
    try:
        normalized = normalize_lens({"name": "Diagram · vision", "glasses": glasses, "surfaces": surfaces})
    except LensError as exc:
        raise ParseError(str(exc)) from exc
    public = dict(normalized)
    public["glasses"] = {k: {"nd": float(g.nd), "vd": float(g.vd)} for k, g in normalized["glasses"].items()}
    return {"lens": public, "warnings": warnings, "method": "vision"}


def parse_diagram(image_path: str | Path, prefer_vision: bool = True) -> dict[str, Any]:
    path = Path(image_path)
    if not path.exists():
        raise ParseError(f"Diagram not found: {path}")
    warnings: list[str] = []
    vision_error: Optional[str] = None
    if prefer_vision and vision_available():
        try:
            return _vision_parse(path, warnings)
        except ParseError as exc:
            vision_error = str(exc)
    if not _ocr_available():
        raise ParseError(vision_error or "Tesseract OCR is not installed and no vision model is configured.")
    image = Image.open(path)
    processed = _preprocess(image)
    best: Optional[dict[str, Any]] = None
    best_score = -1
    errors: list[str] = []
    for psm in (6, 4, 11):
        try:
            lines = _ocr_lines(processed, psm)
        except Exception as exc:
            errors.append(f"psm {psm}: {exc}")
            continue
        text = "\n".join(lines)
        try:
            parsed = parse_text_prescription(text, name=f"{path.stem} · OCR")
        except ParseError as exc:
            errors.append(f"psm {psm}: {exc}")
            continue
        score = len(parsed["lens"]["surfaces"]) * 10
        # Prefer transforms that look like full prescriptions (multiple distinct glasses).
        score += len({s["glass"] for s in parsed["lens"]["surfaces"] if s["glass"] not in ("", "AIR")}) * 3
        if score > best_score:
            best_score = score
            best = parsed
    if best is None:
        detail = errors[-1] if errors else "no readable table"
        if vision_error:
            detail = f"Vision: {vision_error}. OCR: {detail}"
        raise ParseError(
            "Could not read a complete prescription table from the diagram "
            f"({detail}). Crop closer to the table, use a higher-resolution image, "
            "or edit the prescription manually."
        )
    best["warnings"] = warnings + list(best.get("warnings", []))
    best["method"] = "ocr"
    return best
