"""Behavior checks for ADR identity and index validation."""

import tempfile
import unittest
from pathlib import Path

from tooling.check_adrs import validate


def write_adr(root: Path, adr_id: str = "001", status: str = "Proposed") -> None:
    decisions = root / "docs/architecture/decisions"
    decisions.mkdir(parents=True, exist_ok=True)
    (decisions / f"{adr_id}-sample-decision.md").write_text(
        f"# ADR {adr_id} — Sample decision\n\n- Status: {status}\n",
        encoding="utf-8",
    )


def write_index(root: Path, rows: list[str]) -> None:
    path = root / "docs/architecture/decisions/README.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "# Decision index\n\n| ADR | Scope | Status |\n|---|---|---|\n"
        + "\n".join(rows)
        + "\n",
        encoding="utf-8",
    )


def row(
    adr_id: str = "001", target: str | None = None, status: str = "Proposed"
) -> str:
    target = target or f"{adr_id}-sample-decision.md"
    return f"| [{adr_id}]({target}) | sample | {status} |"


class CheckAdrsTests(unittest.TestCase):
    def test_matching_identity_status_and_index_pass(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_adr(root)
            write_index(root, [row()])

            errors = validate(root)

        self.assertEqual(errors, [])

    def test_bold_status_with_explanatory_suffix_normalizes_to_index_state(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_adr(root)
            adr_path = root / "docs/architecture/decisions/001-sample-decision.md"
            adr_path.write_text(
                "# ADR 001 — Sample decision\n\n"
                "**Status: Proposed.** Implementation evidence is not approval.\n",
                encoding="utf-8",
            )
            write_index(root, [row()])

            errors = validate(root)

        self.assertEqual(errors, [])

    def test_duplicate_file_identity_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_adr(root)
            second = root / "docs/architecture/decisions/001-another-decision.md"
            second.write_text(
                "# ADR 001 — Another decision\n\n- Status: Proposed\n", encoding="utf-8"
            )
            write_index(root, [row()])

            errors = validate(root)

        self.assertTrue(any("ADR-IDENTITY-002" in error for error in errors))

    def test_missing_or_unsupported_status_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_adr(root, status="PENDING")
            write_index(root, [row(status="PENDING")])

            errors = validate(root)

        self.assertTrue(any("ADR-STATUS-003" in error for error in errors))

    def test_missing_status_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            decisions = root / "docs/architecture/decisions"
            decisions.mkdir(parents=True)
            (decisions / "001-sample-decision.md").write_text(
                "# ADR 001 — Sample decision\n", encoding="utf-8"
            )
            write_index(root, [row()])

            errors = validate(root)

        self.assertTrue(any("ADR-STATUS-001" in error for error in errors))

    def test_index_requires_existing_matching_file_and_status(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_adr(root)
            write_adr(root, "002")
            write_index(
                root,
                [
                    row(target="002-sample-decision.md", status="Accepted"),
                    row(status="Proposed"),
                ],
            )

            errors = validate(root)

        self.assertTrue(any("ADR-INDEX-003" in error for error in errors))
        self.assertTrue(any("ADR-INDEX-005" in error for error in errors))
        self.assertTrue(any("ADR-INDEX-007" in error for error in errors))

    def test_unindexed_file_and_mismatched_heading_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_adr(root)
            path = root / "docs/architecture/decisions/001-sample-decision.md"
            path.write_text(
                "# ADR 002 — Sample decision\n\n- Status: Proposed\n", encoding="utf-8"
            )
            write_index(root, [])

            errors = validate(root)

        self.assertTrue(any("ADR-IDENTITY-003" in error for error in errors))
        self.assertTrue(any("ADR-INDEX-008" in error for error in errors))

    def test_supersession_references_are_checked_without_changing_statuses(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_adr(root, status="Superseded")
            write_adr(root, "002", status="Accepted")
            first = root / "docs/architecture/decisions/001-sample-decision.md"
            second = root / "docs/architecture/decisions/002-sample-decision.md"
            first.write_text(
                "# ADR 001 — Sample decision\n\n"
                "- Status: Superseded\n- Superseded by: ADR 002\n",
                encoding="utf-8",
            )
            second.write_text(
                "# ADR 002 — Sample decision\n\n"
                "- Status: Accepted\n- Supersedes: ADR 001\n",
                encoding="utf-8",
            )
            first_before = first.read_bytes()
            second_before = second.read_bytes()
            write_index(root, [row(status="Superseded"), row("002", status="Accepted")])

            errors = validate(root)

            self.assertEqual(errors, [])
            self.assertEqual(first.read_bytes(), first_before)
            self.assertEqual(second.read_bytes(), second_before)

    def test_supersession_rejects_missing_target_and_self_reference(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_adr(root, status="Superseded")
            path = root / "docs/architecture/decisions/001-sample-decision.md"
            path.write_text(
                "# ADR 001 — Sample decision\n\n"
                "- Status: Superseded\n- Supersedes: ADR 001\n"
                "- Superseded by: ADR 999\n",
                encoding="utf-8",
            )
            write_index(root, [row(status="Superseded")])

            errors = validate(root)

        codes = {error.split(":", 1)[0] for error in errors}
        self.assertIn("ADR-RELATION-004", codes)
        self.assertIn("ADR-RELATION-007", codes)

    def test_superseded_status_requires_a_successor_reference(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_adr(root, status="Superseded")
            path = root / "docs/architecture/decisions/001-sample-decision.md"
            path.write_text(
                "# ADR 001 — Sample decision\n\n- Status: Superseded\n",
                encoding="utf-8",
            )
            write_index(root, [row(status="Superseded")])

            errors = validate(root)

        self.assertTrue(any("ADR-RELATION-005" in error for error in errors))

    def test_superseded_by_relation_requires_successor_back_reference(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_adr(root, status="Superseded")
            write_adr(root, "002", status="Accepted")
            path = root / "docs/architecture/decisions/001-sample-decision.md"
            path.write_text(
                "# ADR 001 — Sample decision\n\n"
                "- Status: Superseded\n- Superseded by: ADR 002\n",
                encoding="utf-8",
            )
            write_index(root, [row(status="Superseded"), row("002", status="Accepted")])

            errors = validate(root)

        self.assertTrue(any("ADR-RELATION-008" in error for error in errors))

    def test_supersedes_relation_requires_predecessor_back_reference(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_adr(root, status="Accepted")
            write_adr(root, "002", status="Accepted")
            successor = root / "docs/architecture/decisions/002-sample-decision.md"
            successor.write_text(
                "# ADR 002 — Sample decision\n\n"
                "- Status: Accepted\n- Supersedes: ADR 001\n",
                encoding="utf-8",
            )
            write_index(root, [row(status="Accepted"), row("002", status="Accepted")])

            errors = validate(root)

        self.assertTrue(any("ADR-RELATION-009" in error for error in errors))

    def test_supersession_rejects_malformed_and_duplicate_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_adr(root)
            path = root / "docs/architecture/decisions/001-sample-decision.md"
            path.write_text(
                "# ADR 001 — Sample decision\n\n- Status: Proposed\n"
                "- Supersedes: 002\n- Supersedes: ADR 002 extra\n",
                encoding="utf-8",
            )
            write_adr(root, "002")
            write_index(root, [row(), row("002")])

            errors = validate(root)

        codes = {error.split(":", 1)[0] for error in errors}
        self.assertIn("ADR-RELATION-002", codes)
        self.assertIn("ADR-RELATION-003", codes)


if __name__ == "__main__":
    unittest.main()
