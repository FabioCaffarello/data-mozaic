"""Check Markdown links and code fences against an explicit repository snapshot."""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"(?<!!)\[[^\]]+\]\(([^)]+)\)")
FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
SNAPSHOTS = ("candidate", "committed", "worktree")


class Snapshot:
    """A path/content view used to resolve Markdown references."""

    def __init__(self, root: Path, name: str, files: set[str]):
        self.root = root
        self.name = name
        self.files = files

    def read_text(self, relative: str) -> str:
        if self.name == "candidate":
            result = subprocess.run(
                ["git", "-C", str(self.root), "show", f":{relative}"],
                check=True,
                capture_output=True,
            )
            return result.stdout.decode("utf-8")
        if self.name == "committed":
            result = subprocess.run(
                ["git", "-C", str(self.root), "show", f"HEAD:{relative}"],
                check=True,
                capture_output=True,
            )
            return result.stdout.decode("utf-8")
        return (self.root / relative).read_text(encoding="utf-8")

    def contains(self, relative: str) -> bool:
        if self.name == "worktree":
            target = (self.root / relative).resolve()
            return target.is_relative_to(self.root.resolve()) and target.exists()
        if relative in ("", "."):
            return bool(self.files)
        if relative in self.files:
            return True
        prefix = relative.rstrip("/") + "/"
        return any(path.startswith(prefix) for path in self.files)


def _git_paths(root: Path, *args: str) -> set[str]:
    result = subprocess.run(
        ["git", "-C", str(root), *args], check=True, capture_output=True
    )
    return {os.fsdecode(path) for path in result.stdout.split(b"\0") if path}


def load_snapshot(root: Path, name: str) -> Snapshot:
    if name == "worktree":
        paths = set()
        paths.update(path.relative_to(root).as_posix() for path in root.glob("*.md"))
        docs = root / "docs"
        if docs.exists():
            paths.update(
                path.relative_to(root).as_posix() for path in docs.rglob("*.md")
            )
        # `contains` uses the filesystem for this mode; file names are only
        # needed to select Markdown documents for validation.
        return Snapshot(root, name, paths)
    if name == "candidate":
        paths = _git_paths(root, "ls-files", "--cached", "-z")
    elif name == "committed":
        paths = _git_paths(root, "ls-tree", "-r", "--name-only", "-z", "HEAD")
    else:
        raise ValueError(f"unsupported documentation snapshot: {name}")
    return Snapshot(root, name, paths)


def _markdown_paths(snapshot: Snapshot) -> list[str]:
    return sorted(
        path
        for path in snapshot.files
        if path.endswith(".md")
        and ("/" not in path or path.startswith(("docs/", ".agents/")))
    )


def _resolve_link(document: str, target: str) -> str | None:
    parsed = urlsplit(target)
    if parsed.scheme or parsed.netloc or not parsed.path:
        return None

    link_path = unquote(parsed.path)
    if link_path.startswith("/"):
        parts: list[str] = []
        link_parts = PurePosixPath(link_path.lstrip("/")).parts
    else:
        parts = list(PurePosixPath(document).parent.parts)
        link_parts = PurePosixPath(link_path).parts

    escaped = False
    for part in link_parts:
        if part in ("", "."):
            continue
        if part == "..":
            if parts:
                parts.pop()
            else:
                escaped = True
                break
        else:
            parts.append(part)
    if escaped:
        return ""
    return PurePosixPath(*parts).as_posix() if parts else "."


def check_document(snapshot: Snapshot, relative: str) -> list[str]:
    errors = []
    fence_char = None
    fence_len = 0
    try:
        content = snapshot.read_text(relative)
    except (OSError, UnicodeError, subprocess.CalledProcessError) as error:
        return [f"{relative}: cannot read from {snapshot.name} snapshot ({error})"]

    for number, line in enumerate(content.splitlines(), 1):
        match = FENCE.match(line)
        if match:
            marker = match.group(1)
            if fence_char is None:
                fence_char, fence_len = marker[0], len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_len:
                fence_char = None
            continue
        if fence_char:
            continue
        for match in LINK.finditer(line):
            target = match.group(1).split(maxsplit=1)[0].strip("<>")
            resolved = _resolve_link(relative, target)
            if resolved is not None and not snapshot.contains(resolved):
                errors.append(f"{relative}:{number}: missing {target}")
    if fence_char:
        errors.append(f"{relative}: unclosed code fence")
    return errors


def validate_snapshot(
    root: Path = ROOT, name: str = "candidate"
) -> tuple[int, list[str]]:
    try:
        snapshot = load_snapshot(root, name)
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        return 0, [f"cannot load {name} documentation snapshot: {error}"]
    files = _markdown_paths(snapshot)
    errors = [error for path in files for error in check_document(snapshot, path)]
    return len(files), errors


def check(path: Path) -> list[str]:
    """Compatibility helper for checking one working-tree Markdown file."""
    relative = path.relative_to(ROOT).as_posix()
    snapshot = Snapshot(ROOT, "worktree", set())
    return check_document(snapshot, relative)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--snapshot",
        choices=SNAPSHOTS,
        default="candidate",
        help=(
            "candidate reads the Git index (default); committed reads HEAD; "
            "worktree reads the filesystem, including untracked files"
        ),
    )
    args = parser.parse_args()
    count, errors = validate_snapshot(name=args.snapshot)
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print(
        f"Checked {count} Markdown files in {args.snapshot} snapshot: "
        "local links and code fences OK"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
