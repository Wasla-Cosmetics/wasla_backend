"""Audit the production lock with an expiring, version-scoped exception."""

import subprocess
import sys
from datetime import UTC, date, datetime
from pathlib import Path

LOCK = Path(__file__).resolve().parents[1] / "requirements/base.lock"
PILLOW_EXCEPTION_CVE = "CVE-2026-137940"
PILLOW_EXCEPTION_EXPIRES = date(2027, 1, 9)


def audit_command(lock: Path, today: date) -> list[str]:
    command = [
        sys.executable,
        "-m",
        "pip_audit",
        "--require-hashes",
        "-r",
        str(lock),
    ]
    # GHSA-rr9w-vmjp-9cg9: ImageMath integer division/modulo is not
    # used by Wasla. Pillow 13.1.0 is not yet released on PyPI.
    # Keep the exception limited to 13.0.0 and automatically expire it.
    pinned_versions = {
        line.split()[0].lower()
        for line in lock.read_text().splitlines()
        if line.strip()
    }
    if today < PILLOW_EXCEPTION_EXPIRES and "pillow==13.0.0" in pinned_versions:
        command.extend(["--ignore-vuln", PILLOW_EXCEPTION_CVE])
    return command


def main() -> int:
    command = audit_command(LOCK, datetime.now(UTC).date())
    if "--ignore-vuln" in command:
        print(
            f"Temporary exception: {PILLOW_EXCEPTION_CVE} (Pillow 13.0.0); "
            f"expires {PILLOW_EXCEPTION_EXPIRES.isoformat()} UTC.",
            flush=True,
        )
    return subprocess.run(command, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
