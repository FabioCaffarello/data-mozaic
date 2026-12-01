"""Validate the narrowly scoped BC04 and BC13 development env examples."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CONTRACT_PATH = Path("config/development/environment-contracts.json")
KEY = re.compile(r"^[A-Z][A-Z0-9_]*$")
ASSIGNMENT = re.compile(r"^([A-Z][A-Z0-9_]*)=(.*)$")
PLACEHOLDER = "replace-with-"
SAFE_STATIC_VALUES = {"local-fixture-v1", "work_intake_app"}
EXPECTED_OWNERS = {
    "BC04 Execution Coordination": ".env.execution-coordination.example",
    "BC13 Work Intake": ".env.work-intake.example",
}
OWNER_PREFIXES = {
    "BC04 Execution Coordination": "BC04_",
    "BC13 Work Intake": "WORK_INTAKE_",
}


def _example_entries(path: Path) -> tuple[list[str], list[str]]:
    keys: list[str] = []
    errors: list[str] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return [], [f"{path}: required example is missing or unreadable"]

    for number, line in enumerate(lines, 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = ASSIGNMENT.fullmatch(stripped)
        if match is None:
            errors.append(f"{path}:{number}: expected KEY=value or comment")
            continue
        key, value = match.groups()
        if not KEY.fullmatch(key):
            errors.append(f"{path}:{number}: invalid key name")
        if key in keys:
            errors.append(f"{path}:{number}: duplicate key {key}")
        keys.append(key)
        if not value or (PLACEHOLDER not in value and value not in SAFE_STATIC_VALUES):
            errors.append(
                f"{path}:{number}: value must be a documented synthetic placeholder"
            )
    return keys, errors


def _consumer_reads_key(source: str, key: str) -> bool:
    quoted_key = re.escape(key)
    return any(
        re.search(pattern, source)
        for pattern in (
            rf"os\.environ\s*\[\s*(['\"]){quoted_key}\1\s*\]",
            rf"os\.environ\.get\s*\(\s*(['\"]){quoted_key}\1",
        )
    )


def validate_contracts(root: Path = ROOT) -> list[str]:
    contract_path = root / CONTRACT_PATH
    try:
        document: Any = json.loads(contract_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        return [f"{CONTRACT_PATH}: cannot read valid JSON ({error})"]

    errors: list[str] = []
    if not isinstance(document, dict) or document.get("schema_version") != 1:
        return [f"{CONTRACT_PATH}: schema_version must be 1"]
    contracts = document.get("contracts")
    if not isinstance(contracts, list) or not contracts:
        return [f"{CONTRACT_PATH}: contracts must be a non-empty list"]

    seen_templates: set[str] = set()
    seen_keys: set[str] = set()
    for contract in contracts:
        if not isinstance(contract, dict):
            errors.append(f"{CONTRACT_PATH}: each contract must be an object")
            continue
        owner = contract.get("owner")
        template_name = contract.get("template")
        settings = contract.get("settings")
        if not isinstance(owner, str) or not owner.strip():
            errors.append(f"{CONTRACT_PATH}: contract owner must be a non-empty string")
            continue
        if owner not in EXPECTED_OWNERS:
            errors.append(f"{CONTRACT_PATH}: unexpected owner {owner}")
            continue
        if not isinstance(template_name, str) or not template_name.endswith(".example"):
            errors.append(f"{CONTRACT_PATH}: template must name an .example file")
            continue
        if template_name != EXPECTED_OWNERS[owner]:
            errors.append(f"{CONTRACT_PATH}: {owner} must own {EXPECTED_OWNERS[owner]}")
        if template_name in seen_templates:
            errors.append(f"{CONTRACT_PATH}: duplicate template {template_name}")
        seen_templates.add(template_name)
        if Path(template_name).name != template_name:
            errors.append(f"{CONTRACT_PATH}: template must be a repository-root file")
            continue
        template = root / template_name
        actual_keys, parse_errors = _example_entries(template)
        errors.extend(parse_errors)

        if not isinstance(settings, list) or not settings:
            errors.append(f"{CONTRACT_PATH}: {owner} settings must be a non-empty list")
            continue
        expected_keys: list[str] = []
        for setting in settings:
            if not isinstance(setting, dict):
                errors.append(f"{CONTRACT_PATH}: {owner} setting must be an object")
                continue
            key = setting.get("key")
            consumer = setting.get("consumer")
            sensitivity = setting.get("sensitivity")
            if not isinstance(key, str) or not KEY.fullmatch(key):
                errors.append(f"{CONTRACT_PATH}: {owner} has an invalid setting key")
                continue
            if not key.startswith(OWNER_PREFIXES[owner]):
                errors.append(
                    f"{CONTRACT_PATH}: {key} does not match declared owner {owner}"
                )
            if key in seen_keys:
                errors.append(f"{CONTRACT_PATH}: duplicate setting ownership for {key}")
            seen_keys.add(key)
            expected_keys.append(key)
            if not isinstance(consumer, str) or not consumer:
                errors.append(f"{CONTRACT_PATH}: {key} must name an actual consumer")
                continue
            consumer_relative = Path(consumer)
            consumer_path = (root / consumer_relative).resolve()
            if consumer_relative.is_absolute() or not consumer_path.is_relative_to(
                root.resolve()
            ):
                errors.append(
                    f"{CONTRACT_PATH}: {key} consumer must be inside the repository"
                )
                continue
            try:
                source = consumer_path.read_text(encoding="utf-8")
            except OSError:
                errors.append(f"{CONTRACT_PATH}: {key} consumer is missing: {consumer}")
                continue
            if not _consumer_reads_key(source, key):
                errors.append(
                    f"{CONTRACT_PATH}: {consumer} does not directly read {key}"
                )
            if not isinstance(sensitivity, str) or not sensitivity.strip():
                errors.append(f"{CONTRACT_PATH}: {key} needs sensitivity metadata")
        if actual_keys != expected_keys:
            errors.append(
                f"{template_name}: keys must match its contract in the same order; "
                f"expected {expected_keys}, found {actual_keys}"
            )
    return errors


def main() -> int:
    errors = validate_contracts()
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print("BC04/BC13 environment examples match their scoped contracts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
