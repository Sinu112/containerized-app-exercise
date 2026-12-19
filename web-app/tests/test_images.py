"""Test image format, dimensions, and metadata normalization."""

from io import BytesIO

from PIL import Image
import pytest

from camera_web import images


def encoded_photo(size=(50, 50), image_format="PNG"):
    stream = BytesIO()
    Image.new("RGB", size, "white").save(stream, image_format)
    return stream.getvalue()


def test_resize_preserves_aspect_ratio():
    raw, width, height = images.normalize_photo(encoded_photo((3000, 1500)))
    assert (width, height) == (2200, 1100)
    with Image.open(BytesIO(raw)) as photo:
        assert photo.format == "JPEG"
        assert not photo.getexif()


def test_reject_unsupported_and_oversized_images(monkeypatch):
    with pytest.raises(ValueError, match="JPEG, PNG, or WebP"):
        images.normalize_photo(encoded_photo(image_format="GIF"))
    monkeypatch.setattr(images, "MAX_PIXELS", 100)
    with pytest.raises(ValueError, match="25 million"):
        images.normalize_photo(encoded_photo())


def test_corrupt_photo():
    with pytest.raises(ValueError, match="not a valid"):
        images.normalize_photo(b"broken")
