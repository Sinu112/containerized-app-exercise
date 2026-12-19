"""Rebuild fictional, printable CBC fixtures; these are not patient records."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

DESTINATION = Path(__file__).resolve().parents[1] / "web-app/camera_web/static/samples"
FONT_PATHS = (
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/arial.ttf",
)
ROWS = [
    ("WBC", "7.2", "K/uL", "4.0 - 11.0"),
    ("RBC", "4.70", "M/uL", "4.00 - 5.20"),
    ("HGB", "13.6", "g/dL", "12.0 - 16.0"),
    ("HCT", "41.0", "%", "36.0 - 46.0"),
    ("MCV", "87.2", "fL", "80.0 - 100.0"),
    ("PLT", "245", "K/uL", "150 - 400"),
]


def render_sample(sample_id, font_path):
    """Render a single-page example with explicit fictional-data labeling."""

    def font(size):
        return ImageFont.truetype(str(font_path), size)

    rows = list(ROWS)
    if sample_id == "outside-range":
        rows[0] = ("WBC", "12.8", "K/uL", "4.0 - 11.0")
        rows[2] = ("HGB", "10.8", "g/dL", "12.0 - 16.0")
    elif sample_id == "missing-range":
        rows[2] = ("HGB", "13.6", "g/dL", "")
        rows[5] = ("PLT", "245", "K/uL", "")
    image = Image.new("RGB", (1600, 1900), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1600, 24), fill="#197b8d")
    draw.text((110, 110), "REPORTLENS / DEMO DOCUMENT", font=font(30), fill="#197b8d")
    draw.text((110, 190), "Complete Blood Count", font=font(66), fill="#16334b")
    draw.text(
        (110, 280),
        "SYNTHETIC SAMPLE - NOT A PATIENT RECORD",
        font=font(31),
        fill="#555555",
    )
    draw.text(
        (110, 365), "Example ID: " + sample_id.upper(), font=font(27), fill="#333333"
    )
    draw.text(
        (110, 410),
        "English printed report / CBC without differential",
        font=font(27),
        fill="#333333",
    )
    draw.line((110, 490, 1490, 490), fill="#bacbd2", width=3)
    columns = (110, 430, 735, 1100)
    for x, title in zip(columns, ("TEST", "RESULT", "UNIT", "REFERENCE RANGE")):
        draw.text((x, 535), title, font=font(27), fill="#314c5f")
    for index, row in enumerate(rows):
        y = 640 + index * 125
        for x, cell in zip(columns, row):
            draw.text((x, y), cell, font=font(38), fill="#111111")
        draw.line((110, y + 83, 1490, y + 83), fill="#e5ebee", width=2)
    for y, text in (
        (1490, "For learning and software testing only."),
        (1550, "All values and example reference ranges are fictional."),
        (1600, "Do not use this document to make healthcare decisions."),
        (1710, "Print this page and photograph it to test camera capture."),
    ):
        draw.text((110, y), text, font=font(27), fill="#576b78")
    image.save(DESTINATION / f"{sample_id}.png", optimize=True)


def main():
    """Use an installed system font; the committed PNGs need no fonts at runtime."""
    font_path = next((Path(path) for path in FONT_PATHS if Path(path).exists()), None)
    if font_path is None:
        raise SystemExit("Install Arial or DejaVu Sans to regenerate the samples.")
    DESTINATION.mkdir(parents=True, exist_ok=True)
    for sample_id in ("within-range", "outside-range", "missing-range"):
        render_sample(sample_id, font_path)
        print(f"Generated {sample_id}.png")


if __name__ == "__main__":
    main()
