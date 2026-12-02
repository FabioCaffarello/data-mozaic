"""Regression tests for module ownership catalog validation."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "tooling/check_module_ownership.py"
sys.path.insert(0, str(ROOT / "tooling"))
from check_module_ownership import validate_catalog


class ModuleOwnershipTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        (self.root / "apps/python-app").mkdir(parents=True)
        (self.root / "apps/go-app").mkdir(parents=True)
        (self.root / "docs").mkdir()
        (self.root / "docs/evidence.md").write_text("evidence\n", encoding="utf-8")
        (self.root / "pyproject.toml").write_text(
            '[project]\nname="root-tools"\nversion="0.0.0"\n'
            '[tool.uv.workspace]\nmembers=["apps/python-app"]\n'
            "[tool.uv.sources]\npython-app-dist={workspace=true}\n",
            encoding="utf-8",
        )
        (self.root / "apps/python-app/pyproject.toml").write_text(
            '[project]\nname="python-app-dist"\nversion="0.1.0"\n',
            encoding="utf-8",
        )
        (self.root / "apps/go-app/go.mod").write_text(
            "module example.test/repo/apps/go-app\n\ngo 1.22\n", encoding="utf-8"
        )
        (self.root / "apps/python-app/library.yaml").write_text(
            "name: python-app-dist\nowner: Example\n", encoding="utf-8"
        )
        self.catalog_path = self.root / "catalog.json"
        self.catalog = {
            "schema_version": 1,
            "owners": {"app-owner": {"kind": "bounded_context", "name": "Example"}},
            "components": [
                {
                    "id": "python-app",
                    "unit_kind": "python_workspace_member",
                    "language": "python",
                    "path": "apps/python-app",
                    "manifest": "apps/python-app/pyproject.toml",
                    "distribution": "python-app-dist",
                    "owner_ref": "app-owner",
                    "ownership_status": "documented",
                    "contexts": ["app-owner"],
                    "responsibility": "Example application.",
                    "evidence": ["docs/evidence.md"],
                },
                {
                    "id": "go-app",
                    "unit_kind": "go_module",
                    "language": "go",
                    "path": "apps/go-app",
                    "manifest": "apps/go-app/go.mod",
                    "module_path": "example.test/repo/apps/go-app",
                    "owner_ref": "app-owner",
                    "ownership_status": "documented",
                    "contexts": ["app-owner"],
                    "responsibility": "Example Go application.",
                    "evidence": ["docs/evidence.md"],
                },
            ],
        }
        self.save_catalog()

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def save_catalog(self) -> None:
        self.catalog_path.write_text(
            json.dumps(self.catalog, indent=2) + "\n", encoding="utf-8"
        )

    def test_valid_python_and_go_manifest_registration(self) -> None:
        self.assertEqual(validate_catalog(self.catalog_path, self.root), [])

    def test_duplicate_component_identifier_is_rejected(self) -> None:
        self.catalog["components"][1]["id"] = "python-app"
        self.save_catalog()
        self.assertTrue(
            any(
                "duplicate component id 'python-app'" in error
                for error in validate_catalog(self.catalog_path, self.root)
            )
        )

    def test_missing_python_workspace_registration_is_rejected(self) -> None:
        self.catalog["components"] = self.catalog["components"][1:]
        self.save_catalog()
        errors = validate_catalog(self.catalog_path, self.root)
        self.assertIn(
            "uv workspace member is not registered in catalog: apps/python-app", errors
        )

    def test_catalog_entry_outside_workspace_is_rejected(self) -> None:
        (self.root / "apps/extra").mkdir()
        (self.root / "apps/extra/pyproject.toml").write_text(
            '[project]\nname="extra"\n', encoding="utf-8"
        )
        component = dict(self.catalog["components"][0])
        component.update(
            id="extra",
            path="apps/extra",
            manifest="apps/extra/pyproject.toml",
            distribution="extra",
        )
        self.catalog["components"].append(component)
        self.save_catalog()
        self.assertIn(
            "catalog Python member is not in uv workspace: apps/extra",
            validate_catalog(self.catalog_path, self.root),
        )

    def test_go_module_must_be_registered(self) -> None:
        self.catalog["components"] = self.catalog["components"][:1]
        self.save_catalog()
        self.assertIn(
            "Go module is not registered in catalog: apps/go-app/go.mod",
            validate_catalog(self.catalog_path, self.root),
        )

    def test_catalog_go_module_must_exist(self) -> None:
        self.catalog["components"][1]["manifest"] = "apps/missing/go.mod"
        self.catalog["components"][1]["path"] = "apps/missing"
        self.save_catalog()
        errors = validate_catalog(self.catalog_path, self.root)
        self.assertTrue(any("Go module is not present" in error for error in errors))

    def test_unknown_owner_is_rejected(self) -> None:
        self.catalog["components"][0]["owner_ref"] = "unknown-owner"
        self.save_catalog()
        self.assertTrue(
            any(
                "documented ownership requires a known owner_ref" in error
                for error in validate_catalog(self.catalog_path, self.root)
            )
        )

    def test_malformed_owner_reference_is_reported_without_crashing(self) -> None:
        self.catalog["components"][0]["owner_ref"] = ["not-a-scalar"]
        self.catalog["components"][0]["owner_manifest"] = "apps/python-app/library.yaml"
        self.save_catalog()
        errors = validate_catalog(self.catalog_path, self.root)
        self.assertTrue(
            any(
                "documented ownership requires a known owner_ref" in error
                for error in errors
            )
        )

    def test_unresolved_owner_is_explicit(self) -> None:
        self.catalog["components"][0]["ownership_status"] = "review_required"
        self.catalog["components"][0]["owner_ref"] = None
        self.save_catalog()
        self.assertEqual(validate_catalog(self.catalog_path, self.root), [])

    def test_invalid_evidence_path_is_rejected(self) -> None:
        self.catalog["components"][0]["evidence"] = ["../outside.md"]
        self.save_catalog()
        self.assertTrue(
            any(
                "path must remain inside the repository" in error
                for error in validate_catalog(self.catalog_path, self.root)
            )
        )

    def test_distribution_name_must_match_manifest(self) -> None:
        self.catalog["components"][0]["distribution"] = "wrong-name"
        self.save_catalog()
        self.assertTrue(
            any(
                "does not match pyproject name" in error
                for error in validate_catalog(self.catalog_path, self.root)
            )
        )

    def test_unknown_context_reference_is_rejected(self) -> None:
        self.catalog["components"][0]["contexts"] = ["missing"]
        self.save_catalog()
        self.assertTrue(
            any(
                "contexts must reference known owners" in error
                for error in validate_catalog(self.catalog_path, self.root)
            )
        )

    def test_library_owner_manifest_must_match_catalog(self) -> None:
        self.catalog["components"][0]["owner_manifest"] = "apps/python-app/library.yaml"
        (self.root / "apps/python-app/library.yaml").write_text(
            "name: python-app-dist\nowner: another-owner\n", encoding="utf-8"
        )
        self.save_catalog()
        self.assertTrue(
            any(
                "owner_manifest owner does not match" in error
                for error in validate_catalog(self.catalog_path, self.root)
            )
        )

    def test_python_library_requires_owner_manifest(self) -> None:
        self.catalog["components"][0]["path"] = "libs/python-app"
        self.catalog["components"][0]["manifest"] = "libs/python-app/pyproject.toml"
        self.catalog["components"][0]["unit_kind"] = "python_workspace_member"
        (self.root / "libs/python-app").mkdir(parents=True)
        (self.root / "libs/python-app/pyproject.toml").write_text(
            '[project]\nname="python-app-dist"\nversion="0.1.0"\n',
            encoding="utf-8",
        )
        self.save_catalog()
        self.assertIn(
            "python-app: Python library requires owner_manifest",
            validate_catalog(self.catalog_path, self.root),
        )

    def test_cli_validates_repository_catalog_without_mutation(self) -> None:
        catalog = ROOT / "config/development/module-ownership.json"
        before = catalog.read_bytes()
        result = subprocess.run(
            [sys.executable, str(CHECKER)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Python workspace and Go module manifests match", result.stdout)
        self.assertEqual(catalog.read_bytes(), before)

    def test_cli_rejects_unknown_catalog_owner(self) -> None:
        self.catalog["components"][0]["owner_ref"] = "unknown-owner"
        self.save_catalog()
        result = subprocess.run(
            [
                sys.executable,
                str(CHECKER),
                "--root",
                str(self.root),
                "--catalog",
                str(self.catalog_path),
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("documented ownership requires a known owner_ref", result.stderr)


if __name__ == "__main__":
    unittest.main()
