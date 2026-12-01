"""Validate reviewed Compose topology metadata without rendering or starting services."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml

MANIFEST = Path("config/development/compose-topology.json")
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
ENVIRONMENT_SCOPES = {
    "developer-infrastructure",
    "local-integration-infrastructure",
    "local-integration-and-operations",
    "controlled-acquisition-test-or-explicit-operator",
    "ephemeral-acceptance-test",
    "ephemeral-security-test",
}


class DuplicateKeyLoader(yaml.SafeLoader):
    """Safe YAML loader that rejects duplicate mapping keys in Compose source."""


def _construct_mapping(
    loader: DuplicateKeyLoader, node: yaml.MappingNode, deep: bool = False
) -> dict[Any, Any]:
    loader.flatten_mapping(node)
    mapping: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                "duplicate Compose mapping key",
                key_node.start_mark,
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


DuplicateKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping
)


def _inside_repo(root: Path, value: str) -> Path | None:
    candidate = (root / value).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError:
        return None
    return candidate


def _make_targets(path: Path) -> set[str]:
    targets: set[str] = set()
    target_pattern = re.compile(r"^([A-Za-z0-9_.-]+(?:\s+[A-Za-z0-9_.-]+)*)\s*:")
    for line in path.read_text(encoding="utf-8").splitlines():
        match = target_pattern.match(line)
        if match:
            targets.update(match.group(1).split())
    return targets


def _service_networks(service: dict[str, Any]) -> list[str]:
    configured = service.get("networks")
    if configured is None:
        return ["default"]
    if isinstance(configured, dict):
        return sorted(configured)
    if isinstance(configured, list):
        return sorted(configured)
    raise ValueError("service network declaration must be a list or mapping")


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [
            text
            for key, nested in value.items()
            for text in _strings(key) + _strings(nested)
        ]
    if isinstance(value, list):
        return [text for nested in value for text in _strings(nested)]
    return []


def _interpolations(value: Any) -> list[str]:
    return sorted(
        {
            name
            for text in _strings(value)
            for name in re.findall(r"\$\$?\{([A-Za-z_][A-Za-z0-9_]*)", text)
        }
    )


def _service_metadata(service: dict[str, Any]) -> dict[str, Any]:
    build = service.get("build")
    if isinstance(build, dict):
        runtime_source = {
            "context": build.get("context"),
            "dockerfile": build.get("dockerfile"),
        }
        if "target" in build:
            runtime_source["target"] = build["target"]
    else:
        runtime_source = {"image": service.get("image")}
    environment = service.get("environment", {})
    if isinstance(environment, dict):
        environment_keys = sorted(environment)
    elif isinstance(environment, list):
        environment_keys = sorted(item.split("=", 1)[0] for item in environment)
    else:
        environment_keys = []
    env_files = service.get("env_file", [])
    if isinstance(env_files, str):
        env_files = [env_files]
    dependencies = service.get("depends_on", {})
    if isinstance(dependencies, dict):
        dependencies = {
            name: detail.get("condition", "service_started")
            if isinstance(detail, dict)
            else "service_started"
            for name, detail in sorted(dependencies.items())
        }
    elif isinstance(dependencies, list):
        dependencies = {name: "service_started" for name in sorted(dependencies)}
    else:
        dependencies = {}
    resource_limits = {
        key: service[key]
        for key in ("mem_limit", "cpus", "pids_limit")
        if key in service
    }
    security = {
        key: service[key]
        for key in (
            "privileged",
            "read_only",
            "cap_add",
            "cap_drop",
            "security_opt",
            "user",
        )
        if key in service
    }

    return {
        "runtime_source": runtime_source,
        "custom_entrypoint": "entrypoint" in service,
        "custom_command": "command" in service,
        "environment_keys": environment_keys,
        "env_files": env_files,
        "interpolations": _interpolations(service),
        "mounts": service.get("volumes", []),
        "tmpfs": service.get("tmpfs", []),
        "healthcheck_declared": "healthcheck" in service,
        "dependencies": dependencies,
        "restart": service.get("restart"),
        "resource_limits": resource_limits,
        "security": security,
    }


def validate(root: Path) -> list[str]:
    """Return deterministic, value-redacted validation errors."""
    errors: list[str] = []
    manifest_path = root / MANIFEST
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return [f"{MANIFEST}: cannot read valid JSON metadata"]

    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        return [f"{MANIFEST}: schema_version must be 1"]
    entries = manifest.get("compose_files")
    if not isinstance(entries, list) or not entries:
        return [f"{MANIFEST}: compose_files must be a non-empty list"]

    makefile = root / "Makefile"
    targets = _make_targets(makefile) if makefile.is_file() else set()
    seen_ids: set[str] = set()
    seen_paths: set[str] = set()
    loaded: dict[str, dict[str, Any]] = {}

    for index, entry in enumerate(entries):
        label = f"{MANIFEST}:compose_files[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"{label}: entry must be an object")
            continue
        identifier = entry.get("id")
        path_text = entry.get("path")
        owner = entry.get("owner")
        if not isinstance(identifier, str) or not identifier.strip():
            errors.append(f"{label}: id is required")
        elif identifier in seen_ids:
            errors.append(f"{label}: duplicate id {identifier}")
        else:
            seen_ids.add(identifier)
        if not isinstance(path_text, str) or not path_text:
            errors.append(f"{label}: path is required")
            continue
        if path_text in seen_paths:
            errors.append(f"{label}: duplicate Compose path {path_text}")
        seen_paths.add(path_text)
        compose_path = _inside_repo(root, path_text)
        if compose_path is None or not compose_path.is_file():
            errors.append(f"{label}: Compose path is missing or outside the repository")
            continue
        if not isinstance(owner, str) or not owner.strip():
            errors.append(f"{label}: owner is required")
        if not isinstance(entry.get("purpose"), str) or not entry["purpose"].strip():
            errors.append(f"{label}: purpose is required")
        if entry.get("environment") not in ENVIRONMENT_SCOPES:
            errors.append(f"{label}: environment scope is unknown")
        if (
            not isinstance(entry.get("cleanup_owner"), str)
            or not entry["cleanup_owner"].strip()
        ):
            errors.append(f"{label}: cleanup_owner is required")
        for field in ("configuration_inputs", "networks", "volumes", "lifecycle"):
            if not isinstance(entry.get(field), list) or (
                field == "configuration_inputs" and not entry[field]
            ):
                errors.append(f"{label}: {field} must be a list")
        if (
            not isinstance(entry.get("interpolation_variables"), list)
            or not entry["interpolation_variables"]
        ):
            errors.append(f"{label}: interpolation_variables metadata is required")
        project_name = entry.get("project_name")
        if not isinstance(project_name, dict) or not isinstance(
            project_name.get("policy"), str
        ):
            errors.append(f"{label}: project_name policy is required")
        if any(effect not in EFFECTS for effect in entry.get("lifecycle", [])):
            errors.append(
                f"{label}: lifecycle contains an unknown side-effect category"
            )

        try:
            document = yaml.load(
                compose_path.read_text(encoding="utf-8"), Loader=DuplicateKeyLoader
            )
        except (OSError, yaml.YAMLError):
            errors.append(
                f"{label}: Compose YAML is unreadable or has duplicate/invalid keys"
            )
            continue
        if not isinstance(document, dict):
            errors.append(f"{label}: Compose document must be a mapping")
            continue
        if entry.get("interpolation_variables") != _interpolations(document):
            errors.append(
                f"{label}: interpolation variable names differ from Compose source"
            )
        services = document.get("services")
        declared_services = entry.get("services")
        if not isinstance(services, dict) or not isinstance(declared_services, dict):
            errors.append(f"{label}: services must be mappings in Compose and metadata")
            continue
        if set(services) != set(declared_services):
            errors.append(f"{label}: service names do not match Compose source")
        for service_name in sorted(set(services) & set(declared_services)):
            service_meta = declared_services[service_name]
            service = services[service_name]
            if not isinstance(service_meta, dict) or not isinstance(service, dict):
                errors.append(
                    f"{label}: service {service_name} metadata must be an object"
                )
                continue
            if (
                not isinstance(service_meta.get("owner"), str)
                or not service_meta["owner"].strip()
            ):
                errors.append(f"{label}: service {service_name} owner is required")
            try:
                actual_networks = _service_networks(service)
            except ValueError:
                errors.append(
                    f"{label}: service {service_name} has invalid network metadata"
                )
                continue
            if service_meta.get("networks") != actual_networks:
                errors.append(
                    f"{label}: service {service_name} networks differ from Compose source"
                )
            if service_meta.get("profiles", []) != service.get("profiles", []):
                errors.append(
                    f"{label}: service {service_name} profiles differ from Compose source"
                )
            if service_meta.get("ports", []) != service.get("ports", []):
                errors.append(
                    f"{label}: service {service_name} ports differ from Compose source"
                )
            if any(
                service_meta.get(key) != expected
                for key, expected in _service_metadata(service).items()
            ):
                errors.append(
                    f"{label}: service {service_name} runtime metadata differs from Compose source"
                )

        actual_networks = document.get("networks", {})
        actual_volumes = document.get("volumes", {})
        if not isinstance(actual_networks, dict) or sorted(actual_networks) != sorted(
            entry.get("networks", [])
        ):
            errors.append(f"{label}: declared network names differ from Compose source")
        if not isinstance(actual_volumes, dict) or sorted(actual_volumes) != sorted(
            entry.get("volumes", [])
        ):
            errors.append(f"{label}: declared volume names differ from Compose source")
        if isinstance(project_name, dict) and project_name.get(
            "declared"
        ) != document.get("name"):
            errors.append(f"{label}: declared project name differs from Compose source")
        if isinstance(identifier, str):
            loaded[identifier] = document

        consumers = entry.get("consumers")
        if not isinstance(consumers, list) or not consumers:
            errors.append(f"{label}: consumers must be a non-empty list")
            continue
        for consumer in consumers:
            if not isinstance(consumer, dict):
                errors.append(f"{label}: consumer entries must be objects")
                continue
            kind = consumer.get("kind")
            if kind == "make":
                if consumer.get("name") not in targets:
                    errors.append(f"{label}: consumer Make target does not exist")
            elif kind in {"script", "application", "workflow"}:
                reference = consumer.get("path")
                referenced_path = (
                    _inside_repo(root, reference)
                    if isinstance(reference, str)
                    else None
                )
                if referenced_path is None or not referenced_path.is_file():
                    errors.append(
                        f"{label}: consumer source path is missing or outside the repository"
                    )
            else:
                errors.append(f"{label}: consumer kind is unknown")

    assertions = manifest.get("security_assertions")
    if not isinstance(assertions, dict):
        errors.append(f"{MANIFEST}: security_assertions must be an object")
    elif "controlled-acquisition" in loaded:
        compose = loaded["controlled-acquisition"]
        services = compose.get("services", {})
        networks = compose.get("networks", {})
        worker_networks = assertions.get("controlled_acquisition_worker_networks")
        source_networks = assertions.get("controlled_acquisition_source_networks")
        gateway_networks = assertions.get("controlled_acquisition_gateway_networks")
        internal_networks = assertions.get("controlled_acquisition_internal_networks")
        if not isinstance(worker_networks, list) or any(
            services.get(name, {}).get("networks", []) != worker_networks
            for name in ("worker-scrapy-live", "operator-worker-scrapy-live")
        ):
            errors.append(
                f"{MANIFEST}: controlled worker network boundary assertion failed"
            )
        if (
            not isinstance(source_networks, list)
            or _service_networks(services.get("controlled-source", {}))
            != source_networks
        ):
            errors.append(f"{MANIFEST}: controlled source network assertion failed")
        for name in ("worker-scrapy-live", "operator-worker-scrapy-live"):
            worker = services.get(name, {})
            if worker.get("ports", []) != [] or worker.get("read_only") is not True:
                errors.append(
                    f"{MANIFEST}: controlled worker exposure assertion failed"
                )
            if "ALL" not in worker.get(
                "cap_drop", []
            ) or "no-new-privileges:true" not in worker.get("security_opt", []):
                errors.append(
                    f"{MANIFEST}: controlled worker privilege assertion failed"
                )
        if (
            not isinstance(gateway_networks, list)
            or services.get("acquisition-gateway", {}).get("networks", [])
            != gateway_networks
        ):
            errors.append(f"{MANIFEST}: gateway network membership assertion failed")
        if not isinstance(internal_networks, list) or any(
            networks.get(name, {}).get("internal") is not True
            for name in internal_networks
        ):
            errors.append(f"{MANIFEST}: controlled internal network assertion failed")
    if "bc06-artifact-custody" in loaded and isinstance(assertions, dict):
        compose = loaded["bc06-artifact-custody"]
        networks = compose.get("networks", {})
        storage = assertions.get("bc06_internal_storage_network")
        postgres = assertions.get("bc06_external_postgres_network")
        if (
            not isinstance(storage, str)
            or networks.get(storage, {}).get("internal") is not True
        ):
            errors.append(f"{MANIFEST}: BC06 internal storage network assertion failed")
        if (
            not isinstance(postgres, str)
            or networks.get(postgres, {}).get("external") is not True
        ):
            errors.append(
                f"{MANIFEST}: BC06 external PostgreSQL network assertion failed"
            )
        expected_membership = {
            "rustfs": [storage] if isinstance(storage, str) else [],
            "artifact-custody-migrate": [postgres] if isinstance(postgres, str) else [],
            "artifact-custody": sorted(
                item for item in (storage, postgres) if isinstance(item, str)
            ),
        }
        for name, expected in expected_membership.items():
            actual = _service_networks(compose.get("services", {}).get(name, {}))
            if actual != sorted(expected):
                errors.append(
                    f"{MANIFEST}: BC06 service network ownership assertion failed for {name}"
                )
    return sorted(errors)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", type=Path, default=Path(__file__).resolve().parents[1]
    )
    args = parser.parse_args()
    errors = validate(args.root)
    if errors:
        for error in errors:
            print(f"FAIL {error}", file=sys.stderr)
        return 1
    manifest = json.loads((args.root / MANIFEST).read_text(encoding="utf-8"))
    print(
        f"Compose topology metadata valid: {len(manifest['compose_files'])} source files checked; no services rendered or started."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
