"""Validate stable module ownership metadata against Python and Go manifests."""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CATALOG = Path("config/development/module-ownership.json")
UNIT_KINDS = {
    "python_workspace_root",
    "python_workspace_member",
    "go_module",
}
OWNERSHIP_STATES = {"documented", "review_required"}
OWNER_KINDS = {
    "bounded_context",
    "platform_capability",
    "application_composition",
    "library_owner",
}


def _repo_file(root: Path, value: Any, label: str, errors: list[str]) -> Path | None:
    if not isinstance(value, str) or not value:
        errors.append(f"{label}: expected a non-empty repository-relative path")
        return None
    relative = Path(value)
    if relative.is_absolute() or ".." in relative.parts:
        errors.append(f"{label}: path must remain inside the repository: {value}")
        return None
    resolved_root = root.resolve()
    resolved_path = (root / relative).resolve()
    if not resolved_path.is_relative_to(resolved_root):
        errors.append(f"{label}: path resolves outside the repository: {value}")
        return None
    if not resolved_path.exists():
        errors.append(f"{label}: referenced path does not exist: {value}")
        return None
    return resolved_path


def _load_json(path: Path, errors: list[str]) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        errors.append(f"catalog: cannot read valid JSON from {path}: {error}")
        return None
    if not isinstance(value, dict):
        errors.append("catalog: top level must be an object")
        return None
    return value


def _load_toml(path: Path, label: str, errors: list[str]) -> dict[str, Any] | None:
    try:
        with path.open("rb") as stream:
            value = tomllib.load(stream)
    except (OSError, tomllib.TOMLDecodeError) as error:
        errors.append(f"{label}: cannot read valid TOML: {error}")
        return None
    return value


def validate_catalog(catalog_path: Path, root: Path) -> list[str]:
    """Return deterministic diagnostics; no repository files are modified."""
    errors: list[str] = []
    catalog_path = catalog_path if catalog_path.is_absolute() else root / catalog_path
    catalog = _load_json(catalog_path, errors)
    if catalog is None:
        return errors

    if catalog.get("schema_version") != 1:
        errors.append("catalog: schema_version must be 1")
    owners = catalog.get("owners")
    if not isinstance(owners, dict):
        errors.append("catalog: owners must be an object")
        owners = {}
    for owner_id, owner in sorted(owners.items()):
        if not isinstance(owner_id, str) or not owner_id:
            errors.append("catalog: owner identifiers must be non-empty strings")
        if (
            not isinstance(owner, dict)
            or owner.get("kind") not in OWNER_KINDS
            or not isinstance(owner.get("name"), str)
        ):
            errors.append(f"catalog: owner {owner_id!r} needs a known kind and name")

    components = catalog.get("components")
    if not isinstance(components, list):
        errors.append("catalog: components must be an array")
        components = []
    identifiers: set[str] = set()
    python_distributions: dict[str, str] = {}
    python_members: dict[str, dict[str, Any]] = {}
    go_modules: dict[str, dict[str, Any]] = {}

    for index, component in enumerate(components):
        label = f"components[{index}]"
        if not isinstance(component, dict):
            errors.append(f"{label}: expected an object")
            continue
        component_id = component.get("id")
        if not isinstance(component_id, str) or not component_id:
            errors.append(f"{label}: id must be a non-empty string")
            component_id = f"<invalid-{index}>"
        elif component_id in identifiers:
            errors.append(f"{label}: duplicate component id {component_id!r}")
        identifiers.add(component_id)

        kind = component.get("unit_kind")
        if kind not in UNIT_KINDS:
            errors.append(f"{component_id}: unknown unit_kind {kind!r}")
        language = component.get("language")
        expected_language = "go" if kind == "go_module" else "python"
        if language != expected_language:
            errors.append(
                f"{component_id}: unit_kind {kind!r} requires language {expected_language!r}"
            )

        ownership_status = component.get("ownership_status")
        owner_ref = component.get("owner_ref")
        if ownership_status not in OWNERSHIP_STATES:
            errors.append(
                f"{component_id}: invalid ownership_status {ownership_status!r}"
            )
        elif ownership_status == "documented":
            if not isinstance(owner_ref, str) or owner_ref not in owners:
                errors.append(
                    f"{component_id}: documented ownership requires a known owner_ref"
                )
        elif owner_ref is not None:
            errors.append(
                f"{component_id}: review_required ownership must use owner_ref null"
            )

        owner_manifest_value = component.get("owner_manifest")
        component_path_value = component.get("path")
        is_python_library = (
            component.get("unit_kind") == "python_workspace_member"
            and isinstance(component_path_value, str)
            and component_path_value.startswith("libs/")
        )
        if is_python_library and owner_manifest_value is None:
            errors.append(f"{component_id}: Python library requires owner_manifest")
        if owner_manifest_value is not None:
            owner_manifest = _repo_file(
                root, owner_manifest_value, f"{component_id}.owner_manifest", errors
            )
            if owner_manifest is not None:
                try:
                    owner_metadata = yaml.safe_load(
                        owner_manifest.read_text(encoding="utf-8")
                    )
                except (OSError, yaml.YAMLError) as error:
                    errors.append(
                        f"{component_id}.owner_manifest: cannot read valid YAML: {error}"
                    )
                else:
                    owner = (
                        owners.get(owner_ref) if isinstance(owner_ref, str) else None
                    )
                    expected_owner = (
                        owner.get("name") if isinstance(owner, dict) else None
                    )
                    if (
                        not isinstance(owner_metadata, dict)
                        or owner_metadata.get("owner") != expected_owner
                    ):
                        errors.append(
                            f"{component_id}: owner_manifest owner does not match owner_ref {owner_ref!r}"
                        )

        contexts = component.get("contexts")
        if not isinstance(contexts, list) or any(
            not isinstance(context, str) or context not in owners
            for context in contexts
        ):
            errors.append(f"{component_id}: contexts must reference known owners")

        if (
            not isinstance(component.get("responsibility"), str)
            or not component["responsibility"].strip()
        ):
            errors.append(f"{component_id}: responsibility must be documented")

        path = _repo_file(root, component.get("path"), f"{component_id}.path", errors)
        manifest = _repo_file(
            root, component.get("manifest"), f"{component_id}.manifest", errors
        )
        if path is not None and not path.is_dir():
            errors.append(f"{component_id}.path: expected a directory")

        evidence = component.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            errors.append(
                f"{component_id}: evidence must list at least one repository path"
            )
        else:
            for item in evidence:
                _repo_file(root, item, f"{component_id}.evidence", errors)

        if kind in {"python_workspace_root", "python_workspace_member"}:
            if not isinstance(component.get("distribution"), str):
                errors.append(f"{component_id}: Python distribution is required")
            if manifest is not None:
                project = _load_toml(manifest, f"{component_id}.manifest", errors)
                if project is not None:
                    actual_name = project.get("project", {}).get("name")
                    if actual_name != component.get("distribution"):
                        errors.append(
                            f"{component_id}: catalog distribution {component.get('distribution')!r} "
                            f"does not match pyproject name {actual_name!r}"
                        )
            if kind == "python_workspace_member":
                distribution = component.get("distribution")
                if isinstance(distribution, str):
                    if distribution in python_distributions:
                        errors.append(
                            f"{component_id}: duplicate Python distribution {distribution!r}"
                        )
                    python_distributions[distribution] = component_id
                catalog_path_value = component.get("path")
                if isinstance(catalog_path_value, str):
                    if catalog_path_value in python_members:
                        errors.append(
                            f"{component_id}: duplicate uv workspace member path {catalog_path_value!r}"
                        )
                    python_members[catalog_path_value] = component
                expected_manifest = f"{catalog_path_value}/pyproject.toml"
                if component.get("manifest") != expected_manifest:
                    errors.append(
                        f"{component_id}: member manifest must be {expected_manifest!r}"
                    )
        elif kind == "go_module":
            catalog_path_value = component.get("path")
            manifest_value = component.get("manifest")
            if isinstance(manifest_value, str):
                if manifest_value in go_modules:
                    errors.append(
                        f"{component_id}: duplicate Go manifest {manifest_value!r}"
                    )
                go_modules[manifest_value] = component
                expected_manifest = f"{catalog_path_value}/go.mod"
                if manifest_value != expected_manifest:
                    errors.append(
                        f"{component_id}: Go manifest must be {expected_manifest!r}"
                    )
            if manifest is not None:
                try:
                    module_line = next(
                        line.strip()[len("module ") :]
                        for line in manifest.read_text(encoding="utf-8").splitlines()
                        if line.strip().startswith("module ")
                    )
                except (OSError, StopIteration):
                    errors.append(f"{component_id}: go.mod has no module directive")
                else:
                    if module_line != component.get("module_path"):
                        errors.append(
                            f"{component_id}: catalog module_path {component.get('module_path')!r} "
                            f"does not match go.mod {module_line!r}"
                        )
                    if not re.fullmatch(r"[A-Za-z0-9./_-]+", module_line):
                        errors.append(
                            f"{component_id}: invalid Go module path {module_line!r}"
                        )

    root_manifest = root / "pyproject.toml"
    root_project = _load_toml(root_manifest, "root pyproject.toml", errors)
    actual_members: set[str] = set()
    if root_project is not None:
        actual_members_value = (
            root_project.get("tool", {})
            .get("uv", {})
            .get("workspace", {})
            .get("members", [])
        )
        if not isinstance(actual_members_value, list) or any(
            not isinstance(member, str) for member in actual_members_value
        ):
            errors.append(
                "root pyproject.toml: uv.workspace.members must be an array of paths"
            )
        else:
            actual_members = set(actual_members_value)
        workspace_sources = (
            root_project.get("tool", {}).get("uv", {}).get("sources", {})
        )
        if not isinstance(workspace_sources, dict):
            errors.append("root pyproject.toml: tool.uv.sources must be a table")
        else:
            declared_workspace_distributions = {
                name
                for name, source in workspace_sources.items()
                if isinstance(source, dict) and source.get("workspace") is True
            }
            for name in sorted(
                set(python_distributions) - declared_workspace_distributions
            ):
                errors.append(
                    f"Python workspace distribution lacks uv.sources entry: {name}"
                )
            for name in sorted(
                declared_workspace_distributions - set(python_distributions)
            ):
                errors.append(
                    f"uv.sources workspace entry has no catalog distribution: {name}"
                )
    missing_python = actual_members - set(python_members)
    stale_python = set(python_members) - actual_members
    for path in sorted(missing_python):
        errors.append(f"uv workspace member is not registered in catalog: {path}")
    for path in sorted(stale_python):
        errors.append(f"catalog Python member is not in uv workspace: {path}")

    actual_go: set[str] = set()
    apps = root / "apps"
    if apps.exists():
        actual_go = {
            path.relative_to(root).as_posix()
            for path in apps.rglob("go.mod")
            if ".git" not in path.parts
        }
    missing_go = actual_go - set(go_modules)
    stale_go = set(go_modules) - actual_go
    for path in sorted(missing_go):
        errors.append(f"Go module is not registered in catalog: {path}")
    for path in sorted(stale_go):
        errors.append(f"catalog Go module is not present: {path}")

    return sorted(set(errors))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="repository root")
    parser.add_argument(
        "--catalog", type=Path, default=DEFAULT_CATALOG, help="catalog path"
    )
    args = parser.parse_args()
    errors = validate_catalog(args.catalog, args.root)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(
        "module ownership catalog: valid (Python workspace and Go module manifests match)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
