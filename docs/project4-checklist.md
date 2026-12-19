# Project 4 requirement audit

[Project overview](../README.md) · [Assignment text](../instructions.md) · [Development](development.md)

This checklist maps the technical and documentation requirements to the
implementation and records the validation evidence for the application.

## System requirements

| Assignment requirement | Implementation and evidence | Status |
| --- | --- | --- |
| Three separate, networked containers | [`docker-compose.yml`](../docker-compose.yml) defines the web app, OCR client and official MongoDB image | Implemented; local Compose stack verified |
| Start the entire system with Compose | One root Compose command builds and starts all services; dependency health checks gate startup | Implemented |
| Python machine-learning client in its own directory | [`camera_ml`](../machine-learning-client/camera_ml) uses a pretrained Tesseract English OCR model and structured CBC extraction | Implemented |
| Data from a camera or other hardware sensor | Phone capture and desktop webcam routes pass image bytes through the web app into the worker queue | Implemented; camera routing and upload paths covered by regression checks |
| Analysis beyond raw data collection | OCR reads text; the parser extracts values, units, ranges, confidence and review warnings for six CBC measures | Implemented |
| ML client connects with `pymongo` and saves metadata/results | [`worker.py`](../machine-learning-client/camera_ml/worker.py) claims jobs and saves OCR output, observations and processing state | Implemented |
| Flask web app with `pymongo` | [`camera_web`](../web-app/camera_web) validates images, queues work, reads progress/results and stores confirmed reviews | Implemented |
| Dashboard shows activity and analytical results | Processing states, OCR review, reading overview, measure cards, history and guide are exposed in the interface | Implemented |
| MongoDB stores shared data | Images, queue state, OCR, checked fields and reading results persist in a named volume | Implemented; persistence checked locally |
| Independent dependencies; no vendored packages | Each service has its own requirements files and Dockerfile; virtual environments and generated data are ignored | Implemented |
| Black and Pylint | Both packages and utility scripts pass their configured checks | Verified locally |
| ML pytest suite with at least 80% coverage | [`machine-learning-client/tests`](../machine-learning-client/tests) and an enforced coverage threshold | 55 tests passed; 98.76% coverage |
| Web pytest / pytest-flask with at least 80% coverage | [`web-app/tests`](../web-app/tests), `pytest-flask` dependency and an enforced coverage threshold | 86 tests passed; 98.93% coverage |
| Separate build/test CI for both Python subsystems | [`web-app.yml`](../.github/workflows/web-app.yml) and [`ml-client.yml`](../.github/workflows/ml-client.yml) run on PRs and pushes to main/master | Automated on PRs and main; see linked workflow runs |

The machine-learning component uses pretrained OCR; it does not claim to train a
diagnostic model. The web app is the sensor input path, which the assignment
explicitly allows. Bundled fictional reports provide repeatable OCR test inputs
while phone and desktop camera controls provide the sensor capture paths.

## Documentation requirements

| Requirement | Evidence |
| --- | --- |
| Plain-language project description | [README](../README.md) explains the purpose, supported data and user workflow |
| Two build/test status badges | README links the web and ML workflow badges for the main branch |
| Contributor names linked to GitHub | Xinyu Sun / Sinu112 is linked in the README; no unverified collaborators are listed |
| Setup on different platforms | Docker commands for macOS/Linux and Windows in the README; native instructions in [development.md](development.md) |
| Database setup and starter data | Compose starts MongoDB; data is created on first save; three fictional examples require no database import |
| Environment configuration | [`.env.example`](../.env.example) plus documented settings and copy commands; `.env` is ignored |
| Clear presentation of implementation | Desktop/mobile screenshots, feature table, architecture, [design decisions](design.md), tests and limitations |

## Local verification · 2026-12-18

| Check | Result |
| --- | --- |
| Flask / web Python tests | **86 passed**, **98.93%** coverage |
| OCR / worker Python tests | **55 passed**, **98.76%** coverage |
| JavaScript behavior tests | **29 passed** |
| Total automated tests | **170 passed** |
| Black | **20 files** passed |
| Pylint | Both Python packages and utility scripts scored **10/10** |
| Docker services | All three running; database and web health checks passed |
| Docker HTTP smoke | Passed: all six values, units and ranges; confirmed review; overview, guide and questions; stored results; deletion of only the test scan |

Reproducible commands are in
[development.md](development.md#tests-and-continuous-integration). These are local
results. Check the repository's
[GitHub Actions runs](https://github.com/Sinu112/containerized-app-exercise/actions)
for remote status on the current revision.

Additional exercised implementation paths include:

- Complete, flagged and missing-range synthetic reports. Missing ranges stay
  unresolved, and invalid lower/upper bounds fail with an inline error.
- Reopening confirmed reports without changing their stored review or original
  OCR; retained data after a normal stack stop and restart.
- Responsive intake, review, history and guide; single-column mobile result
  cards; image expansion and long field/error text without horizontal overflow.
- Desktop camera routing, pending permission cancellation, and simulated stream
  cleanup.

## GitHub CI evidence

The implementation at commit `2262d98` passed all four application workflows
on the Project4 pull request:

| Workflow | Result |
| --- | --- |
| [Web app](https://github.com/Sinu112/containerized-app-exercise/actions/runs/50438062764) | Passed: JavaScript tests, Flask coverage and Docker build |
| [ML client](https://github.com/Sinu112/containerized-app-exercise/actions/runs/50438062714) | Passed: real OCR tests, worker coverage and Docker build |
| [Lint and formatting](https://github.com/Sinu112/containerized-app-exercise/actions/runs/50438062703) | Passed: Black and Pylint for both services and scripts |
| [Three-service integration](https://github.com/Sinu112/containerized-app-exercise/actions/runs/50438062702) | Passed: Compose startup and the complete HTTP smoke workflow |

The README badges display the latest build/test status on `main`.
