"""Validate uploads and strip metadata before storing a bounded JPEG."""

from io import BytesIO
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_PIXELS = 25_000_000


def normalize_photo(raw):
    """Accept JPEG/PNG/WebP photos, resize, and return JPEG bytes and dimensions."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw)) as photo:
                if photo.format not in {"JPEG", "PNG", "WEBP"}:
                    raise ValueError("Choose a JPEG, PNG, or WebP photo.")
                if photo.width * photo.height > MAX_PIXELS:
                    raise ValueError(
                        "Photo must contain no more than 25 million pixels."
                    )
                photo.load()
                normalized = ImageOps.exif_transpose(photo).convert("RGB")
                normalized.thumbnail((2200, 2200))
                # Copy pixels into a fresh image so EXIF/ICC metadata is discarded.
                clean = Image.new("RGB", normalized.size)
                clean.paste(normalized)
                output = BytesIO()
                clean.save(output, format="JPEG", quality=92)
                if output.tell() > 10 * 1024 * 1024:
                    raise ValueError(
                        "The image is too large. Crop the report and try again."
                    )
                return output.getvalue(), clean.width, clean.height
    except (
        UnidentifiedImageError,
        OSError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as error:
        raise ValueError("This file is not a valid supported photo.") from error
