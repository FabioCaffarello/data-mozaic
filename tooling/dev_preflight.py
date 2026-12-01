"""Read-only developer prerequisite checks driven by command-capabilities.json."""

from __future__ import annotations

import argparse
import json
import platform
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "config/development/command-capabilities.json"
RESULTS = {"PASS", "FAIL", "WARN", "NOT_APPLICABLE", "UNKNOWN"}
EFFECTS = {
    "READ_ONLY",
    "LOCAL_EPHEMERAL_WRITE",
    "LOCAL_PERSISTENT_WRITE",
    "SERVICE_LIFECYCLE",
    "NETWORK_ACCESS",
    "DATABASE_MUTATION",
    "CREDENTIAL_OR_PRIVILEGED_ACTION",
    "DESTRUCTIVE_OPERATION",
    "UNKNOWN",
}
VERSION_PATTERN = re.compile(r"(?:go|v)?(\d+(?:\.\d+){1,3})(?!\d)", re.IGNORECASE)
MAKE_TARGET_PATTERN = re.compile(r"^([A-Za-z0-9_.%/-]+)(?:\s+[A-Za-z0-9_.%/-]+)*:")


def load_catalog(path: Path = CATALOG) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def make_targets(path: Path) -> set[str]:
    targets: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        match = MAKE_TARGET_PATTERN.match(line)
        if match and match.group(1) != ".PHONY":
            targets.update(line.split(":", 1)[0].split())
    return targets


def validate_catalog(catalog: dict[str, Any], root: Path = ROOT) -> list[str]:
    """Validate metadata shape and source/target references without running recipes."""
    errors: list[str] = []
    if catalog.get("schema_version") != 1:
        errors.append("schema_version must be 1")
    effects = catalog.get("effect_categories")
    if not isinstance(effects, list) or set(effects) != EFFECTS:
        errors.append("effect_categories must contain the supported taxonomy exactly")
    tools = catalog.get("tools")
    capabilities = catalog.get("capabilities")
    commands = catalog.get("commands")
    if (
        not isinstance(tools, dict)
        or not isinstance(capabilities, dict)
        or not isinstance(commands, list)
    ):
        return errors + [
            "tools, capabilities and commands must be objects, object and array"
        ]

    for name, tool in tools.items():
        if not isinstance(tool, dict) or not isinstance(tool.get("executable"), str):
            errors.append(f"tool {name!r} requires an executable")
        elif not isinstance(tool.get("version_args"), list) or not all(
            isinstance(arg, str) for arg in tool["version_args"]
        ):
            errors.append(f"tool {name!r} requires string version_args")
        if (
            isinstance(tool, dict)
            and tool.get("minimum_version") is not None
            and (
                not isinstance(tool["minimum_version"], str)
                or not re.fullmatch(r"\d+(?:\.\d+){1,3}", tool["minimum_version"])
            )
        ):
            errors.append(f"tool {name!r} has invalid minimum_version")

    for capability, spec in capabilities.items():
        if not isinstance(spec, dict):
            errors.append(f"capability {capability!r} must be an object")
            continue
        for tool in spec.get("tools", []):
            if tool not in tools:
                errors.append(
                    f"capability {capability!r} references unknown tool {tool!r}"
                )
        for tool in spec.get("optional_tools", []):
            if tool not in tools:
                errors.append(
                    f"capability {capability!r} references unknown optional tool {tool!r}"
                )
        required_files = spec.get("required_files", [])
        optional_files = spec.get("optional_files", [])
        if not isinstance(required_files, list) or not isinstance(optional_files, list):
            errors.append(f"capability {capability!r} file lists must be arrays")
        else:
            for relative_path in required_files + optional_files:
                if not isinstance(relative_path, str):
                    errors.append(
                        f"capability {capability!r} file paths must be strings"
                    )
                    continue
                try:
                    (root / relative_path).resolve().relative_to(root.resolve())
                except ValueError:
                    errors.append(
                        f"capability {capability!r} file path escapes repository: {relative_path!r}"
                    )
        support = spec.get("platform_support", {})
        if not isinstance(support, dict) or any(
            status
            not in {
                "CI_VERIFIED",
                "LOCALLY_VERIFIED",
                "DECLARED_SUPPORTED",
                "BEST_EFFORT",
                "UNSUPPORTED",
                "UNDETERMINED",
            }
            for status in support.values()
        ):
            errors.append(
                f"capability {capability!r} has invalid platform support status"
            )

    targets = (
        make_targets(root / "Makefile") if (root / "Makefile").is_file() else set()
    )
    seen_ids: set[str] = set()
    required_fields = {
        "command",
        "target",
        "purpose",
        "owner",
        "capabilities",
        "prerequisites",
        "configuration",
        "services",
        "effects",
        "network_behavior",
        "persistent_side_effects",
        "destructive_potential",
        "privileges",
        "ci_applicability",
        "safe_default_policy",
        "sources",
    }
    for index, command in enumerate(commands):
        label = f"commands[{index}]"
        if not isinstance(command, dict):
            errors.append(f"{label} must be an object")
            continue
        command_id = command.get("id")
        if not isinstance(command_id, str) or not command_id:
            errors.append(f"{label} requires a non-empty id")
        elif command_id in seen_ids:
            errors.append(f"duplicate command id {command_id!r}")
        else:
            seen_ids.add(command_id)
        for field in sorted(required_fields - command.keys()):
            errors.append(f"{label} missing {field}")
        for field in (
            "id",
            "command",
            "purpose",
            "owner",
            "network_behavior",
            "persistent_side_effects",
            "destructive_potential",
            "privileges",
            "ci_applicability",
            "safe_default_policy",
        ):
            if not isinstance(command.get(field), str) or not command[field].strip():
                errors.append(f"{label} requires non-empty string metadata {field!r}")
        for field in (
            "capabilities",
            "prerequisites",
            "configuration",
            "services",
            "effects",
            "sources",
        ):
            if not isinstance(command.get(field), list) or not all(
                isinstance(value, str) and value for value in command[field]
            ):
                errors.append(f"{label} requires string array metadata {field!r}")
        target = command.get("target")
        if not isinstance(target, str) or target not in targets:
            errors.append(f"{label} references unknown Make target {target!r}")
        for capability in (
            command.get("capabilities", [])
            if isinstance(command.get("capabilities"), list)
            else []
        ):
            if capability not in capabilities:
                errors.append(f"{label} references unknown capability {capability!r}")
        for effect in (
            command.get("effects", [])
            if isinstance(command.get("effects"), list)
            else []
        ):
            if effect not in EFFECTS:
                errors.append(f"{label} has invalid effect {effect!r}")
        for source in (
            command.get("sources", [])
            if isinstance(command.get("sources"), list)
            else []
        ):
            if not isinstance(source, str):
                errors.append(f"{label} source references must be strings")
                continue
            source_path = (root / source).resolve()
            try:
                source_path.relative_to(root.resolve())
            except ValueError:
                errors.append(f"{label} source escapes repository: {source!r}")
                continue
            if not source_path.is_file():
                errors.append(f"{label} source does not exist: {source!r}")
    return errors


def numeric_version(value: str) -> tuple[int, ...] | None:
    match = VERSION_PATTERN.search(value)
    if not match:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def _check(
    check_id: str,
    result: str,
    observed: str,
    required: str | None,
    explanation: str,
    remediation: str,
) -> dict[str, str | None]:
    return {
        "id": check_id,
        "result": result,
        "observed": observed,
        "required": required,
        "explanation": explanation,
        "remediation": remediation,
    }


def run_preflight(
    catalog: dict[str, Any],
    capability: str,
    root: Path = ROOT,
    which: Callable[[str], str | None] = shutil.which,
    run: Callable[..., Any] = subprocess.run,
    system: Callable[[], str] = platform.system,
    machine: Callable[[], str] = platform.machine,
) -> list[dict[str, str | None]]:
    spec = catalog["capabilities"][capability]
    checks: list[dict[str, str | None]] = []
    required_tools = set(spec.get("tools", []))
    optional_tools = set(spec.get("optional_tools", []))
    for tool_name in sorted(set(catalog["tools"]) - required_tools - optional_tools):
        checks.append(
            _check(
                f"tool.{tool_name}",
                "NOT_APPLICABLE",
                "not probed",
                None,
                f"{tool_name} is not required for the {capability} capability.",
                "",
            )
        )
    for tool_name in sorted(required_tools | optional_tools):
        tool = catalog["tools"][tool_name]
        executable = tool["executable"]
        required_tool = tool_name in required_tools
        executable_path = which(executable)
        if executable_path is None:
            checks.append(
                _check(
                    f"tool.{tool_name}",
                    "FAIL" if required_tool else "WARN",
                    "not found on PATH",
                    "required" if required_tool else "optional",
                    f"{'Required' if required_tool else 'Optional'} tool {executable} is unavailable for {capability}.",
                    f"Install {executable} using the repository developer guide."
                    if required_tool
                    else "Install only if your workflow needs it.",
                )
            )
            continue
        checks.append(
            _check(
                f"tool.{tool_name}",
                "PASS",
                "executable found",
                "required" if required_tool else "optional",
                f"{'Required' if required_tool else 'Optional'} executable {executable} is available.",
                "",
            )
        )
        try:
            completed = run(
                [executable_path, *tool["version_args"]],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=2.0,
                check=False,
            )
        except subprocess.TimeoutExpired:
            checks.append(
                _check(
                    f"version.{tool_name}",
                    "UNKNOWN",
                    "version query timed out",
                    tool.get("minimum_version"),
                    f"Could not classify the {tool_name} version within the 2 second limit.",
                    f"Check {tool_name} manually; preflight did not retry or perform setup.",
                )
            )
            continue
        except OSError:
            checks.append(
                _check(
                    f"version.{tool_name}",
                    "UNKNOWN",
                    "version query could not be started",
                    tool.get("minimum_version"),
                    f"The {tool_name} version command could not be inspected.",
                    f"Check {tool_name} installation manually.",
                )
            )
            continue
        output = f"{completed.stdout or ''} {completed.stderr or ''}".strip()
        version = numeric_version(output)
        minimum = tool.get("minimum_version")
        if completed.returncode != 0 or version is None:
            checks.append(
                _check(
                    f"version.{tool_name}",
                    "UNKNOWN",
                    "unrecognized version response",
                    minimum,
                    f"Could not classify the {tool_name} version response.",
                    f"Check {tool_name} manually; preflight does not install or update it.",
                )
            )
        elif minimum is None:
            observed = ".".join(str(part) for part in version)
            checks.append(
                _check(
                    f"version.{tool_name}",
                    "UNKNOWN",
                    observed,
                    None,
                    tool.get(
                        "version_evidence",
                        "No authoritative minimum version is declared.",
                    ),
                    "Confirm compatibility with the project owner before proposing a minimum.",
                )
            )
        else:
            required_version = tuple(int(part) for part in minimum.split("."))
            observed = ".".join(str(part) for part in version)
            result = "PASS" if _version_at_least(version, required_version) else "FAIL"
            checks.append(
                _check(
                    f"version.{tool_name}",
                    result,
                    observed,
                    minimum,
                    f"{tool_name} {observed} {'meets' if result == 'PASS' else 'is below'} the declared minimum {minimum}.",
                    "Install a compatible version without changing repository configuration."
                    if result == "FAIL"
                    else "",
                )
            )

    for required in sorted(spec.get("required_files", [])):
        exists = (root / required).is_file()
        checks.append(
            _check(
                f"file.required.{required}",
                "PASS" if exists else "FAIL",
                "present" if exists else "absent",
                "present",
                f"Required file {required} {'exists' if exists else 'is missing'}; contents were not read.",
                f"Create or restore {required} using its owner documentation."
                if not exists
                else "",
            )
        )
    for optional in sorted(spec.get("optional_files", [])):
        exists = (root / optional).is_file()
        checks.append(
            _check(
                f"file.optional.{optional}",
                "PASS" if exists else "WARN",
                "present" if exists else "absent",
                "optional",
                f"Optional file {optional} is {'available' if exists else 'not present'}; contents were not read.",
                "Prepare it only if the selected workflow needs it."
                if not exists
                else "",
            )
        )

    system_key = system().lower()
    support_key = {"darwin": "darwin", "linux": "linux", "windows": "windows"}.get(
        system_key
    )
    platform_id = f"{support_key}/{machine().lower()}" if support_key else None
    support_map = spec.get("platform_support", {})
    support = support_map.get(platform_id, support_map.get(support_key, "UNDETERMINED"))
    support_result = {
        "CI_VERIFIED": "PASS",
        "LOCALLY_VERIFIED": "PASS",
        "DECLARED_SUPPORTED": "PASS",
        "BEST_EFFORT": "WARN",
        "UNDETERMINED": "UNKNOWN",
        "UNSUPPORTED": "FAIL",
    }[support]
    checks.append(
        _check(
            "platform.support",
            support_result,
            f"{system()}/{machine()}",
            support,
            f"Platform evidence level for {system_key} is {support}.",
            "Use the CI-verified environment or report the unsupported platform."
            if support in {"UNDETERMINED", "UNSUPPORTED"}
            else "",
        )
    )
    return sorted(checks, key=lambda item: str(item["id"]))


def _version_at_least(found: tuple[int, ...], minimum: tuple[int, ...]) -> bool:
    width = max(len(found), len(minimum))
    return found + (0,) * (width - len(found)) >= minimum + (0,) * (
        width - len(minimum)
    )


def render_text(capability: str, checks: list[dict[str, str | None]]) -> str:
    lines = [f"Developer preflight: {capability}"]
    for check in checks:
        suffix = f" — {check['explanation']}"
        if check["remediation"]:
            suffix += f" Remediation: {check['remediation']}"
        lines.append(f"{check['result']:<15} {check['id']}{suffix}")
    failures = sum(check["result"] == "FAIL" for check in checks)
    lines.append(
        f"Summary: {len(checks)} checks, {failures} failure(s). Preflight made no environment changes."
    )
    return "\n".join(lines)


def result_exit_status(checks: list[dict[str, str | None]]) -> int:
    return 1 if any(check["result"] == "FAIL" for check in checks) else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capability", default="governance")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    try:
        catalog = load_catalog()
        errors = validate_catalog(catalog)
        if errors:
            print("Invalid developer command catalog:", file=sys.stderr)
            for error in errors:
                print(f"- {error}", file=sys.stderr)
            return 2
        if args.capability not in catalog["capabilities"]:
            print(f"Unknown capability: {args.capability}", file=sys.stderr)
            return 2
        checks = run_preflight(catalog, args.capability)
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as error:
        print(
            f"Preflight could not load its metadata: {type(error).__name__}",
            file=sys.stderr,
        )
        return 2
    if args.format == "json":
        print(
            json.dumps(
                {"capability": args.capability, "checks": checks},
                indent=2,
                sort_keys=True,
            )
        )
    else:
        print(render_text(args.capability, checks))
    return result_exit_status(checks)


if __name__ == "__main__":
    raise SystemExit(main())
