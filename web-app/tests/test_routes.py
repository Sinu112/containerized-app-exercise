"""Test upload validation, database persistence, and the HTTP contract."""

from io import BytesIO
from unittest.mock import patch

from bson import ObjectId
from pymongo.errors import ConnectionFailure

from camera_web import create_app


def upload(client, raw, **fields):
    """Post a photo using the same multipart contract as the browser."""
    return client.post(
        "/api/scans", data={"photo": (BytesIO(raw), "test.png"), **fields}
    )


def test_dashboard(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"ReportLens" in response.data


def test_upload_round_trip(client, database, photo_bytes):
    response = upload(client, photo_bytes, source="camera")
    assert response.status_code == 202
    scan = response.get_json()
    assert scan["status"] == "queued"
    assert scan["source"] == "camera"
    assert scan["width"] == 80
    assert "image" not in scan
    stored = database.scans.find_one({"_id": ObjectId(scan["id"])})
    assert stored["image"].startswith(b"\xff\xd8")
    assert stored["attempts"] == 0
    assert client.get(f"/api/scans/{scan['id']}").get_json() == scan
    assert client.get("/api/scans").get_json()["scans"] == [scan]
    image = client.get(scan["image_url"])
    assert image.mimetype == "image/jpeg"
    assert image.headers["Cache-Control"] == "no-store"


def test_invalid_uploads(client, photo_bytes):
    assert client.post("/api/scans").status_code == 400
    assert upload(client, b"not an image").status_code == 400
    assert upload(client, photo_bytes, source="unknown").status_code == 400
    assert upload(client, b"x" * (5 * 1024 * 1024)).status_code == 413


def test_unknown_scans(client):
    for scan_id in ("invalid", str(ObjectId())):
        assert client.get(f"/api/scans/{scan_id}").status_code == 404
        assert client.get(f"/api/scans/{scan_id}/image").status_code == 404


def test_results_and_history_limit(client, database, photo_bytes):
    for _ in range(32):
        upload(client, photo_bytes)
    latest = client.get("/api/scans").get_json()["scans"]
    assert len(latest) == 30
    database.scans.update_one(
        {"_id": ObjectId(latest[0]["id"])},
        {"$set": {"status": "completed", "result": {"example_metric": 3}}},
    )
    detail = client.get(f"/api/scans/{latest[0]['id']}").get_json()
    assert detail["result"] == {"example_metric": 3}


def test_database_errors_and_health(client, database):
    with patch.object(database, "command", return_value={"ok": 1}):
        assert client.get("/health").status_code == 200
    with patch.object(database, "command", side_effect=ConnectionFailure("offline")):
        assert client.get("/health").status_code == 503
    with patch.object(database.scans, "find", side_effect=ConnectionFailure("offline")):
        assert client.get("/api/scans").status_code == 503


def test_app_configures_real_client_without_connecting():
    app = create_app({"MONGO_URI": "mongodb://localhost:27099", "MONGO_DB": "isolated"})
    assert app.extensions["database"].name == "isolated"
    app.extensions["mongo_client"].close()
