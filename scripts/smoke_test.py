"""Verify a running ReportLens stack using only its synthetic CBC fixture."""

import argparse
from decimal import Decimal, InvalidOperation
import json
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen


EXPECTED = {
    "WBC": (7.2, "K/uL", 4.0, 11.0),
    "RBC": (4.7, "M/uL", 4.0, 5.2),
    "HGB": (13.6, "g/dL", 12.0, 16.0),
    "HCT": (41.0, "%", 36.0, 46.0),
    "MCV": (87.2, "fL", 80.0, 100.0),
    "PLT": (245.0, "K/uL", 150.0, 400.0),
}


class SmokeTestFailure(RuntimeError):
    """A running service did not meet the integration contract."""


def require(condition, message):
    """Raise a useful error without relying on Python assert optimization."""
    if not condition:
        raise SmokeTestFailure(message)


def api(base_url, method, path, payload=None, expected_status=200):
    """Make one JSON request and require its expected HTTP status."""
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(
        base_url + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=10) as response:
            status, body = response.status, response.read()
    except HTTPError as error:
        status, body = error.code, error.read()
    require(
        status == expected_status,
        f"{method} {path}: expected HTTP {expected_status}, got {status}; "
        f"{body.decode('utf-8', errors='replace')[:300]}",
    )
    return json.loads(body) if body and status != 404 else None


def wait_for_health(base_url, timeout):
    """Wait for Flask and its database connection to become available."""
    deadline = time.monotonic() + timeout
    last_error = None
    while time.monotonic() < deadline:
        try:
            result = api(base_url, "GET", "/health")
            require(result.get("status") == "ok", "Health endpoint is not ready.")
            return
        except (OSError, ValueError, SmokeTestFailure) as error:
            last_error = error
            time.sleep(1)
    raise SmokeTestFailure(f"Services did not become ready: {last_error}")


def wait_for_scan(base_url, scan_id, timeout):
    """Wait for this script's queued job to pass through the actual worker."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        scan = api(base_url, "GET", f"/api/scans/{scan_id}")
        require(scan["status"] != "failed", f"OCR worker failed: {scan.get('error')}")
        if scan["status"] == "completed":
            return scan
        time.sleep(0.5)
    raise SmokeTestFailure("The OCR worker did not complete the synthetic sample.")


def check_observations(observations):
    """Require real OCR to recover all six known fixture values and ranges."""
    by_code = {item["code"]: item for item in observations}
    require(
        len(observations) == 6 and set(by_code) == set(EXPECTED),
        f"Expected six unique CBC observations; found {list(by_code)}.",
    )
    for code, (value, unit, low, high) in EXPECTED.items():
        item = by_code[code]
        for field, expected in (
            ("value", value),
            ("reference_low", low),
            ("reference_high", high),
        ):
            actual = item.get(field)
            try:
                matches = Decimal(str(actual)) == Decimal(str(expected))
            except InvalidOperation:
                matches = False
            require(
                matches,
                f"{code} {field}: expected {expected}, got {actual!r}.",
            )
        require(item.get("unit") == unit, f"{code}: unexpected OCR unit.")


def check_reader(summary):
    """Require a useful reading guide alongside the numeric comparisons."""
    require(summary.get("reader_version") == 2, "Reading guide is not current.")
    overview = summary.get("overview", {})
    require(overview.get("headline") and overview.get("text"), "Missing overview.")
    require(
        overview.get("focus_codes") == [] and overview.get("missing_codes") == [],
        "Within-range fixture should not have flagged or unresolved fields.",
    )
    groups = summary.get("reading_groups", [])
    require(
        {code for group in groups for code in group["codes"]} == set(EXPECTED),
        "Related-measure explanations do not cover all six CBC fields.",
    )
    require(
        all(group.get("explanation") and group.get("limitation") for group in groups),
        "Missing related-measure context or limits.",
    )
    questions = summary.get("questions", [])
    require(
        questions
        and all(item.get("text") and item.get("reason") for item in questions),
        "Missing care-team conversation prompts.",
    )
    require(
        all(
            item.get("reading_note") and item.get("limitation")
            for item in summary["items"]
        ),
        "Missing individual reading notes or limits.",
    )


def run_smoke(base_url, timeout):
    """Create, review and delete one known fixture; leave other reports alone."""
    wait_for_health(base_url, timeout)
    created = api(base_url, "POST", "/api/samples/within-range", expected_status=202)
    scan_id = created["id"]
    try:
        scan = wait_for_scan(base_url, scan_id, timeout)
        require(scan.get("summary") is None, "Unreviewed OCR has a summary.")
        observations = scan["result"]["observations"]
        check_observations(observations)
        # Only this known synthetic fixture is auto-confirmed. Never use this
        # script to approve OCR extracted from a person's actual medical report.
        fields = ("code", "value", "unit", "reference_low", "reference_high")
        reviewed = api(
            base_url,
            "POST",
            f"/api/scans/{scan_id}/review",
            {
                "confirmed": True,
                "observations": [
                    {field: item[field] for field in fields} for item in observations
                ],
            },
        )
        check_observations(reviewed["review"]["observations"])
        summary = reviewed["summary"]
        check_reader(summary)
        require(len(summary["items"]) == 6, "Summary is missing CBC observations.")
        require(
            summary["counts"].get("within_range") == 6,
            "The synthetic within-range fixture was compared incorrectly.",
        )
        for item in summary["items"]:
            require(item["status"] == "within_range", "Unexpected summary status.")
            require(
                bool(item.get("explanation")), "Missing plain-language explanation."
            )
            require(
                item.get("source_url", "").startswith("https://medlineplus.gov/"),
                "Missing authoritative explanation source.",
            )
        persisted = api(base_url, "GET", f"/api/scans/{scan_id}")
        require(persisted["review"] == reviewed["review"], "Review did not persist.")
        require(persisted["summary"] == summary, "Summary did not persist.")
    finally:
        api(base_url, "DELETE", f"/api/scans/{scan_id}", expected_status=204)
    api(base_url, "GET", f"/api/scans/{scan_id}", expected_status=404)
    print(
        "PASS: real OCR extracted all six expected values, units and ranges; "
        "review, overview, reading guide and questions persisted; "
        "this test's scan was deleted."
    )


def main():
    """Run the smoke check against a native or Docker Compose instance."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:5054")
    parser.add_argument("--timeout", type=float, default=90)
    args = parser.parse_args()
    require(args.timeout > 0, "Timeout must be positive.")
    run_smoke(args.base_url.rstrip("/"), args.timeout)


if __name__ == "__main__":
    main()
