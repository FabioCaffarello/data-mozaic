from __future__ import annotations

import os
import subprocess
import unittest
from pathlib import Path

import yaml

WORKFLOW_PATH = Path(__file__).parents[1] / ".github" / "workflows" / "ci.yml"
UPLOAD_STEP_ID = "upload_scout_release"
ARTIFACT_ID_EXPRESSION = "${{ steps.upload_scout_release.outputs.artifact-id }}"
ARTIFACT_DIGEST_EXPRESSION = "${{ steps.upload_scout_release.outputs.artifact-digest }}"


def integration_security_steps() -> tuple[dict, list[dict]]:
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    job = workflow["jobs"]["integration-security"]
    return job, job["steps"]


def step_named(steps: list[dict], name: str) -> tuple[int, dict]:
    matches = [
        (index, step) for index, step in enumerate(steps) if step.get("name") == name
    ]
    if len(matches) != 1:
        raise AssertionError(f"expected one workflow step named {name!r}")
    return matches[0]


class WorkflowArtifactIdentityTests(unittest.TestCase):
    def test_download_uses_exact_upload_output_id_without_name_fallback(self) -> None:
        _, steps = integration_security_steps()
        upload_index, upload = step_named(
            steps, "Upload Linux release candidate bundle"
        )
        validate_index, validate = step_named(
            steps, "Validate uploaded release artifact identity"
        )
        download_index, download = step_named(
            steps, "Download the distributed bundle for independent re-verification"
        )

        self.assertLess(upload_index, validate_index)
        self.assertLess(validate_index, download_index)
        self.assertEqual(upload["id"], UPLOAD_STEP_ID)
        self.assertEqual(
            upload["uses"],
            "actions/upload-artifact@b7c566a772e6b6bfb58ed0dc250532a479d7789f",
        )
        self.assertEqual(validate["env"]["ARTIFACT_ID"], ARTIFACT_ID_EXPRESSION)
        self.assertEqual(validate["env"]["ARTIFACT_DIGEST"], ARTIFACT_DIGEST_EXPRESSION)
        self.assertEqual(
            download["uses"],
            "actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333",
        )
        self.assertEqual(download["with"]["artifact-ids"], ARTIFACT_ID_EXPRESSION)
        self.assertNotIn("name", download["with"])
        self.assertNotIn("pattern", download["with"])
        self.assertEqual(download["with"]["digest-mismatch"], "error")
        self.assertNotIn("continue-on-error", validate)
        self.assertNotIn("continue-on-error", download)

    def test_missing_or_malformed_upload_outputs_fail_before_download(self) -> None:
        _, steps = integration_security_steps()
        _, validate = step_named(steps, "Validate uploaded release artifact identity")
        script = validate["run"]

        cases = [
            ("", "a" * 64, 1),
            ("0", "a" * 64, 1),
            ("123x", "a" * 64, 1),
            ("123", "", 1),
            ("123", "g" * 64, 1),
            ("123", "a" * 64, 0),
        ]
        for artifact_id, digest, expected_returncode in cases:
            with self.subTest(artifact_id=artifact_id, digest=digest):
                environment = os.environ.copy()
                environment.update(
                    {
                        "ARTIFACT_ID": artifact_id,
                        "ARTIFACT_DIGEST": digest,
                        "ARTIFACT_NAME": "scout-broker-linux-amd64-test-sha",
                        "WORKFLOW_RUN_ID": "42",
                        "WORKFLOW_RUN_ATTEMPT": "2",
                    }
                )
                result = subprocess.run(
                    ["bash", "--noprofile", "--norc", "-euo", "pipefail", "-c", script],
                    check=False,
                    capture_output=True,
                    text=True,
                    env=environment,
                )
                self.assertEqual(result.returncode, expected_returncode)

                if expected_returncode:
                    self.assertTrue(
                        "refusing ambiguous download" in result.stderr
                        or "valid artifact SHA-256 digest" in result.stderr
                    )
                else:
                    self.assertIn("artifact_id=123", result.stdout)
                    self.assertIn(f"archive_sha256={'a' * 64}", result.stdout)
                    self.assertIn(
                        "workflow_run_id=42 workflow_run_attempt=2", result.stdout
                    )

    def test_workflow_keeps_attempt_scoped_paths_and_least_privilege(self) -> None:
        job, steps = integration_security_steps()
        _, upload = step_named(steps, "Upload Linux release candidate bundle")
        _, download = step_named(
            steps, "Download the distributed bundle for independent re-verification"
        )

        self.assertEqual(job["permissions"], {"actions": "read", "contents": "read"})
        self.assertIn(
            "${{ github.run_id }}-${{ github.run_attempt }}", download["with"]["path"]
        )
        self.assertIn(
            "${{ github.run_id }}-${{ github.run_attempt }}", upload["with"]["path"]
        )

    def test_independent_verifier_still_checks_source_manifest_and_bundle(self) -> None:
        _, steps = integration_security_steps()
        verify_index, verify = step_named(steps, "Verify the exact downloaded artifact")
        download_index, _ = step_named(
            steps, "Download the distributed bundle for independent re-verification"
        )

        self.assertLess(download_index, verify_index)
        self.assertNotIn("continue-on-error", verify)
        script = verify["run"]
        self.assertIn(
            'grep -Fx "commit=$COMMIT_SHA" "$downloaded/release-evidence.txt"', script
        )
        self.assertIn(
            'grep -Fx "tree=$TREE_SHA" "$downloaded/release-evidence.txt"', script
        )
        self.assertIn(
            'grep -Fx "manifest_sha256=$MANIFEST_SHA" "$downloaded/release-evidence.txt"',
            script,
        )
        self.assertIn('"$downloaded/bundle"', script)
        self.assertIn('--expected-commit "$COMMIT_SHA"', script)
        self.assertIn('--expected-tree "$TREE_SHA"', script)
        self.assertIn('--expected-manifest-sha256 "$MANIFEST_SHA"', script)
