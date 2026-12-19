"""Isolated application and photo fixtures for pytest-flask."""

from io import BytesIO

import mongomock
from PIL import Image
import pytest

from camera_web import create_app


@pytest.fixture
def database():
    """Give every test a fresh database."""
    return mongomock.MongoClient(tz_aware=True).test_camera


@pytest.fixture
def app(database):
    """Provide the application consumed by pytest-flask's client fixture."""
    return create_app({"TESTING": True}, database=database)


@pytest.fixture
def photo_bytes():
    """Make a small valid photo without relying on camera hardware."""
    stream = BytesIO()
    Image.new("RGB", (80, 60), "white").save(stream, "PNG")
    return stream.getvalue()
