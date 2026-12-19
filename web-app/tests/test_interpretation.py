"""Check exact interval comparisons, explicit review, and fail-closed inputs."""

from copy import deepcopy

import pytest

from camera_web.interpretation import explain_observations, validate_observations


def checked_payload(**changes):
    """Make one fully specified row; intentionally do not supply default ranges in app."""
    row = {
        "code": "WBC",
        "value": "7.2",
        "unit": "10^9/L",
        "reference_low": "4.0",
        "reference_high": "11.0",
    }
    row.update(changes)
    return {"confirmed": True, "observations": [row]}


@pytest.mark.parametrize(
    "value,status",
    [
        ("3.9", "below_range"),
        ("4.0", "within_range"),
        ("11", "within_range"),
        ("11.01", "above_range"),
    ],
)
def test_own_report_boundaries_are_inclusive(value, status):
    rows = validate_observations(checked_payload(value=value))
    result = explain_observations(rows)
    assert result["items"][0]["status"] == status
    assert result["counts"]["needs_review"] == 5
    assert result["counts"][status] == 1
    assert all(
        item["source_url"].startswith("https://medlineplus.gov/")
        for item in result["items"]
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"value": ""},
        {"reference_low": None},
        {"reference_high": ""},
        {"unit": ""},
        {"unit": "g/dL"},
    ],
)
def test_missing_or_incompatible_fields_are_not_interpreted(changes):
    result = explain_observations(validate_observations(checked_payload(**changes)))
    assert result["counts"]["needs_review"] == 6
    assert result["items"][0]["status"] == "needs_review"


def test_microliter_notation_and_exact_decimals():
    rows = validate_observations(
        checked_payload(
            value="0.3", unit="10^3/µL", reference_low="0.1", reference_high="0.3"
        )
    )
    assert explain_observations(rows)["items"][0]["status"] == "within_range"


@pytest.mark.parametrize(
    "payload",
    [
        None,
        [],
        {},
        {"confirmed": False},
        {"confirmed": True, "observations": []},
        {"confirmed": True, "observations": "wrong"},
        {"confirmed": True, "observations": ["wrong"]},
    ],
)
def test_explicit_valid_review_is_required(payload):
    with pytest.raises(ValueError):
        validate_observations(payload)


@pytest.mark.parametrize(
    "value", [True, [], {}, "NaN", "Infinity", "-1", "<5", "1,000", "1e3", "1O.4"]
)
def test_ambiguous_or_nonfinite_results_are_rejected(value):
    with pytest.raises(ValueError):
        validate_observations(checked_payload(value=value))


@pytest.mark.parametrize(
    "changes",
    [
        {"code": "ALT"},
        {"code": []},
        {"unit": []},
        {"unit": "x" * 33},
        {"reference_low": "12", "reference_high": "11"},
        {"reference_low": "11", "reference_high": "11"},
    ],
)
def test_bad_units_codes_and_ranges_are_rejected(changes):
    with pytest.raises(ValueError):
        validate_observations(checked_payload(**changes))


def test_duplicate_codes_and_excess_rows_rejected():
    payload = checked_payload()
    payload["observations"] *= 2
    with pytest.raises(ValueError):
        validate_observations(payload)
    payload["observations"] *= 4
    with pytest.raises(ValueError):
        validate_observations(payload)


def test_review_does_not_modify_original_ocr_data():
    payload = checked_payload(value=7.2)
    original = deepcopy(payload)
    reviewed = validate_observations(payload)
    assert payload == original
    assert reviewed[0]["value"] == "7.2"
    assert reviewed[1]["value"] is None


def test_whitespace_is_missing_not_zero():
    reviewed = validate_observations(checked_payload(value="  "))
    assert reviewed[0]["value"] is None
