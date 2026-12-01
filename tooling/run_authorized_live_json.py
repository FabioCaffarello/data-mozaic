"""Run the controlled live JSON flow through BC04, Scrapy, gateway, BC06 and BC05."""

from __future__ import annotations

import argparse
import ast
import atexit
import base64
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import uuid
from datetime import UTC, datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

import rfc8785
from acquisition_acceptance_support import (
    InProcessBC05Publisher,
    artifact_request,
    artifact_request_identity,
    configuration,
    key_material,
    write,
)
from acquisition_application import (
    ExactJSONSchemaPayloadContractValidator,
    FixtureImportError,
    TrustedAcquisitionApplication,
    stable_identifier,
)
from acquisition_application.adapters.artifact_custody import ArtifactCustodyHTTPClient
from acquisition_application.adapters.gateway_evidence import (
    GatewayEvidenceMetadataHTTPClient,
    GatewayEvidenceReleaseHTTPClient,
)
from acquisition_output.adapters.http_custody import ArtifactCustodyHTTPAdapter
from acquisition_output.adapters.mongodb import MongoOutputStore, MongoResources
from acquisition_output.adapters.mongodb.config import MongoSettings
from acquisition_output.adapters.publication_grant import (
    Ed25519PublicationGrantVerifier,
)
from acquisition_output.application import AcquisitionOutputApplication
from acquisition_output.domain import (
    PayloadContractRef,
    ProducerIdentity,
)
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from execution_coordination.adapters.acquisition_authorization_http import (
    acquisition_authorization_handler,
)
from execution_coordination.adapters.execution_capability import (
    ExecutionCapabilitySigner,
)
from execution_coordination.adapters.postgres_durable import (
    PostgresDurableRunRepository,
)
from execution_coordination.adapters.publication_grant import (
    Ed25519PublicationGrantSigner,
)
from execution_coordination.adapters.trusted_live_authority import TrustedLiveAuthority
from execution_coordination.durable_application import DurableExecutionCoordinator
from execution_coordination.durable_domain import FailureDisposition
from mozaic_bot_build import canonical_json, verify_bot_build
from mozaic_contract_resolution import ContractReference, ImmutableContractRegistry

ROOT = Path(__file__).resolve().parents[1]


class _ControlledEvidenceReleaseAuthorization:
    """Test-scoped operator allowlist; never used by production packages."""

    def assert_can_release(self, operator_identity: str, tenant_id: str, run_id: str):
        if operator_identity != "controlled-acceptance-operator":
            raise PermissionError("operator is not authorized for evidence release")


COMPOSE = ROOT / "deployments/compose/acquisition-live.compose.yaml"
TENANT = "tenant-controlled-live-json"
SOURCE_ID = "controlled-http"
REVISION_ID = "controlled-v1"
POLICY_ID = "controlled-live-json-get"
POLICY_VERSION = "1.0.0"
AUTHORITY_ID = "local-controlled-live-authority"
RUN_ISOLATION_ID: str | None = None
AUDIENCE = "data-mozaic/acquisition-gateway"
PAYLOAD_SCHEMA = (
    ROOT / "examples/use-cases/controlled-live-json/output-contract.schema.json"
)
EXPECTED = ROOT / "examples/use-cases/controlled-live-json/expected-records.jsonl"
CASE_KIND = "json"
ARTIFACT_SIZE: int | None = None
MEDIA_TYPE = "application/json"
SOURCE_PATH = "/v1/items"
SOURCE_PATHS = ("/v1/items",)
SOURCE_PATH_PREFIXES = SOURCE_PATHS
PAGINATION_IMPORT_KWARGS: dict[str, object] = {}
REDIRECT_IMPORT_KWARGS: dict[str, object] = {}
PLAYBOOK = ROOT / "examples/use-cases/controlled-live-json/capture-playbook.yaml"
FIXTURES = ROOT / "examples/use-cases/controlled-live-json/fixtures"
FAILURE_CASES = {
    "oversized",
    "slow",
    "malformed",
    "invalid-output",
    "interrupted-body",
    "pagination-incomplete",
}
RAW_ARTIFACT_CASES = {"raw-pdf", "raw-csv", "raw-zip", "raw-binary", "raw-json"}
RAW_ARTIFACT_MEDIA = {
    "raw-pdf": "application/pdf",
    "raw-csv": "text/csv",
    "raw-zip": "application/zip",
    "raw-binary": "application/octet-stream",
    "raw-json": "application/json",
}
RAW_ARTIFACT_PATHS = {
    case: "/v1/artifacts/" + case.removeprefix("raw-") for case in RAW_ARTIFACT_CASES
}
RAW_ARTIFACT_FILES = {
    "raw-pdf": "sample.pdf",
    "raw-csv": "sample.csv",
    "raw-zip": "sample.zip",
    "raw-binary": "sample.bin",
    "raw-json": "sample.json",
}
RAW_ARTIFACT_FAULTS = {
    "oversized",
    "interrupted",
    "media-type",
    "content-encoding",
    "ack-loss",
}
RAW_ARTIFACT_FAULT_DIAGNOSTICS = {
    "oversized": ("response_too_large",),
    "interrupted": ("response_interrupted",),
    "media-type": ("GATEWAY_EVIDENCE_INVALID",),
    "content-encoding": ("content_encoding_denied",),
}
FAILURE_DIAGNOSTICS = {
    "oversized": ("response_too_large", "GATEWAY_RESPONSE_TOO_LARGE"),
    "slow": (
        "upstream_request_failed",
        "GATEWAY_UNAVAILABLE",
        "deadline",
        "timeout",
    ),
    "malformed": ("Expecting value", "JSONDecodeError", "JSONDecode"),
    "invalid-output": ("FIELD_CONVERSION_INVALID",),
    "interrupted-body": (
        "response_interrupted",
        "GATEWAY_UNAVAILABLE",
        "ClientPayloadError",
    ),
    "pagination-incomplete": ("PAGINATION_UNEXPECTED_BUDGET_EXHAUSTED",),
}


class _InjectedImportInterruption(RuntimeError):
    pass


class _ImportInterruptionProxy:
    """Harness-only failures at BC05's trusted importer boundary."""

    def __init__(self, application, mode: str):
        self._application = application
        self._mode = mode
        self.output_set_id: str | None = None
        self.staged = 0
        self.stage_attempts = 0

    def __getattr__(self, name):
        return getattr(self._application, name)

    def create_output_set(self, spec, operation):
        self.output_set_id = spec.output_set_id
        if self._mode == "custody-before-stage":
            raise _InjectedImportInterruption("injected-after-custody-before-set")
        return self._application.create_output_set(spec, operation)

    def stage_output(self, output):
        self.stage_attempts += 1
        if self._mode == "partial-stage" and self.stage_attempts == 2:
            raise _InjectedImportInterruption("injected-during-output-staging")
        result = self._application.stage_output(output)
        self.staged += 1
        return result


def _configure_case(case: str) -> None:
    global CASE_KIND, TENANT, POLICY_ID, PAYLOAD_SCHEMA, EXPECTED
    global REVISION_ID
    global MEDIA_TYPE, SOURCE_PATH, SOURCE_PATHS, SOURCE_PATH_PREFIXES
    global PAGINATION_IMPORT_KWARGS
    global REDIRECT_IMPORT_KWARGS
    global PLAYBOOK, FIXTURES
    if case not in {
        "json",
        "html",
        "pagination",
        "pagination-planned",
        "redirect",
        "redirect-denied",
        "redirect-budget",
        "ack-loss",
        "pagination-cancel",
        "gateway-restart",
        "custody-interruption",
        "partial-stage-interruption",
        "work-intake",
        "json-work-intake",
        *sorted(RAW_ARTIFACT_CASES),
        *RAW_ARTIFACT_CASES,
        *FAILURE_CASES,
    }:
        raise ValueError("controlled case must be json, html or pagination variant")
    CASE_KIND = case
    REVISION_ID = (
        "controlled-work-intake-v1"
        if case == "work-intake"
        else "controlled-work-intake-v1"
        if case == "json-work-intake"
        else "controlled-raw-" + case.removeprefix("raw-") + "-v1"
        if case in RAW_ARTIFACT_CASES
        else "controlled-v1"
    )
    TENANT = (
        "tenant-work-intake-m5"
        if case == "work-intake"
        else "tenant-controlled-live-" + case
    )
    POLICY_ID = (
        "controlled-live-"
        + case
        + "-get"
        + (
            "-" + REVISION_ID
            if case in RAW_ARTIFACT_CASES or case == "json-work-intake"
            else ""
        )
    )
    use_case_name = (
        "controlled-live-json"
        if case
        in {
            "ack-loss",
            "custody-interruption",
            "partial-stage-interruption",
            "oversized",
            "slow",
            "malformed",
            "invalid-output",
            "interrupted-body",
            "work-intake",
            "json-work-intake",
            *sorted(RAW_ARTIFACT_CASES),
            *FAILURE_CASES - {"pagination-incomplete"},
        }
        else "controlled-live-pagination-planned"
        if case == "pagination-incomplete"
        else "controlled-live-pagination"
        if case in {"pagination-cancel", "gateway-restart"}
        else "controlled-live-redirect-budget"
        if case == "redirect-budget"
        else "controlled-live-redirect"
        if case in {"redirect", "redirect-denied", "redirect-budget"}
        else "controlled-live-" + case
    )
    use_case = (
        ROOT / "examples/use-cases/raw-artifact/cases" / case.removeprefix("raw-")
        if case in RAW_ARTIFACT_CASES
        else ROOT / "examples/use-cases" / use_case_name
    )
    PAYLOAD_SCHEMA = use_case / "output-contract.schema.json"
    EXPECTED = use_case / "expected-records.jsonl"
    PLAYBOOK = (
        ROOT / "examples/use-cases/controlled-work-intake/capture-playbook.yaml"
        if case == "work-intake"
        else use_case / "capture-playbook.yaml"
    )
    FIXTURES = (
        ROOT / "examples/use-cases/controlled-work-intake/fixtures"
        if case == "work-intake"
        else use_case / "fixtures"
    )
    MEDIA_TYPE = RAW_ARTIFACT_MEDIA.get(
        case,
        (
            "text/html"
            if case
            in {"html", "pagination", "pagination-planned", "pagination-incomplete"}
            else "application/json"
        ),
    )
    SOURCE_PATHS = (
        (RAW_ARTIFACT_PATHS[case],)
        if case in RAW_ARTIFACT_CASES
        else ("/v1/window/1", "/v1/window/2")
        if case in {"pagination-planned", "pagination-incomplete"}
        else ("/v1/redirect-chain/0",)
        if case == "redirect-budget"
        else ("/v1/redirect",)
        if case in {"redirect", "redirect-denied"}
        else ("/v1/pages/1", "/v1/pages/2")
        if case in {"pagination", "pagination-cancel", "gateway-restart"}
        else ("/v1/html",)
        if case == "html"
        else ("/v1/oversized",)
        if case == "oversized"
        else ("/v1/slow",)
        if case == "slow"
        else ("/v1/malformed",)
        if case == "malformed"
        else ("/v1/invalid-output",)
        if case == "invalid-output"
        else ("/v1/interrupted-body",)
        if case == "interrupted-body"
        else ("/v1/items",)
    )
    SOURCE_PATH = SOURCE_PATHS[0]
    SOURCE_PATH_PREFIXES = (
        SOURCE_PATHS
        if case in RAW_ARTIFACT_CASES
        else ("/v1/window/",)
        if case == "pagination-planned"
        else ("/v1/redirect-chain",)
        if case == "redirect-budget"
        else ("/v1/redirect", "/v1/items")
        if case in {"redirect", "redirect-denied"}
        else ("/v1/window/",)
        if case == "pagination-incomplete"
        else SOURCE_PATHS
    )
    PAGINATION_IMPORT_KWARGS = (
        {
            "authorized_pagination_mode": (
                "bounded_window" if case == "pagination-planned" else "natural_end"
            ),
            "authorized_max_pages": 2 if case == "pagination-planned" else None,
            "authorized_origin": "https://api.fixture.test",
            "authorized_path_prefixes": SOURCE_PATH_PREFIXES,
        }
        if case
        in {
            "pagination",
            "pagination-planned",
            "pagination-cancel",
            "pagination-incomplete",
            "gateway-restart",
        }
        else {}
    )
    REDIRECT_IMPORT_KWARGS = (
        {
            "expected_effective_paths": ("/v1/items",),
            "expected_redirect_counts": (1,),
        }
        if case == "redirect"
        else {}
    )


def _run(
    args: list[str], *, env: dict[str, str], timeout: int = 300, capture: bool = False
):
    result = subprocess.run(
        args,
        cwd=ROOT,
        env=env,
        check=False,
        timeout=timeout,
        capture_output=capture,
        text=True,
    )
    if result.returncode:
        detail = (
            ((result.stderr or "") + "\n" + (result.stdout or ""))[-5000:]
            if capture
            else ""
        )
        raise RuntimeError(
            f"command failed ({result.returncode}): {' '.join(args)}\n{detail}"
        )
    return result


def _readiness_cli(
    env: dict[str, str], *, release_id: str | None = None
) -> tuple[int, dict[str, object]]:
    command = [sys.executable, str(ROOT / "tooling/acquisition_preflight.py")]
    if release_id is not None:
        command.extend(("--release-id", release_id))
    result = subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        check=False,
        timeout=20,
        capture_output=True,
        text=True,
    )
    try:
        document = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError("acquisition preflight returned invalid JSON") from error
    if not isinstance(document, dict):
        raise TypeError("acquisition preflight returned a non-object result")
    return result.returncode, document


def _assert_preflight_negative(
    label: str,
    env: dict[str, str],
    *,
    release_id: str,
    expected_check: str,
) -> dict[str, object]:
    status, report = _readiness_cli(env, release_id=release_id)
    checks = report.get("checks")
    check = checks.get(expected_check) if isinstance(checks, dict) else None
    if (
        status != 1
        or report.get("state") != "not_ready"
        or not isinstance(check, dict)
        or check.get("state") != "blocked"
    ):
        raise RuntimeError(
            f"readiness negative {label} did not block {expected_check}: {report}"
        )
    return {"case": label, "check": expected_check, "detail": check}


def _run_readiness_acceptance(
    env: dict[str, str], *, release_id: str, temporary: Path
) -> dict[str, object]:
    status, valid = _readiness_cli(env, release_id=release_id)
    if status != 0 or valid.get("state") != "ready":
        raise RuntimeError(
            f"valid controlled acquisition preflight was not ready: {valid}"
        )
    negatives = []
    negatives.append(
        _assert_preflight_negative(
            "gateway-unavailable",
            env | {"GATEWAY_HTTP_URL": "http://127.0.0.1:1"},
            release_id=release_id,
            expected_check="gateway_connectivity",
        )
    )
    negatives.append(
        _assert_preflight_negative(
            "operator-identity-missing",
            env | {"MOZAIC_OPERATOR_ID": ""},
            release_id=release_id,
            expected_check="operator_identity",
        )
    )
    missing_contracts = temporary / "missing-contracts"
    missing_contracts.mkdir(mode=0o700, exist_ok=True)
    negatives.append(
        _assert_preflight_negative(
            "exact-contract-unavailable",
            env | {"MOZAIC_PREFLIGHT_CONTRACT_ROOT": str(missing_contracts)},
            release_id=release_id,
            expected_check="contract_availability",
        )
    )
    negatives.append(
        _assert_preflight_negative(
            "release-unavailable",
            env,
            release_id="preflight-release-does-not-exist",
            expected_check="requested_release",
        )
    )
    return {"valid": valid, "negative": negatives}


def _run_operator_workflow(
    *,
    env: dict[str, str],
    compose: list[str],
    project: str,
    release_id: str,
    build_digest: str,
    runtime_digest: str,
    policy_path: Path,
    fixture_path: Path,
    trusted_keys: dict[str, bytes],
    cap_seed: bytes,
    input_contract: ContractReference,
    coordinator: DurableExecutionCoordinator,
    app: AcquisitionOutputApplication,
    contract: PayloadContractRef,
    operation_token: str,
    api_port: int,
    gateway_port: int,
    temporary: Path,
) -> None:
    """Exercise the installed operator CLI as a fresh-process consumer."""
    if len(trusted_keys) != 1:
        raise RuntimeError("controlled authority trust set is not exact")
    key_id, trusted_public = next(iter(trusted_keys.items()))
    authority_public = temporary / "operator-authority-public.key"
    authority_public.write_bytes(trusted_public)
    authority_public.chmod(0o444)
    capability_seed_path = temporary / "operator-capability.key"
    capability_seed_path.write_bytes(cap_seed)
    capability_seed_path.chmod(0o600)

    operator_env = env | {
        "MOZAIC_AUTHORITY_ID": AUTHORITY_ID,
        "MOZAIC_AUTHORITY_TRUSTED_PUBLIC_KEY_FILE": str(authority_public),
        "MOZAIC_EXECUTION_CAPABILITY_SIGNING_KEY_FILE": str(capability_seed_path),
        "MOZAIC_EXECUTION_CAPABILITY_KEY_ID": "gateway-test-key",
        "MOZAIC_LIVE_COMPOSE_PROJECT": project,
        "MOZAIC_PAYLOAD_CONTRACT_ROOT": str(ROOT / "contracts/payload/draft/v1"),
        "MOZAIC_LIVE_PLAYBOOK": str(policy_path.resolve().relative_to(ROOT.resolve())),
        "MOZAIC_LIVE_FIXTURES": str(fixture_path.resolve().relative_to(ROOT.resolve())),
        "MOZAIC_LIVE_CAPABILITY_FILE": str(temporary / "operator-unused-capability"),
        "MOZAIC_LIVE_RESULT_PARENT": str(temporary / "operator-unused-results"),
        "GATEWAY_HTTP_URL": f"http://127.0.0.1:{gateway_port}",
        "GATEWAY_EVIDENCE_IMPORT_TOKEN": env["GATEWAY_EVIDENCE_IMPORT_TOKEN"],
        "MOZAIC_OPERATOR_ID": "controlled-acceptance-operator",
    }
    if key_id != "controlled-m4-test-authority":
        raise RuntimeError("operator workflow received unexpected test authority")

    image = f"{project}-operator-worker-scrapy-live:latest"
    built = _run(
        ["docker", "image", "inspect", image, "--format", "{{.Id}}"],
        env=operator_env,
        capture=True,
    ).stdout.strip()
    if built != runtime_digest:
        raise RuntimeError(
            "operator worker image differs from the approved BotBuild runtime"
        )

    api_server = ThreadingHTTPServer(
        ("0.0.0.0", api_port),
        acquisition_authorization_handler(coordinator, bearer_token=operation_token),
    )
    api_server.daemon_threads = True
    threading.Thread(target=api_server.serve_forever, daemon=True).start()
    try:
        _run(
            compose
            + [
                "up",
                "--build",
                "--wait",
                "-d",
                "acquisition-gateway",
                "controlled-source",
            ],
            env=operator_env,
            timeout=300,
        )

        def command(*arguments: str) -> object:
            result = subprocess.run(
                [
                    "uv",
                    "run",
                    "--locked",
                    "--all-packages",
                    "acquisition-operator",
                    *arguments,
                ],
                cwd=ROOT,
                env=operator_env,
                check=False,
                capture_output=True,
                text=True,
                timeout=420,
            )
            if result.returncode:
                detail = (result.stderr + "\n" + result.stdout)[-5000:]
                raise RuntimeError(
                    f"acquisition-operator {' '.join(arguments[:1])} failed ({result.returncode}): {detail}"
                )
            try:
                return json.loads(result.stdout)
            except json.JSONDecodeError as error:
                raise RuntimeError(
                    "acquisition-operator returned invalid JSON"
                ) from error

        tenant = "tenant-m9-operator-" + uuid.uuid4().hex[:12]
        contract_doc = {
            "contract_id": input_contract.contract_id,
            "version": input_contract.version,
            "digest": input_contract.digest,
        }
        documents: list[tuple[int, dict[str, object], Path]] = []
        for label, limit in (("first", 1), ("second", 2)):
            doc: dict[str, object] = {
                "tenant_id": tenant,
                "input_id": "operator-" + label,
                "source_id": SOURCE_ID,
                "source_revision_id": REVISION_ID,
                "input_contract": contract_doc,
                "idempotency_scope": "m9-operator-acceptance",
                "idempotency_key": label + "-" + uuid.uuid4().hex,
                "release_id": release_id,
                "parameters": {"limit": limit},
            }
            path = temporary / f"operator-input-{label}.json"
            path.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
            path.chmod(0o600)
            documents.append((limit, doc, path))

        submissions = []
        for _limit, _doc, path in documents:
            submissions.append(command("submit", "--document", str(path)))
        if len(submissions) != 2 or any(
            not isinstance(item, dict) or item.get("state") != "pending"
            for item in submissions
        ):
            raise RuntimeError("operator submit did not persist both controlled Inputs")
        replay = command("submit", "--document", str(documents[0][2]))
        if replay.get("submission_id") != submissions[0].get("submission_id"):
            raise RuntimeError(
                "operator submission replay changed its durable identity"
            )
        if submissions[0].get("parameters_digest") == submissions[1].get(
            "parameters_digest"
        ):
            raise RuntimeError(
                "parameterized Inputs did not retain distinct canonical digests"
            )

        admitted = command("dispatch", "--tenant-id", tenant, "--limit", "2")
        if (
            not isinstance(admitted, list)
            or len(admitted) != 2
            or any(
                item.get("state") != "admitted" or not item.get("run_id")
                for item in admitted
            )
        ):
            raise RuntimeError("operator dispatch did not receive two BC04 admissions")
        run_results = []
        for limit, document, _path in documents:
            submission = next(
                item for item in submissions if item["input_id"] == document["input_id"]
            )
            result = command(
                "execute",
                "--tenant-id",
                tenant,
                "--submission-id",
                str(submission["submission_id"]),
            )
            if result.get("state") != "succeeded" or not result.get(
                "publication_receipt"
            ):
                raise RuntimeError(
                    "protected operator execution did not publish successfully"
                )
            run_id = str(result["run_id"])
            run = coordinator.inspect(tenant, run_id)
            if (
                run.state.value != "succeeded"
                or run.intent.binding.release_id != release_id
                or run.intent.binding.build_manifest_digest != build_digest
                or run.intent.binding.runtime_image_digest != runtime_digest
            ):
                raise RuntimeError(
                    "BC04 terminal identity differs from approved release/build/runtime"
                )
            output_set_id = run.reservation.output_set_id if run.reservation else None
            if not output_set_id:
                raise RuntimeError(
                    "BC04 completed run has no durable publication reservation"
                )
            expected = [
                {
                    "enabled": True,
                    "id": f"parameter-{limit}",
                    "quantity": limit,
                    "unit_price": f"{limit}.25",
                }
            ]
            refs, _digests, _outputs, _observations = _verify_outputs(
                tenant,
                run_id,
                output_set_id,
                1,
                contract,
                expected_payloads=expected,
            )
            page = app.read_published_outputs(tenant, output_set_id, limit=10)
            target = f"https://api.fixture.test/v1/items?limit={limit}"
            if any(
                output.payload.get("_provenance", {}).get("source_url") != target
                for output in page.outputs
            ):
                raise RuntimeError(
                    "published provenance differs from the authorized parameter target"
                )
            inspected = command(
                "inspect",
                "--tenant-id",
                tenant,
                "--submission-id",
                str(submission["submission_id"]),
            )
            if (
                inspected.get("execution_state") != "succeeded"
                or inspected.get("publication_receipt") != result["publication_receipt"]
            ):
                raise RuntimeError(
                    "fresh-process operator inspection differs from BC04 result"
                )
            replayed = command(
                "execute",
                "--tenant-id",
                tenant,
                "--submission-id",
                str(submission["submission_id"]),
            )
            if not replayed.get("replayed") or replayed.get("run_id") != run_id:
                raise RuntimeError(
                    "completed-result operator replay changed the run identity"
                )
            reconciled = command(
                "reconcile",
                "--tenant-id",
                tenant,
                "--submission-id",
                str(submission["submission_id"]),
            )
            if reconciled.get("submission", {}).get("run_id") != run_id:
                raise RuntimeError(
                    "operator reconciliation did not resolve the existing admission"
                )
            run_results.append(
                {
                    "input_id": document["input_id"],
                    "limit": limit,
                    "submission_id": submission["submission_id"],
                    "parameters_digest": submission["parameters_digest"],
                    "run_id": run_id,
                    "output_set_id": output_set_id,
                    "publication_receipt": result["publication_receipt"],
                    "artifact_ids": refs,
                    "independent_publication_read": True,
                    "fresh_process_inspection": True,
                    "completed_result_replay": True,
                }
            )
        if run_results[0]["run_id"] == run_results[1]["run_id"]:
            raise RuntimeError("distinct parameterized Inputs shared a CaptureRun")

        reacquire_doc = dict(documents[0][1])
        reacquire_doc["input_id"] = "operator-reacquisition"
        reacquire_doc["idempotency_key"] = "reacquire-" + uuid.uuid4().hex
        reacquire_path = temporary / "operator-input-reacquire.json"
        reacquire_path.write_text(
            json.dumps(reacquire_doc, separators=(",", ":")), encoding="utf-8"
        )
        reacquire_path.chmod(0o600)
        reacquired = command("submit", "--document", str(reacquire_path))
        command("dispatch", "--tenant-id", tenant, "--limit", "1")
        reacquired_result = command(
            "execute",
            "--tenant-id",
            tenant,
            "--submission-id",
            str(reacquired["submission_id"]),
        )
        if reacquired_result.get("run_id") in {item["run_id"] for item in run_results}:
            raise RuntimeError(
                "intentional reacquisition reused a historical CaptureRun"
            )

        cancel_doc = dict(documents[0][1])
        cancel_doc["input_id"] = "operator-cancel-pending"
        cancel_doc["idempotency_key"] = "cancel-" + uuid.uuid4().hex
        cancel_path = temporary / "operator-input-cancel.json"
        cancel_path.write_text(
            json.dumps(cancel_doc, separators=(",", ":")), encoding="utf-8"
        )
        cancel_path.chmod(0o600)
        pending = command("submit", "--document", str(cancel_path))
        cancelled = command(
            "cancel",
            "--tenant-id",
            tenant,
            "--submission-id",
            str(pending["submission_id"]),
        )
        if cancelled.get("state") != "cancelled":
            raise RuntimeError(
                "operator cancellation did not preserve BC13 pending semantics"
            )

        print(
            "OPERATOR_ACQUISITION_ACCEPTED "
            + json.dumps(
                {
                    "tenant_id": tenant,
                    "release_id": release_id,
                    "build_manifest_digest": build_digest,
                    "runtime_image_digest": runtime_digest,
                    "parameterized_runs": run_results,
                    "idempotent_submit": True,
                    "intentional_reacquisition_run_id": reacquired_result["run_id"],
                    "pending_cancellation": True,
                    "fresh_process_commands": True,
                    "trusted_import_and_publication": True,
                },
                sort_keys=True,
            )
        )
    finally:
        api_server.shutdown()
        api_server.server_close()
        _run(compose + ["down", "--remove-orphans"], env=operator_env, timeout=90)


def _worker_failure_diagnostic(error: RuntimeError) -> str | None:
    """Read the generated worker's final status record from captured output."""
    detail = str(error)
    stdout_marker = "stdout_tail="
    stdout_start = detail.find(stdout_marker)
    if stdout_start >= 0:
        tail_and_stderr = detail[stdout_start + len(stdout_marker) :]
        tail_match = re.match(
            r"(?P<literal>'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\") "
            r"stderr_tail=(?P<stderr_literal>'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\")\Z",
            tail_and_stderr,
        )
        if tail_match is not None:
            try:
                stdout_tail = ast.literal_eval(tail_match.group("literal"))
                stderr_tail = ast.literal_eval(tail_match.group("stderr_literal"))
            except (SyntaxError, ValueError):
                stdout_tail = None
                stderr_tail = None
            if isinstance(stdout_tail, str) and isinstance(stderr_tail, str):
                detail = stdout_tail

    decoder = json.JSONDecoder()
    for line in reversed(detail.splitlines()):
        marker = line.find('{"diagnostic":')
        if marker < 0:
            continue
        try:
            candidate = line[marker:]
            report, end = decoder.raw_decode(candidate)
        except json.JSONDecodeError:
            continue
        suffix = candidate[end:]
        wrapped_stderr_suffix = False
        for prefix in (
            "\\n' stderr_tail=",
            "' stderr_tail=",
            '\\n" stderr_tail=',
            '" stderr_tail=',
        ):
            if not suffix.startswith(prefix):
                continue
            try:
                stderr = ast.literal_eval(suffix[len(prefix) :])
            except (SyntaxError, ValueError):
                continue
            wrapped_stderr_suffix = isinstance(stderr, str)
            break
        if suffix and not suffix.isspace() and not wrapped_stderr_suffix:
            continue
        if isinstance(report, dict) and report.get("state") == "failed":
            diagnostic = report.get("diagnostic")
            return diagnostic if isinstance(diagnostic, str) else None
    return None


def _is_malformed_response_input(case_kind: str, input_id: str | None) -> bool:
    """Identify the single BC13 input bound to the controlled malformed fixture."""
    return case_kind == "work-intake" and input_id == "input-D"


def _diagnostic_has_code(diagnostic: str | None, code: str) -> bool:
    """Match the stable leading runtime code without depending on parser wording."""
    prefix = f"[{code}]"
    return diagnostic == prefix or (
        diagnostic is not None and diagnostic.startswith(prefix + " ")
    )


def _assert_malformed_response_failure(
    input_id: str | None, error: RuntimeError | None
) -> str | None:
    """Require input D to fail at the JSON parser with its classified error."""
    if not _is_malformed_response_input("work-intake", input_id):
        return None
    if error is None:
        raise RuntimeError(
            "controlled malformed response unexpectedly completed successfully"
        )
    diagnostic = _worker_failure_diagnostic(error)
    if not _diagnostic_has_code(diagnostic, "JSON_DOCUMENT_INVALID"):
        raise RuntimeError(
            "parameterized M5 failure did not report JSON_DOCUMENT_INVALID: "
            f"observed={diagnostic!r}"
        ) from error
    return diagnostic


def _digest(value: object) -> str:
    return "sha256:" + hashlib.sha256(rfc8785.dumps(value)).hexdigest()


def _publishable(document: dict[str, object], field: str) -> dict[str, object]:
    document[field] = _digest(
        {key: value for key, value in document.items() if key != field}
    )
    return document


def _port() -> int:
    with socket.socket() as listener:
        listener.bind(("0.0.0.0", 0))
        return int(listener.getsockname()[1])


def _gateway_resource_snapshot(port: int, token: str) -> dict[str, int | bool]:
    request = Request(
        f"http://127.0.0.1:{port}/internal/v1/resources",
        headers={"Authorization": "Bearer " + token},
    )
    with urlopen(request, timeout=3) as response:
        payload = response.read(4097)
        if len(payload) > 4096:
            raise RuntimeError("gateway resource snapshot exceeded its bound")
    result = json.loads(payload)
    if not isinstance(result, dict) or any(
        (
            not isinstance(value, bool)
            if key == "spool_archive_exhausted"
            else not isinstance(value, int) or isinstance(value, bool) or value < 0
        )
        for key, value in result.items()
    ):
        raise RuntimeError("gateway resource snapshot is invalid")
    return result


def _release_published_gateway_evidence(
    *,
    importer: TrustedAcquisitionApplication,
    app: AcquisitionOutputApplication,
    gateway_port: int,
    import_token: str,
    release_token: str,
    tenant_id: str,
    run_id: str,
    bundle: object,
) -> dict[str, int]:
    """Harness measures effects; reusable acquisition application decides eligibility."""
    before = _gateway_resource_snapshot(gateway_port, import_token)
    eligibility = importer.inspect_evidence_release(tenant_id, run_id, bundle)
    if getattr(bundle, "artifact_only", False):
        operator_env = os.environ.copy()
        operator_env.update(
            {
                "GATEWAY_HTTP_URL": f"http://127.0.0.1:{gateway_port}",
                "GATEWAY_EVIDENCE_IMPORT_TOKEN": import_token,
                "GATEWAY_EVIDENCE_RELEASE_TOKEN": release_token,
                "MOZAIC_OPERATOR_ID": "controlled-acceptance-operator",
                "MOZAIC_EVIDENCE_RELEASE_OPERATORS": "controlled-acceptance-operator",
            }
        )
        command = [
            sys.executable,
            str(ROOT / "tooling/acquisition_release_evidence.py"),
            "--tenant-id",
            tenant_id,
            "--run-id",
            run_id,
            *[
                argument
                for page in bundle.pages
                for argument in ("--fetch-id", page.evidence_ref)
            ],
            "--release",
        ]
        operation = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            env=operator_env,
            timeout=45,
        )
        if operation.returncode:
            raise RuntimeError(
                "operator evidence-release command failed: "
                + operation.stdout[-2048:]
                + operation.stderr[-2048:]
            )
        result = json.loads(operation.stdout)
        if result.get("state") != "released":
            raise RuntimeError("operator evidence-release command did not release")
        repeated = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            env=operator_env,
            timeout=45,
        )
        if repeated.returncode:
            raise RuntimeError("idempotent operator evidence release failed")
        repeated_result = json.loads(repeated.stdout)
        if repeated_result.get("released") != result.get("released"):
            raise RuntimeError("repeated evidence release changed its outcome")
    else:
        result = importer.release_published_evidence(
            tenant_id,
            run_id,
            bundle,
            operator_identity="controlled-acceptance-operator",
        )
    released_bytes = sum(int(item["size_bytes"]) for item in result["released"])
    after = _gateway_resource_snapshot(gateway_port, import_token)
    if before["spool_bytes_used"] - after["spool_bytes_used"] != released_bytes:
        raise RuntimeError("Gateway release did not reclaim the expected spool bytes")
    if before["spool_entries"] - after["spool_entries"] != len(result["released"]):
        raise RuntimeError(
            "Gateway release did not reclaim the expected active evidence entries"
        )
    metadata_client = GatewayEvidenceMetadataHTTPClient(
        f"http://127.0.0.1:{gateway_port}", import_token
    )
    for page in bundle.pages:
        historical = metadata_client.get(
            tenant_id=tenant_id,
            run_id=run_id,
            attempt_id=eligibility["attempt_id"],
            generation=eligibility["generation"],
            fetch_id=page.evidence_ref,
        )
        if (
            historical.get("body_state") != "released"
            or historical.get("body_digest") != page.digest
            or historical.get("body_size") != page.acquired_size
        ):
            raise RuntimeError("Gateway archived evidence provenance diverged")

    # Verify the public result remains available after temporary body removal.
    post_release = app.read_published_outputs(
        tenant_id, eligibility["output_set_id"], limit=100
    )
    if (
        not post_release.outputs
        or post_release.outputs[0].output_set_id != eligibility["output_set_id"]
    ):
        raise RuntimeError("published result became unavailable after evidence release")
    expected_artifacts = {}
    for page in bundle.pages:
        identity = (
            {
                "tenant": tenant_id,
                "run": run_id,
                "attempt": eligibility["attempt_id"],
                "fetch": page.evidence_ref,
                "digest": page.digest,
            }
            if eligibility["profile"] == "artifact"
            else {
                "tenant": tenant_id,
                "run": run_id,
                "attempt": eligibility["attempt_id"],
                "url": page.url,
                "page": page.evidence_ref,
                "digest": page.digest,
            }
        )
        expected_artifacts[stable_identifier("artifact-", identity)] = (
            page.acquired_size,
            page.digest,
        )
    for artifact_id, expected_identity in expected_artifacts.items():
        stored_size, stored_digest = artifact_request_identity(tenant_id, artifact_id)
        if (stored_size, stored_digest) != expected_identity:
            raise RuntimeError(
                "BC06 artifact changed or became unavailable after Gateway body release"
            )
    return {
        "released_bytes": released_bytes,
        "spool_bytes_before": before["spool_bytes_used"],
        "spool_bytes_after": after["spool_bytes_used"],
        "retained_entries": after["spool_entries"],
        "entries_before_release": before["spool_entries"],
        "archive_bytes_used": after["spool_archive_bytes_used"],
    }


def _expected_artifact_identity() -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    if ARTIFACT_SIZE is None:
        path = (
            ROOT
            / "examples/use-cases/raw-artifact/expected"
            / RAW_ARTIFACT_FILES[CASE_KIND]
        )
        source = path.open("rb")
        try:
            while chunk := source.read(64 << 10):
                size += len(chunk)
                digest.update(chunk)
        finally:
            source.close()
    else:
        for offset in range(0, ARTIFACT_SIZE, 64 << 10):
            stop = min(offset + (64 << 10), ARTIFACT_SIZE)
            chunk = bytes(((index * 31 + 17) & 0xFF) for index in range(offset, stop))
            size += len(chunk)
            digest.update(chunk)
    return size, "sha256:" + digest.hexdigest()


def _contract_registry() -> ImmutableContractRegistry:
    return ImmutableContractRegistry(ROOT / "contracts/payload/draft/v1")


def _payload_contract(
    registry: ImmutableContractRegistry,
) -> PayloadContractRef:
    contract_id = (
        "controlled-work-intake.record"
        if CASE_KIND in {"work-intake", "json-work-intake"}
        else "controlled-live-html.record"
        if CASE_KIND == "html"
        else "controlled-live-pagination.record"
        if CASE_KIND.startswith("pagination")
        else "controlled-live-json.record"
    )
    installed = registry.installed_reference(contract_id, "1.0.0")
    return PayloadContractRef(
        installed.contract_id, installed.version, installed.digest
    )


def _application(
    store: MongoOutputStore, registry: ImmutableContractRegistry
) -> AcquisitionOutputApplication:
    seed, key_id, _ = key_material()
    public = (
        Ed25519PrivateKey.from_private_bytes(seed)
        .public_key()
        .public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    )
    return AcquisitionOutputApplication(
        store,
        store,
        payload_contracts=ExactJSONSchemaPayloadContractValidator(registry),
        custody=ArtifactCustodyHTTPAdapter(
            os.environ["ARTIFACT_CUSTODY_HTTP_URL"],
            os.environ["ARTIFACT_CUSTODY_LOCAL_TOKEN"],
        ),
        outbox=store,
        publication_grants=Ed25519PublicationGrantVerifier({key_id: public}),
    )


def _authority_snapshot(
    policy: dict[str, object],
    build: dict[str, object],
    build_directory: Path,
    playbook_path: Path,
    runtime_digest: str,
    release_id: str,
    generation: int,
    input_contract: ContractReference | None = None,
    output_contract: dict[str, object] | None = None,
) -> tuple[bytes, dict[str, bytes]]:
    if os.environ.get("MOZAIC_LIFECYCLE_ACCEPTANCE") == "1":
        from acquisition_lifecycle_acceptance_support import publish_controlled_release
        from mozaic_contract_resolution import ContractReference

        contract = (
            None
            if CASE_KIND in RAW_ARTIFACT_CASES
            else _payload_contract(_contract_registry())
        )
        return publish_controlled_release(
            root=ROOT,
            source_id=SOURCE_ID,
            revision_id=REVISION_ID,
            source_path_prefixes=tuple(SOURCE_PATH_PREFIXES),
            policy=policy,
            payload_contract=ContractReference(
                contract.contract_id, contract.version, contract.digest
            )
            if contract is not None
            else None,
            build_manifest=build,
            build_directory=build_directory,
            playbook_path=playbook_path,
            runtime_digest=runtime_digest,
            input_contract=input_contract,
            output_contract=output_contract,
            release_id=release_id,
            expected_generation=generation,
            authority_id=AUTHORITY_ID,
        )
    now = datetime.now(UTC)
    contract = (
        None
        if CASE_KIND in RAW_ARTIFACT_CASES
        else _payload_contract(_contract_registry())
    )
    source = _publishable(
        {
            "contract_version": "source-revision/v1",
            "source_id": SOURCE_ID,
            "revision_id": REVISION_ID,
            "owner": "Data Mozaic controlled test infrastructure",
            "status": "eligible",
            "scope": {
                "origins": ["https://api.fixture.test"],
                "methods": ["GET"],
                "path_prefixes": list(SOURCE_PATH_PREFIXES),
                "query_parameter_values": {},
            },
            "configuration_version": "1.0.0",
            "configuration_digest": "",
            "metadata": {"classification": "controlled-test-only"},
        },
        "configuration_digest",
    )
    release = _publishable(
        {
            "contract_version": "bot-release/v4"
            if CASE_KIND in RAW_ARTIFACT_CASES
            else "bot-release/v2",
            "release_id": release_id,
            "status": "approved",
            "bot_id": build["bot_id"],
            "build_id": build["build_id"],
            "build_manifest_digest": "sha256:"
            + hashlib.sha256(canonical_json(build)).hexdigest(),
            "backend_id": "scrapy-live-http",
            "backend_version": str(build["backend_version"]),
            "runtime_profile_id": "scrapy-live-http-v1",
            "runtime_image_digest": runtime_digest,
            "source_id": SOURCE_ID,
            "source_revision_id": REVISION_ID,
            "policy_id": POLICY_ID,
            "policy_version": POLICY_VERSION,
            "compiler_compatibility": "scrapy-live-http/v1",
            "approved_at": now.isoformat(),
            "approval_evidence_ref": "operator://controlled-live-"
            + CASE_KIND
            + "/approval",
            **(
                {"output_contract": output_contract}
                if CASE_KIND in RAW_ARTIFACT_CASES
                else {
                    "payload_contract": {
                        "contract_id": contract.contract_id,
                        "version": contract.version,
                        "digest": contract.digest,
                    }
                }
            ),
            **(
                {
                    "input_contract": {
                        "contract_id": input_contract.contract_id,
                        "version": input_contract.version,
                        "digest": input_contract.digest,
                    },
                    "input_request": {
                        "url": "https://api.fixture.test" + SOURCE_PATH,
                        "method": "GET",
                    },
                }
                if CASE_KIND in RAW_ARTIFACT_CASES and input_contract is not None
                else {}
            ),
        },
        "release_digest",
    )
    snapshot: dict[str, object] = {
        "contract_version": "live-authority-snapshot/v1",
        "authority_id": AUTHORITY_ID,
        "generation": generation,
        "issued_at": now.isoformat(),
        "expires_at": (now + timedelta(hours=2)).isoformat(),
        "source_revisions": [source],
        "policies": [policy],
        "releases": [release],
    }
    snapshot["snapshot_digest"] = _digest(snapshot)
    key = Ed25519PrivateKey.generate()
    public = key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    signature = (
        base64.urlsafe_b64encode(key.sign(rfc8785.dumps(snapshot))).decode().rstrip("=")
    )
    envelope = {
        "snapshot": snapshot,
        "key_id": "controlled-authority-key-v1",
        "signature": signature,
    }
    trusted = {"controlled-authority-key-v1": public}
    return json.dumps(envelope, separators=(",", ":")).encode(), trusted


def _policy() -> dict[str, object]:
    response_limit = ARTIFACT_SIZE or 100_000
    source_ip = "172.30.249.10"
    if RUN_ISOLATION_ID is not None:
        source_ip = f"172.30.{240 + (int(RUN_ISOLATION_ID, 36) % 9)}.10"
    policy: dict[str, object] = {
        "contract_version": "acquisition-policy/v1",
        "policy_id": POLICY_ID,
        "policy_version": POLICY_VERSION,
        "source_id": SOURCE_ID,
        "source_revision_id": REVISION_ID,
        "status": "eligible",
        "origins": ["https://api.fixture.test"],
        "methods": ["GET"],
        "path_prefixes": list(SOURCE_PATH_PREFIXES),
        "query_parameter_values": {},
        "dns_policy": "test-fixture-only",
        "test_destination_cidrs": [source_ip + "/32"],
        "redirect_policy": (
            "revalidate-every-hop"
            if CASE_KIND in {"redirect", "redirect-budget"}
            else "deny"
        ),
        "max_requests": 4
        if CASE_KIND == "redirect-budget"
        else 2
        if CASE_KIND in {"redirect", "redirect-denied"}
        else len(SOURCE_PATHS),
        "max_concurrency": 1,
        "requests_per_second": 10,
        "max_response_bytes": response_limit,
        "max_total_response_bytes": max(200_000, response_limit),
        "deadline_seconds": 15 if CASE_KIND == "slow" else 90,
        "require_tls": False,
        "credential_refs": [],
        "evidence_retention_policy_ref": "controlled-test-retention-v1",
    }
    if CASE_KIND in {"work-intake", "json-work-intake"}:
        policy["query_parameter_values"] = {"limit": ["1", "2", "3"]}
    return _publishable(policy, "policy_digest")


def _verify_outputs(
    tenant: str,
    run_id: str,
    output_set_id: str,
    expected_records: int,
    contract: PayloadContractRef,
    *,
    expected_payloads: list[dict[str, object]] | None = None,
) -> tuple[list[str], str, list[str], list[str]]:
    with MongoResources(MongoSettings.from_env()) as resources:
        app = _application(MongoOutputStore(resources), contract)
        page = app.read_published_outputs(tenant, output_set_id, limit=100)
        if len(page.outputs) != expected_records or page.next_cursor is not None:
            raise RuntimeError(
                "independent BC05 read differs from controlled JSON records"
            )
        output_ids = [output.identity.output_id for output in page.outputs]
        observation_ids = [output.identity.observation_id for output in page.outputs]
        if (
            len(set(output_ids)) != expected_records
            or len(set(observation_ids)) != expected_records
        ):
            raise RuntimeError("published replay duplicated an output or observation")
        if any(output.output_type != "composite" for output in page.outputs):
            raise RuntimeError("published live records are not composite outputs")
        if any(output.output_set_id != output_set_id for output in page.outputs):
            raise RuntimeError("published output escaped its OutputSet")
        if run_id is not None and any(
            output.binding.execution.run_id != run_id for output in page.outputs
        ):
            raise RuntimeError("published record provenance points to another run")
        if expected_payloads is not None:
            published_payloads = [
                {
                    key: value
                    for key, value in output.payload.items()
                    if key != "_provenance"
                }
                for output in page.outputs
            ]
            if sorted(map(canonical_json, published_payloads)) != sorted(
                map(canonical_json, expected_payloads)
            ):
                raise RuntimeError(
                    "independent published record read differs from the input oracle: "
                    f"published={published_payloads!r}; expected={expected_payloads!r}"
                )
        refs = {
            item.artifact.artifact_id: item.artifact
            for output in page.outputs
            for item in output.artifact_items
        }
        if not refs:
            raise RuntimeError("published output set contains no custody artifacts")
        artifact_digests: list[str] = []
        for ref in refs.values():
            body = artifact_request(tenant, ref.artifact_id)
            actual = hashlib.sha256(body).hexdigest()
            if len(body) != ref.size_bytes or actual != ref.digest.removeprefix(
                "sha256:"
            ):
                raise RuntimeError("BC06 artifact retrieval digest verification failed")
            artifact_digests.append("sha256:" + actual)
        return (
            sorted(refs),
            ",".join(sorted(artifact_digests)),
            sorted(output_ids),
            sorted(observation_ids),
        )


def main() -> int:
    global ARTIFACT_SIZE, AUTHORITY_ID, POLICY_ID, RUN_ISOLATION_ID, TENANT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--case",
        choices=(
            "json",
            "html",
            "pagination",
            "pagination-planned",
            "redirect",
            "redirect-denied",
            "redirect-budget",
            "ack-loss",
            "pagination-cancel",
            "gateway-restart",
            "custody-interruption",
            "partial-stage-interruption",
            "oversized",
            "slow",
            "malformed",
            "invalid-output",
            "interrupted-body",
            "pagination-incomplete",
            "work-intake",
            "json-work-intake",
            *sorted(RAW_ARTIFACT_CASES),
        ),
        default="json",
    )
    parser.add_argument("--raw-fault", choices=sorted(RAW_ARTIFACT_FAULTS))
    parser.add_argument(
        "--isolation-id",
        help="short lowercase identifier to isolate parallel controlled raw runs",
    )
    parser.add_argument(
        "--artifact-size",
        type=int,
        help="controlled deterministic body size for raw-only v4 resource experiments",
    )
    parser.add_argument(
        "--max-evidence-entries",
        type=int,
        default=500,
        help="controlled Gateway active-entry capacity (normally 500)",
    )
    parser.add_argument(
        "--max-spool-bytes",
        type=int,
        help="controlled Gateway byte capacity for isolated resource acceptance",
    )
    parser.add_argument(
        "--readiness-conformance",
        action="store_true",
        help="exercise the operational preflight against this controlled journey",
    )
    parser.add_argument(
        "--operator-workflow",
        action="store_true",
        help="exercise the configuration-backed acquisition-operator CLI end to end",
    )
    parser.add_argument(
        "--playbook",
        type=Path,
        help="use an explicitly supplied immutable controlled candidate for vertical acceptance",
    )
    args = parser.parse_args()
    if not 1 <= args.max_evidence_entries <= 500:
        parser.error("--max-evidence-entries must be from 1 through 500")
    if (
        args.max_spool_bytes is not None
        and not 2_000_000 <= args.max_spool_bytes <= 67_108_864
    ):
        parser.error("--max-spool-bytes must be from 2000000 through 67108864")
    raw_fault = args.raw_fault
    if args.isolation_id is not None and not re.fullmatch(
        r"[a-z0-9]{1,12}", args.isolation_id
    ):
        parser.error(
            "--isolation-id must contain 1–12 lowercase ASCII letters or digits"
        )
    if args.isolation_id is not None and args.case not in RAW_ARTIFACT_CASES:
        parser.error("--isolation-id requires a raw-only v4 --case")
    if args.operator_workflow and args.case != "work-intake":
        parser.error("--operator-workflow requires --case work-intake")
    RUN_ISOLATION_ID = args.isolation_id
    if (
        RUN_ISOLATION_ID is None
        and args.case == "raw-json"
        and args.max_evidence_entries < 500
    ):
        # Keep controlled small-capacity experiments on a dedicated preserved
        # Gateway volume instead of inheriting unrelated historical fixtures.
        RUN_ISOLATION_ID = "m9reuse"
    if RUN_ISOLATION_ID is not None:
        AUTHORITY_ID = "local-live-" + RUN_ISOLATION_ID
    if raw_fault is not None and args.case not in RAW_ARTIFACT_CASES:
        parser.error("--raw-fault requires a raw-only v4 --case")
    if args.artifact_size is not None and (
        args.case not in RAW_ARTIFACT_CASES
        or not 1 <= args.artifact_size <= 2_000_000
        or raw_fault is not None
    ):
        parser.error(
            "--artifact-size requires successful raw-only v4 and must fit the historical 2,000,000-byte limit"
        )
    if args.playbook is not None and args.case not in {
        "json",
        "work-intake",
        "json-work-intake",
        *RAW_ARTIFACT_CASES,
    }:
        parser.error("--playbook override is restricted to controlled profile journeys")
    ARTIFACT_SIZE = args.artifact_size
    _configure_case(args.case)
    if RUN_ISOLATION_ID is not None:
        POLICY_ID = POLICY_ID + "-" + RUN_ISOLATION_ID
    playbook_path = PLAYBOOK
    if args.playbook is not None:
        import yaml

        candidate_path = args.playbook
        if candidate_path.is_symlink() or not candidate_path.is_file():
            parser.error("--playbook must name a regular, non-symlink candidate")
        candidate_bytes = candidate_path.read_bytes()
        if not 0 < len(candidate_bytes) <= 1_000_000:
            parser.error("--playbook candidate exceeds the bounded document size")
        try:
            candidate = yaml.safe_load(candidate_bytes)
        except (UnicodeDecodeError, yaml.YAMLError) as error:
            parser.error(f"--playbook candidate is invalid YAML: {error}")
        if not isinstance(candidate, dict):
            parser.error("--playbook candidate must contain an object")
        try:
            candidate_path.resolve(strict=True).relative_to(ROOT.resolve())
        except ValueError:
            parser.error(
                "--playbook candidate must be inside the repository build context"
            )
        expected_origin = "https://api.fixture.test"
        expected_dsl = (
            "capture-playbook-draft/v4"
            if args.case in RAW_ARTIFACT_CASES
            else "capture-playbook-draft/v3"
            if args.case in {"work-intake", "json-work-intake"}
            else "capture-playbook-draft/v2"
        )
        if (
            candidate.get("source", {}).get("source_id") != "controlled-http"
            or candidate.get("source", {}).get("revision") != REVISION_ID
            or candidate.get("source", {}).get("origin") != expected_origin
            or candidate.get("dsl_version") != expected_dsl
        ):
            parser.error(
                "--playbook candidate does not bind this exact controlled source revision and profile"
            )
        playbook_path = candidate_path.resolve(strict=True)
    if ARTIFACT_SIZE is not None:
        POLICY_ID = (
            "controlled-resource-" + str(ARTIFACT_SIZE) + "-" + uuid.uuid4().hex[:8]
        )
    required = (
        "BC04_DATABASE_URL",
        "BC04_GRANT_SIGNING_KEY",
        "BC04_GRANT_KEY_ID",
        "ARTIFACT_CUSTODY_LOCAL_TOKEN",
        "ARTIFACT_CUSTODY_HTTP_URL",
    )
    if any(not os.environ.get(name) for name in required):
        raise SystemExit(
            "load the existing BC04 and BC06 local configuration before running this gate"
        )
    repo = PostgresDurableRunRepository(os.environ["BC04_DATABASE_URL"])
    authority_head = repo.authority_snapshot_head(AUTHORITY_ID)
    next_generation = (authority_head[0] + 1) if authority_head else 1
    run_id, request_id = (
        str(uuid.uuid4()),
        "controlled-live-request-" + uuid.uuid4().hex,
    )
    release_id = "controlled-live-release-" + uuid.uuid4().hex[:12]
    if CASE_KIND in RAW_ARTIFACT_CASES:
        TENANT = (
            "tenant-m6-" + CASE_KIND.removeprefix("raw-") + "-" + uuid.uuid4().hex[:8]
        )
    operation_token = base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("=")
    evidence_token = base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("=")
    evidence_release_token = (
        base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("=")
    )
    api_port, gateway_port = _port(), _port()
    project = (
        "data-mozaic-authorized-live-"
        + CASE_KIND
        + ("-m9-release" if CASE_KIND == "raw-json" else "")
        + ("-operator-" + uuid.uuid4().hex[:8] if args.operator_workflow else "")
        + ("-" + raw_fault if raw_fault else "")
        + ("-" + RUN_ISOLATION_ID if RUN_ISOLATION_ID else "")
    )
    resource_start_snapshot: dict[str, int] | None = None

    with tempfile.TemporaryDirectory(prefix="dm-authorized-live-json-") as temporary:
        root = Path(temporary)
        trusted_dir, capability_file, cap_seed, _initial_policy = configuration(
            root / "trusted", root / "tls"
        )
        policy = _policy()
        (trusted_dir / "policies.json").chmod(0o600)
        (trusted_dir / "policies.json").write_text(
            json.dumps({"policies": [policy]}, separators=(",", ":"))
        )
        (trusted_dir / "policies.json").chmod(0o444)
        (trusted_dir / "keys.json").chmod(0o600)
        (trusted_dir / "keys.json").write_text(
            json.dumps(
                {
                    "gateway-test-key": base64.urlsafe_b64encode(
                        Ed25519PrivateKey.from_private_bytes(cap_seed)
                        .public_key()
                        .public_bytes(
                            serialization.Encoding.Raw, serialization.PublicFormat.Raw
                        )
                    )
                    .decode()
                    .rstrip("=")
                }
            )
        )
        (trusted_dir / "keys.json").chmod(0o444)
        # Build the actual live runtime image, then verify and extract its compiled BotBuild.
        results = root / "results"
        results.mkdir(mode=0o777)
        results.chmod(0o777)
        env = os.environ | {
            "MOZAIC_LIVE_TRUSTED_CONFIG": str(trusted_dir),
            "MOZAIC_LIVE_CAPABILITY_FILE": str(capability_file),
            "MOZAIC_LIVE_RESULT_PARENT": str(results),
            "MOZAIC_GATEWAY_HOST_PORT": str(gateway_port),
            "GATEWAY_HTTP_URL": f"http://127.0.0.1:{gateway_port}",
            "MOZAIC_BC04_TEST_PORT": str(api_port),
            "MOZAIC_TEST_TLS_DIRECTORY": str(root / "tls"),
            "MOZAIC_TEST_SOURCE_UID": str(os.getuid()),
            "GATEWAY_TEST_STATIC_AUTHORIZATION": "0",
            "GATEWAY_BC04_AUTHORIZATION_URL": f"http://host.docker.internal:{api_port}/internal/v1/acquisition-operations/admit",
            "GATEWAY_BC04_AUTHORIZATION_TOKEN": operation_token,
            "GATEWAY_EVIDENCE_IMPORT_TOKEN": evidence_token,
            "GATEWAY_EVIDENCE_RELEASE_TOKEN": evidence_release_token,
            "MOZAIC_OPERATOR_ID": "controlled-acceptance-operator",
            "MOZAIC_EVIDENCE_RELEASE_OPERATORS": "controlled-acceptance-operator",
            "GATEWAY_MAX_EVIDENCE_FILES": str(args.max_evidence_entries),
            "GATEWAY_MAX_SPOOL_BYTES": str(
                args.max_spool_bytes
                if args.max_spool_bytes is not None
                else int(_policy()["max_response_bytes"])
                if CASE_KIND == "raw-json"
                else 67_108_864
            ),
            "CONTROLLED_SOURCE_ARTIFACT_SIZE": (
                str(ARTIFACT_SIZE) if ARTIFACT_SIZE is not None else ""
            ),
            "MOZAIC_LIVE_PLAYBOOK": str(
                playbook_path.resolve().relative_to(ROOT.resolve())
            ),
            "MOZAIC_LIVE_FIXTURES": str(FIXTURES.relative_to(ROOT)),
        }
        if RUN_ISOLATION_ID is not None:
            subnet_octet = 240 + (int(RUN_ISOLATION_ID, 36) % 9)
            env["MOZAIC_CONTROLLED_SOURCE_SUBNET"] = f"172.30.{subnet_octet}.0/24"
            env["MOZAIC_CONTROLLED_SOURCE_IP"] = f"172.30.{subnet_octet}.10"
        if CASE_KIND in FAILURE_CASES:
            scenario_directory = ROOT / ".local/controlled-live-scenarios"
            scenario_directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            scenario_id = uuid.uuid4().hex
            scenario_playbook = scenario_directory / f"{scenario_id}.yaml"
            scenario_fixtures = scenario_directory / scenario_id
            shutil.copytree(FIXTURES, scenario_fixtures)
            scenario_text = playbook_path.read_text()
            if CASE_KIND == "pagination-incomplete":
                scenario_text = scenario_text.replace(
                    "completion_mode: bounded_window",
                    "completion_mode: natural_end",
                ).replace("max_pages: 2", "max_pages: 1")
                scenario_index = scenario_fixtures / "index.json"
                index_document = json.loads(scenario_index.read_bytes())
                scenario_index.write_text(
                    json.dumps(index_document, separators=(",", ":"))
                )
            else:
                scenario_text = scenario_text.replace("/v1/items", SOURCE_PATH)
                scenario_index = scenario_fixtures / "index.json"
                index_document = json.loads(scenario_index.read_bytes())
                for page in index_document["pages"]:
                    page["url"] = "https://api.fixture.test" + SOURCE_PATH
                scenario_index.write_text(
                    json.dumps(index_document, separators=(",", ":"))
                )
            scenario_playbook.write_text(scenario_text)
            scenario_playbook.chmod(0o600)
            atexit.register(
                lambda playbook=scenario_playbook, fixture_dir=scenario_fixtures: (
                    playbook.unlink(missing_ok=True),
                    shutil.rmtree(fixture_dir, ignore_errors=True),
                )
            )
            env["MOZAIC_LIVE_PLAYBOOK"] = str(scenario_playbook.relative_to(ROOT))
            env["MOZAIC_LIVE_FIXTURES"] = str(scenario_fixtures.relative_to(ROOT))
        compose = [
            "docker",
            "compose",
            "--project-name",
            project,
            "--file",
            str(COMPOSE),
        ]
        worker_service = (
            "operator-worker-scrapy-live"
            if args.operator_workflow
            else "worker-scrapy-live"
        )
        worker_profile = "operator" if args.operator_workflow else "test"
        _run(
            compose + ["--profile", worker_profile, "build", worker_service],
            env=env,
        )
        image = f"{project}-{worker_service}:latest"
        inspected = json.loads(
            _run(["docker", "image", "inspect", image], env=env, capture=True).stdout
        )[0]
        runtime_digest = inspected["Id"]
        container = _run(
            ["docker", "create", image], env=env, capture=True
        ).stdout.strip()
        build_dir = root / "live-bot"
        try:
            _run(
                ["docker", "cp", f"{container}:/opt/live-bot", str(build_dir)], env=env
            )
        finally:
            subprocess.run(
                ["docker", "rm", container], check=False, capture_output=True
            )
        manifest = json.loads((build_dir / "manifest.json").read_bytes())
        raw_manifest = (build_dir / "manifest.json").read_bytes()
        verify_bot_build(build_dir, hashlib.sha256(raw_manifest).hexdigest())
        build_digest = "sha256:" + hashlib.sha256(canonical_json(manifest)).hexdigest()
        if manifest.get("backend_id") != "scrapy-live-http" or not manifest.get(
            "build_id"
        ):
            raise RuntimeError("compiled BotBuild identity is invalid")

        registry = _contract_registry()
        input_contract = (
            registry.installed_reference("controlled.input.empty", "1.0.0")
            if CASE_KIND in RAW_ARTIFACT_CASES
            else registry.installed_reference("controlled.input.limit", "1.0.0")
            if CASE_KIND == "work-intake"
            else registry.installed_reference("controlled.input.limit", "1.0.0")
            if CASE_KIND == "json-work-intake"
            else None
        )
        snapshot_bytes, trusted_keys = _authority_snapshot(
            policy,
            manifest,
            build_dir,
            ROOT / env["MOZAIC_LIVE_PLAYBOOK"],
            runtime_digest,
            release_id,
            next_generation,
            input_contract=ContractReference(
                input_contract.contract_id,
                input_contract.version,
                input_contract.digest,
            )
            if input_contract is not None
            else None,
            output_contract=(
                manifest.get("output_contract")
                if CASE_KIND in RAW_ARTIFACT_CASES
                else None
            ),
        )
        authority = TrustedLiveAuthority(
            snapshot_bytes,
            trusted_public_keys=trusted_keys,
            minimum_generation=1,
            authority_registry=repo,
        )
        cap_signer = ExecutionCapabilitySigner(cap_seed, key_id="gateway-test-key")
        grant_seed, grant_key_id, _ = key_material()
        contract = (
            None if CASE_KIND in RAW_ARTIFACT_CASES else _payload_contract(registry)
        )
        with MongoResources(MongoSettings.from_env()) as resources:
            store = MongoOutputStore(resources)
            app = _application(store, registry)
            publication_ack_loss = CASE_KIND == "ack-loss" or raw_fault == "ack-loss"
            publisher = InProcessBC05Publisher(app, lose_ack=publication_ack_loss)
            coordinator = DurableExecutionCoordinator(
                repo,
                publisher,
                Ed25519PublicationGrantSigner(grant_seed, key_id=grant_key_id),
                lease_seconds=120,
                live_authority=authority,
                execution_capability_signer=cap_signer,
                execution_capability_verifier=cap_signer,
            )
            importer = TrustedAcquisitionApplication(
                repo,
                app,
                ArtifactCustodyHTTPClient(
                    os.environ["ARTIFACT_CUSTODY_HTTP_URL"],
                    os.environ["ARTIFACT_CUSTODY_LOCAL_TOKEN"],
                ),
                finalization=coordinator,
                evidence_release=GatewayEvidenceReleaseHTTPClient(
                    f"http://127.0.0.1:{gateway_port}", evidence_release_token
                ),
                evidence_release_authorizer=_ControlledEvidenceReleaseAuthorization(),
            )
            if args.operator_workflow:
                _run_operator_workflow(
                    env=env,
                    compose=compose,
                    project=project,
                    release_id=release_id,
                    build_digest=build_digest,
                    runtime_digest=runtime_digest,
                    policy_path=playbook_path,
                    fixture_path=FIXTURES,
                    trusted_keys=trusted_keys,
                    cap_seed=cap_seed,
                    input_contract=input_contract,
                    coordinator=coordinator,
                    app=app,
                    contract=contract,
                    operation_token=operation_token,
                    api_port=api_port,
                    gateway_port=gateway_port,
                    temporary=root,
                )
                return 0
            if CASE_KIND == "json-work-intake":
                from acquisition_lifecycle_acceptance_support import active_lifecycle
                from work_intake.adapters.composition import compose_work_intake
                from work_intake.domain import LogicalInput

                input_reference = ContractReference(
                    input_contract.contract_id,
                    input_contract.version,
                    input_contract.digest,
                )
                operations = compose_work_intake(
                    database_url=os.environ["WORK_INTAKE_DATABASE_URL"],
                    migrations_root=ROOT / "migrations",
                    contract_root=ROOT / "contracts/payload/draft/v1",
                    lifecycle=active_lifecycle(),
                    coordinator=coordinator,
                )
                accepted = operations.submit(
                    logical_input=LogicalInput(
                        TENANT,
                        "structured-json-limit-2",
                        SOURCE_ID,
                        REVISION_ID,
                        input_reference,
                    ),
                    idempotency_scope="agent-to-raw-json-acceptance",
                    idempotency_key="structured-json-" + release_id,
                    release_id=release_id,
                    parameters={"limit": 2},
                )
                dispatch_results = operations.dispatch_pending(
                    worker_id="agent-to-raw-json-dispatcher",
                    limit=1,
                    tenant_id=TENANT,
                )
                if len(dispatch_results) != 1:
                    raise RuntimeError(
                        "BC13 did not dispatch the structured JSON Scout proposal"
                    )
                accepted = operations.inspect(TENANT, accepted.intent.submission_id)
                if accepted.run_id is None:
                    raise RuntimeError(
                        "structured JSON BC13 submission was not admitted by BC04: "
                        f"state={accepted.state.value}; diagnostic={accepted.diagnostic_code}"
                    )
                accepted_submissions = [accepted]
            elif CASE_KIND == "work-intake":
                from acquisition_lifecycle_acceptance_support import active_lifecycle
                from work_intake.adapters.composition import compose_work_intake
                from work_intake.domain import LogicalInput

                lifecycle = active_lifecycle()
                input_reference = ContractReference(
                    input_contract.contract_id,
                    input_contract.version,
                    input_contract.digest,
                )
                operations = compose_work_intake(
                    database_url=os.environ["WORK_INTAKE_DATABASE_URL"],
                    migrations_root=ROOT / "migrations",
                    contract_root=ROOT / "contracts/payload/draft/v1",
                    lifecycle=lifecycle,
                    coordinator=coordinator,
                )
                pending_cancel = operations.submit(
                    logical_input=LogicalInput(
                        TENANT,
                        "input-P",
                        SOURCE_ID,
                        REVISION_ID,
                        input_reference,
                    ),
                    idempotency_scope="controlled-m5-acceptance",
                    idempotency_key="pending-cancellation-" + release_id,
                    release_id=release_id,
                    parameters={"limit": 1},
                )
                pending_cancel_result = operations.cancel(
                    TENANT, pending_cancel.intent.submission_id
                )
                if getattr(pending_cancel_result, "state", None).value != "cancelled":
                    raise RuntimeError("BC13 did not cancel pending work")
                ambiguous_cancel = operations.submit(
                    logical_input=LogicalInput(
                        TENANT,
                        "input-X",
                        SOURCE_ID,
                        REVISION_ID,
                        input_reference,
                    ),
                    idempotency_scope="controlled-m5-acceptance",
                    idempotency_key="ambiguous-cancellation-" + release_id,
                    release_id=release_id,
                    parameters={"limit": 1},
                )
                accepted_submissions = [ambiguous_cancel] + [
                    operations.submit(
                        logical_input=LogicalInput(
                            TENANT,
                            "input-" + label,
                            SOURCE_ID,
                            REVISION_ID,
                            input_reference,
                        ),
                        idempotency_scope="controlled-m5-acceptance",
                        idempotency_key="input-" + label + "-" + release_id,
                        release_id=release_id,
                        parameters={"limit": limit},
                    )
                    for label, limit in (("A", 1), ("B", 2), ("C", 3), ("D", 1))
                ]
                intentional_reacquisition = operations.submit(
                    logical_input=LogicalInput(
                        TENANT,
                        "input-A",
                        SOURCE_ID,
                        REVISION_ID,
                        input_reference,
                    ),
                    idempotency_scope="controlled-m5-acceptance",
                    idempotency_key="intentional-reacquisition-A-" + release_id,
                    release_id=release_id,
                    parameters={"limit": 1},
                )
                accepted_submissions.append(intentional_reacquisition)
                # Inject an acknowledgment loss after the real BC04 admission
                # commits. A fresh BC04 coordinator and BC13 composition must
                # resolve that receipt before attempting any new admission.
                admit_live_run = coordinator.admit_live_run
                lost_ack_run_ids: list[str] = []

                def admit_then_lose_ack(**admission):
                    admitted_snapshot = admit_live_run(**admission)
                    lost_ack_run_ids.append(admitted_snapshot.intent.run_id)
                    coordinator.admit_live_run = admit_live_run
                    raise RuntimeError("injected_bc04_admission_ack_loss")

                coordinator.admit_live_run = admit_then_lose_ack
                try:
                    operations.dispatch_pending(
                        worker_id="controlled-m5-dispatcher-before-ack-loss",
                        limit=1,
                        tenant_id=TENANT,
                    )
                except RuntimeError as error:
                    if str(error) != "injected_bc04_admission_ack_loss":
                        raise
                else:
                    raise RuntimeError("M5 acknowledgment-loss injection did not fire")
                coordinator = DurableExecutionCoordinator(
                    repo,
                    publisher,
                    Ed25519PublicationGrantSigner(grant_seed, key_id=grant_key_id),
                    lease_seconds=120,
                    live_authority=authority,
                    execution_capability_signer=cap_signer,
                    execution_capability_verifier=cap_signer,
                )
                importer.finalization = coordinator
                operations = compose_work_intake(
                    database_url=os.environ["WORK_INTAKE_DATABASE_URL"],
                    migrations_root=ROOT / "migrations",
                    contract_root=ROOT / "contracts/payload/draft/v1",
                    lifecycle=lifecycle,
                    coordinator=coordinator,
                )
                first_reconciliation = operations.reconcile(
                    worker_id="controlled-m5-reconciler-after-restart",
                    limit=1,
                    tenant_id=TENANT,
                )
                if (
                    len(first_reconciliation) != 1
                    or first_reconciliation[0].intent.submission_id
                    != ambiguous_cancel.intent.submission_id
                    or first_reconciliation[0].run_id != lost_ack_run_ids[0]
                ):
                    raise RuntimeError(
                        "fresh BC04 coordinator did not resolve the original admission receipt"
                    )
                ambiguous_cancellation_result = operations.cancel(
                    TENANT, ambiguous_cancel.intent.submission_id
                )
                ambiguous_cancellation_replay = operations.cancel(
                    TENANT, ambiguous_cancel.intent.submission_id
                )
                if (
                    ambiguous_cancellation_result.state.value != "cancelled"
                    or ambiguous_cancellation_replay.state.value != "cancelled"
                    or ambiguous_cancellation_result.intent.run_id
                    != lost_ack_run_ids[0]
                ):
                    raise RuntimeError(
                        "ambiguous-dispatch cancellation did not resolve and delegate the BC04 run"
                    )
                print(
                    "WORK_INTAKE_CANCELLATION_ACCEPTED "
                    + json.dumps(
                        {
                            "pending_submission_state": pending_cancel_result.state.value,
                            "pending_submission_was_not_dispatched": True,
                            "recovered_run_id": lost_ack_run_ids[0],
                            "bc04_terminal_state": ambiguous_cancellation_result.state.value,
                            "cancel_replay_same_outcome": (
                                ambiguous_cancellation_replay.state.value
                                == ambiguous_cancellation_result.state.value
                            ),
                        },
                        sort_keys=True,
                    )
                )
                dispatch_results = operations.reconcile(
                    worker_id="controlled-m5-reconciler-after-restart",
                    limit=10,
                    tenant_id=TENANT,
                )
                by_submission = {
                    item.intent.submission_id: item for item in dispatch_results
                }
                by_submission[ambiguous_cancel.intent.submission_id] = (
                    operations.inspect(TENANT, ambiguous_cancel.intent.submission_id)
                )
                accepted_submissions = [
                    by_submission[item.intent.submission_id]
                    for item in accepted_submissions
                ]
                if any(item.run_id is None for item in accepted_submissions):
                    raise RuntimeError("BC13 did not admit every controlled input")
                pending_after_dispatch = operations.inspect(
                    TENANT, pending_cancel.intent.submission_id
                )
                if (
                    pending_after_dispatch.state.value != "cancelled"
                    or pending_after_dispatch.run_id is not None
                ):
                    raise RuntimeError(
                        "pending cancellation was reclaimed by BC13 dispatch"
                    )
                if (
                    len(lost_ack_run_ids) != 1
                    or accepted_submissions[0].intent.submission_id
                    != ambiguous_cancel.intent.submission_id
                    or accepted_submissions[0].run_id != lost_ack_run_ids[0]
                ):
                    raise RuntimeError(
                        "BC13 admission recovery did not reuse the committed BC04 run: "
                        f"injected={lost_ack_run_ids!r}; "
                        f"reconciled={accepted_submissions[0].run_id!r}"
                    )
                print(
                    "WORK_INTAKE_ADMISSION_ACK_LOSS_RECOVERED "
                    + json.dumps(
                        {
                            "fresh_coordinator": True,
                            "fresh_composition": True,
                            "original_run_id": lost_ack_run_ids[0],
                            "recovered_run_id": accepted_submissions[0].run_id,
                            "deterministic_exception_injection": True,
                            "additional_capture_run": False,
                        },
                        sort_keys=True,
                    )
                )
                ambiguous_outcome = operations.inspect_execution(
                    TENANT, ambiguous_cancel.intent.submission_id
                )
                if ambiguous_outcome.state.value != "cancelled":
                    raise RuntimeError(
                        "BC13 cancellation inspection did not reflect BC04 terminal state"
                    )
            elif CASE_KIND in RAW_ARTIFACT_CASES:
                from acquisition_lifecycle_acceptance_support import active_lifecycle
                from work_intake.adapters.composition import compose_work_intake
                from work_intake.domain import LogicalInput

                empty_input_ref = ContractReference(
                    input_contract.contract_id,
                    input_contract.version,
                    input_contract.digest,
                )
                operations = compose_work_intake(
                    database_url=os.environ["WORK_INTAKE_DATABASE_URL"],
                    migrations_root=ROOT / "migrations",
                    contract_root=ROOT / "contracts/payload/draft/v1",
                    lifecycle=active_lifecycle(),
                    coordinator=coordinator,
                )
                accepted = operations.submit(
                    logical_input=LogicalInput(
                        TENANT,
                        "raw-" + CASE_KIND.removeprefix("raw-"),
                        SOURCE_ID,
                        REVISION_ID,
                        empty_input_ref,
                    ),
                    idempotency_scope="controlled-m6-raw-acceptance",
                    idempotency_key=CASE_KIND + "-" + release_id,
                    release_id=release_id,
                    parameters={},
                )
                accepted_submissions = [accepted]
                reacquisition = None
                if CASE_KIND == "raw-json":
                    reacquisition = operations.submit(
                        logical_input=LogicalInput(
                            TENANT,
                            "raw-json",
                            SOURCE_ID,
                            REVISION_ID,
                            empty_input_ref,
                        ),
                        idempotency_scope="controlled-m6-raw-acceptance",
                        idempotency_key="raw-json-intentional-reacquisition-"
                        + release_id,
                        release_id=release_id,
                        parameters={},
                    )
                    accepted_submissions.append(reacquisition)
                dispatched = operations.dispatch_pending(
                    worker_id="controlled-m6-raw-dispatcher",
                    limit=len(accepted_submissions),
                    tenant_id=TENANT,
                )
                if len(dispatched) != len(accepted_submissions):
                    raise RuntimeError("raw artifact work was not admitted by BC04")
                accepted_submissions = [
                    operations.inspect(TENANT, item.intent.submission_id)
                    for item in accepted_submissions
                ]
                for item in accepted_submissions:
                    if item.run_id is None:
                        raise RuntimeError(
                            "raw artifact submission was not admitted: "
                            f"state={item.state.value}; "
                            f"diagnostic={item.diagnostic_code}"
                        )
                if reacquisition is not None and (
                    accepted_submissions[0].intent.submission_id
                    == accepted_submissions[1].intent.submission_id
                    or accepted_submissions[0].run_id == accepted_submissions[1].run_id
                ):
                    raise RuntimeError(
                        "intentional raw reacquisition collapsed submission or CaptureRun identity"
                    )
            else:
                coordinator.admit_live_run(
                    tenant_id=TENANT,
                    run_id=run_id,
                    request_id=request_id,
                    idempotency_key="controlled-live-" + run_id,
                    deadline=datetime.now(UTC) + timedelta(minutes=3),
                    source_id=SOURCE_ID,
                    source_revision_id=REVISION_ID,
                    policy_id=POLICY_ID,
                    policy_version=POLICY_VERSION,
                    release_id=release_id,
                    build_id=str(manifest["build_id"]),
                    build_manifest_digest=build_digest,
                    runtime_image_digest=runtime_digest,
                    max_attempts=1,
                )
                accepted_submissions = [None]
            base_env = env
            m5_observations: list[dict[str, object]] = []
            m5_failures: list[dict[str, object]] = []
            for intake_submission in accepted_submissions:
                intake_input_id = (
                    intake_submission.intent.input_id
                    if intake_submission is not None
                    else None
                )
                expected_m5_failure = _is_malformed_response_input(
                    CASE_KIND, intake_input_id
                )
                if intake_submission is not None:
                    if intake_input_id == "input-X":
                        continue
                    run_id = intake_submission.run_id
                    if run_id is None:
                        raise RuntimeError("BC13 submission has no CaptureRun")
                lease = coordinator.acquire_attempt(
                    TENANT, run_id, "protected-live-scrapy", "claim-" + run_id
                )
                env = base_env
                expected_records_path = EXPECTED
                if intake_submission is not None:
                    parameter_document = json.loads(
                        intake_submission.intent.parameters_json.decode("utf-8")
                    )
                    parameter_value = (
                        None
                        if CASE_KIND in RAW_ARTIFACT_CASES
                        else parameter_document["limit"]
                    )
                    parameter_file = root / (
                        "parameters-" + intake_submission.intent.submission_id + ".json"
                    )
                    parameter_file.write_bytes(intake_submission.intent.parameters_json)
                    # The protected worker runs as UID 65532. The temporary
                    # parent directory is private to this harness, while this
                    # mounted input file must be readable by that container UID.
                    parameter_file.chmod(0o444)
                    result_parent = results / intake_submission.intent.submission_id
                    result_parent.mkdir(mode=0o777)
                    result_parent.chmod(0o777)
                    if CASE_KIND in {"work-intake", "json-work-intake"}:
                        expected_records_path = root / (
                            "expected-" + str(parameter_value) + ".jsonl"
                        )
                        expected_records_path.write_text(
                            json.dumps(
                                {
                                    "enabled": True,
                                    "id": f"parameter-{parameter_value}",
                                    "quantity": parameter_value,
                                    "unit_price": f"{parameter_value}.25",
                                },
                                separators=(",", ":"),
                            )
                            + "\n",
                            encoding="utf-8",
                        )
                    env = base_env | {
                        "MOZAIC_LIVE_RESULT_PARENT": str(result_parent),
                        "MOZAIC_LIVE_INPUT_PARAMETERS_FILE": str(parameter_file),
                        "MOZAIC_ENABLE_INPUT_PARAMETERS": "/run/mozaic/input-parameters",
                    }
                else:
                    parameter_value = None
                api_handler = acquisition_authorization_handler(
                    coordinator, bearer_token=operation_token
                )
                if CASE_KIND == "pagination-cancel":

                    class CancelAfterOperationAdmission(api_handler):
                        cancel_run_id = run_id

                        def do_POST(self):
                            super().do_POST()
                            coordinator.cancel(
                                TENANT,
                                self.cancel_run_id,
                                "cancel-after-admission-" + self.cancel_run_id,
                            )

                    api_handler = CancelAfterOperationAdmission
                restart_completed = threading.Event()
                restart_errors: list[str] = []
                if CASE_KIND == "gateway-restart":
                    admission_count = 0
                    admission_lock = threading.Lock()

                    def restart_gateway(
                        restart_env=env,
                        failure_kinds=restart_errors,
                        completed_event=restart_completed,
                    ):
                        try:
                            _run(
                                compose
                                + ["restart", "--timeout", "1", "acquisition-gateway"],
                                env=restart_env,
                                timeout=45,
                            )
                            _run(
                                compose + ["up", "--wait", "-d", "acquisition-gateway"],
                                env=restart_env,
                                timeout=45,
                            )
                        except (
                            RuntimeError,
                            subprocess.TimeoutExpired,
                            OSError,
                        ) as error:
                            failure_kinds.append(type(error).__name__)
                        finally:
                            completed_event.set()

                    class RestartGatewayAfterFirstAdmission(api_handler):
                        restart_lock = admission_lock

                        def do_POST(self):
                            nonlocal admission_count
                            super().do_POST()
                            with self.restart_lock:
                                admission_count += 1
                                should_restart = admission_count == 1
                            if should_restart:
                                threading.Thread(
                                    target=restart_gateway, daemon=True
                                ).start()

                    api_handler = RestartGatewayAfterFirstAdmission
                api_server = ThreadingHTTPServer(("0.0.0.0", api_port), api_handler)
                api_server.daemon_threads = True
                threading.Thread(target=api_server.serve_forever, daemon=True).start()
                try:
                    _run(
                        compose
                        + [
                            "up",
                            "--build",
                            "--wait",
                            "-d",
                            "acquisition-gateway",
                            "controlled-source",
                        ],
                        env=(
                            env
                            | {
                                "CONTROLLED_SOURCE_MALFORMED": (
                                    "1" if expected_m5_failure else "0"
                                ),
                                "CONTROLLED_SOURCE_RAW_FAULT": raw_fault or "",
                            }
                        ),
                        timeout=300,
                    )
                    resource_start_snapshot = _gateway_resource_snapshot(
                        gateway_port, evidence_token
                    )
                    readiness_observation = None
                    if args.readiness_conformance:
                        readiness_observation = _run_readiness_acceptance(
                            env, release_id=release_id, temporary=root
                        )
                    # Capability issuance follows gateway startup because gateway
                    # restart invalidates capabilities issued before its epoch.
                    capability = coordinator.issue_execution_capability(
                        lease, audience=AUDIENCE
                    )
                    encoded = (
                        base64.urlsafe_b64encode(
                            json.dumps(capability, separators=(",", ":")).encode()
                        )
                        .decode()
                        .rstrip("=")
                    )
                    capability_file.chmod(0o600)
                    write(capability_file, encoded.encode(), 0o444)
                    try:
                        _run(
                            compose
                            + [
                                "--profile",
                                "test",
                                "run",
                                "--rm",
                                "worker-scrapy-live",
                            ],
                            env=env,
                            timeout=120,
                            capture=CASE_KIND
                            in {
                                "redirect-denied",
                                "redirect-budget",
                                "pagination-cancel",
                                "gateway-restart",
                                *FAILURE_CASES,
                            }
                            or raw_fault in RAW_ARTIFACT_FAULT_DIAGNOSTICS
                            or expected_m5_failure,
                        )
                    except RuntimeError as error:
                        if CASE_KIND in FAILURE_CASES:
                            diagnostic = _worker_failure_diagnostic(error)
                            expected_diagnostics = FAILURE_DIAGNOSTICS[CASE_KIND]
                            if diagnostic is None or not any(
                                marker.casefold() in diagnostic.casefold()
                                for marker in expected_diagnostics
                            ):
                                raise RuntimeError(
                                    "controlled live scenario failed without its "
                                    f"expected worker diagnostic: {CASE_KIND}; "
                                    f"observed={diagnostic!r}"
                                ) from error
                        elif raw_fault in RAW_ARTIFACT_FAULT_DIAGNOSTICS:
                            diagnostic = _worker_failure_diagnostic(error)
                            expected_diagnostics = RAW_ARTIFACT_FAULT_DIAGNOSTICS[
                                raw_fault
                            ]
                            if diagnostic is None or not any(
                                marker.casefold() in diagnostic.casefold()
                                for marker in expected_diagnostics
                            ):
                                raise RuntimeError(
                                    "raw v4 fault failed without its expected diagnostic: "
                                    f"{raw_fault}; observed={diagnostic!r}"
                                ) from error
                        elif expected_m5_failure:
                            diagnostic = _assert_malformed_response_failure(
                                intake_input_id, error
                            )
                        expected_rejection = (
                            (
                                CASE_KIND in {"redirect-denied", "redirect-budget"}
                                and "redirect_denied" in str(error)
                            )
                            or (
                                CASE_KIND == "pagination-cancel"
                                and "current_attempt" in str(error)
                            )
                            or CASE_KIND in FAILURE_CASES
                            or raw_fault in RAW_ARTIFACT_FAULT_DIAGNOSTICS
                            or expected_m5_failure
                            or CASE_KIND == "gateway-restart"
                        )
                        if not expected_rejection:
                            raise
                        if CASE_KIND == "gateway-restart":
                            if not restart_completed.wait(45) or restart_errors:
                                raise RuntimeError(
                                    "gateway restart did not complete successfully"
                                ) from error
                            stale_results = root / "stale-results"
                            stale_results.mkdir(mode=0o777)
                            stale_results.chmod(0o777)
                            stale_env = env | {
                                "MOZAIC_LIVE_RESULT_PARENT": str(stale_results)
                            }
                            try:
                                _run(
                                    compose
                                    + [
                                        "--profile",
                                        "test",
                                        "run",
                                        "--rm",
                                        "worker-scrapy-live",
                                    ],
                                    env=stale_env,
                                    timeout=60,
                                    capture=True,
                                )
                            except RuntimeError as stale_error:
                                if "capability_expired_or_stale" not in str(
                                    stale_error
                                ):
                                    raise RuntimeError(
                                        "gateway restart did not invalidate the prior capability"
                                    ) from stale_error
                            else:
                                raise RuntimeError(
                                    "gateway restart allowed the prior capability"
                                )
                        if CASE_KIND == "pagination-cancel":
                            failed = coordinator.inspect(TENANT, run_id)
                            expected_state = "cancelled"
                        else:
                            failed = coordinator.fail_attempt(
                                lease,
                                FailureDisposition.PERMANENT,
                                (
                                    "controlled_redirect_denied"
                                    if CASE_KIND
                                    in {"redirect-denied", "redirect-budget"}
                                    else "controlled_response_failure"
                                ),
                                "fail-" + run_id,
                            )
                            expected_state = "failed"
                        if (
                            failed.state.value != expected_state
                            or failed.publication_receipt is not None
                        ):
                            raise RuntimeError(
                                "denied redirect did not fail BC04 without publication"
                            ) from error
                        if raw_fault in RAW_ARTIFACT_FAULT_DIAGNOSTICS:
                            raw_submission = operations.inspect(
                                TENANT, accepted_submissions[0].intent.submission_id
                            )
                            authoritative = operations.inspect_execution(
                                TENANT, accepted_submissions[0].intent.submission_id
                            )
                            if (
                                raw_submission.run_id != run_id
                                or authoritative.state.value != "failed"
                                or authoritative.publication_receipt is not None
                            ):
                                raise RuntimeError(
                                    "raw v4 failure is not reflected in authoritative BC13/BC04 state"
                                ) from error
                        if expected_m5_failure:
                            failed_submission = operations.inspect(
                                TENANT, intake_submission.intent.submission_id
                            )
                            if failed_submission.run_id != run_id:
                                raise RuntimeError(
                                    "failed M5 submission lost its original run correlation"
                                )
                            authoritative = operations.inspect_execution(
                                TENANT, intake_submission.intent.submission_id
                            )
                            if authoritative.state.value != "failed":
                                raise RuntimeError(
                                    "BC13 inspection did not reflect authoritative BC04 failure"
                                )
                            m5_failures.append(
                                {
                                    "input_id": failed_submission.intent.input_id,
                                    "submission_id": failed_submission.intent.submission_id,
                                    "run_id": run_id,
                                    "bc04_state": authoritative.state.value,
                                    "publication_receipt": failed.publication_receipt,
                                    "failure_diagnostic": diagnostic,
                                }
                            )
                            print(
                                "WORK_INTAKE_ACQUISITION_FAILURE_NO_PUBLICATION "
                                + json.dumps(m5_failures[-1], sort_keys=True)
                            )
                            continue
                        print(
                            (
                                "AUTHORIZED_CONTROLLED_LIVE_FAILURE_ACCEPTED "
                                if CASE_KIND in FAILURE_CASES
                                else "AUTHORIZED_CONTROLLED_LIVE_NEGATIVE_ACCEPTED "
                            )
                            + json.dumps(
                                {
                                    "run_id": run_id,
                                    "attempt_id": lease.attempt_id,
                                    "state": failed.state.value,
                                    "publication_receipt": failed.publication_receipt,
                                    "raw_fault": raw_fault,
                                    "submission_id": (
                                        accepted_submissions[0].intent.submission_id
                                        if raw_fault
                                        else None
                                    ),
                                    "authoritative_bc13_state": (
                                        authoritative.state.value
                                        if raw_fault in RAW_ARTIFACT_FAULT_DIAGNOSTICS
                                        else None
                                    ),
                                    "diagnostic": (
                                        diagnostic
                                        if CASE_KIND in FAILURE_CASES
                                        or raw_fault in RAW_ARTIFACT_FAULT_DIAGNOSTICS
                                        else "current_attempt_revoked"
                                        if CASE_KIND == "pagination-cancel"
                                        else CASE_KIND.replace("-", "_")
                                    ),
                                },
                                sort_keys=True,
                            )
                        )
                        return 0
                    else:
                        if expected_m5_failure:
                            _assert_malformed_response_failure(intake_input_id, None)
                        if CASE_KIND in {"redirect-denied", "redirect-budget"}:
                            raise RuntimeError("gateway unexpectedly allowed redirect")
                        if raw_fault in RAW_ARTIFACT_FAULT_DIAGNOSTICS:
                            raise RuntimeError(
                                f"raw v4 fault unexpectedly completed successfully: {raw_fault}"
                            )
                    readiness_capacity_exhausted = False
                    if args.readiness_conformance:
                        status, capacity_report = _readiness_cli(
                            env, release_id=release_id
                        )
                        checks = capacity_report.get("checks")
                        capacity_check = (
                            checks.get("gateway_capacity")
                            if isinstance(checks, dict)
                            else None
                        )
                        if (
                            status != 1
                            or capacity_report.get("state") != "not_ready"
                            or not isinstance(capacity_check, dict)
                            or capacity_check.get("state") != "blocked"
                            or "exhausted" not in str(capacity_check.get("detail", ""))
                        ):
                            raise RuntimeError(
                                "Gateway full active entry capacity was not reported blocked: "
                                + json.dumps(capacity_report, sort_keys=True)
                            )
                        readiness_capacity_exhausted = True

                    result_dir = Path(env["MOZAIC_LIVE_RESULT_PARENT"]) / "result"

                    def verify_result(
                        directory: Path, tenant: str = TENANT, run: str = run_id
                    ):
                        return importer.verify_live_result(
                            tenant,
                            run,
                            result_dir=directory,
                            gateway_evidence_url=f"http://127.0.0.1:{gateway_port}",
                            gateway_evidence_token=evidence_token,
                            build_root=build_dir,
                            max_response_bytes=int(policy["max_response_bytes"]),
                        )

                    for test_name, overrides in (
                        ("stale-run", {"run": str(uuid.uuid4())}),
                        ("cross-tenant", {"tenant": "tenant-not-authorized"}),
                    ):
                        try:
                            verify_result(
                                result_dir,
                                tenant=overrides.get("tenant", TENANT),
                                run=overrides.get("run", run_id),
                            )
                        except FixtureImportError:
                            pass
                        else:
                            raise RuntimeError(
                                f"live evidence importer accepted {test_name}"
                            )
                    unknown_bundle = root / ("unknown-fetch-result-" + run_id)
                    shutil.copytree(result_dir, unknown_bundle)
                    unknown_rows = [
                        json.loads(line)
                        for line in (unknown_bundle / "fetch-evidence.jsonl")
                        .read_text()
                        .splitlines()
                    ]
                    unknown_rows[0]["fetch_id"] = "0" * 32
                    (unknown_bundle / "fetch-evidence.jsonl").write_text(
                        "".join(
                            json.dumps(row, separators=(",", ":")) + "\n"
                            for row in unknown_rows
                        )
                    )
                    try:
                        verify_result(unknown_bundle)
                    except FixtureImportError:
                        pass
                    else:
                        raise RuntimeError("live importer accepted an unknown fetch id")
                    corrupt_bundle = root / ("corrupt-result-" + run_id)
                    shutil.copytree(result_dir, corrupt_bundle)
                    evidence_rows = [
                        json.loads(line)
                        for line in (corrupt_bundle / "fetch-evidence.jsonl")
                        .read_text()
                        .splitlines()
                    ]
                    evidence_rows[0]["body_sha256"] = "0" * 64
                    (corrupt_bundle / "fetch-evidence.jsonl").write_text(
                        json.dumps(evidence_rows[0], separators=(",", ":")) + "\n"
                    )
                    try:
                        verify_result(corrupt_bundle)
                    except FixtureImportError:
                        pass
                    else:
                        raise RuntimeError(
                            "live importer accepted divergent worker evidence"
                        )
                    verified = verify_result(result_dir)
                    expected_records: list[dict[str, object]] = []
                    actual_records: list[dict[str, object]] = []
                    if CASE_KIND in RAW_ARTIFACT_CASES:
                        expected_size, expected_digest = _expected_artifact_identity()
                        if (
                            not verified.artifact_only
                            or verified.records
                            or len(verified.pages) != 1
                            or verified.pages[0].url
                            != "https://api.fixture.test" + SOURCE_PATH
                            or verified.pages[0].media_type
                            != RAW_ARTIFACT_MEDIA[CASE_KIND]
                            or verified.pages[0].acquired_size != expected_size
                            or verified.pages[0].digest != expected_digest
                            or verified.pages[0].body_representation
                            != "decoded-http-entity"
                        ):
                            raise RuntimeError(
                                "raw artifact differs from independent controlled source bytes"
                            )
                    else:
                        expected_records = [
                            json.loads(line)
                            for line in expected_records_path.read_text(
                                encoding="utf-8"
                            ).splitlines()
                            if line
                        ]
                        actual_records = [
                            {
                                key: value
                                for key, value in record.items()
                                if key != "_provenance"
                            }
                            for record in verified.records
                        ]
                        if actual_records != expected_records:
                            raise RuntimeError(
                                "live acquisition differs from independent test oracle"
                            )
                    if intake_submission is not None:
                        expected_target = (
                            "https://api.fixture.test" + SOURCE_PATH
                            if CASE_KIND in RAW_ARTIFACT_CASES
                            else "https://api.fixture.test/v1/items?limit="
                            + str(parameter_value)
                        )
                        if (
                            len(verified.pages) != 1
                            or verified.pages[0].url != expected_target
                        ):
                            raise RuntimeError(
                                "gateway FetchEvidence target differs from the BC13 parameter binding"
                            )
                        if CASE_KIND not in RAW_ARTIFACT_CASES and any(
                            record.get("_provenance", {}).get("source_url")
                            != expected_target
                            for record in verified.records
                        ):
                            raise RuntimeError(
                                "record provenance differs from the authorized input target"
                            )
                    if CASE_KIND in {"pagination", "pagination-planned"} and tuple(
                        urlsplit(page.url).path for page in verified.pages
                    ) != tuple(SOURCE_PATHS):
                        raise RuntimeError(
                            "controlled live page sequence differs from its oracle"
                        )
                    producer = ProducerIdentity(
                        str(manifest["bot_id"]),
                        "collector-live-v1",
                        "collector.scrapy-live-http",
                        str(manifest["backend_version"]),
                        release_id,
                        build_digest,
                    )
                    import_arguments = {
                        "bundle": verified,
                        "producer": producer,
                        "retention_policy_ref": str(
                            policy["evidence_retention_policy_ref"]
                        ),
                    }
                    if CASE_KIND not in RAW_ARTIFACT_CASES:
                        import_arguments.update(
                            {
                                "payload_contract": contract,
                                "artifact_representation": "decoded_http_entity",
                                "artifact_title": "Controlled live "
                                + CASE_KIND.upper()
                                + " HTTP entity",
                                "artifact_role": "acquired-source-response",
                            }
                        )
                    importer_app = (
                        _ImportInterruptionProxy(
                            app,
                            "custody-before-stage"
                            if CASE_KIND == "custody-interruption"
                            else "partial-stage",
                        )
                        if CASE_KIND
                        in {"custody-interruption", "partial-stage-interruption"}
                        else app
                    )
                    try:
                        output_set_id, manifest_digest = (
                            TrustedAcquisitionApplication(
                                repo,
                                importer_app,
                                ArtifactCustodyHTTPClient(
                                    os.environ["ARTIFACT_CUSTODY_HTTP_URL"],
                                    os.environ["ARTIFACT_CUSTODY_LOCAL_TOKEN"],
                                ),
                            ).import_verified_artifact_result(
                                TENANT, run_id, **import_arguments
                            )
                            if CASE_KIND in RAW_ARTIFACT_CASES
                            else TrustedAcquisitionApplication(
                                repo,
                                importer_app,
                                ArtifactCustodyHTTPClient(
                                    os.environ["ARTIFACT_CUSTODY_HTTP_URL"],
                                    os.environ["ARTIFACT_CUSTODY_LOCAL_TOKEN"],
                                ),
                            ).import_verified_result(TENANT, run_id, **import_arguments)
                        )
                    except _InjectedImportInterruption:
                        if CASE_KIND not in {
                            "custody-interruption",
                            "partial-stage-interruption",
                        }:
                            raise
                        custodied: list[str] = []
                        for page in verified.pages:
                            artifact_id = stable_identifier(
                                "artifact-",
                                {
                                    "tenant": TENANT,
                                    "run": run_id,
                                    "attempt": lease.attempt_id,
                                    "url": page.url,
                                    "page": page.evidence_ref,
                                    "digest": page.digest,
                                },
                            )
                            stored = artifact_request(TENANT, artifact_id)
                            if hashlib.sha256(
                                stored
                            ).hexdigest() != page.digest.removeprefix("sha256:"):
                                raise RuntimeError(
                                    "BC06 recovery artifact bytes diverged"
                                )
                            custodied.append(artifact_id)
                        visible_outputs = ()
                        incomplete_set = (
                            importer_app.output_set_id
                            if CASE_KIND == "partial-stage-interruption"
                            else None
                        )
                        if incomplete_set is not None:
                            visible_outputs = app.read_published_outputs(
                                TENANT, incomplete_set, limit=10
                            ).outputs
                        failed = coordinator.fail_attempt(
                            lease,
                            FailureDisposition.PERMANENT,
                            "controlled_import_interrupted",
                            "fail-import-" + run_id,
                        )
                        if (
                            failed.state.value != "failed"
                            or failed.publication_receipt is not None
                            or visible_outputs
                        ):
                            raise RuntimeError(
                                "interrupted live import exposed output or terminal success"
                            )
                        retained_snapshot = _gateway_resource_snapshot(
                            gateway_port, evidence_token
                        )
                        retained_body_bytes = sum(
                            page.acquired_size for page in verified.pages
                        )
                        if (
                            resource_start_snapshot is None
                            or retained_snapshot["spool_bytes_used"]
                            - resource_start_snapshot["spool_bytes_used"]
                            < retained_body_bytes
                        ):
                            raise RuntimeError(
                                "pending or partial import released required Gateway body bytes"
                            )
                        print(
                            "AUTHORIZED_CONTROLLED_LIVE_IMPORT_INTERRUPTION "
                            + json.dumps(
                                {
                                    "run_id": run_id,
                                    "attempt_id": lease.attempt_id,
                                    "state": failed.state.value,
                                    "custodied_artifact_ids": custodied,
                                    "output_set_id": incomplete_set,
                                    "staged_outputs": importer_app.staged,
                                    "published_outputs_visible": len(visible_outputs),
                                    "publication_receipt": failed.publication_receipt,
                                    "gateway_body_bytes_retained": retained_body_bytes,
                                    "gateway_spool_bytes_after": retained_snapshot[
                                        "spool_bytes_used"
                                    ],
                                },
                                sort_keys=True,
                            )
                        )
                        verified.cleanup()
                        return 0
                    if CASE_KIND in RAW_ARTIFACT_CASES:
                        replay_set_id, replay_manifest_digest = (
                            importer.import_verified_artifact_result(
                                TENANT, run_id, **import_arguments
                            )
                        )
                    else:
                        replay_set_id, replay_manifest_digest = (
                            importer.import_verified_result(
                                TENANT, run_id, **import_arguments
                            )
                        )
                    if (replay_set_id, replay_manifest_digest) != (
                        output_set_id,
                        manifest_digest,
                    ):
                        raise RuntimeError(
                            "live result replay changed OutputSet identity or manifest"
                        )
                    # Keep the verified spool through the idempotent import
                    # replay; downstream staging and publication use only the
                    # independently verified BC06 reference from this point.
                    verified.cleanup()
                    before_replay = app.inspect_output_set(TENANT, output_set_id)
                    after_replay = app.inspect_output_set(TENANT, replay_set_id)
                    if before_replay is None or after_replay is None:
                        raise RuntimeError("live replay OutputSet disappeared")
                    durable_membership_before = (
                        before_replay.state.value,
                        before_replay.member_count,
                        before_replay.encoded_output_bytes,
                        before_replay.artifact_reference_count,
                        before_replay.custody_reference_count,
                        before_replay.manifest_digest,
                    )
                    durable_membership_after = (
                        after_replay.state.value,
                        after_replay.member_count,
                        after_replay.encoded_output_bytes,
                        after_replay.artifact_reference_count,
                        after_replay.custody_reference_count,
                        after_replay.manifest_digest,
                    )
                    if (
                        durable_membership_before != durable_membership_after
                        or after_replay.state.value != "sealed"
                        or after_replay.member_count
                        != (
                            1
                            if CASE_KIND in RAW_ARTIFACT_CASES
                            else len(verified.records)
                        )
                        or after_replay.artifact_reference_count
                        != (
                            1
                            if CASE_KIND in RAW_ARTIFACT_CASES
                            else len(verified.records)
                        )
                        or after_replay.custody_reference_count
                        != (
                            1
                            if CASE_KIND in RAW_ARTIFACT_CASES
                            else len(verified.records)
                        )
                        or after_replay.manifest_digest != manifest_digest
                    ):
                        raise RuntimeError(
                            "live replay changed durable OutputSet membership or custody references"
                        )
                    try:
                        reservation, published_receipt = importer.finalize_output_set(
                            lease, output_set_id, manifest_digest
                        )
                    except TimeoutError:
                        if not publication_ack_loss:
                            raise
                        pending = coordinator.inspect(TENANT, run_id)
                        if (
                            pending.reservation is None
                            or pending.state.value != "finalization_pending"
                        ):
                            raise RuntimeError(
                                "lost acknowledgment did not preserve BC04 reservation"
                            )
                        bc05_receipt = publisher.get_publication_receipt(
                            TENANT, output_set_id
                        )
                        if bc05_receipt is None:
                            raise RuntimeError(
                                "BC05 did not commit before simulated acknowledgment loss"
                            )
                        reservation = pending.reservation
                        recovery_coordinator = DurableExecutionCoordinator(
                            repo,
                            publisher,
                            Ed25519PublicationGrantSigner(
                                grant_seed, key_id=grant_key_id
                            ),
                            lease_seconds=120,
                            live_authority=authority,
                            execution_capability_signer=cap_signer,
                            execution_capability_verifier=cap_signer,
                        )
                        recovery_importer = TrustedAcquisitionApplication(
                            repo,
                            app,
                            ArtifactCustodyHTTPClient(
                                os.environ["ARTIFACT_CUSTODY_HTTP_URL"],
                                os.environ["ARTIFACT_CUSTODY_LOCAL_TOKEN"],
                            ),
                            finalization=recovery_coordinator,
                        )
                        final = recovery_importer.reconcile_finalization(TENANT, run_id)
                        published_receipt = final.publication_receipt
                        if published_receipt != bc05_receipt:
                            raise RuntimeError(
                                "BC04 reconciliation receipt differs from durable BC05 receipt"
                            )
                    final = coordinator.inspect(TENANT, run_id)
                    if (
                        final.state.value != "succeeded"
                        or final.publication_receipt is None
                    ):
                        raise RuntimeError(
                            "BC04 did not record successful authorized publication"
                        )
                    if final.publication_receipt != published_receipt:
                        raise RuntimeError(
                            "BC04 durable receipt differs from BC05 publication response"
                        )
                    durable_bc05_receipt = publisher.get_publication_receipt(
                        TENANT, output_set_id
                    )
                    if durable_bc05_receipt != final.publication_receipt:
                        raise RuntimeError(
                            "independent BC05 receipt differs from BC04 terminal receipt"
                        )
                    if CASE_KIND in RAW_ARTIFACT_CASES:
                        page = app.read_published_outputs(
                            TENANT, output_set_id, limit=10
                        )
                        if (
                            len(page.outputs) != 1
                            or page.outputs[0].output_type != "artifact"
                            or len(page.outputs[0].artifact_items) != 1
                        ):
                            raise RuntimeError(
                                "BC05 did not independently expose one ArtifactOutput"
                            )
                        artifact_ref = page.outputs[0].artifact_items[0].artifact
                        stored_size, stored_digest = artifact_request_identity(
                            TENANT, artifact_ref.artifact_id
                        )
                        expected_size, expected_digest = _expected_artifact_identity()
                        if (
                            stored_digest != expected_digest
                            or artifact_ref.digest != stored_digest
                            or artifact_ref.size_bytes != stored_size
                            or artifact_ref.media_type != RAW_ARTIFACT_MEDIA[CASE_KIND]
                            or page.outputs[0].binding.execution.run_id != run_id
                        ):
                            raise RuntimeError(
                                "independent BC05/BC06 artifact retrieval differs from gateway evidence"
                            )
                        artifacts = [artifact_ref.artifact_id]
                        artifact_digests = [artifact_ref.digest]
                        output_ids = [page.outputs[0].identity.output_id]
                        observation_ids = [page.outputs[0].identity.observation_id]
                        if raw_fault == "ack-loss":
                            print(
                                "RAW_V4_PUBLICATION_ACK_LOSS_RECONCILED "
                                + json.dumps(
                                    {
                                        "tenant_id": TENANT,
                                        "submission_id": accepted_submissions[
                                            0
                                        ].intent.submission_id,
                                        "run_id": run_id,
                                        "attempt_id": lease.attempt_id,
                                        "output_set_id": output_set_id,
                                        "manifest_digest": manifest_digest,
                                        "publication_receipt": final.publication_receipt,
                                        "artifact_ref": {
                                            "artifact_id": artifact_ref.artifact_id,
                                            "size_bytes": artifact_ref.size_bytes,
                                            "digest": artifact_ref.digest,
                                            "media_type": artifact_ref.media_type,
                                        },
                                        "output_id": output_ids[0],
                                        "observation_id": observation_ids[0],
                                        "independent_bytes_verified": True,
                                        "fresh_coordinator": True,
                                        "deterministic_ack_loss_injection": True,
                                    },
                                    sort_keys=True,
                                )
                            )
                    else:
                        (
                            artifacts,
                            artifact_digests,
                            output_ids,
                            observation_ids,
                        ) = _verify_outputs(
                            TENANT,
                            run_id,
                            output_set_id,
                            len(verified.records),
                            contract,
                            expected_payloads=expected_records,
                        )
                    release_evidence = _release_published_gateway_evidence(
                        importer=importer,
                        app=app,
                        gateway_port=gateway_port,
                        import_token=evidence_token,
                        release_token=evidence_release_token,
                        tenant_id=TENANT,
                        run_id=run_id,
                        bundle=verified,
                    )
                    replay_after_release = (
                        importer.import_verified_artifact_result(
                            TENANT,
                            run_id,
                            bundle=verified,
                            producer=producer,
                            retention_policy_ref=str(
                                policy["evidence_retention_policy_ref"]
                            ),
                        )
                        if CASE_KIND in RAW_ARTIFACT_CASES
                        else importer.import_verified_result(
                            TENANT,
                            run_id,
                            bundle=verified,
                            payload_contract=contract,
                            producer=producer,
                        )
                    )
                    if replay_after_release != (output_set_id, manifest_digest):
                        raise RuntimeError(
                            "completed-result replay changed after safe Gateway body release"
                        )
                    print(
                        "GATEWAY_EVIDENCE_BODY_RELEASED "
                        + json.dumps(
                            {
                                "tenant_id": TENANT,
                                "run_id": run_id,
                                "attempt_id": lease.attempt_id,
                                "output_set_id": output_set_id,
                                **release_evidence,
                                "provenance_retained": True,
                                "completed_result_replay_after_release": True,
                            },
                            sort_keys=True,
                        )
                    )
                    evidence_ids = [page.evidence_ref for page in verified.pages]
                    correlation: dict[str, object] = {}
                    if intake_submission is not None:
                        stored_submission = operations.inspect(
                            TENANT, intake_submission.intent.submission_id
                        )
                        authoritative_outcome = operations.inspect_execution(
                            TENANT, intake_submission.intent.submission_id
                        )
                        if (
                            stored_submission.run_id != run_id
                            or stored_submission.intent.input_id
                            != intake_submission.intent.input_id
                            or authoritative_outcome.state.value != "succeeded"
                            or authoritative_outcome.intent.run_id != run_id
                        ):
                            raise RuntimeError(
                                "BC13 submission does not resolve its authoritative BC04 outcome"
                            )
                        correlation = {
                            "input_id": stored_submission.intent.input_id,
                            "submission_id": stored_submission.intent.submission_id,
                            "submission_parameter_digest": stored_submission.intent.parameters_digest,
                            "authorized_request_target": verified.pages[0].url,
                        }
                        m5_observations.append(
                            {
                                **correlation,
                                "run_id": run_id,
                                "output_set_id": output_set_id,
                                "publication_receipt": final.publication_receipt,
                                "artifact_ids": artifacts,
                                "artifact_digests": artifact_digests,
                                "output_ids": output_ids,
                                "observation_ids": observation_ids,
                                "record_content": actual_records,
                            }
                        )
                    print(
                        "AUTHORIZED_CONTROLLED_LIVE_"
                        + CASE_KIND.upper()
                        + "_ACCEPTED "
                        + json.dumps(
                            {
                                "run_id": run_id,
                                "attempt_id": lease.attempt_id,
                                "generation": lease.generation,
                                "build_id": manifest["build_id"],
                                "build_manifest_digest": build_digest,
                                "runtime_image_digest": runtime_digest,
                                "release_id": release_id,
                                **correlation,
                                **(
                                    {
                                        "payload_contract": {
                                            "contract_id": contract.contract_id,
                                            "version": contract.version,
                                            "digest": contract.digest,
                                        }
                                    }
                                    if contract is not None
                                    else {
                                        "output_contract": manifest.get(
                                            "output_contract"
                                        )
                                    }
                                ),
                                "fetch_ids": evidence_ids,
                                "redirect_counts": [
                                    page.redirect_count for page in verified.pages
                                ],
                                "artifact_ids": artifacts,
                                "artifact_digests": artifact_digests,
                                "output_set_id": output_set_id,
                                "manifest_digest": manifest_digest,
                                "reservation_id": reservation.reservation_id,
                                "publication_receipt": final.publication_receipt,
                                "records": len(verified.records),
                                "state": final.state.value,
                                **(
                                    {
                                        "gateway_resource_snapshot": _gateway_resource_snapshot(
                                            gateway_port, evidence_token
                                        ),
                                        "gateway_resource_start_snapshot": resource_start_snapshot,
                                    }
                                    if CASE_KIND in RAW_ARTIFACT_CASES
                                    and raw_fault is None
                                    else {}
                                ),
                            },
                            sort_keys=True,
                        )
                    )
                finally:
                    api_server.shutdown()
                    api_server.server_close()
                    _run(compose + ["down", "--remove-orphans"], env=env, timeout=90)
            if CASE_KIND == "raw-json":
                if (
                    len(m5_observations) != 2
                    or m5_observations[0]["submission_id"]
                    == m5_observations[1]["submission_id"]
                    or m5_observations[0]["run_id"] == m5_observations[1]["run_id"]
                    or m5_observations[0]["output_set_id"]
                    == m5_observations[1]["output_set_id"]
                    or m5_observations[0]["observation_ids"]
                    == m5_observations[1]["observation_ids"]
                    or m5_observations[0]["artifact_digests"]
                    != m5_observations[1]["artifact_digests"]
                ):
                    raise RuntimeError(
                        "intentional raw reacquisition did not preserve distinct observations"
                    )
                for observation in m5_observations:
                    page = app.read_published_outputs(
                        TENANT, observation["output_set_id"], limit=10
                    )
                    if (
                        len(page.outputs) != 1
                        or page.outputs[0].output_type != "artifact"
                        or page.outputs[0].identity.observation_id
                        != observation["observation_ids"][0]
                    ):
                        raise RuntimeError(
                            "published raw observation changed after intentional reacquisition"
                        )
                print(
                    "RAW_ARTIFACT_INTENTIONAL_REACQUISITION_ACCEPTED "
                    + json.dumps(
                        {
                            "same_logical_input": True,
                            "distinct_submissions": [
                                item["submission_id"] for item in m5_observations
                            ],
                            "distinct_runs": [
                                item["run_id"] for item in m5_observations
                            ],
                            "distinct_output_sets": [
                                item["output_set_id"] for item in m5_observations
                            ],
                            "same_content_digest": m5_observations[0][
                                "artifact_digests"
                            ][0],
                            "previous_output_immutable": True,
                        },
                        sort_keys=True,
                    )
                )
            if args.readiness_conformance:
                from acquisition_lifecycle_acceptance_support import active_lifecycle

                active_lifecycle().revoke_release(
                    release_id, actor_id="controlled-test-operator"
                )
                revoked_status, revoked_report = _readiness_cli(
                    env, release_id=release_id
                )
                revoked_checks = revoked_report.get("checks")
                revoked_check = (
                    revoked_checks.get("requested_release")
                    if isinstance(revoked_checks, dict)
                    else None
                )
                if (
                    revoked_status != 1
                    or revoked_report.get("state") != "not_ready"
                    or not isinstance(revoked_check, dict)
                    or revoked_check.get("state") != "blocked"
                ):
                    raise RuntimeError(
                        "revoked release did not block acquisition preflight"
                    )
                readiness_observation["negative"].append(
                    {
                        "case": "release-revoked",
                        "check": "requested_release",
                        "detail": revoked_check,
                    }
                )
                print(
                    "ACQUISITION_PREFLIGHT_ACCEPTED "
                    + json.dumps(
                        {
                            "valid": readiness_observation["valid"],
                            "negative": readiness_observation["negative"],
                            "gateway_capacity_exhausted": readiness_capacity_exhausted,
                        },
                        sort_keys=True,
                    )
                )
            if CASE_KIND == "work-intake":
                revoked_pending = operations.submit(
                    logical_input=LogicalInput(
                        TENANT,
                        "input-revocation-check",
                        SOURCE_ID,
                        REVISION_ID,
                        input_reference,
                    ),
                    idempotency_scope="controlled-m5-acceptance",
                    idempotency_key="revocation-check-" + release_id,
                    release_id=release_id,
                    parameters={"limit": 1},
                )
                lifecycle.revoke_release(
                    release_id, actor_id="controlled-test-operator"
                )
                lifecycle.publish_authority_snapshot()
                revoked_result = operations.dispatch_pending(
                    worker_id="controlled-m5-after-revocation",
                    limit=1,
                    tenant_id=TENANT,
                )
                revoked_submission = operations.inspect(
                    TENANT, revoked_pending.intent.submission_id
                )
                if (
                    len(revoked_result) != 1
                    or revoked_submission.state.value != "rejected"
                    or revoked_submission.run_id is not None
                    or revoked_submission.diagnostic_code != "release_revoked"
                    or repo.get_by_idempotency(
                        TENANT, revoked_pending.intent.dispatch_operation_id
                    )
                    is not None
                ):
                    raise RuntimeError(
                        "effective release revocation did not reject new BC13 admission"
                    )
                input_a = next(
                    item for item in m5_observations if item["input_id"] == "input-A"
                )
                (
                    artifacts_after_revocation,
                    digests_after_revocation,
                    _output_ids_after_revocation,
                    _observation_ids_after_revocation,
                ) = _verify_outputs(
                    TENANT,
                    str(input_a["run_id"]),
                    str(input_a["output_set_id"]),
                    1,
                    contract,
                    expected_payloads=[
                        {
                            "id": "parameter-1",
                            "quantity": 1,
                            "unit_price": "1.25",
                            "enabled": True,
                        }
                    ],
                )
                if not artifacts_after_revocation or not digests_after_revocation:
                    raise RuntimeError(
                        "previously published output became inaccessible after release revocation"
                    )
                print(
                    "WORK_INTAKE_REVOCATION_ACCEPTED "
                    + json.dumps(
                        {
                            "new_submission_state": revoked_submission.state.value,
                            "new_run_created": False,
                            "authority_generation": repo.authority_snapshot_head(
                                AUTHORITY_ID
                            )[0],
                            "previous_publication_still_readable": True,
                        },
                        sort_keys=True,
                    )
                )
                if (
                    len(m5_observations) != 4
                    or len(m5_failures) != 1
                    or len({item["input_id"] for item in m5_observations}) != 3
                    or len({item["submission_id"] for item in m5_observations}) != 4
                    or len(
                        {
                            item["submission_parameter_digest"]
                            for item in m5_observations
                        }
                    )
                    != 3
                    or len({item["run_id"] for item in m5_observations}) != 4
                    or len({item["output_set_id"] for item in m5_observations}) != 4
                    or len(
                        {
                            output_id
                            for item in m5_observations
                            for output_id in item["output_ids"]
                        }
                    )
                    != 4
                    or len(
                        {
                            observation_id
                            for item in m5_observations
                            for observation_id in item["observation_ids"]
                        }
                    )
                    != 4
                ):
                    raise RuntimeError(
                        "M5 acceptance did not preserve three distinct Input-to-output identities"
                    )
                input_a_observations = [
                    item for item in m5_observations if item["input_id"] == "input-A"
                ]
                if (
                    len(input_a_observations) != 2
                    or input_a_observations[0]["submission_id"]
                    == input_a_observations[1]["submission_id"]
                    or input_a_observations[0]["run_id"]
                    == input_a_observations[1]["run_id"]
                    or input_a_observations[0]["output_set_id"]
                    == input_a_observations[1]["output_set_id"]
                ):
                    raise RuntimeError(
                        "intentional reacquisition did not create distinct submission, run and OutputSet identities"
                    )
                print(
                    "WORK_INTAKE_INTENTIONAL_REACQUISITION "
                    + json.dumps(input_a_observations, sort_keys=True)
                )
                print(
                    "WORK_INTAKE_THREE_INPUTS_CORRELATED "
                    + json.dumps(m5_observations, sort_keys=True)
                )

    if os.environ.get("MOZAIC_LIFECYCLE_ACCEPTANCE") == "1":
        from acquisition_lifecycle_acceptance_support import (
            revoke_and_verify_admission_denial,
        )

        print(
            "M4_RELEASE_REVOCATION_ACCEPTED "
            + json.dumps(revoke_and_verify_admission_denial(), sort_keys=True)
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
