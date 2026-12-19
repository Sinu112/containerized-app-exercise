"""Dashboard and JSON endpoints backed by the MongoDB scan queue."""

from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

from bson import Binary, ObjectId
from bson.errors import InvalidId
from flask import (
    Blueprint,
    abort,
    current_app,
    jsonify,
    render_template,
    request,
    send_file,
)
from werkzeug.utils import secure_filename

from camera_web.images import normalize_photo
from camera_web.interpretation import (
    explain_observations,
    reading_from_saved_review,
    validate_observations,
)
from camera_web.samples import SAMPLES

pages = Blueprint("pages", __name__)


def public_scan(scan):
    """Serialize only public metadata, without returning image bytes."""
    review, summary = (None, None)
    if scan["status"] == "completed":
        review, summary = reading_from_saved_review(scan.get("review"))
    return {
        "id": str(scan["_id"]),
        "filename": scan["filename"],
        "source": scan["source"],
        "status": scan["status"],
        "created_at": scan["created_at"]
        .replace(tzinfo=timezone.utc)
        .isoformat(timespec="milliseconds"),
        "width": scan["width"],
        "height": scan["height"],
        "result": scan.get("result"),
        "error": scan.get("error"),
        "review": review,
        "summary": summary,
        "image_url": f"/api/scans/{scan['_id']}/image",
    }


def find_scan(scan_id, include_image=False):
    """Return a scan or a 404 for missing or malformed identifiers."""
    try:
        object_id = ObjectId(scan_id)
    except InvalidId:
        abort(404)
    projection = None if include_image else {"image": 0}
    scan = current_app.extensions["database"].scans.find_one(
        {"_id": object_id}, projection
    )
    if scan is None:
        abort(404, description="Report not found.")
    return scan


@pages.get("/")
def dashboard():
    """Render the camera and history dashboard."""
    return render_template("index.html")


@pages.get("/health")
def health():
    """Report database connectivity for container health checks."""
    current_app.extensions["database"].command("ping")
    return jsonify(status="ok")


@pages.post("/api/scans")
def create_scan():
    """Validate a photo and enqueue work for the ML container."""
    photo = request.files.get("photo")
    if photo is None or not photo.filename:
        return jsonify(error="Choose a photo or capture a camera frame."), 400
    source = request.form.get("source", "upload")
    if source not in {"camera", "upload"}:
        return jsonify(error="Source must be camera or upload."), 400
    try:
        image, width, height = normalize_photo(photo.read())
    except ValueError as error:
        return jsonify(error=str(error)), 400
    scan = queue_scan(image, width, height, photo.filename, source)
    return jsonify(public_scan(scan)), 202


def queue_scan(image, width, height, filename, source):
    """Store an image and enqueue OCR work; the worker owns the analysis stage."""
    scan = {
        "filename": secure_filename(filename)[:120] or "report.jpg",
        "source": source,
        "status": "queued",
        "created_at": datetime.now(timezone.utc),
        "width": width,
        "height": height,
        "image": Binary(image),
        "attempts": 0,
    }
    current_app.extensions["database"].scans.insert_one(scan)
    return scan


@pages.get("/api/scans")
def list_scans():
    """Return the latest 30 scans, newest first."""
    scans = (
        current_app.extensions["database"]
        .scans.find({}, {"image": 0})
        .sort([("created_at", -1), ("_id", -1)])
        .limit(30)
    )
    return jsonify(scans=[public_scan(scan) for scan in scans])


@pages.get("/api/scans/<scan_id>")
def scan_detail(scan_id):
    """Expose the processing state of one scan."""
    return jsonify(public_scan(find_scan(scan_id)))


@pages.get("/api/scans/<scan_id>/image")
def scan_image(scan_id):
    """Serve the normalized JPEG stored alongside a scan."""
    response = send_file(
        BytesIO(find_scan(scan_id, include_image=True)["image"]), mimetype="image/jpeg"
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@pages.get("/api/samples")
def list_samples():
    """List bundled fictional reports; no patient data is included."""
    return jsonify(
        samples=[
            {"id": sample_id, **sample, "image_url": f"/static/samples/{sample_id}.png"}
            for sample_id, sample in SAMPLES.items()
        ]
    )


@pages.post("/api/samples/<sample_id>")
def create_sample(sample_id):
    """Run the real OCR pipeline on a selected synthetic sample."""
    if sample_id not in SAMPLES:
        abort(404, description="Sample not found.")
    path = Path(current_app.static_folder) / "samples" / f"{sample_id}.png"
    image, width, height = normalize_photo(path.read_bytes())
    scan = queue_scan(image, width, height, f"demo-{sample_id}.jpg", "demo")
    return jsonify(public_scan(scan)), 202


@pages.post("/api/scans/<scan_id>/review")
def review_scan(scan_id):
    """Interpret only fields explicitly checked by the user against their report."""
    scan = find_scan(scan_id)
    if scan["status"] != "completed" or not isinstance(
        (scan.get("result") or {}).get("observations"), list
    ):
        return (
            jsonify(error="Wait for text extraction to finish before reviewing."),
            409,
        )
    try:
        observations = validate_observations(request.get_json(silent=True))
    except ValueError as error:
        return jsonify(error=str(error)), 400
    review = {
        "confirmed_at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "observations": observations,
    }
    summary = explain_observations(observations)
    updated = current_app.extensions["database"].scans.update_one(
        {"_id": scan["_id"], "status": "completed"},
        {"$set": {"review": review, "summary": summary}},
    )
    if not updated.matched_count:
        return (
            jsonify(error="This report is no longer available. Refresh the history."),
            409,
        )
    scan.update(review=review, summary=summary)
    return jsonify(public_scan(scan))


@pages.delete("/api/scans/<scan_id>")
def delete_scan(scan_id):
    """Delete a report, its stored image, extracted text, and checked results."""
    scan = find_scan(scan_id)
    current_app.extensions["database"].scans.delete_one({"_id": scan["_id"]})
    return "", 204
