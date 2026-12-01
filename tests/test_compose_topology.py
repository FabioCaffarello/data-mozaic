from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tooling.check_compose_topology import _service_metadata, validate


class ComposeTopologyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.compose_path = self.root / "deployments/compose/example.compose.yaml"
        self.compose_path.parent.mkdir(parents=True)
        self.compose_path.write_text(
            "name: test-topology\nservices:\n  db:\n    image: 'example:${TAG:-1}'\n    networks: [local]\n"
            "    profiles: [tests]\n    ports: ['127.0.0.1:5432:5432']\n"
            "networks:\n  local:\n    internal: true\n"
            "volumes:\n  data: {}\n",
            encoding="utf-8",
        )
        (self.root / "Makefile").write_text("db-up:\n\t@true\n", encoding="utf-8")
        (self.root / "tooling").mkdir()
        (self.root / "tooling/check.py").write_text("pass\n", encoding="utf-8")
        self.manifest_path = self.root / "config/development/compose-topology.json"
        self.manifest_path.parent.mkdir(parents=True)
        self.manifest = {
            "schema_version": 1,
            "compose_files": [
                {
                    "id": "example",
                    "path": "deployments/compose/example.compose.yaml",
                    "owner": "Example owner",
                    "purpose": "Test fixture",
                    "environment": "ephemeral-acceptance-test",
                    "interpolation_variables": ["TAG"],
                    "cleanup_owner": "Fixture test owner.",
                    "project_name": {
                        "declared": "test-topology",
                        "policy": "Test-only fixed name.",
                    },
                    "configuration_inputs": ["Synthetic fixture only"],
                    "services": {
                        "db": {
                            "owner": "Example owner",
                            "networks": ["local"],
                            "profiles": ["tests"],
                            "ports": ["127.0.0.1:5432:5432"],
                        }
                    },
                    "networks": ["local"],
                    "volumes": ["data"],
                    "consumers": [
                        {"kind": "make", "name": "db-up"},
                        {"kind": "script", "path": "tooling/check.py"},
                    ],
                    "lifecycle": ["LOCAL_PERSISTENT_WRITE", "SERVICE_LIFECYCLE"],
                }
            ],
            "security_assertions": {},
        }
        self.manifest["compose_files"][0]["services"]["db"].update(
            _service_metadata(
                {
                    "image": "example:${TAG:-1}",
                    "networks": ["local"],
                    "profiles": ["tests"],
                    "ports": ["127.0.0.1:5432:5432"],
                }
            )
        )
        self.manifest["compose_files"][0]["services"]["db"]["interpolations"] = ["TAG"]
        self._save_manifest()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _save_manifest(self) -> None:
        self.manifest_path.write_text(json.dumps(self.manifest), encoding="utf-8")

    def test_valid_metadata_matches_source_without_mutating_files(self) -> None:
        before = {
            path.relative_to(self.root): path.read_bytes()
            for path in self.root.rglob("*")
            if path.is_file()
        }
        self.assertEqual(validate(self.root), [])
        after = {
            path.relative_to(self.root): path.read_bytes()
            for path in self.root.rglob("*")
            if path.is_file()
        }
        self.assertEqual(before, after)

    def test_public_cli_entrypoint_validates_catalog(self) -> None:
        script = (
            Path(__file__).resolve().parents[1] / "tooling/check_compose_topology.py"
        )
        result = subprocess.run(
            [sys.executable, str(script), "--root", str(self.root)],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("1 source files checked", result.stdout)
        self.assertNotIn("environment", result.stdout.lower())

    def test_missing_compose_file_fails(self) -> None:
        self.compose_path.unlink()
        self.assertTrue(
            any("missing or outside" in error for error in validate(self.root))
        )

    def test_service_names_must_match_compose_source(self) -> None:
        self.manifest["compose_files"][0]["services"].pop("db")
        self._save_manifest()
        self.assertTrue(
            any("service names do not match" in error for error in validate(self.root))
        )

    def test_service_networks_profiles_and_ports_must_match(self) -> None:
        self.manifest["compose_files"][0]["services"]["db"]["networks"] = ["outside"]
        self.manifest["compose_files"][0]["services"]["db"]["profiles"] = []
        self.manifest["compose_files"][0]["services"]["db"]["ports"] = []
        self._save_manifest()
        errors = validate(self.root)
        self.assertTrue(any("networks differ" in error for error in errors))
        self.assertTrue(any("profiles differ" in error for error in errors))
        self.assertTrue(any("ports differ" in error for error in errors))

    def test_make_consumer_must_exist(self) -> None:
        self.manifest["compose_files"][0]["consumers"][0]["name"] = "missing-target"
        self._save_manifest()
        self.assertTrue(
            any("Make target does not exist" in error for error in validate(self.root))
        )

    def test_source_reference_must_exist_and_stay_in_repository(self) -> None:
        self.manifest["compose_files"][0]["consumers"][1]["path"] = "../outside.py"
        self._save_manifest()
        self.assertTrue(
            any("outside the repository" in error for error in validate(self.root))
        )

    def test_unknown_lifecycle_effect_fails(self) -> None:
        self.manifest["compose_files"][0]["lifecycle"].append("MAGIC")
        self._save_manifest()
        self.assertTrue(
            any("unknown side-effect" in error for error in validate(self.root))
        )

    def test_duplicate_yaml_keys_fail_without_echoing_values(self) -> None:
        self.compose_path.write_text(
            "services:\n  db:\n    image: safe\n    image: secret-placeholder\n",
            encoding="utf-8",
        )
        errors = validate(self.root)
        self.assertTrue(any("duplicate/invalid keys" in error for error in errors))
        self.assertNotIn("secret-placeholder", " ".join(errors))

    def test_duplicate_metadata_identifiers_fail(self) -> None:
        duplicate = dict(self.manifest["compose_files"][0])
        self.manifest["compose_files"].append(duplicate)
        self._save_manifest()
        self.assertTrue(any("duplicate id" in error for error in validate(self.root)))

    def test_invalid_file_path_is_rejected(self) -> None:
        self.manifest["compose_files"][0]["path"] = "../../outside.compose.yaml"
        self._save_manifest()
        self.assertTrue(
            any("outside the repository" in error for error in validate(self.root))
        )

    def test_required_metadata_and_owner_are_enforced(self) -> None:
        self.manifest["compose_files"][0]["services"]["db"]["owner"] = ""
        self.manifest["compose_files"][0]["environment"] = ""
        self._save_manifest()
        errors = validate(self.root)
        self.assertTrue(
            any("service db owner is required" in error for error in errors)
        )
        self.assertTrue(
            any("environment scope is unknown" in error for error in errors)
        )

    def test_configuration_input_metadata_cannot_be_omitted(self) -> None:
        self.manifest["compose_files"][0]["configuration_inputs"] = []
        self._save_manifest()
        self.assertTrue(
            any(
                "configuration_inputs must be a list" in error
                for error in validate(self.root)
            )
        )

    def test_invalid_manifest_is_reported_deterministically(self) -> None:
        self.manifest["compose_files"][0]["volumes"] = ["unexpected"]
        self._save_manifest()
        first = validate(self.root)
        second = validate(self.root)
        self.assertEqual(first, second)
        self.assertTrue(any("volume names differ" in error for error in first))

    def test_repository_topology_and_security_assertions_validate(self) -> None:
        repository_root = Path(__file__).resolve().parents[1]
        self.assertEqual(validate(repository_root), [])


if __name__ == "__main__":
    unittest.main()
