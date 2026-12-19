"""Extract printed English CBC rows with Tesseract; never infer medical facts."""

from collections import Counter
from decimal import Decimal
from io import BytesIO
import re

from PIL import Image, ImageOps, UnidentifiedImageError
import pytesseract

MODEL = "Tesseract 5 English OCR + conservative CBC parser"
CODES = ("WBC", "RBC", "HGB", "HCT", "MCV", "PLT")
MAX_PIXELS = 20_000_000
NUMBER = r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)"
ALIASES = {
    "WBC": r"WBC|White\s+(?:Blood\s+)?Cell(?:s)?(?:\s+Count)?|Leukocytes",
    "RBC": r"RBC|Red\s+(?:Blood\s+)?Cell(?:s)?(?:\s+Count)?|Erythrocytes",
    "HGB": r"HGB|Hb|Ha?emoglobin",
    "HCT": r"HCT|Ha?ematocrit",
    "MCV": r"MCV|Mean\s+Corpuscular\s+Volume",
    "PLT": r"PLT|Platelets?(?:\s+Count)?",
}
LABELS = {
    code: re.compile(
        rf"^(?:{aliases})(?=\s|[:(\d<>]|$)\s*(?:\({code}\))?\s*:?\s*",
        re.IGNORECASE,
    )
    for code, aliases in ALIASES.items()
}
VALUE = re.compile(rf"^({NUMBER})(?![\d.,])")
RANGE = re.compile(
    rf"^\s*(?:ref(?:erence)?\s*(?:range|interval)?\s*:?\s*)?"
    rf"[\[(]?\s*({NUMBER})\s*(?:-|to)\s*({NUMBER})\s*[\])]?\s*$",
    re.IGNORECASE,
)
UNIT_NAMES = {
    "10^9/l": "10^9/L",
    "10^12/l": "10^12/L",
    "10^3/ul": "10^3/uL",
    "10^6/ul": "10^6/uL",
    "k/ul": "K/uL",
    "m/ul": "M/uL",
    "cells/ul": "cells/uL",
    "/ul": "cells/uL",
    "g/dl": "g/dL",
    "g/l": "g/L",
    "l/l": "L/L",
    "fl": "fL",
    "%": "%",
}
UNIT = re.compile(
    r"^(?:[x*]\s*)?(10\s*\^\s*(?:12|9|6|3)\s*/\s*[u]?l|"
    r"[km]\s*/\s*ul|cells\s*/\s*ul|/\s*ul|g\s*/\s*d?l|"
    r"l\s*/\s*l|fl|%)",
    re.IGNORECASE,
)
ALLOWED_UNITS = {
    "WBC": {"10^9/L", "10^3/uL", "K/uL", "cells/uL"},
    "RBC": {"10^12/L", "10^6/uL", "M/uL", "cells/uL"},
    "HGB": {"g/dL", "g/L"},
    "HCT": {"%", "L/L"},
    "MCV": {"fL"},
    "PLT": {"10^9/L", "10^3/uL", "K/uL", "cells/uL"},
}


def normalize_line(line):
    """Normalize typography without correcting potentially meaningful digits."""
    return (
        line.replace("¹²", "^12")
        .replace("⁹", "^9")
        .replace("³", "^3")
        .replace("⁶", "^6")
        .translate(
            str.maketrans({"µ": "u", "μ": "u", "×": "x", "–": "-", "−": "-", "—": "-"})
        )
        .strip()
    )


def extract_unit_and_range(tail):
    """Extract exact units and a single range; refuse extra numeric columns."""
    tail = re.sub(r"^[HL]\s+", "", tail.strip(), flags=re.IGNORECASE)
    unit_match = UNIT.match(tail)
    if unit_match:
        unit = UNIT_NAMES.get(re.sub(r"\s", "", unit_match[1]).lower(), unit_match[1])
        range_text = tail[unit_match.end() :].strip()
    else:
        # Keep an unfamiliar unit visible, but do not invent a supported unit.
        unknown = re.fullmatch(rf"([^\d]*?)\s*({NUMBER}\s*(?:-|to).*)", tail)
        unit, range_text = (unknown[1].strip(), unknown[2]) if unknown else (tail, "")
        if RANGE.fullmatch(tail):
            unit, range_text = "", tail
    match = RANGE.fullmatch(range_text)
    low, high = (match[1], match[2]) if match else (None, None)
    return unit, low, high


def parse_line(source_line, confidence=100.0):
    """Parse one labeled CBC row, preserving uncertain fields for human review."""
    line = normalize_line(source_line)
    label = next(
        (
            (code, match)
            for code, pattern in LABELS.items()
            if (match := pattern.match(line))
        ),
        None,
    )
    if label is None:
        return None
    code, match = label
    tail = line[match.end() :]
    value_match = VALUE.match(tail)
    if value_match:
        suffix = tail[value_match.end() :]
        if suffix and not suffix[0].isspace() and not UNIT.match(suffix):
            # A glued OCR letter/exponent may be part of the number. Do not
            # silently turn "7O.2", "7.2abc" or "7.2e3" into a numeric prefix.
            value_match = None
    value = value_match[1] if value_match else None
    unit, low, high = extract_unit_and_range(
        tail[value_match.end() :] if value_match else ""
    )
    valid_range = low is not None and 0 <= Decimal(low) < Decimal(high)
    return {
        "code": code,
        "value": value,
        "unit": unit,
        "reference_low": low,
        "reference_high": high,
        "confidence": round(float(confidence), 1),
        "source_line": source_line,
        "needs_review": (
            value is None
            or Decimal(value) < 0
            or unit not in ALLOWED_UNITS[code]
            or not valid_range
            or confidence < 85
        ),
    }


def parse_cbc_lines(lines):
    """Return all recognized rows and explicit missing/ambiguous-data warnings."""
    observations = [
        row for line, confidence in lines if (row := parse_line(line, confidence))
    ]
    counts = Counter(row["code"] for row in observations)
    warnings = []
    missing = [code for code in CODES if not counts[code]]
    if missing:
        warnings.append("Not found in OCR text: " + ", ".join(missing) + ".")
    for code, count in counts.items():
        if count > 1:
            warnings.append(
                f"Multiple {code} rows found; choose the correct row "
                "from the original report."
            )
    for row in observations:
        if counts[row["code"]] > 1:
            row["needs_review"] = True
        low, high = row["reference_low"], row["reference_high"]
        if low is not None and high is not None and Decimal(low) >= Decimal(high):
            warnings.append(
                f"{row['code']}: extracted reference interval {low} - {high} "
                "is invalid: the lower bound must be below the upper bound. "
                "Check both bounds against the original report."
            )
        elif row["needs_review"]:
            warnings.append(
                f"{row['code']}: verify the value, unit and reference range "
                "against the original image."
            )
    if not observations:
        warnings.append(
            "No supported CBC rows recognized. "
            "Use a clear English report with one test per line."
        )
    return observations, list(dict.fromkeys(warnings))


def prepare_photo(image_bytes):
    """Decode, orient and improve contrast while bounding OCR resource usage."""
    if not image_bytes:
        raise ValueError("The photo is empty.")
    try:
        with Image.open(BytesIO(image_bytes)) as photo:
            if photo.width * photo.height > MAX_PIXELS:
                raise ValueError("The photo exceeds the 20 megapixel limit.")
            gray = ImageOps.exif_transpose(photo).convert("L")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise ValueError("The photo could not be decoded.") from error
    if gray.width < 1600:
        scale = min(2.0, 1600 / gray.width)
        if gray.width * gray.height * scale**2 <= MAX_PIXELS:
            gray = gray.resize(
                (int(gray.width * scale), int(gray.height * scale)),
                Image.Resampling.LANCZOS,
            )
    return ImageOps.autocontrast(gray)


def ocr_lines(photo):
    """Run the installed trained English LSTM model and retain line confidence."""
    try:
        data = pytesseract.image_to_data(
            photo,
            lang="eng",
            config="--oem 1 --psm 6",
            output_type=pytesseract.Output.DICT,
            timeout=45,
        )
    except (
        pytesseract.TesseractNotFoundError,
        pytesseract.TesseractError,
        OSError,
    ) as error:
        raise RuntimeError(
            "The English Tesseract OCR engine is unavailable."
        ) from error
    groups = {}
    for index, word in enumerate(data["text"]):
        if not word.strip():
            continue
        key = tuple(
            data[field][index] for field in ("block_num", "par_num", "line_num")
        )
        words, confidences = groups.setdefault(key, ([], []))
        words.append(word.strip())
        confidences.append(max(0.0, min(100.0, float(data["conf"][index]))))
    return [
        (" ".join(words), sum(scores) / len(scores))
        for words, scores in groups.values()
    ]


def analyze_photo(image_bytes):
    """Extract CBC data without assigning clinical flags, diagnoses or ranges."""
    lines = ocr_lines(prepare_photo(image_bytes))
    observations, warnings = parse_cbc_lines(lines)
    if not lines:
        warnings.insert(
            0,
            "No readable text found. Retake the photo with good light "
            "and the report in focus.",
        )
    return {
        "raw_text": "\n".join(line for line, _confidence in lines),
        "observations": observations,
        "warnings": warnings,
        "model": MODEL,
        "ocr_confidence": (
            round(sum(confidence for _line, confidence in lines) / len(lines), 1)
            if lines
            else 0.0
        ),
        "language": "eng",
    }
