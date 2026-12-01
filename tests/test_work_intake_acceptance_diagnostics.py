from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tooling"))

from run_authorized_live_json import (
    _assert_malformed_response_failure,
    _diagnostic_has_code,
    _is_malformed_response_input,
    _worker_failure_diagnostic,
)


def _status_record(diagnostic: str) -> str:
    return json.dumps({"diagnostic": diagnostic, "state": "failed"}) + "\n"


def _wrapped_failure(stdout: str, stderr: str = "<empty>") -> RuntimeError:
    return RuntimeError(
        "command failed (1): docker compose run --rm worker-scrapy-live\n"
        "compiled Scrapy live BotBuild failed "
        "(stage=bot-execution, exit_code=1): "
        f"stdout_tail={stdout!r} stderr_tail={stderr!r}"
    )


class WorkIntakeAcceptanceDiagnosticTests(unittest.TestCase):
    def test_failure_record_parses_bounded_stdout_tail_with_stderr_suffix(self):
        error = _wrapped_failure(
            _status_record(
                "[JSON_DOCUMENT_INVALID] Expecting value: line 1 column 11 (char 10)"
            )
        )

        self.assertEqual(
            _worker_failure_diagnostic(error),
            "[JSON_DOCUMENT_INVALID] Expecting value: line 1 column 11 (char 10)",
        )

    def test_failure_record_parses_updated_format_with_nonempty_stderr_tail(self):
        error = _wrapped_failure(
            _status_record("[JSON_DOCUMENT_INVALID] parser detail"),
            "captured stderr with 'quoted text'",
        )

        self.assertEqual(
            _worker_failure_diagnostic(error),
            "[JSON_DOCUMENT_INVALID] parser detail",
        )

    def test_failure_record_parses_status_json_with_single_quoted_parser_detail(self):
        diagnostic = (
            "[GATEWAY_EVIDENCE_INVALID] gateway evidence metadata differs: "
            "size=45; digest_match=True; fetch_id_present=True; "
            "evidence_ref_present=True; media_type='text/plain'; "
            "allowed=['application/pdf']"
        )
        error = _wrapped_failure(_status_record(diagnostic))

        self.assertEqual(_worker_failure_diagnostic(error), diagnostic)

    def test_failure_record_parses_status_json_with_trailing_wrapper_output(self):
        diagnostic = "[GATEWAY_EVIDENCE_INVALID] media type rejected"
        error = _wrapped_failure(_status_record(diagnostic))
        error.args = (f"{error.args[0]}\r\nwrapper cleanup detail",)

        self.assertEqual(_worker_failure_diagnostic(error), diagnostic)

    def test_failure_record_keeps_legacy_unwrapped_stdout_compatibility(self):
        error = RuntimeError(
            "compiled Scrapy live BotBuild failed: "
            + _status_record("[JSON_DOCUMENT_INVALID] legacy parser detail")
        )

        self.assertEqual(
            _worker_failure_diagnostic(error),
            "[JSON_DOCUMENT_INVALID] legacy parser detail",
        )

    def test_failure_record_rejects_unrecognized_trailing_text(self):
        error = _wrapped_failure(
            _status_record("[JSON_DOCUMENT_INVALID] parser detail").rstrip()
            + " garbage"
        )

        self.assertIsNone(_worker_failure_diagnostic(error))

    def test_failure_record_rejects_malformed_status_json(self):
        error = _wrapped_failure('{"diagnostic": "[JSON_DOCUMENT_INVALID]')

        self.assertIsNone(_worker_failure_diagnostic(error))

    def test_malformed_input_requires_the_stable_code_not_parser_wording(self):
        for detail in (
            "Expecting value: line 1 column 11 (char 10)",
            "Unterminated array at position 10",
        ):
            with self.subTest(detail=detail):
                diagnostic = f"[JSON_DOCUMENT_INVALID] {detail}"
                accepted = _assert_malformed_response_failure(
                    "input-D", _wrapped_failure(_status_record(diagnostic))
                )
                self.assertEqual(accepted, diagnostic)

    def test_malformed_input_rejects_an_unrelated_failure_code(self):
        error = _wrapped_failure(_status_record("[GATEWAY_FAILURE] request denied"))

        with self.assertRaisesRegex(
            RuntimeError, "did not report JSON_DOCUMENT_INVALID"
        ):
            _assert_malformed_response_failure("input-D", error)

    def test_malformed_input_rejects_missing_or_unclassified_diagnostic(self):
        for stdout in (
            json.dumps({"state": "failed"}) + "\n",
            json.dumps({"diagnostic": "JSON document invalid", "state": "failed"})
            + "\n",
        ):
            with self.subTest(stdout=stdout):
                error = _wrapped_failure(stdout)
                with self.assertRaisesRegex(
                    RuntimeError, "did not report JSON_DOCUMENT_INVALID"
                ):
                    _assert_malformed_response_failure("input-D", error)

    def test_malformed_input_rejects_unexpected_success(self):
        with self.assertRaisesRegex(
            RuntimeError, "unexpectedly completed successfully"
        ):
            _assert_malformed_response_failure("input-D", None)

    def test_malformed_fixture_binding_is_limited_to_input_d(self):
        self.assertTrue(_is_malformed_response_input("work-intake", "input-D"))
        for input_id in (None, "input-A", "input-B", "input-C", "input-X"):
            with self.subTest(input_id=input_id):
                self.assertFalse(_is_malformed_response_input("work-intake", input_id))
                self.assertIsNone(_assert_malformed_response_failure(input_id, None))
        self.assertFalse(_is_malformed_response_input("json-work-intake", "input-D"))

    def test_other_diagnostic_codes_do_not_match_malformed_code(self):
        self.assertFalse(
            _diagnostic_has_code(
                "[GATEWAY_FAILURE] status 403", "JSON_DOCUMENT_INVALID"
            )
        )
        self.assertFalse(
            _diagnostic_has_code(
                "prefix [JSON_DOCUMENT_INVALID]", "JSON_DOCUMENT_INVALID"
            )
        )
        self.assertTrue(
            _diagnostic_has_code(
                "[JSON_DOCUMENT_INVALID] parser detail", "JSON_DOCUMENT_INVALID"
            )
        )


if __name__ == "__main__":
    unittest.main()
