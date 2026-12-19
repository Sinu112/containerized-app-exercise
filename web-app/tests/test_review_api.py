"""Verify review gating, persistent corrections, demo OCR jobs, and deletion."""

from copy import deepcopy

from bson import ObjectId
import pytest


def ready_report(client, database):
    response = client.post("/api/samples/within-range")
    scan = response.get_json()
    database.scans.update_one(
        {"_id": ObjectId(scan["id"])},
        {
            "$set": {
                "status": "completed",
                "result": {"raw_text": "WBC 7.2 10^9/L 4.0-11.0", "observations": []},
            }
        },
    )
    return scan


def review_payload():
    return {
        "confirmed": True,
        "observations": [
            {
                "code": "WBC",
                "value": "7.2",
                "unit": "10^9/L",
                "reference_low": "4.0",
                "reference_high": "11.0",
            }
        ],
    }


def test_demo_images_and_queue_are_real(client, database):
    samples = client.get("/api/samples").get_json()["samples"]
    assert len(samples) == 3
    for sample in samples:
        assert client.get(sample["image_url"]).mimetype == "image/png"
        response = client.post(f"/api/samples/{sample['id']}")
        assert response.status_code == 202
        report = response.get_json()
        assert report["source"] == "demo"
        assert report["status"] == "queued"
        assert report["review"] is None
        assert report["summary"] is None
        assert (
            len(database.scans.find_one({"_id": ObjectId(report["id"])})["image"])
            > 1000
        )
    assert client.post("/api/samples/unknown").status_code == 404


def test_review_requires_finished_ocr_and_confirmation(client, database):
    pending = client.post("/api/samples/within-range").get_json()
    assert (
        client.post(
            f"/api/scans/{pending['id']}/review", json=review_payload()
        ).status_code
        == 409
    )
    report = ready_report(client, database)
    path = f"/api/scans/{report['id']}/review"
    assert client.post(path, json={"observations": []}).status_code == 400
    assert (
        client.post(path, data="invalid", content_type="application/json").status_code
        == 400
    )
    response = client.post(path, json=review_payload())
    assert response.status_code == 200
    checked = response.get_json()
    assert checked["summary"]["counts"] == {
        "within_range": 1,
        "below_range": 0,
        "above_range": 0,
        "needs_review": 5,
    }
    assert checked["review"]["confirmed_at"]
    assert checked["result"]["raw_text"] == "WBC 7.2 10^9/L 4.0-11.0"
    assert (
        client.get(f"/api/scans/{report['id']}").get_json()["summary"]
        == checked["summary"]
    )


def test_review_can_be_corrected_without_replacing_ocr(client, database):
    report = ready_report(client, database)
    path = f"/api/scans/{report['id']}/review"
    client.post(path, json=review_payload())
    payload = review_payload()
    payload["observations"][0]["value"] = "12.8"
    response = client.post(path, json=payload).get_json()
    assert response["summary"]["items"][0]["status"] == "above_range"
    assert "7.2" in response["result"]["raw_text"]


def test_lost_decimal_range_requires_correction_without_overwriting_ocr(
    client, database
):
    report = ready_report(client, database)
    path = f"/api/scans/{report['id']}"
    payload = review_payload()
    payload["observations"][0]["reference_low"] = "40"
    database.scans.update_one(
        {"_id": ObjectId(report["id"])},
        {
            "$set": {
                "result": {
                    "raw_text": "WBC 7.2 10^9/L 40-11.0",
                    "observations": [payload["observations"][0].copy()],
                }
            }
        },
    )

    rejected = client.post(path + "/review", json=payload)
    assert rejected.status_code == 400
    assert "range low 40" in rejected.get_json()["error"]
    assert "range high 11.0" in rejected.get_json()["error"]
    saved = client.get(path).get_json()
    assert saved["review"] is None
    assert saved["summary"] is None

    payload["observations"][0]["reference_low"] = "4.0"
    corrected = client.post(path + "/review", json=payload)
    assert corrected.status_code == 200
    saved = corrected.get_json()
    assert saved["summary"]["items"][0]["status"] == "within_range"
    assert saved["review"]["observations"][0]["reference_low"] == "4.0"
    assert saved["result"]["observations"][0]["reference_low"] == "40"


def test_delete_removes_image_and_results(client, database):
    report = ready_report(client, database)
    path = f"/api/scans/{report['id']}"
    assert client.delete(path).status_code == 204
    assert database.scans.find_one({"_id": ObjectId(report["id"])}) is None
    assert client.get(path).status_code == 404
    assert client.get(path + "/image").status_code == 404
    assert client.delete(path).status_code == 404


def test_private_api_responses_are_not_cached(client):
    response = client.get("/api/scans")
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert client.get("/api/not-found").is_json


def test_legacy_summary_is_enriched_on_read_only_from_saved_review(client, database):
    report = ready_report(client, database)
    identifier = {"_id": ObjectId(report["id"])}
    observations = review_payload()["observations"]
    observations[0]["value"] = "12.8"
    database.scans.update_one(
        identifier,
        {
            "$set": {
                "review": {
                    "confirmed_at": "2026-12-16T12:00:00Z",
                    "observations": observations,
                },
                "summary": {
                    "items": [{"code": "WBC", "value": "old summary must not win"}]
                },
                "result": {
                    "raw_text": "WBC 1.0",
                    "observations": [{"code": "WBC", "value": "1.0"}],
                },
            }
        },
    )
    before = deepcopy(database.scans.find_one(identifier))
    detail = client.get(f"/api/scans/{report['id']}").get_json()
    listing = client.get("/api/scans").get_json()["scans"][0]
    for scan in (detail, listing):
        assert scan["summary"]["reader_version"] == 2
        assert scan["summary"]["items"][0]["value"] == "12.8"
        assert scan["summary"]["items"][0]["status"] == "above_range"
        assert scan["result"]["observations"][0]["value"] == "1.0"
    assert database.scans.find_one(identifier) == before


@pytest.mark.parametrize(
    "review",
    [
        None,
        "broken",
        {"observations": []},
        {
            "confirmed_at": "2026-12-16T12:00:00Z",
            "observations": [{"code": "WBC", "value": "7O.2"}],
        },
    ],
)
def test_bad_saved_confirmation_cannot_show_a_stale_or_ocr_based_reading(
    client, database, review
):
    report = ready_report(client, database)
    identifier = {"_id": ObjectId(report["id"])}
    database.scans.update_one(
        identifier,
        {
            "$set": {
                "review": review,
                "summary": {"reader_version": 2, "overview": {"headline": "stale"}},
                "result": {
                    "raw_text": "WBC 7.2",
                    "observations": review_payload()["observations"],
                },
            }
        },
    )
    before = deepcopy(database.scans.find_one(identifier))
    response = client.get(f"/api/scans/{report['id']}")
    assert response.status_code == 200
    assert response.get_json()["summary"] is None
    assert response.get_json()["review"] is None
    assert client.get("/api/scans").get_json()["scans"][0]["summary"] is None
    assert database.scans.find_one(identifier) == before
