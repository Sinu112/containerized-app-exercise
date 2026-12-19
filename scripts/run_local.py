"""Run ReportLens locally with an isolated MongoDB and three owned processes."""

import argparse
from contextlib import ExitStack
import importlib.util
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"


class LauncherError(RuntimeError):
    """An actionable local startup or service error."""


def port_number(value):
    """Parse a fixed nonprivileged or privileged TCP port."""
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("Port must be an integer.") from error
    if not 1 <= number <= 65535:
        raise argparse.ArgumentTypeError("Port must be between 1 and 65535.")
    return number


def check_port(host, port):
    """Refuse occupied ports instead of touching an existing service."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind((host, port))
    except OSError as error:
        raise LauncherError(
            f"Cannot use {host}:{port}: {error}. Stop your previous ReportLens "
            "launcher or choose another --web-port / --mongo-port. "
            "No existing process was stopped."
        ) from error


def check_dependencies():
    """Validate installed tools without installing or changing system services."""
    missing = [
        name
        for name in ("flask", "pymongo", "PIL", "pytesseract")
        if importlib.util.find_spec(name) is None
    ]
    if missing:
        raise LauncherError(
            f"Missing Python packages: {', '.join(missing)}. Install both "
            "requirements files into the environment running this script; "
            "see README.md."
        )
    binaries = {name: shutil.which(name) for name in ("mongod", "tesseract")}
    for name, executable in binaries.items():
        if executable is None:
            raise LauncherError(f"{name} is not on PATH. See README.md for setup.")
    try:
        languages = subprocess.run(
            [binaries["tesseract"], "--list-langs"],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise LauncherError(f"Tesseract could not start: {error}") from error
    if "eng" not in (languages.stdout + languages.stderr).split():
        raise LauncherError("Tesseract's English (eng) language data is missing.")
    return binaries


def service_commands(args, binaries):
    """Describe exactly the three long-running services owned by this launcher."""
    return (
        (
            "mongo",
            ROOT,
            [
                binaries["mongod"],
                "--dbpath",
                str(LOCAL / "mongo"),
                "--bind_ip",
                "127.0.0.1",
                "--port",
                str(args.mongo_port),
            ],
        ),
        (
            "web",
            ROOT / "web-app",
            [
                sys.executable,
                "-m",
                "flask",
                "--app",
                "camera_web",
                "run",
                "--host",
                args.host,
                "--port",
                str(args.web_port),
                "--no-reload",
                "--no-debugger",
            ],
        ),
        (
            "worker",
            ROOT / "machine-learning-client",
            [sys.executable, "-m", "camera_ml"],
        ),
    )


def check_children(children):
    """Surface a failed service and point to its own log file."""
    for name, process in children:
        code = process.poll()
        if code is not None:
            raise LauncherError(
                f"{name} exited with code {code}. Read "
                f"{LOCAL / f'service-{name}.log'} for details."
            )


def wait_until_ready(children, web_port, stopped):
    """Wait until Flask can ping this launcher's MongoDB."""
    deadline = time.monotonic() + 45
    while not stopped.is_set() and time.monotonic() < deadline:
        check_children(children)
        try:
            with urlopen(f"http://127.0.0.1:{web_port}/health", timeout=1) as response:
                if json.load(response).get("status") == "ok":
                    return
        except (OSError, ValueError):
            pass
        stopped.wait(0.25)
    if not stopped.is_set():
        raise LauncherError(f"Services did not become ready. Check logs in {LOCAL}.")


def stop_children(children):
    """Terminate, wait for, then if necessary kill only processes we created."""
    for _name, process in reversed(children):
        if process.poll() is None:
            process.terminate()
    for _name, process in reversed(children):
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def run(args):
    """Start services, monitor them, and retain the local database after stopping."""
    if args.mongo_port == args.web_port:
        raise LauncherError("MongoDB and Flask need different ports.")
    binaries = check_dependencies()
    check_port("127.0.0.1", args.mongo_port)
    check_port(args.host, args.web_port)
    (LOCAL / "mongo").mkdir(parents=True, exist_ok=True)
    environment = os.environ.copy()
    environment.update(
        MONGO_URI=f"mongodb://127.0.0.1:{args.mongo_port}",
        MONGO_DB="reportlens_local",
        POLL_INTERVAL="1",
        PYTHONUNBUFFERED="1",
        FLASK_DEBUG="0",
    )
    stopped = threading.Event()
    children = []
    previous_handlers = {
        event: signal.signal(event, lambda *_unused: stopped.set())
        for event in (signal.SIGINT, signal.SIGTERM)
    }
    with ExitStack() as logs:
        try:
            for name, directory, command in service_commands(args, binaries):
                if stopped.is_set():
                    break
                log = logs.enter_context((LOCAL / f"service-{name}.log").open("ab"))
                process = logs.enter_context(
                    subprocess.Popen(
                        command,
                        cwd=directory,
                        env=environment,
                        stdin=subprocess.DEVNULL,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        start_new_session=os.name != "nt",
                        creationflags=(
                            subprocess.CREATE_NEW_PROCESS_GROUP
                            if os.name == "nt"
                            else 0
                        ),
                    )
                )
                children.append((name, process))
            wait_until_ready(children, args.web_port, stopped)
            if not stopped.is_set():
                print(f"ReportLens is ready: http://127.0.0.1:{args.web_port}")
                if args.host == "0.0.0.0":
                    print(f"Phone on your Wi-Fi: http://<computer-IP>:{args.web_port}")
                print(f"Database: reportlens_local | Data and logs: {LOCAL}")
                print(
                    "Press Ctrl+C to stop these three services and retain reports.",
                    flush=True,
                )
            while not stopped.wait(0.5):
                check_children(children)
        finally:
            stop_children(children)
            for event, handler in previous_handlers.items():
                signal.signal(event, handler)
    print("ReportLens services stopped. Saved reports remain in .local/mongo.")


def main():
    """Parse launcher options before checking optional installed dependencies."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web-port", type=port_number, default=5054)
    parser.add_argument("--mongo-port", type=port_number, default=27054)
    parser.add_argument("--host", choices=("127.0.0.1", "0.0.0.0"), default="127.0.0.1")
    args = parser.parse_args()
    try:
        run(args)
    except (LauncherError, OSError) as error:
        print(f"ReportLens could not run: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
