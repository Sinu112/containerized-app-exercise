# ReportLens · Project 4

[![Web app](https://github.com/Sinu112/containerized-app-exercise/actions/workflows/web-app.yml/badge.svg?branch=main)](https://github.com/Sinu112/containerized-app-exercise/actions/workflows/web-app.yml)
[![ML client](https://github.com/Sinu112/containerized-app-exercise/actions/workflows/ml-client.yml/badge.svg?branch=main)](https://github.com/Sinu112/containerized-app-exercise/actions/workflows/ml-client.yml)

**Photograph. Review. Understand.** ReportLens turns a printed English complete
blood count (CBC) report into a clear, source-linked reading guide. Take a photo,
check the extracted numbers against the image, and explore what each measurement
means in everyday language.

Developed by [Xinyu Sun · Sinu112](https://github.com/Sinu112) for the
[Containerized App Exercise](instructions.md).

![ReportLens desktop: top navigation, soft gradient hero, and report intake](docs/images/desktop.png)

<details>
<summary>View the mobile layout</summary>
<br>
<img src="docs/images/mobile.png" width="390" alt="ReportLens mobile: compact hero, three-step workflow, and visible photo controls">
</details>

## From a camera image to a reading guide

1. **Capture or upload.** Use a phone camera, desktop webcam, image upload, or a
   clearly labeled fictional example. The web app validates and normalizes the
   image before storing it.
2. **Read with OCR.** An independent Python worker runs Tesseract's pretrained
   English OCR model, extracts six CBC observations, and saves its results and
   review warnings to MongoDB.
3. **Check every field.** Compare the value, unit, and printed reference range
   with the original image. Correct errors and explicitly confirm the review.
4. **Understand and revisit.** Read the overall summary, related measurement
   groups, individual explanations, limitations, and questions to discuss with a
   health professional. Saved reports can be reopened or deleted with their images.

The six supported measurements are **WBC, RBC, HGB, HCT, MCV, and PLT**. Missing
reference ranges stay missing, and unsupported or incomplete fields remain
unresolved. All comparisons use the range the user checked on that report.

The result page goes beyond repeating a high/low marker: it explains what each
measurement represents, relates the red-cell measurements to one another, and
provides questions matched to flagged or incomplete fields. Explanations use
deterministic educational templates linked to MedlinePlus. Processing runs
locally; no external language-model account or paid API is required.

## What was built

| Area | Implementation |
| --- | --- |
| Capture | Separate photo and file controls; desktop live preview; phone rear-camera request; explicit upload after capture; camera cleanup on close/navigation |
| OCR pipeline | Image normalization, local pretrained OCR, structured CBC extraction, uncertainty warnings, queue leases and bounded retries |
| Review | Original image alongside editable values, units and ranges; required confirmation; inline invalid-range errors; preserved original OCR |
| Reading guide | Overview, related measurement groups, six source-linked result cards, unresolved-field handling, and discussion questions |
| Persistence | MongoDB stores images, processing state, OCR output, confirmed fields and explanations; named Docker volume retains reports |
| Interface | Responsive top navigation, gradient hero, curved white reading surface, CSS glass-like objects, capsule actions, and a compact report-focused layout |
| Engineering | Separate Python dependencies and Docker images, three-service Compose stack, subsystem coverage checks, JavaScript regression tests, and integration smoke testing |

Read the [design decisions](docs/design.md) and the
[requirement-by-requirement audit](docs/project4-checklist.md).

## Three-container architecture

```mermaid
flowchart LR
    Camera[Phone camera / desktop webcam / image] --> Web[web-app<br>Flask + Gunicorn]
    Web -->|Store image and queue work| DB[(database<br>MongoDB 7)]
    DB -->|Claim queued work| ML[machine-learning-client<br>Python + Tesseract]
    ML -->|Save OCR and observations| DB
    DB -->|Read status and results| Web
    Web -->|Save confirmed review| DB
```

Both Python services connect through `pymongo`. The worker has no user interface;
Flask provides capture, progress, review, results, history, and the reading guide.
MongoDB uses its official image and is reachable only inside the Compose network.

## Run the project

Install and start Docker Desktop on macOS/Windows, or Docker Engine with Compose
v2 on Linux. Clone this repository and open a terminal in its root.

**macOS / Linux**

```sh
cp .env.example .env
docker compose up --build -d
```

**Windows PowerShell**

```powershell
Copy-Item .env.example .env
docker compose up --build -d
```

Open [localhost:5054](http://localhost:5054). Choose **A complete report**, wait
for OCR, check the fields, confirm them, and read the result. The three built-in
examples are image files that pass through the same OCR and database pipeline;
no starter database import is required.

Compose reads the ignored root `.env` automatically. No secret is required for
the local demo; [`.env.example`](.env.example) contains all settings:

| Setting | Default | Meaning |
| --- | --- | --- |
| `WEB_PORT` | `5054` | Browser-facing port; change it if that port is occupied |
| `WEB_BIND_ADDRESS` | `127.0.0.1` | Local access; use `0.0.0.0` for a trusted LAN phone demo |
| `MONGO_DB` | `reportlens` | Database name shared by the web app and worker |
| `POLL_INTERVAL` | `1` | Worker idle polling interval in seconds |

Compose supplies `MONGO_URI=mongodb://database:27017` to both Python services.
The database is created when the first report is saved.

```sh
docker compose ps
docker compose logs -f machine-learning-client

# Verify the full running stack using one disposable fictional report.
python3 scripts/smoke_test.py --base-url http://127.0.0.1:5054

# Stop the stack while retaining saved reports.
docker compose down
```

On Windows, run the smoke command with `py -3` instead of `python3`.
See [development and troubleshooting](docs/development.md) for native setup,
tests, service logs, alternative ports, and intentional data removal.

## Camera input

For a repeatable sensor demo, print a [fictional sample report](web-app/camera_web/static/samples),
photograph the sheet, and run the photo through review and results. Loading a
bundled image alone does not demonstrate a hardware sensor.

For a phone, connect it and the computer to the same trusted Wi-Fi. Set
`WEB_BIND_ADDRESS=0.0.0.0`, run `docker compose up -d`, and visit
`http://<computer-Wi-Fi-IP>:5054` on the phone. Choose **Take a photo**, then
**Read this report**. Some browsers offer a chooser instead of opening the camera;
taking a photo in the Camera app and uploading it is also supported. Restore the
loopback binding after the LAN demo.

On a desktop, **Take a photo** requests the live webcam. Allow permission, capture
a frame, then upload it. Live browser preview needs `localhost` or trusted HTTPS;
an ordinary HTTP LAN address on a phone does not qualify. See the
[camera setup instructions](docs/development.md#phone-and-webcam-demonstration).

## Validation

The latest local audit passed **170 tests**: 86 Flask tests, 55 OCR/worker tests,
and 29 JavaScript interaction tests. Python coverage is **98.93%** for the web
service and **98.76%** for the worker, exceeding the required 80%. Black and
Pylint passed, and the complete Docker HTTP smoke test passed.

The web and OCR workflows each enforce coverage and build their Docker image.
Additional workflows run Black/Pylint and start all three containers for the
HTTP smoke test. The badges above track `main`; the detailed audit links to the
GitHub runs and records reproducible local results.

The [Project 4 checklist](docs/project4-checklist.md) maps each requirement to its
implementation and records the commands and evidence used to verify it.

## Scope and limits

ReportLens is a single-user educational course prototype for clear, one-page,
printed **English CBC images**. It does not support every laboratory layout,
handwriting, Chinese reports, PDFs, differential counts, or other test types.
OCR can misread decimals and units, which is why human review is required.

It explains terms and confirmed ranges; it does not diagnose disease, prescribe
treatment, or decide urgency. This local demo has no authentication or per-user
isolation: use fictional examples on shared instances. See
[MedlinePlus: understanding lab results](https://medlineplus.gov/lab-tests/how-to-understand-your-lab-results/)
and [complete blood count](https://medlineplus.gov/lab-tests/complete-blood-count-cbc/).
