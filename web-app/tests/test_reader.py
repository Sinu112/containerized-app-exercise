"""Check useful reading narratives and safe enrichment of saved confirmations."""

from copy import deepcopy

import pytest

from camera_web.interpretation import (
    explain_observations,
    reading_from_saved_review,
    validate_observations,
)


def reviewed_rows(**changes):
    """Build a fictional report without sharing production sample data."""
    fixtures = [
        ("WBC", "7.2", "K/uL", "4.0", "11.0"),
        ("RBC", "4.70", "M/uL", "4.00", "5.20"),
        ("HGB", "13.6", "g/dL", "12.0", "16.0"),
        ("HCT", "41.0", "%", "36.0", "46.0"),
        ("MCV", "87.2", "fL", "80.0", "100.0"),
        ("PLT", "245", "K/uL", "150", "400"),
    ]
    fields = ("code", "value", "unit", "reference_low", "reference_high")
    rows = [
        {**dict(zip(fields, fixture)), **changes.get(fixture[0], {})}
        for fixture in fixtures
    ]
    return validate_observations({"confirmed": True, "observations": rows})


def test_flagged_report_narrative_uses_confirmed_statuses_and_related_questions():
    rows = reviewed_rows(WBC={"value": "12.8"}, HGB={"value": "10.8"})
    summary = explain_observations(rows)
    assert summary["reader_version"] == 2
    assert summary["overview"]["focus_codes"] == ["WBC", "HGB"]
    assert summary["overview"]["missing_codes"] == []
    assert "WBC is above" in summary["overview"]["text"]
    assert "HGB is below" in summary["overview"]["text"]
    assert summary["counts"] == {
        "within_range": 4,
        "above_range": 1,
        "below_range": 1,
        "needs_review": 0,
    }
    assert summary["questions"][0]["codes"] == ["WBC", "HGB"]
    assert any(
        question["codes"] == ["RBC", "HGB", "HCT", "MCV"]
        for question in summary["questions"]
    )
    assert all(
        question["text"] and question["reason"] for question in summary["questions"]
    )


def test_in_range_report_does_not_claim_health_or_invent_a_trend():
    summary = explain_observations(reviewed_rows())
    assert summary["overview"]["focus_codes"] == []
    assert summary["overview"]["missing_codes"] == []
    assert "does not establish your overall health" in summary["overview"]["text"]
    assert (
        "single report cannot establish a trend" in summary["questions"][-1]["reason"]
    )
    assert all(item["status"] == "within_range" for item in summary["items"])


def test_incomplete_and_unsupported_rows_stay_out_of_focus_comparisons():
    summary = explain_observations(
        reviewed_rows(HGB={"reference_high": None}, PLT={"unit": "unknown"})
    )
    assert summary["overview"]["focus_codes"] == []
    assert summary["overview"]["missing_codes"] == ["HGB", "PLT"]
    assert summary["counts"]["within_range"] == 4
    assert summary["counts"]["needs_review"] == 2
    assert "partial" in summary["overview"]["headline"].lower()
    unresolved = [item for item in summary["items"] if item["status"] == "needs_review"]
    assert all("remains unresolved" in item["reading_note"] for item in unresolved)
    assert any(
        question["codes"] == ["HGB", "PLT"] and "unclear" in question["text"]
        for question in summary["questions"]
    )


def test_wholly_unresolved_report_does_not_generate_a_comparison_or_trend_question():
    rows = validate_observations({"confirmed": True, "observations": [{"code": "WBC"}]})
    summary = explain_observations(rows)
    assert summary["counts"]["needs_review"] == 6
    assert summary["overview"]["focus_codes"] == []
    assert len(summary["overview"]["missing_codes"]) == 6
    assert "None of the six" in summary["overview"]["text"]
    assert len(summary["questions"]) == 1
    assert "unclear details" in summary["questions"][0]["text"]


@pytest.mark.parametrize("code", ["WBC", "RBC", "HGB", "HCT", "MCV", "PLT"])
@pytest.mark.parametrize(
    "value,expected", [("0", "lower than"), ("999999", "higher than")]
)
def test_status_aware_notes_preserve_values_without_assigning_severity(
    code, value, expected
):
    rows = reviewed_rows(**{code: {"value": value}})
    summary = explain_observations(rows)
    item = next(item for item in summary["items"] if item["code"] == code)
    assert expected in item["reading_note"]
    assert item["value"] == value
    assert item["limitation"]
    assert summary["overview"]["focus_codes"] == [code]
    assert not {"diagnosis", "severity", "risk_score", "treatment"}.intersection(item)


def test_groups_explain_all_six_metrics_and_source_links_remain_authoritative():
    summary = explain_observations(reviewed_rows())
    assert [group["codes"] for group in summary["reading_groups"]] == [
        ["WBC"],
        ["RBC", "HGB", "HCT", "MCV"],
        ["PLT"],
    ]
    source_urls = {source["url"] for source in summary["sources"]}
    for entry in summary["items"] + summary["reading_groups"]:
        assert entry["source_url"] in source_urls
        assert entry["source_url"].startswith("https://medlineplus.gov/lab-tests/")
        assert entry["limitation"]
    assert summary["source_url"] in source_urls
    assert summary["note"]
    # A caller changing one response must not mutate future shared group content.
    summary["reading_groups"][0]["codes"].append("unknown")
    assert explain_observations(reviewed_rows())["reading_groups"][0]["codes"] == [
        "WBC"
    ]


def test_valid_legacy_review_is_enriched_without_modifying_saved_fields():
    saved = {"confirmed_at": "2026-12-16T12:00:00Z", "observations": reviewed_rows()}
    before = deepcopy(saved)
    checked, summary = reading_from_saved_review(saved)
    assert checked == before
    assert saved == before
    assert summary["reader_version"] == 2
    assert summary["counts"]["within_range"] == 6


@pytest.mark.parametrize(
    "saved",
    [
        None,
        [],
        "broken",
        {},
        {"confirmed_at": 123},
        {"confirmed_at": "not a date", "observations": []},
        {"confirmed_at": "2026-12-16T12:00:00Z", "observations": []},
        {"observations": [{"code": "WBC", "value": "7.2"}]},
        {
            "confirmed_at": "2026-12-16T12:00:00Z",
            "observations": [{"code": "WBC", "value": "7O.2"}],
        },
        {
            "confirmed_at": "2026-12-16T12:00:00Z",
            "observations": [{"code": "WBC"}, {"code": "WBC"}],
        },
        {
            "confirmed_at": "2026-12-16T12:00:00Z",
            "observations": [
                {"code": "WBC", "reference_low": "40", "reference_high": "11"}
            ],
        },
    ],
)
def test_malformed_or_unconfirmed_legacy_review_has_no_reading(saved):
    assert reading_from_saved_review(saved) == (None, None)
