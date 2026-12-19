"""Explain checked CBC fields using a small, cited educational vocabulary."""

from datetime import datetime
from decimal import Decimal
import re

CBC_SOURCE = "https://medlineplus.gov/lab-tests/complete-blood-count-cbc/"
RANGE_SOURCE = "https://medlineplus.gov/lab-tests/how-to-understand-your-lab-results/"
WBC_SOURCE = "https://medlineplus.gov/lab-tests/white-blood-count-wbc/"
MCV_SOURCE = "https://medlineplus.gov/lab-tests/mcv-mean-corpuscular-volume/"
PLATELET_SOURCE = "https://medlineplus.gov/lab-tests/platelet-tests/"
HEMOGLOBIN_SOURCE = "https://medlineplus.gov/lab-tests/hemoglobin-test/"
CATALOG = {
    "WBC": {
        "name": "White blood cells",
        "explanation": (
            "White blood cells help defend your body against infections. "
            "WBC counts all white cell types together."
        ),
        "measurement": "total white blood cell count",
        "reading_context": "This total combines the different white-cell types.",
        "limitation": (
            "This total does not show which white cell types account for a "
            "difference; that breakdown is a separate differential test."
        ),
        "source_url": WBC_SOURCE,
        "units": {"10^9/L", "10^3/uL", "K/uL", "cells/uL"},
    },
    "RBC": {
        "name": "Red blood cells",
        "explanation": (
            "Red blood cells carry oxygen from your lungs around your body. "
            "RBC tells you how many are in a given volume of blood."
        ),
        "measurement": "red blood cell count",
        "reading_context": "The count does not describe the average size of the cells.",
        "limitation": (
            "Read this count alongside hemoglobin, hematocrit and cell size. "
            "One result does not explain the cause of a difference."
        ),
        "source_url": CBC_SOURCE,
        "units": {"10^12/L", "10^6/uL", "M/uL", "cells/uL"},
    },
    "HGB": {
        "name": "Hemoglobin",
        "explanation": (
            "Hemoglobin is the protein in red cells that carries oxygen. "
            "HGB measures its concentration in your blood."
        ),
        "measurement": "hemoglobin concentration",
        "reading_context": (
            "This measures the oxygen-carrying protein, rather than counting cells."
        ),
        "limitation": (
            "This number alone cannot identify the cause of a high or low "
            "reading; other results and your history provide context."
        ),
        "source_url": HEMOGLOBIN_SOURCE,
        "units": {"g/dL", "g/L"},
    },
    "HCT": {
        "name": "Hematocrit",
        "explanation": (
            "Hematocrit describes how much of your blood volume is occupied "
            "by red cells. It is a proportion, rather than a cell count."
        ),
        "measurement": "proportion of blood occupied by red cells",
        "reading_context": (
            "A proportion describes blood volume, rather than the number of cells."
        ),
        "limitation": (
            "Hematocrit and RBC describe different features. Read hematocrit "
            "with the other red-cell measurements and your clinical history."
        ),
        "source_url": CBC_SOURCE,
        "units": {"%", "L/L"},
    },
    "MCV": {
        "name": "Mean corpuscular volume",
        "explanation": (
            "MCV describes the average size of your red blood cells. "
            "It adds information about cell size to the red-cell count."
        ),
        "measurement": "average red blood cell size",
        "reading_context": (
            "Average size and the number of red cells are different measurements."
        ),
        "limitation": (
            "MCV cannot diagnose a condition by itself. A value inside the "
            "listed range does not rule out a blood-related problem."
        ),
        "source_url": MCV_SOURCE,
        "units": {"fL"},
    },
    "PLT": {
        "name": "Platelets",
        "explanation": (
            "Platelets help your blood form clots to stop bleeding. "
            "PLT measures how many platelets are in your blood."
        ),
        "measurement": "platelet count",
        "reading_context": (
            "This measures platelet number, not their ability to form clots."
        ),
        "limitation": (
            "A platelet count does not measure how well platelets work. "
            "Platelet function is assessed with different tests."
        ),
        "source_url": PLATELET_SOURCE,
        "units": {"10^9/L", "10^3/uL", "K/uL", "cells/uL"},
    },
}
READING_GROUPS = (
    {
        "title": "White cells: the total and the breakdown",
        "codes": ["WBC"],
        "explanation": (
            "WBC gives a combined count of cells involved in immune defense. "
            "A differential, if ordered, gives counts of the individual types."
        ),
        "limitation": (
            "A higher or lower total cannot identify a cause on its own. "
            "Your care team reads it with other tests and your history."
        ),
        "source_url": WBC_SOURCE,
    },
    {
        "title": "Red cells: four views of oxygen-carrying cells",
        "codes": ["RBC", "HGB", "HCT", "MCV"],
        "explanation": (
            "RBC is the cell count, HGB the oxygen-carrying protein concentration, "
            "HCT the share of blood made up of red cells, and MCV their average "
            "size. These describe related features of the same cells."
        ),
        "limitation": (
            "One of these values cannot stand in for the others. "
            "Their pattern needs the rest of your health information."
        ),
        "source_url": CBC_SOURCE,
    },
    {
        "title": "Platelets: count and function are different",
        "codes": ["PLT"],
        "explanation": (
            "PLT counts the platelets that help form clots. It describes "
            "their number; platelet function tests assess how they work."
        ),
        "limitation": (
            "This count alone cannot describe your overall clotting function "
            "or explain a difference from the report's range."
        ),
        "source_url": PLATELET_SOURCE,
    },
)
SOURCES = (
    ("Complete Blood Count (CBC)", CBC_SOURCE),
    ("How to Understand Your Lab Results", RANGE_SOURCE),
    ("White Blood Count (WBC)", WBC_SOURCE),
    ("Hemoglobin Test", HEMOGLOBIN_SOURCE),
    ("MCV (Mean Corpuscular Volume)", MCV_SOURCE),
    ("Platelet Tests", PLATELET_SOURCE),
)
NUMBER = re.compile(r"^\d{1,9}(?:\.\d{1,4})?$")


def numeric_text(value, label):
    """Keep checked numbers exact; reject inequalities and uncertain OCR strings."""
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError(f"{label}: enter a number or leave it blank.")
    text = str(value).strip()
    if not text:
        return None
    if not NUMBER.fullmatch(text):
        raise ValueError(
            f"{label}: use a non-negative decimal number, or leave it blank."
        )
    return text


def validate_observations(payload):
    """Validate an explicit human review without filling in medical reference ranges."""
    if not isinstance(payload, dict) or payload.get("confirmed") is not True:
        raise ValueError(
            "Confirm that you checked the fields against the original report."
        )
    observations = payload.get("observations")
    if not isinstance(observations, list) or not 1 <= len(observations) <= 6:
        raise ValueError("Provide between one and six CBC rows to review.")
    checked = {}
    for row in observations:
        if not isinstance(row, dict):
            raise ValueError("Each CBC row must be an object.")
        code = row.get("code")
        if not isinstance(code, str) or code not in CATALOG or code in checked:
            raise ValueError("Use each supported CBC code at most once.")
        unit = row.get("unit", "")
        if not isinstance(unit, str) or len(unit) > 32:
            raise ValueError(f"{code}: the unit must be a short text label.")
        fields = {
            key: numeric_text(row.get(key), f"{code} {key.replace('_', ' ')}")
            for key in ("value", "reference_low", "reference_high")
        }
        low, high = fields["reference_low"], fields["reference_high"]
        if low is not None and high is not None and Decimal(low) >= Decimal(high):
            raise ValueError(
                f"{code}: range low {low} must be below range high {high}. "
                "Check both fields against the original photo, including decimal "
                "points, or leave unreadable range fields blank."
            )
        checked[code] = {"code": code, "unit": unit.strip(), **fields}
    return [
        checked.get(
            code,
            {
                "code": code,
                "value": None,
                "unit": "",
                "reference_low": None,
                "reference_high": None,
            },
        )
        for code in CATALOG
    ]


def compare_row(row):
    """Compare a complete checked row only with its own reported reference interval."""
    values = [row["value"], row["reference_low"], row["reference_high"]]
    if any(value is None for value in values):
        return (
            "needs_review",
            "A value or reference bound is missing. Check the original report.",
        )
    normalized = row["unit"].replace("μ", "u").replace("µ", "u")
    allowed = {unit.lower() for unit in CATALOG[row["code"]]["units"]}
    if normalized.lower() not in allowed:
        return (
            "needs_review",
            "The unit is missing or unsupported. No comparison was made.",
        )
    value, low, high = (Decimal(item) for item in values)
    if value < low:
        return "below_range", "Below the reference range you checked on this report."
    if value > high:
        return "above_range", "Above the reference range you checked on this report."
    return "within_range", "Within the reference range you checked on this report."


def reading_note(entry, status):
    """Describe a checked measurement's position without inferring a cause."""
    if status == "needs_review":
        return (
            "This reading remains unresolved. Confirm its value, unit and "
            "printed reference bounds before drawing a comparison."
        )
    position = {
        "above_range": "higher than",
        "below_range": "lower than",
        "within_range": "within",
    }[status]
    return (
        f"The {entry['measurement']} you checked is {position} this report's "
        f"reference interval. {entry['reading_context']}"
    )


def reading_overview(items, counts):
    """Build a factual narrative from the existing statuses, without risk scoring."""
    above = [item["code"] for item in items if item["status"] == "above_range"]
    below = [item["code"] for item in items if item["status"] == "below_range"]
    missing = [item["code"] for item in items if item["status"] == "needs_review"]
    focus = [
        item["code"]
        for item in items
        if item["status"] in {"above_range", "below_range"}
    ]
    sentences = []
    if focus:
        headline = "Some readings need context beyond the range"
        for codes, direction in ((above, "above"), (below, "below")):
            if codes:
                verb = "is" if len(codes) == 1 else "are"
                sentences.append(
                    f"{', '.join(codes)} {verb} {direction} the reference "
                    "range you confirmed on this report."
                )
        sentences.append("These comparisons do not identify a cause.")
    elif len(missing) == len(items):
        headline = "More details are needed for a reading"
        sentences.append("None of the six supported readings can yet be compared.")
    elif missing:
        headline = "A partial reading is available"
        sentences.append(
            f"The {counts['within_range']} comparable readings fall within "
            "their checked reference ranges."
        )
    else:
        headline = "Your checked readings fall within their listed ranges"
        sentences.append(
            "All six supported readings fall within the ranges you confirmed. "
            "This does not establish your overall health."
        )
    if missing:
        sentences.append(
            f"Unresolved readings: {', '.join(missing)}. A value, "
            "compatible unit or reference bound is missing."
        )
    sentences.append(
        "The sections below explain what each group measures and what "
        "to ask when reading this report with your care team."
    )
    return {
        "headline": headline,
        "text": " ".join(sentences),
        "focus_codes": focus,
        "missing_codes": missing,
    }


def reading_questions(items):
    """Offer contextual questions, without prescribing tests or follow-up timing."""
    comparable = [item["code"] for item in items if item["status"] != "needs_review"]
    focus = [
        item["code"]
        for item in items
        if item["status"] in {"above_range", "below_range"}
    ]
    missing = [item["code"] for item in items if item["status"] == "needs_review"]
    questions = []
    if comparable:
        questions.append(
            {
                "text": (
                    f"How do {', '.join(focus)} fit with my history and other results?"
                    if focus
                    else "How do these readings fit with my history and symptoms?"
                ),
                "reason": (
                    "The report's ranges provide a comparison; "
                    "your health history adds meaning to the numbers."
                ),
                "codes": focus or comparable,
            }
        )
    if missing:
        questions.append(
            {
                "text": (
                    "Can you help confirm the unclear details for "
                    f"{', '.join(missing)}?"
                ),
                "reason": (
                    "Those rows remain unresolved, so no range comparison "
                    "was made for them."
                ),
                "codes": missing,
            }
        )
    red_focus = [code for code in focus if code in {"RBC", "HGB", "HCT", "MCV"}]
    if red_focus:
        questions.append(
            {
                "text": (
                    "How do the red-cell count, hemoglobin, hematocrit "
                    "and size fit together?"
                ),
                "reason": (
                    "They describe different features of red cells and "
                    "should be read together."
                ),
                "codes": ["RBC", "HGB", "HCT", "MCV"],
            }
        )
    if comparable:
        questions.append(
            {
                "text": (
                    "Are earlier results from the same lab comparable "
                    "with this report?"
                ),
                "reason": (
                    "This single report cannot establish a trend. "
                    "Labs can use different methods and reference ranges."
                ),
                "codes": comparable,
            }
        )
    return questions


def explain_observations(observations):
    """Build source-linked reading cards, never diagnoses or treatment advice."""
    counts = dict.fromkeys(
        ("within_range", "below_range", "above_range", "needs_review"), 0
    )
    items = []
    for row in observations:
        entry = CATALOG[row["code"]]
        status, comparison = compare_row(row)
        counts[status] += 1
        items.append(
            {
                **row,
                "name": entry["name"],
                "explanation": entry["explanation"],
                "status": status,
                "comparison": comparison,
                "source_url": entry["source_url"],
                "reading_note": reading_note(entry, status),
                "limitation": entry["limitation"],
            }
        )
    return {
        "items": items,
        "counts": counts,
        "note": (
            "Comparisons use the ranges you checked on this report. "
            "Outside a range does not establish a diagnosis; "
            "within a range does not guarantee good health. "
            "Discuss results with a qualified health professional."
        ),
        "source_url": RANGE_SOURCE,
        "reader_version": 2,
        "overview": reading_overview(items, counts),
        "reading_groups": [
            {**group, "codes": list(group["codes"])} for group in READING_GROUPS
        ],
        "questions": reading_questions(items),
        "sources": [{"title": title, "url": url} for title, url in SOURCES],
    }


def reading_from_saved_review(review):
    """Rebuild a reading only from valid saved confirmation, without modifying it."""
    if not isinstance(review, dict) or not isinstance(review.get("confirmed_at"), str):
        return None, None
    try:
        datetime.fromisoformat(review["confirmed_at"])
        observations = validate_observations(
            {"confirmed": True, "observations": review.get("observations")}
        )
    except ValueError:
        return None, None
    checked_review = {**review, "observations": observations}
    return checked_review, explain_observations(observations)
