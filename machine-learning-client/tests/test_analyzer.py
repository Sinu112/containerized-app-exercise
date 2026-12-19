"""Verify conservative extraction and real, offline Tesseract inference."""

from io import BytesIO
from pathlib import Path
import shutil
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont
import pytest

from camera_ml import analyzer

ROWS = [
    "WBC 7.2 10^9/L 4.0 - 11.0",
    "RBC 4.70 10^12/L 4.00 - 5.20",
    "HGB 13.6 g/dL 12.0 - 16.0",
    "HCT 41.0 % 36.0 - 46.0",
    "MCV 87.2 fL 80 - 100",
    "PLT 245 10^9/L 150 - 400",
]


def photo_bytes(size=(100, 100)):
    output = BytesIO()
    Image.new("RGB", size, "white").save(output, "PNG")
    return output.getvalue()


def test_complete_report_extracts_only_printed_values():
    observations, warnings = analyzer.parse_cbc_lines([(row, 96) for row in ROWS])
    assert warnings == []
    assert [row["code"] for row in observations] == list(analyzer.CODES)
    assert observations[0] == {
        "code": "WBC",
        "value": "7.2",
        "unit": "10^9/L",
        "reference_low": "4.0",
        "reference_high": "11.0",
        "confidence": 96.0,
        "source_line": ROWS[0],
        "needs_review": False,
    }
    assert all(not row["needs_review"] for row in observations)
    assert not any("diagnosis" in row or "flag" in row for row in observations)


@pytest.mark.parametrize(
    "line,code",
    [
        ("White Blood Cell Count (WBC): 7.2 x 10⁹/L 4.0–11.0", "WBC"),
        ("Red Blood Cells 4.70 10¹²/L4.00-5.20", "RBC"),
        ("Haemoglobin 13.6 g/dL 12.0-16.0", "HGB"),
        ("Hemoglobin 136 g/L 120 to 160", "HGB"),
        ("Hematocrit 41.0 % [36.0 - 46.0]", "HCT"),
        ("Mean Corpuscular Volume 87.2 fL Reference range: 80-100", "MCV"),
        ("Platelet Count 245 10³/μL 150-400", "PLT"),
        ("RBC4.70 10^12/L4.00-5.20", "RBC"),
        ("HGB 13.6 H g/dL 12-16", "HGB"),
        ("HGB 13.6g/dL 12-16", "HGB"),
        ("WBC 7.2K/uL 4-11", "WBC"),
    ],
)
def test_supported_aliases_and_typography(line, code):
    result = analyzer.parse_line(line)
    assert result["code"] == code
    assert result["needs_review"] is False
    assert result["source_line"] == line


@pytest.mark.parametrize(
    "line",
    [
        "WBC 7.2 10^9/L",
        "WBC 7.2 mg/dL 4-11",
        "WBC 7.2 4-11",
        "WBC 7.2 10^9/L 11-4",
        "WBC 7.2 10^9/L 4-4",
        "WBC 7.2 10^9/L 4-11 5-12",
        "WBC <0.1 10^9/L 4-11",
        "WBC 7,2 10^9/L 4-11",
        "WBC 7.2.4 10^9/L 4-11",
        "WBC unreadable",
        "WBC -1 10^9/L 4-11",
        "HGB 13.6 fL 12-16",
        "WBC 7.2 1049/L 4-11",
        "WBC 7.2 K/uL -1-11",
    ],
)
def test_ambiguous_fields_require_review(line):
    result = analyzer.parse_line(line)
    assert result["needs_review"] is True


def test_missing_range_is_never_filled_from_medical_defaults():
    result = analyzer.parse_line("HGB 13.6 g/dL")
    assert result["reference_low"] is None
    assert result["reference_high"] is None


@pytest.mark.parametrize("low,high", [("40", "11.0"), ("11.0", "11.0")])
def test_invalid_reference_interval_has_specific_warning_without_correction(low, high):
    source = f"WBC 7.2 K/ul {low}-{high}"
    rows, warnings = analyzer.parse_cbc_lines([(source, 96)])
    assert rows[0]["reference_low"] == low
    assert rows[0]["reference_high"] == high
    assert rows[0]["source_line"] == source
    assert rows[0]["value"] == "7.2"
    assert rows[0]["needs_review"] is True
    assert (
        f"WBC: extracted reference interval {low} - {high} "
        "is invalid: the lower bound must be below the upper bound. "
        "Check both bounds against the original report."
    ) in warnings
    assert not any("WBC: verify" in warning for warning in warnings)


@pytest.mark.parametrize("value", ["7O.2", "7.2abc", "7.2e3", "7,2", "7.2.4"])
def test_malformed_numeric_tokens_are_not_truncated(value):
    result = analyzer.parse_line(f"WBC {value} K/uL 4-11")
    assert result["value"] is None
    assert result["needs_review"] is True


def test_unsupported_unit_is_preserved_for_correction():
    result = analyzer.parse_line("HGB 13.6 mg/dL 12-16")
    assert result["unit"] == "mg/dL"
    assert result["reference_low"] == "12"


def test_unrecognized_rows_are_not_mapped_to_similar_codes():
    assert analyzer.parse_line("MCHC 32 g/dL 30-36") is None
    assert analyzer.parse_line("Patient asked about WBC") is None


def test_duplicates_missing_rows_and_low_confidence_are_explicit():
    rows, warnings = analyzer.parse_cbc_lines(
        [(ROWS[0], 95), (ROWS[0], 95), (ROWS[2], 40)]
    )
    assert len(rows) == 3
    assert all(row["needs_review"] for row in rows)
    assert any("Multiple WBC" in warning for warning in warnings)
    assert any("RBC" in warning and "Not found" in warning for warning in warnings)
    assert len(warnings) == len(set(warnings))


@pytest.mark.parametrize("raw", [b"", b"broken image"])
def test_reject_invalid_photos(raw):
    with pytest.raises(ValueError):
        analyzer.analyze_photo(raw)


def test_pixel_limit_is_enforced():
    with patch.object(analyzer, "MAX_PIXELS", 10):
        with pytest.raises(ValueError, match="megapixel"):
            analyzer.prepare_photo(photo_bytes())


def test_preprocessing_orients_resizes_and_grayscales():
    photo = analyzer.prepare_photo(photo_bytes())
    assert photo.mode == "L"
    assert photo.size == (200, 200)
    assert analyzer.prepare_photo(photo_bytes((1800, 200))).size == (1800, 200)


def test_ocr_word_grouping_and_confidence():
    data = {
        "text": ["", "WBC", "7.2", "10^9/L", "4-11", "HGB", "13.6"],
        "conf": [-1, "96", 100, 92, 96, 80, 100],
        "block_num": [0, 1, 1, 1, 1, 1, 1],
        "par_num": [0, 1, 1, 1, 1, 1, 1],
        "line_num": [0, 1, 1, 1, 1, 2, 2],
    }
    with patch.object(analyzer.pytesseract, "image_to_data", return_value=data) as call:
        lines = analyzer.ocr_lines(Image.new("L", (100, 100)))
    assert lines == [("WBC 7.2 10^9/L 4-11", 96.0), ("HGB 13.6", 90.0)]
    assert call.call_args.kwargs["lang"] == "eng"
    assert call.call_args.kwargs["timeout"] == 45


def test_ocr_engine_unavailable_has_clear_error():
    with patch.object(
        analyzer.pytesseract,
        "image_to_data",
        side_effect=analyzer.pytesseract.TesseractNotFoundError(),
    ):
        with pytest.raises(RuntimeError, match="engine is unavailable"):
            analyzer.ocr_lines(Image.new("L", (10, 10)))


def test_blank_report_returns_reviewable_empty_result():
    with patch.object(analyzer, "ocr_lines", return_value=[]):
        result = analyzer.analyze_photo(photo_bytes())
    assert result["raw_text"] == ""
    assert result["observations"] == []
    assert result["ocr_confidence"] == 0
    assert any("No readable text" in warning for warning in result["warnings"])


def test_analysis_contract():
    with patch.object(analyzer, "ocr_lines", return_value=[(row, 96) for row in ROWS]):
        result = analyzer.analyze_photo(photo_bytes())
    assert result["language"] == "eng"
    assert result["model"].startswith("Tesseract 5")
    assert result["ocr_confidence"] == 96
    assert result["raw_text"] == "\n".join(ROWS)
    assert len(result["observations"]) == 6


@pytest.mark.skipif(
    shutil.which("tesseract") is None, reason="Tesseract binary is not installed"
)
def test_real_tesseract_on_generated_english_report():
    font_paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/System/Library/Fonts/Menlo.ttc",
    ]
    font_path = next((path for path in font_paths if Path(path).exists()), None)
    font = (
        ImageFont.truetype(font_path, 32)
        if font_path
        else ImageFont.load_default(size=32)
    )
    photo = Image.new("RGB", (1600, 550), "white")
    canvas = ImageDraw.Draw(photo)
    for index, line in enumerate(ROWS):
        line = line.replace("10^9/L", "K/uL").replace("10^12/L", "M/uL")
        canvas.text((60, 50 + index * 70), line, fill="black", font=font)
    output = BytesIO()
    photo.save(output, "PNG")
    result = analyzer.analyze_photo(output.getvalue())
    assert {row["code"] for row in result["observations"]} == set(analyzer.CODES)
    assert [row["value"] for row in result["observations"]] == [
        "7.2",
        "4.70",
        "13.6",
        "41.0",
        "87.2",
        "245",
    ]
    assert result["ocr_confidence"] > 70
