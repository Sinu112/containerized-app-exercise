"""Poll a MongoDB queue and write real analysis results back to each scan."""

from datetime import datetime, timedelta, timezone
import logging
import os
import signal
import threading
from uuid import uuid4

from pymongo import MongoClient, ReturnDocument
from pymongo.errors import PyMongoError

from camera_ml.analyzer import analyze_photo

LOGGER = logging.getLogger(__name__)


def process_one(collection, analyzer=analyze_photo):
    """Claim one job atomically, recover expired leases, and persist its result."""
    now = datetime.now(timezone.utc)
    collection.update_many(
        {"status": "processing", "lease_until": {"$lt": now}, "attempts": {"$gte": 3}},
        {
            "$set": {
                "status": "failed",
                "error": "Analysis timed out after 3 attempts.",
                "completed_at": now,
            },
            "$unset": {"lease_until": "", "claim": ""},
        },
    )
    claim = str(uuid4())
    job = collection.find_one_and_update(
        {
            "attempts": {"$lt": 3},
            "$or": [
                {"status": "queued"},
                {"status": "processing", "lease_until": {"$lt": now}},
            ],
        },
        {
            "$set": {
                "status": "processing",
                "lease_until": now + timedelta(minutes=2),
                "claim": claim,
            },
            "$inc": {"attempts": 1},
        },
        sort=[("created_at", 1)],
        return_document=ReturnDocument.AFTER,
    )
    if job is None:
        return False
    try:
        result = analyzer(bytes(job["image"]))
        update = {"status": "completed", "result": result}
    except (ValueError, RuntimeError) as error:
        LOGGER.warning("Analysis failed for %s: %s", job["_id"], error)
        update = {"status": "failed", "error": "Could not analyze this photo."}
    update["completed_at"] = datetime.now(timezone.utc)
    collection.update_one(
        {"_id": job["_id"], "claim": claim, "status": "processing"},
        {
            "$set": update,
            "$unset": {
                "lease_until": "",
                "claim": "",
                "error" if update["status"] == "completed" else "result": "",
            },
        },
    )
    LOGGER.info("Scan %s: %s", job["_id"], update["status"])
    return True


def run_worker(collection, stop_event, poll_interval=1.0):
    """Keep processing until stopped; retry after temporary database outages."""
    while not stop_event.is_set():
        try:
            if process_one(collection):
                continue
        except PyMongoError:
            LOGGER.exception("Database unavailable; retrying")
        stop_event.wait(poll_interval)


def initialize_queue(collection, stop_event, poll_interval):
    """Wait for MongoDB at startup while still responding to shutdown signals."""
    while not stop_event.is_set():
        try:
            collection.create_index([("status", 1), ("created_at", 1)])
            return True
        except PyMongoError:
            LOGGER.exception("Database unavailable during startup; retrying")
            stop_event.wait(poll_interval)
    return False


def main():
    """Connect to MongoDB and handle container shutdown gracefully."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    poll_interval = max(0.1, float(os.getenv("POLL_INTERVAL", "1")))
    stop_event = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_args: stop_event.set())
    signal.signal(signal.SIGINT, lambda *_args: stop_event.set())
    with MongoClient(
        os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017"),
        serverSelectionTimeoutMS=3000,
        tz_aware=True,
    ) as mongo:
        collection = mongo[os.getenv("MONGO_DB", "reportlens")].scans
        if initialize_queue(collection, stop_event, poll_interval):
            LOGGER.info("ReportLens English CBC OCR worker ready")
            run_worker(collection, stop_event, poll_interval)
