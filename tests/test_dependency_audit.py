from datetime import date
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts.audit_dependencies import (
    PILLOW_EXCEPTION_CVE,
    PILLOW_EXCEPTION_EXPIRES,
    audit_command,
    main,
)


class DependencyAuditTests(TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.lock = Path(self.directory.name) / "base.lock"

    def command(self, version, today):
        self.lock.write_text(f"pillow=={version} \\\n    --hash=sha256:example\n")
        return audit_command(self.lock, today)

    def test_exception_applies_only_to_pinned_affected_version(self):
        command = self.command("13.0.0", date(2026, 12, 26))
        self.assertIn("--require-hashes", command)
        self.assertEqual(command[-2:], ["--ignore-vuln", PILLOW_EXCEPTION_CVE])
        self.assertEqual(command.count("--ignore-vuln"), 1)

    def test_exception_expires_automatically(self):
        command = self.command("13.0.0", PILLOW_EXCEPTION_EXPIRES)
        self.assertNotIn("--ignore-vuln", command)

    def test_exception_not_applied_to_other_versions(self):
        for version in ("12.2.0", "13.1.0"):
            with self.subTest(version=version):
                command = self.command(version, date(2026, 12, 26))
                self.assertNotIn("--ignore-vuln", command)

    def test_audit_failure_is_propagated_to_ci(self):
        command = self.command("13.0.0", date(2026, 12, 26))
        with (
            patch("scripts.audit_dependencies.audit_command", return_value=command),
            patch(
                "scripts.audit_dependencies.subprocess.run",
                return_value=CompletedProcess(command, 1),
            ) as run,
        ):
            self.assertEqual(main(), 1)
        run.assert_called_once_with(command, check=False)
