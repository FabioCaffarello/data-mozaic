from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from tooling.scrapy_live_gateway_smoke import _execute_build


class ScrapyLiveGatewaySmokeTests(unittest.TestCase):
    def test_nonzero_bot_exit_reports_stage_code_and_empty_streams(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            build = root / "build"
            build.mkdir()
            result = subprocess.CompletedProcess(
                args=["python", "bot.py"], returncode=1, stdout="", stderr=""
            )

            with (
                patch(
                    "tooling.scrapy_live_gateway_smoke.subprocess.run",
                    return_value=result,
                ),
                self.assertRaises(SystemExit) as raised,
            ):
                _execute_build(build, root / "result")

        self.assertEqual(
            str(raised.exception),
            "compiled Scrapy live BotBuild failed "
            "(stage=bot-execution, exit_code=1): "
            "stdout_tail='<empty>' stderr_tail='<empty>'",
        )

    def test_nonzero_bot_exit_distinguishes_uncaptured_and_empty_streams(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            build = root / "build"
            build.mkdir()
            result = subprocess.CompletedProcess(
                args=["python", "bot.py"], returncode=1, stdout=None, stderr=""
            )

            with (
                patch(
                    "tooling.scrapy_live_gateway_smoke.subprocess.run",
                    return_value=result,
                ),
                self.assertRaises(SystemExit) as raised,
            ):
                _execute_build(build, root / "result")

        self.assertEqual(
            str(raised.exception),
            "compiled Scrapy live BotBuild failed "
            "(stage=bot-execution, exit_code=1): "
            "stdout_tail='<not captured>' stderr_tail='<empty>'",
        )

    def test_nonzero_bot_exit_distinguishes_empty_and_uncaptured_streams(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            build = root / "build"
            build.mkdir()
            result = subprocess.CompletedProcess(
                args=["python", "bot.py"], returncode=1, stdout="", stderr=None
            )

            with (
                patch(
                    "tooling.scrapy_live_gateway_smoke.subprocess.run",
                    return_value=result,
                ),
                self.assertRaises(SystemExit) as raised,
            ):
                _execute_build(build, root / "result")

        self.assertEqual(
            str(raised.exception),
            "compiled Scrapy live BotBuild failed "
            "(stage=bot-execution, exit_code=1): "
            "stdout_tail='<empty>' stderr_tail='<not captured>'",
        )

    def test_nonzero_bot_exit_keeps_only_bounded_stream_tails(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            build = root / "build"
            build.mkdir()
            result = subprocess.CompletedProcess(
                args=["python", "bot.py"],
                returncode=23,
                stdout="o" * 1200,
                stderr="e" * 1200,
            )

            with (
                patch(
                    "tooling.scrapy_live_gateway_smoke.subprocess.run",
                    return_value=result,
                ),
                self.assertRaises(SystemExit) as raised,
            ):
                _execute_build(build, root / "result")

        message = str(raised.exception)
        self.assertIn("exit_code=23", message)
        self.assertIn("stdout_tail='" + "o" * 1000 + "'", message)
        self.assertIn("stderr_tail='" + "e" * 1000 + "'", message)
        self.assertNotIn("o" * 1001, message)
        self.assertNotIn("e" * 1001, message)

    def test_zero_exit_keeps_success_validation_and_gateway_denial(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            build = root / "build"
            build.mkdir()
            output = root / "result"
            source_url = "https://controlled-source.test/v1/items"
            (build / "manifest.json").write_text(
                json.dumps({"output_contract": {"mode": "records"}}),
                encoding="utf-8",
            )
            capability = root / "capability"
            capability.write_text("test-capability", encoding="utf-8")

            def run_bot(command, **_kwargs):
                result_dir = Path(command[command.index("--output") + 1])
                result_dir.mkdir()
                (result_dir / "report.json").write_text(
                    json.dumps(
                        {
                            "requests": 1,
                            "pages": 1,
                            "records": 1,
                            "response_bytes": 3,
                        }
                    ),
                    encoding="utf-8",
                )
                (result_dir / "records.jsonl").write_text(
                    json.dumps(
                        {"id": "item-1", "_provenance": {"source_url": source_url}}
                    )
                    + "\n",
                    encoding="utf-8",
                )
                (result_dir / "fetch-evidence.jsonl").write_text(
                    json.dumps(
                        {
                            "source_url": source_url,
                            "body_sha256": "a" * 64,
                            "body_size_bytes": 3,
                        }
                    )
                    + "\n",
                    encoding="utf-8",
                )
                return subprocess.CompletedProcess(
                    args=command, returncode=0, stdout="", stderr=""
                )

            forbidden_response = urllib.error.HTTPError(
                "http://gateway.test/v1/fetch", 403, "Forbidden", {}, None
            )
            with (
                patch(
                    "tooling.scrapy_live_gateway_smoke.subprocess.run",
                    side_effect=run_bot,
                ),
                patch(
                    "tooling.scrapy_live_gateway_smoke.urllib.request.urlopen",
                    side_effect=forbidden_response,
                ) as urlopen,
                patch.dict(
                    os.environ,
                    {
                        "MOZAIC_EXECUTION_CAPABILITY_FILE": str(capability),
                        "MOZAIC_ACQUISITION_GATEWAY_URL": "http://gateway.test",
                    },
                ),
                patch("builtins.print") as print_output,
            ):
                _execute_build(build, output)

        urlopen.assert_called_once()
        self.assertIn(
            "Compiled live BotBuild acquired the selected controlled HTTP payload",
            print_output.call_args.args[0],
        )


if __name__ == "__main__":
    unittest.main()
