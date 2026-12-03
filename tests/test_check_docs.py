"""Behavior checks for documentation snapshot validation."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tooling import check_docs


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def initialize_repository(root: Path) -> None:
    git(root, "init", "--quiet", "--initial-branch=main")
    git(root, "config", "user.name", "Governance Test")
    git(root, "config", "user.email", "governance-test@example.invalid")


def commit_all(root: Path) -> None:
    git(root, "add", "--all")
    git(root, "commit", "--quiet", "-m", "test(docs): create snapshot fixture")


class CheckDocsTests(unittest.TestCase):
    def test_candidate_includes_repository_agent_instructions_and_skill_references(
        self,
    ):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            initialize_repository(root)
            skills = root / ".agents/skills/example"
            skills.mkdir(parents=True)
            (root / "README.md").write_text("# Repository\n", encoding="utf-8")
            (skills / "SKILL.md").write_text(
                "# Example\n\n[missing](references/not-present.md)\n",
                encoding="utf-8",
            )
            commit_all(root)

            count, errors = check_docs.validate_snapshot(root, "candidate")

        self.assertEqual(count, 2)
        self.assertEqual(
            errors,
            [".agents/skills/example/SKILL.md:3: missing references/not-present.md"],
        )

    def test_committed_relative_links_external_links_anchors_and_fences(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            initialize_repository(root)
            (root / "docs").mkdir()
            (root / "docs/page.md").write_text("# Heading\n", encoding="utf-8")
            (root / "README.md").write_text(
                "[valid](docs/page.md#heading)\n"
                "[repository root](.)\n"
                "[external](https://example.com/path)\n"
                "```text\n[ignored](missing.md)\n```\n",
                encoding="utf-8",
            )
            commit_all(root)

            count, errors = check_docs.validate_snapshot(root, "committed")

        self.assertEqual(count, 2)
        self.assertEqual(errors, [])

    def test_missing_tracked_relative_link_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            initialize_repository(root)
            (root / "README.md").write_text("[broken](missing.md)\n", encoding="utf-8")
            commit_all(root)

            _, errors = check_docs.validate_snapshot(root, "candidate")

        self.assertEqual(len(errors), 1)
        self.assertIn("README.md:1: missing missing.md", errors[0])

    def test_untracked_local_target_does_not_satisfy_candidate_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            initialize_repository(root)
            (root / "docs").mkdir()
            (root / "README.md").write_text(
                "[local](docs/local.md)\n", encoding="utf-8"
            )
            commit_all(root)
            (root / "docs/local.md").write_text("# Local only\n", encoding="utf-8")

            _, candidate_errors = check_docs.validate_snapshot(root, "candidate")
            _, worktree_errors = check_docs.validate_snapshot(root, "worktree")

        self.assertTrue(
            any("missing docs/local.md" in error for error in candidate_errors)
        )
        self.assertEqual(worktree_errors, [])

    def test_staged_new_document_and_target_are_valid_candidate_content(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            initialize_repository(root)
            (root / "README.md").write_text("# Existing\n", encoding="utf-8")
            commit_all(root)
            (root / "docs").mkdir()
            (root / "assets").mkdir()
            (root / "docs/new.md").write_text(
                "[schema](../assets/schema.json#record)\n", encoding="utf-8"
            )
            (root / "assets/schema.json").write_text("{}\n", encoding="utf-8")
            git(root, "add", "docs/new.md", "assets/schema.json")

            candidate_count, candidate_errors = check_docs.validate_snapshot(
                root, "candidate"
            )
            committed_count, committed_errors = check_docs.validate_snapshot(
                root, "committed"
            )

        self.assertEqual(candidate_count, 2)
        self.assertEqual(candidate_errors, [])
        self.assertEqual(committed_count, 1)
        self.assertEqual(committed_errors, [])

    def test_candidate_reads_staged_document_content_not_worktree_edits(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            initialize_repository(root)
            (root / "README.md").write_text("# Existing\n", encoding="utf-8")
            commit_all(root)
            (root / "README.md").write_text("[staged](present.md)\n", encoding="utf-8")
            (root / "present.md").write_text("# Present\n", encoding="utf-8")
            git(root, "add", "README.md", "present.md")
            (root / "README.md").write_text(
                "[unstaged](missing.md)\n", encoding="utf-8"
            )

            candidate_count, candidate_errors = check_docs.validate_snapshot(
                root, "candidate"
            )
            worktree_count, worktree_errors = check_docs.validate_snapshot(
                root, "worktree"
            )

        self.assertEqual(candidate_count, 2)
        self.assertEqual(candidate_errors, [])
        self.assertEqual(worktree_count, 2)
        self.assertTrue(any("missing.md" in error for error in worktree_errors))

    def test_staged_deletion_removes_target_from_candidate_but_not_head(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            initialize_repository(root)
            (root / "README.md").write_text("[target](target.md)\n", encoding="utf-8")
            (root / "target.md").write_text("# Target\n", encoding="utf-8")
            commit_all(root)
            git(root, "rm", "target.md")

            candidate_count, candidate_errors = check_docs.validate_snapshot(
                root, "candidate"
            )
            committed_count, committed_errors = check_docs.validate_snapshot(
                root, "committed"
            )

        self.assertEqual(candidate_count, 1)
        self.assertTrue(any("missing target.md" in error for error in candidate_errors))
        self.assertEqual(committed_count, 2)
        self.assertEqual(committed_errors, [])

    def test_checker_helper_uses_worktree_and_checks_code_fences(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "exists.md").write_text("# Exists\n", encoding="utf-8")
            doc = root / "doc.md"
            doc.write_text(
                "[valid](exists.md)\n[external](https://example.com)\n"
                "```text\n[ignored](missing.md)\n```\n",
                encoding="utf-8",
            )
            with patch.object(check_docs, "ROOT", root):
                self.assertEqual(check_docs.check(doc), [])

                doc.write_text("```mermaid\n", encoding="utf-8")
                errors = check_docs.check(doc)
        self.assertEqual(errors, ["doc.md: unclosed code fence"])


if __name__ == "__main__":
    unittest.main()
