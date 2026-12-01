from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from tooling.dev_preflight import (
    ROOT,
    load_catalog,
    main,
    result_exit_status,
    run_preflight,
    validate_catalog,
)


def fixture_catalog() -> dict:
    return {
        "schema_version": 1,
        "effect_categories": [
            "READ_ONLY",
            "LOCAL_EPHEMERAL_WRITE",
            "LOCAL_PERSISTENT_WRITE",
            "SERVICE_LIFECYCLE",
            "NETWORK_ACCESS",
            "DATABASE_MUTATION",
            "CREDENTIAL_OR_PRIVILEGED_ACTION",
            "DESTRUCTIVE_OPERATION",
            "UNKNOWN",
        ],
        "tools": {
            "needed": {
                "executable": "needed-tool",
                "version_args": ["--version"],
                "minimum_version": "3.12",
            },
            "optional": {
                "executable": "optional-tool",
                "version_args": ["--version"],
                "minimum_version": None,
                "version_evidence": "Minimum unknown",
            },
        },
        "capabilities": {
            "sample": {
                "tools": ["needed"],
                "optional_tools": ["optional"],
                "required_files": ["needed.file"],
                "optional_files": ["optional.file"],
                "platform_support": {"linux": "CI_VERIFIED", "darwin": "BEST_EFFORT"},
            },
            "other": {
                "tools": [],
                "required_files": [],
                "optional_files": [],
                "platform_support": {"linux": "CI_VERIFIED"},
            },
        },
        "commands": [],
    }


class DeveloperPreflightTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "needed.file").write_text("synthetic\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def probe(
        self,
        catalog=None,
        *,
        found=True,
        available=None,
        output="needed-tool 3.12.1",
        returncode=0,
        system="Linux",
        machine="arm64",
        run=None,
    ):
        catalog = catalog or fixture_catalog()
        available = set(available or ())
        if found:
            available.add("needed-tool")
        which = Mock(
            side_effect=lambda executable: (
                f"/fixture/bin/{executable}" if executable in available else None
            )
        )
        if run is None:
            run = Mock(
                return_value=SimpleNamespace(
                    stdout=output, stderr="", returncode=returncode
                )
            )
        checks = run_preflight(
            catalog,
            "sample",
            root=self.root,
            which=which,
            run=run,
            system=lambda: system,
            machine=lambda: machine,
        )
        return checks, which, run

    def test_required_tool_present_and_version_meets_minimum(self) -> None:
        checks, _, _ = self.probe()
        by_id = {check["id"]: check for check in checks}
        self.assertEqual(by_id["tool.needed"]["result"], "PASS")
        self.assertEqual(by_id["version.needed"]["result"], "PASS")

    def test_required_tool_absent_fails(self) -> None:
        checks, _, run = self.probe(found=False)
        by_id = {check["id"]: check for check in checks}
        self.assertEqual(by_id["tool.needed"]["result"], "FAIL")
        self.assertNotIn("version.needed", by_id)
        run.assert_not_called()
        self.assertEqual(result_exit_status(checks), 1)

    def test_optional_tool_absent_warns_without_failure(self) -> None:
        checks, _, _ = self.probe()
        by_id = {check["id"]: check for check in checks}
        self.assertEqual(by_id["tool.optional"]["result"], "WARN")
        self.assertEqual(result_exit_status(checks), 0)

    def test_invalid_version_fails(self) -> None:
        checks, _, _ = self.probe(output="needed-tool 3.11.9")
        by_id = {check["id"]: check for check in checks}
        self.assertEqual(by_id["version.needed"]["result"], "FAIL")

    def test_unknown_minimum_is_reported_unknown(self) -> None:
        catalog = fixture_catalog()
        catalog["capabilities"]["sample"]["tools"] = ["optional"]
        catalog["capabilities"]["sample"]["optional_tools"] = []
        checks, _, _ = self.probe(
            catalog,
            found=False,
            available={"optional-tool"},
            output="optional-tool 5.1.0",
        )
        by_id = {check["id"]: check for check in checks}
        self.assertEqual(by_id["version.optional"]["result"], "UNKNOWN")

    def test_go_version_prefix_is_parsed(self) -> None:
        catalog = fixture_catalog()
        catalog["capabilities"]["sample"]["tools"] = ["optional"]
        catalog["capabilities"]["sample"]["optional_tools"] = []
        checks, _, _ = self.probe(
            catalog,
            found=False,
            available={"optional-tool"},
            output="go version go1.27.4 darwin/arm64",
        )
        by_id = {check["id"]: check for check in checks}
        self.assertEqual(by_id["version.optional"]["observed"], "1.27.4")

    def test_malformed_version_output_is_unknown_without_echoing_output(self) -> None:
        fixture_marker = "fixture-only-output"
        checks, _, _ = self.probe(output=fixture_marker)
        by_id = {check["id"]: check for check in checks}
        self.assertEqual(by_id["version.needed"]["result"], "UNKNOWN")
        self.assertNotIn(fixture_marker, json.dumps(checks))

    def test_version_timeout_is_unknown(self) -> None:
        def timed_out(*args, **kwargs):
            raise subprocess.TimeoutExpired(args[0], kwargs["timeout"])

        checks, _, _ = self.probe(run=timed_out)
        by_id = {check["id"]: check for check in checks}
        self.assertEqual(by_id["version.needed"]["result"], "UNKNOWN")

    def test_capability_limits_tool_queries(self) -> None:
        catalog = fixture_catalog()
        run = Mock(
            return_value=SimpleNamespace(stdout="3.12.1", stderr="", returncode=0)
        )
        checks = run_preflight(
            catalog,
            "other",
            root=self.root,
            which=Mock(return_value=None),
            run=run,
            system=lambda: "Linux",
        )
        self.assertTrue(
            all(
                check["result"] == "NOT_APPLICABLE"
                for check in checks
                if check["id"].startswith("tool.")
            )
        )
        run.assert_not_called()

    def test_platform_applicability_is_explicit(self) -> None:
        checks, _, _ = self.probe(system="Darwin")
        by_id = {check["id"]: check for check in checks}
        self.assertEqual(by_id["platform.support"]["result"], "WARN")
        catalog = fixture_catalog()
        catalog["capabilities"]["sample"]["platform_support"]["darwin/arm64"] = (
            "LOCALLY_VERIFIED"
        )
        checks, _, _ = self.probe(catalog, system="Darwin")
        by_id = {check["id"]: check for check in checks}
        self.assertEqual(by_id["platform.support"]["result"], "PASS")
        checks, _, _ = self.probe(system="FreeBSD")
        by_id = {check["id"]: check for check in checks}
        self.assertEqual(by_id["platform.support"]["result"], "UNKNOWN")

    def test_missing_required_file_fails_and_optional_absence_warns(self) -> None:
        (self.root / "needed.file").unlink()
        checks, _, _ = self.probe()
        by_id = {check["id"]: check for check in checks}
        self.assertEqual(by_id["file.required.needed.file"]["result"], "FAIL")
        self.assertEqual(by_id["file.optional.optional.file"]["result"], "WARN")

    def test_file_probe_never_reads_secret_contents(self) -> None:
        fixture_marker = "synthetic-config-fixture"
        (self.root / "needed.file").write_text(fixture_marker, encoding="utf-8")
        checks, _, _ = self.probe()
        self.assertNotIn(fixture_marker, json.dumps(checks))

    def test_output_order_is_deterministic(self) -> None:
        first, _, _ = self.probe()
        second, _, _ = self.probe()
        self.assertEqual(first, second)
        self.assertEqual(
            [check["id"] for check in first], sorted(check["id"] for check in first)
        )

    def test_unknown_capability_is_rejected_with_usage_error(self) -> None:
        output = io.StringIO()
        with contextlib.redirect_stderr(output):
            status = main(["--capability", "unknown"])
        self.assertEqual(status, 2)
        self.assertIn("Unknown capability", output.getvalue())

    def test_json_cli_output_is_valid_and_stable(self) -> None:
        process = subprocess.run(
            [
                sys.executable,
                "tooling/dev_preflight.py",
                "--capability",
                "governance",
                "--format",
                "json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        self.assertIn(process.returncode, {0, 1})
        payload = json.loads(process.stdout)
        self.assertEqual(payload["capability"], "governance")
        self.assertTrue(
            all(
                {"id", "result", "observed", "required", "explanation", "remediation"}
                <= set(item)
                for item in payload["checks"]
            )
        )

    def test_catalog_schema_and_real_make_targets_validate(self) -> None:
        self.assertEqual(validate_catalog(load_catalog(), ROOT), [])

    def test_catalog_rejects_unknown_target_effect_and_capability(self) -> None:
        catalog = load_catalog()
        command = catalog["commands"][0]
        command["target"] = "does-not-exist"
        command["effects"].append("MAGIC")
        command["capabilities"].append("unknown")
        errors = validate_catalog(catalog, ROOT)
        self.assertTrue(any("unknown Make target" in error for error in errors))
        self.assertTrue(any("invalid effect" in error for error in errors))
        self.assertTrue(any("unknown capability" in error for error in errors))

    def test_catalog_rejects_missing_owner_metadata(self) -> None:
        catalog = load_catalog()
        catalog["commands"][0]["owner"] = " "
        errors = validate_catalog(catalog, ROOT)
        self.assertTrue(
            any("non-empty string metadata 'owner'" in error for error in errors)
        )

    def test_catalog_rejects_duplicate_ids_and_out_of_repository_sources(self) -> None:
        catalog = load_catalog()
        duplicate = dict(catalog["commands"][0])
        duplicate["sources"] = ["../secret.txt"]
        catalog["commands"].append(duplicate)
        errors = validate_catalog(catalog, ROOT)
        self.assertTrue(any("duplicate command id" in error for error in errors))
        self.assertTrue(any("source escapes repository" in error for error in errors))

    def test_side_effect_categories_are_explicit_for_sensitive_commands(self) -> None:
        catalog = load_catalog()
        commands = {command["id"]: command for command in catalog["commands"]}
        self.assertIn("DATABASE_MUTATION", commands["db-migrate"]["effects"])
        self.assertIn("READ_ONLY", commands["db-status"]["effects"])
        self.assertIn("SERVICE_LIFECYCLE", commands["db-up"]["effects"])
        self.assertIn(
            "CREDENTIAL_OR_PRIVILEGED_ACTION",
            commands["authorized-live-acquisition"]["effects"],
        )
        self.assertIn("UNKNOWN", commands["release-evidence-inspection"]["effects"])

    def test_preflight_only_executes_declared_version_queries(self) -> None:
        checks, _, run = self.probe()
        self.assertTrue(checks)
        self.assertTrue(
            all(call.args[0][-1] == "--version" for call in run.call_args_list)
        )

    def test_smoke_cli_help(self) -> None:
        process = subprocess.run(
            [sys.executable, "tooling/dev_preflight.py", "--help"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        self.assertEqual(process.returncode, 0)
        self.assertIn("--capability", process.stdout)
        self.assertIn("--format", process.stdout)


if __name__ == "__main__":
    unittest.main()
