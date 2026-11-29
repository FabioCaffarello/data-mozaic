"""Validate established ADR identity, status, and index consistency."""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DECISION_ROOT = Path("docs/architecture/decisions")
INDEX_NAME = "README.md"
SUPPORTED_STATUSES = {"Proposed", "Accepted", "Rejected", "Superseded"}
ADR_FILE = re.compile(r"^(\d{3})-[a-z0-9-]+\.md$")
ADR_TITLE = re.compile(r"^#\s+ADR\s+(\d{3})(?:\s|:|$)")
ADR_STATUS = re.compile(
    r"^(?:- Status:\s*|\*\*Status:\s*)(.*?)\s*(?:\*\*)?$", re.MULTILINE
)
INDEX_ROW = re.compile(r"^\|\s*\[(\d{3})\]\(([^)]+\.md)\)\s*\|([^|]*)\|([^|]*)\|\s*$")


def validate(root: Path = ROOT) -> list[str]:
    decision_root = root / DECISION_ROOT
    index_path = decision_root / INDEX_NAME
    errors: list[str] = []
    if not index_path.is_file():
        return ["ADR-INDEX-001: missing docs/architecture/decisions/README.md"]

    files_by_id: dict[str, list[Path]] = {}
    for path in sorted(decision_root.glob("[0-9][0-9][0-9]-*.md")):
        match = ADR_FILE.fullmatch(path.name)
        if match is None:
            errors.append(
                f"ADR-IDENTITY-001: unsupported ADR filename {path.relative_to(root)}"
            )
            continue
        adr_id = match.group(1)
        files_by_id.setdefault(adr_id, []).append(path)

    content_by_id: dict[str, tuple[str | None, str | None, Path]] = {}
    for adr_id, paths in sorted(files_by_id.items()):
        if len(paths) > 1:
            names = ", ".join(path.name for path in paths)
            errors.append(f"ADR-IDENTITY-002: duplicate ADR ID {adr_id}: {names}")
        for path in paths:
            text = path.read_text(encoding="utf-8")
            title_match = next(
                (
                    match
                    for line in text.splitlines()
                    if (match := ADR_TITLE.match(line))
                ),
                None,
            )
            title_id = title_match.group(1) if title_match else None
            if title_id != adr_id:
                errors.append(
                    f"ADR-IDENTITY-003: {path.relative_to(root)} filename ID {adr_id} "
                    f"does not match heading ID {title_id or 'missing'}"
                )

            statuses = ADR_STATUS.findall(text)
            status = None
            if len(statuses) == 0:
                errors.append(
                    f"ADR-STATUS-001: {path.relative_to(root)} is missing '- Status: …'"
                )
            elif len(statuses) > 1:
                errors.append(
                    f"ADR-STATUS-002: {path.relative_to(root)} has multiple status fields"
                )
            else:
                status_match = re.match(
                    r"(Proposed|Accepted|Rejected|Superseded)\b", statuses[0]
                )
                if status_match is None:
                    errors.append(
                        f"ADR-STATUS-003: {path.relative_to(root)} has unsupported status {statuses[0]!r}"
                    )
                else:
                    status = status_match.group(1)
            content_by_id[adr_id] = (title_id, status, path)

    index_text = index_path.read_text(encoding="utf-8")
    index_by_id: dict[str, tuple[str, str]] = {}
    for number, line in enumerate(index_text.splitlines(), 1):
        if not line.startswith("|") or not re.match(r"^\|\s*\[\d{3}\]", line):
            continue
        row = INDEX_ROW.fullmatch(line)
        if row is None:
            errors.append(f"ADR-INDEX-002: malformed ADR index row at line {number}")
            continue
        adr_id, target, _, status = (part.strip() for part in row.groups())
        if adr_id in index_by_id:
            errors.append(
                f"ADR-INDEX-003: duplicate ADR index ID {adr_id} at line {number}"
            )
            continue
        index_by_id[adr_id] = (target, status)
        target_path = (decision_root / target).resolve()
        if (
            not target_path.is_relative_to(decision_root.resolve())
            or not target_path.is_file()
        ):
            errors.append(
                f"ADR-INDEX-004: ADR {adr_id} references missing or out-of-scope file {target}"
            )
        elif target_path.name[:3] != adr_id:
            errors.append(
                f"ADR-INDEX-005: ADR {adr_id} points to filename with ID {target_path.name[:3]}"
            )

        registered = content_by_id.get(adr_id)
        if registered is None:
            errors.append(
                f"ADR-INDEX-006: ADR {adr_id} is indexed but has no decision file"
            )
        elif status != registered[1]:
            errors.append(
                f"ADR-INDEX-007: ADR {adr_id} index status {status!r} "
                f"does not match file status {registered[1]!r}"
            )

    for adr_id in sorted(content_by_id.keys() - index_by_id.keys()):
        errors.append(f"ADR-INDEX-008: ADR {adr_id} has no index row")
    for adr_id in sorted(index_by_id.keys() - content_by_id.keys()):
        # ADR-INDEX-006 reports this as an index-only decision; this set check
        # also catches a row that points to a missing file under a different path.
        if not any(f"ADR-INDEX-006: ADR {adr_id} " in error for error in errors):
            errors.append(f"ADR-INDEX-008: ADR {adr_id} has no decision file")
    return errors


def main() -> int:
    errors = validate()
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print("ADR identity, status, and index checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
