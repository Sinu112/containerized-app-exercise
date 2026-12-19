ReportLens English CBC OCR worker

This service claims queued MongoDB scans, reads their captured/uploaded images
with the pretrained English Tesseract LSTM OCR model, and saves extracted text,
confidence, six supported CBC observations and review warnings. Processing is
entirely local: no external AI API, training step or patient-data transfer.

Supported rows: WBC, RBC, HGB, HCT, MCV and PLT, including common English long
names. Each row should contain one result, its unit and the report's printed
low-high reference range. Unicode superscripts and dashes are normalized.
Numeric OCR errors such as 1049/L are never guessed to mean 10^9/L.

The parser preserves source text. Missing/uncertain values, incompatible units,
missing/reversed reference ranges, duplicate tests and low-confidence rows
require review. Missing reference ranges remain null. This service does not
assign clinical flags, diagnose conditions or supply medical reference ranges.
Every extracted report must be checked against its image in the web interface.

Runtime:
  Python 3.12, Pillow, pytesseract, pymongo
  System Tesseract 5 with the eng language model (included by Dockerfile)
  MONGO_URI defaults to mongodb://127.0.0.1:27017
  MONGO_DB defaults to reportlens
  POLL_INTERVAL defaults to 1 second

From this directory, after installing requirements-dev.txt:
  python -m camera_ml
  python -m pytest tests --cov=camera_ml --cov-fail-under=80
  python -m black --check camera_ml tests
  python -m pylint camera_ml

Tests include offline parser fixtures, mocked OCR failure handling, queue
leases/retries and a real generated-image OCR test when Tesseract is installed.
The worker retries database startup/outages, limits leases to three attempts,
protects against stale workers and responds to SIGTERM/SIGINT gracefully.
