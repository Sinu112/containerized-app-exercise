"""Exercise queue states, retries, and stale-worker protection."""

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import mongomock
from pymongo.errors import ConnectionFailure
import pytest

from camera_ml import worker


@pytest.fixture
def queue():
    return mongomock.MongoClient(tz_aware=True).test_camera.scans


def enqueue(queue, **fields):
    doc = {
        "status": "queued",
        "attempts": 0,
        "image": b"photo",
        "created_at": datetime.now(timezone.utc),
        **fields,
    }
    return queue.insert_one(doc).inserted_id


def test_success_and_empty_queue(queue):
    assert worker.process_one(queue) is False
    job_id = enqueue(queue)
    assert worker.process_one(queue, lambda raw: {"length": len(raw)}) is True
    job = queue.find_one({"_id": job_id})
    assert job["status"] == "completed"
    assert job["result"] == {"length": 5}
    assert job["attempts"] == 1
    assert "lease_until" not in job
    assert worker.process_one(queue) is False


def test_invalid_photo_becomes_failed(queue):
    job_id = enqueue(queue)
    worker.process_one(queue, Mock(side_effect=ValueError("invalid image")))
    assert queue.find_one({"_id": job_id})["status"] == "failed"


def test_expired_leases_are_retried_with_a_limit(queue):
    expired = datetime.now(timezone.utc) - timedelta(minutes=3)
    retry_id = enqueue(queue, status="processing", attempts=1, lease_until=expired)
    exhausted_id = enqueue(queue, status="processing", attempts=3, lease_until=expired)
    worker.process_one(queue, lambda _: {})
    assert queue.find_one({"_id": retry_id})["status"] == "completed"
    assert queue.find_one({"_id": retry_id})["attempts"] == 2
    assert queue.find_one({"_id": exhausted_id})["status"] == "failed"


def test_live_lease_is_not_stolen(queue):
    enqueue(
        queue,
        status="processing",
        lease_until=datetime.now(timezone.utc) + timedelta(minutes=1),
    )
    assert worker.process_one(queue) is False


def test_stale_worker_cannot_overwrite_new_claim(queue):
    job_id = enqueue(queue)

    def steal_claim(_raw):
        queue.update_one({"_id": job_id}, {"$set": {"claim": "other-worker"}})
        return {"stale": True}

    worker.process_one(queue, steal_claim)
    assert "result" not in queue.find_one({"_id": job_id})


def test_poll_loop_handles_work_and_database_failures(queue):
    stop = Mock()
    stop.is_set.side_effect = [False, False, False, True]
    with patch.object(
        worker, "process_one", side_effect=[True, False, ConnectionFailure("offline")]
    ):
        worker.run_worker(queue, stop, 0.1)
    assert stop.wait.call_count == 2


def test_main_sets_up_database_and_stops(queue):
    mongo = Mock()
    mongo.__enter__ = Mock(return_value=mongo)
    mongo.__exit__ = Mock(return_value=False)
    mongo.__getitem__ = Mock(return_value=Mock(scans=queue))
    with (
        patch.object(worker, "MongoClient", return_value=mongo),
        patch.object(worker.signal, "signal"),
        patch.object(worker, "run_worker") as run,
    ):
        worker.main()
    run.assert_called_once()


def test_startup_retries_database_and_can_stop():
    collection = Mock()
    collection.create_index.side_effect = [ConnectionFailure("offline"), None]
    stop = Mock()
    stop.is_set.side_effect = [False, False]
    assert worker.initialize_queue(collection, stop, 0.1) is True
    stop.wait.assert_called_once_with(0.1)
    stop.is_set.side_effect = [True]
    assert worker.initialize_queue(collection, stop, 0.1) is False


def test_failed_ocr_clears_stale_result(queue):
    job_id = enqueue(queue, result={"stale": True})
    worker.process_one(queue, Mock(side_effect=RuntimeError("OCR timed out")))
    job = queue.find_one({"_id": job_id})
    assert job["status"] == "failed"
    assert "result" not in job
    assert "completed_at" in job
