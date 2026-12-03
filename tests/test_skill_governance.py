"""Deterministic checks for repository skill identity metadata."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tooling.check_skill_governance import validate

ROOT = Path(__file__).resolve().parents[1]


def write_skill(root: Path, directory: str, content: str) -> str:
    path = root / ".agents/skills" / directory / "SKILL.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path.relative_to(root).as_posix()


def skill(name: str, description: str = "A repeatable workflow.") -> str:
    return f"---\nname: {name}\ndescription: {description}\n---\n\n# {name}\n"


class SkillGovernanceTests(unittest.TestCase):
    def test_valid_skill_metadata_passes_without_mutation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            relative = write_skill(root, "sample-workflow", skill("sample-workflow"))
            path = root / relative
            before = path.read_bytes()

            errors = validate(root, [relative])

            self.assertEqual(errors, [])
            self.assertEqual(path.read_bytes(), before)

    def test_duplicate_identifier_is_rejected_deterministically(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = write_skill(root, "first", skill("same-name"))
            second = write_skill(root, "second", skill("same-name"))

            first_errors = validate(root, [second, first])
            second_errors = validate(root, [first, second])

        self.assertEqual(first_errors, second_errors)
        self.assertTrue(any("SKILL-META-004" in error for error in first_errors))

    def test_missing_name_description_and_malformed_yaml_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            missing = write_skill(
                root,
                "missing-fields",
                "---\nname: \ndescription: []\n---\n# Missing\n",
            )
            malformed = write_skill(
                root,
                "malformed",
                "---\nname: [unclosed\ndescription: value\n---\n",
            )

            errors = validate(root, [missing, malformed])

        codes = {error.split(":", 1)[0] for error in errors}
        self.assertIn("SKILL-META-001", codes)
        self.assertIn("SKILL-META-002", codes)
        self.assertIn("SKILL-META-005", codes)

    def test_directory_identity_and_unsupported_paths_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            relative = write_skill(root, "expected-name", skill("different-name"))

            errors = validate(root, [relative, "../outside/SKILL.md"])

        codes = {error.split(":", 1)[0] for error in errors}
        self.assertIn("SKILL-META-003", codes)
        self.assertIn("SKILL-PATH-001", codes)

    def test_missing_tracked_skill_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            errors = validate(Path(directory), [".agents/skills/missing/SKILL.md"])

        self.assertEqual(len(errors), 1)
        self.assertIn("SKILL-FILE-001", errors[0])

    def test_public_cli_validates_repository_skills(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "tooling/check_skill_governance.py")],
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("3 tracked skills", result.stdout)


if __name__ == "__main__":
    unittest.main()
