"""Validate repository skill identity and required discovery metadata."""

from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

import yaml

ROOT = Path(__file__).resolve().parents[1]
SKILL_PREFIX = PurePosixPath(".agents/skills")
SKILL_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _tracked_skill_files(root: Path) -> list[str]:
    result = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z", "--", ".agents/skills"],
        check=True,
        capture_output=True,
    )
    return sorted(
        path.decode("utf-8")
        for path in result.stdout.split(b"\0")
        if path.endswith(b"/SKILL.md")
    )


def _frontmatter(text: str) -> tuple[dict[str, object] | None, str | None]:
    lines = text.splitlines()
    if not lines or lines[0] != "---":
        return None, "missing opening YAML front matter delimiter"
    try:
        closing = lines.index("---", 1)
    except ValueError:
        return None, "missing closing YAML front matter delimiter"
    try:
        value = yaml.safe_load("\n".join(lines[1:closing]))
    except yaml.YAMLError as error:
        return None, f"malformed YAML front matter ({error.__class__.__name__})"
    if not isinstance(value, dict):
        return None, "YAML front matter must be a mapping"
    return value, None


def validate(root: Path = ROOT, skill_files: Iterable[str] | None = None) -> list[str]:
    """Validate tracked skill metadata without changing repository files."""
    if skill_files is None:
        try:
            skill_files = _tracked_skill_files(root)
        except (OSError, subprocess.CalledProcessError) as error:
            return [
                f"SKILL-INDEX-001: cannot list tracked skills ({type(error).__name__})"
            ]

    paths = sorted(set(skill_files))
    errors: list[str] = []
    if not paths:
        return ["SKILL-INDEX-002: no tracked .agents/skills/*/SKILL.md files found"]

    names: dict[str, str] = {}
    root_path = root.resolve()
    for relative in paths:
        rel = PurePosixPath(relative)
        if (
            rel.is_absolute()
            or len(rel.parts) != 4
            or rel.parts[:2] != SKILL_PREFIX.parts
            or rel.parts[-1] != "SKILL.md"
            or ".." in rel.parts
        ):
            errors.append(f"SKILL-PATH-001: unsupported skill path {relative}")
            continue

        path = (root / Path(*rel.parts)).resolve()
        try:
            path.relative_to(root_path)
        except ValueError:
            errors.append(
                f"SKILL-PATH-002: skill path escapes repository root: {relative}"
            )
            continue
        if not path.is_file():
            errors.append(f"SKILL-FILE-001: tracked skill file is missing: {relative}")
            continue

        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            errors.append(
                f"SKILL-FILE-002: cannot read {relative} ({type(error).__name__})"
            )
            continue
        metadata, metadata_error = _frontmatter(text)
        if metadata_error:
            errors.append(f"SKILL-META-001: {relative}: {metadata_error}")
            continue
        assert metadata is not None

        name = metadata.get("name")
        description = metadata.get("description")
        if not isinstance(name, str) or not name.strip():
            errors.append(f"SKILL-META-002: {relative} requires a non-empty name")
        else:
            if not SKILL_NAME.fullmatch(name) or name != rel.parts[2]:
                errors.append(
                    f"SKILL-META-003: {relative} name must be a lowercase hyphenated "
                    "identifier matching its directory"
                )
            if name in names:
                errors.append(
                    f"SKILL-META-004: duplicate skill name {name} in "
                    f"{names[name]} and {relative}"
                )
            else:
                names[name] = relative

        if not isinstance(description, str) or not description.strip():
            errors.append(
                f"SKILL-META-005: {relative} requires a non-empty description"
            )

    return sorted(errors)


def main() -> int:
    errors = validate()
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print(f"skill metadata valid ({len(_tracked_skill_files(ROOT))} tracked skills)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
