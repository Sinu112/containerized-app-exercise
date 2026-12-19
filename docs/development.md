# Development and verification

[Project overview](../README.md) · [Design](design.md) · [Project 4 checklist](project4-checklist.md)

## Repository map

```text
web-app/                     Flask, HTML/CSS/JS, Python and browser tests
machine-learning-client/     Python OCR worker and tests
scripts/run_local.py         Native three-process launcher
scripts/smoke_test.py        Disposable end-to-end HTTP verification
scripts/generate_samples.py  Reproducible fictional CBC fixtures
docker-compose.yml          Three services and persistent MongoDB volume
.env.example                Compose configuration example
.github/workflows/          Subsystem CI, lint, and integration checks
docs/                       Design, verification, and UI screenshots
```

## Docker development

Follow the [README quick start](../README.md#run-the-project). Each Python service
has independent requirements files, a Dockerfile and a build context. MongoDB
uses its official image; the Python images run as unprivileged application users.

```sh
docker compose ps
docker compose logs --tail 100 web-app machine-learning-client database
docker compose up -d --build --no-deps web-app
docker compose up -d --build --no-deps machine-learning-client
docker compose down
```

Source files are copied into images, so rebuild the relevant service after
editing code. A normal stop retains reports. Only use
`docker compose down --volumes` when intentionally erasing this stack's saved
images, reports and reviews.

If port 5054 is occupied, set `WEB_PORT=5055` in `.env`, run
`docker compose up -d`, and use port 5055 in the browser and smoke command.
MongoDB does not publish a host port. The local `.env`, virtual environments,
database files, test output and service logs are ignored by Git.

## Phone and webcam demonstration

Synthetic samples make repeatable testing easy, but **loading a bundled image or
an online image alone does not demonstrate the assignment's sensor requirement**.
For a camera demo, print one of the fictional reports in
[`web-app/camera_web/static/samples`](../web-app/camera_web/static/samples), photograph
that sheet with a phone or webcam, and run that captured image through the app.
No real patient's report or extensive photo collection is needed.

1. Connect the phone and computer to the same trusted Wi-Fi.
2. Set `WEB_BIND_ADDRESS=0.0.0.0` in `.env`, then run
   `docker compose up -d` to recreate the web service with the new binding.
3. Find the computer's Wi-Fi IPv4 address in its network settings. On the phone,
   open `http://<computer-Wi-Fi-IP>:5054`. `localhost` on the phone points to the
   phone, not the computer. Permit port 5054 through the local firewall if needed;
   guest networks sometimes prevent devices from reaching each other.
4. Choose **Take a photo**. On phones and tablets, it requests the rear camera
   through `capture="environment"`; some browsers may show a file chooser instead. If
   necessary, take a photo with the phone's Camera app, then upload that photo.
5. Choose **Read this report**, wait for OCR, compare all six fields against the
   printed sheet, correct any mistakes, and confirm. Delete the scan after
   demonstrating it if desired.
6. Restore `WEB_BIND_ADDRESS=127.0.0.1` and run `docker compose up -d` when done.

On a desktop computer, **Take a photo** opens the live webcam preview. Allow
camera access, choose **Capture photo**, and then **Read this report**. The
preview does not upload automatically. **Choose a photo** always opens the file
picker, and **Use live camera** is available as an explicit live-preview option
on either device type.

Live camera preview uses `getUserMedia`: it works on computer `localhost` or a
trusted HTTPS origin. A phone visiting an ordinary HTTP LAN address does **not**
receive the localhost exception. Use the phone-photo/file-upload route on a LAN,
or configure trusted HTTPS if live preview is needed. Native file capture still
depends on the phone and browser. References:
[HTML capture](https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Attributes/capture)
and [getUserMedia secure contexts](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia).

Native capture availability depends on the selected phone and browser. The
photo, field-review and results controls are available in the mobile layout.

## Native development without Docker

Use Python 3.12, a locally installed MongoDB server, and Tesseract with English
language data. Check that `mongod --version`, `tesseract --version`, and
`tesseract --list-langs` work; the latter must list `eng`. Keep `tesseract` on your
`PATH` in the worker terminal. Tesseract is an operating-system dependency, not
installed by `pip`.

- On macOS, install Tesseract through Homebrew (`brew install tesseract`) and use
  the [MongoDB macOS installation instructions](https://www.mongodb.com/docs/manual/tutorial/install-mongodb-on-os-x/).
- On Debian/Ubuntu, install OCR with
  `sudo apt-get install tesseract-ocr tesseract-ocr-eng` and follow the
  [MongoDB Linux instructions](https://www.mongodb.com/docs/manual/administration/install-on-linux/).
- On Windows, use the
  [Tesseract installation guidance](https://tesseract-ocr.github.io/tessdoc/Installation.html)
  and [MongoDB Windows instructions](https://www.mongodb.com/docs/manual/tutorial/install-mongodb-on-windows/).
  Add the directory containing `tesseract.exe` to `PATH` before opening terminals.

### One-command native launcher

After installing MongoDB and Tesseract, install both Python subsystems into a
single environment at the repository root:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r web-app/requirements-dev.txt -r machine-learning-client/requirements-dev.txt
.venv/bin/python scripts/run_local.py
```

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r web-app/requirements-dev.txt -r machine-learning-client/requirements-dev.txt
.\.venv\Scripts\python.exe scripts/run_local.py
```

Open [http://127.0.0.1:5054](http://127.0.0.1:5054). The launcher starts its own
MongoDB on `127.0.0.1:27054`, the Flask server, and the OCR worker. It uses database
`reportlens_local` and retains its files in `.local/mongo`; service logs are
`.local/service-mongo.log`, `.local/service-web.log`, and
`.local/service-worker.log`. No existing system database is used or stopped.
Press **Ctrl+C** in that terminal to stop the launcher's three services. Reports
remain available when the same launcher starts again.

The script checks installed dependencies, the English OCR model, and ports before
launching. If another preview is already running on port 5054 or 27054, it refuses
to start another instance. Stop the earlier launcher first, or use
`--web-port 5055 --mongo-port 27055` when those ports are free. Only one launcher
can use the `.local/mongo` directory at a time, even with different ports.

For a phone on the same trusted Wi-Fi:

```sh
.venv/bin/python scripts/run_local.py --host 0.0.0.0
```

Open `http://<computer-Wi-Fi-IP>:5054` on the phone and use the phone-photo control.
MongoDB remains bound to loopback. The phone camera and HTTPS limitations above
still apply. Native `.env` settings do not override the launcher's explicit local
configuration; run `python scripts/run_local.py --help` for its port/host options.

### Separate development terminals

For independent subsystem development, start your local MongoDB service first.
By default both Python applications use
`mongodb://127.0.0.1:27017`, database `reportlens`. Native processes read exported
environment variables; they **do not load the root `.env` automatically**. For a
different MongoDB port or database, set both variables identically in both
terminals.

In a first macOS/Linux terminal, from the repository root:

```sh
cd web-app
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
export MONGO_URI=mongodb://127.0.0.1:27017
export MONGO_DB=reportlens
python -m flask --app camera_web run --host 127.0.0.1 --port 5054
```

In a second terminal, from the repository root:

```sh
cd machine-learning-client
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
export MONGO_URI=mongodb://127.0.0.1:27017
export MONGO_DB=reportlens
python -m camera_ml
```

For Windows PowerShell, use `py -3.12 -m venv .venv`, activate with
`.\.venv\Scripts\Activate.ps1`, and replace the `export` lines in **both** terminals
with:

```powershell
$env:MONGO_URI = "mongodb://127.0.0.1:27017"
$env:MONGO_DB = "reportlens"
```

The remaining `python -m ...` commands work in the activated environment on all
three platforms. For a native LAN phone demo, change Flask's `--host` argument to
`0.0.0.0`; the same camera and HTTPS constraints described above apply. Stop the
web server and worker with Ctrl+C.

## Tests and continuous integration

Inside `web-app`, with its environment activated:

```sh
python -m pytest tests --cov=camera_web --cov-report=term-missing --cov-fail-under=80
python -m black --check .
python -m pylint camera_web
```

With Node.js 22 or later, run the browser interaction regression tests from
`web-app` (no npm dependencies are needed):

```sh
node --test tests-js/*.test.cjs
```

These tests execute the application JavaScript with a minimal DOM and simulated
camera streams to cover desktop/mobile routing, permission failures, stream
cleanup, and result rendering. They also check legacy reading compatibility,
literal text rendering, safe source links, and unresolved fields.

Inside `machine-learning-client`, with its own environment activated and Tesseract
installed:

```sh
python -m pytest tests --cov=camera_ml --cov-report=term-missing --cov-fail-under=80
python -m black --check .
python -m pylint camera_ml
```

The subsystem tests use isolated test data and an in-memory MongoDB substitute.
The smoke script uses a real running web service, MongoDB, and OCR worker: it
queues a synthetic example, asserts all six expected values, units and ranges,
confirms **only that known synthetic fixture**, checks its sourced summary and
stored review, then deletes only the scan it created. It never bulk-deletes saved
reports or confirms an actual medical report.

The GitHub workflows enforce at least 80% Python coverage for each subsystem and
build both Docker images on pull requests and pushes to `main`/`master`.
The web workflow also runs the JavaScript camera regression tests.
`lint.yml` runs Black and Pylint. `integration.yml` starts all three containers,
waits for readiness, runs the HTTP smoke test, and removes the disposable CI stack.

Run utility-script checks from the repository root:

```sh
python -m black --check scripts
python -m pylint scripts/*.py
python scripts/smoke_test.py --base-url http://127.0.0.1:5054
```

See the [Project 4 checklist](project4-checklist.md) for dated local results and
links from the technical requirements to their implementation.
