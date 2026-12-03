"""Contracts for the curated Make help and commit-message hook entrypoint."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
HELP_COMMAND = re.compile(r"^\s{2}make ([a-z0-9][a-z0-9-]*)\s+(.+)$")


class MakeHelpTests(unittest.TestCase):
    def run_help(self, path: str | None = None) -> str:
        env = os.environ.copy()
        if path is not None:
            env["PATH"] = path
        result = subprocess.run(
            [shutil.which("make") or "make", "help"],
            cwd=ROOT,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout

    def help_commands(self, output: str) -> dict[str, str]:
        commands: dict[str, str] = {}
        for line in output.splitlines():
            match = HELP_COMMAND.match(line)
            if match:
                name, description = match.groups()
                self.assertNotIn(name, commands, f"duplicate help entry: {name}")
                self.assertTrue(description.strip(), f"missing description: {name}")
                commands[name] = description
        return commands

    def test_help_lists_primary_developer_commands_and_keeps_scope_curated(self):
        output = self.run_help()
        commands = self.help_commands(output)

        self.assertTrue(
            {
                "check",
                "ci",
                "governance-check",
                "preflight",
                "docs-check",
                "adr-check",
                "module-ownership-check",
                "compose-topology-check",
                "hooks-install",
                "pre-commit",
            }.issubset(commands)
        )
        for internal in (
            "execution-coordination-durable-setup",
            "artifact-custody-db-bootstrap",
            "acquisition-output-mongo-provision",
            "artifact-custody-object-provision",
        ):
            self.assertNotIn(internal, commands)

        make_targets = set()
        for line in (ROOT / "Makefile").read_text(encoding="utf-8").splitlines():
            if line.startswith(("\t", ".PHONY:")) or ":" not in line:
                continue
            lhs = line.split(":", maxsplit=1)[0].split()
            make_targets.update(lhs)
        self.assertTrue(set(commands).issubset(make_targets))

    def test_help_descriptions_identify_read_only_and_mutating_boundaries(self):
        commands = self.help_commands(self.run_help())

        self.assertIn("read-only", commands["preflight"])
        self.assertIn("does not start services", commands["compose-topology-check"])
        self.assertIn("writes test data", commands["test-integration"])
        self.assertIn(
            "--release explicitly performs a release",
            commands["acquisition-release-evidence"],
        )
        output = self.run_help()
        self.assertIn(
            "Review config/development/command-capabilities.json and the owning component runbook",
            output,
        )
        self.assertIn("mutate persistent state", output)

    def test_help_output_is_deterministic_and_does_not_launch_tools(self):
        with tempfile.TemporaryDirectory() as temporary:
            bin_dir = Path(temporary)
            marker = bin_dir / "unexpected-tool-invocation"
            for tool in ("docker", "uv", "python3", "git"):
                executable = bin_dir / tool
                executable.write_text(
                    f"#!/bin/sh\nprintf '%s\\n' {tool} >> '{marker}'\n",
                    encoding="utf-8",
                )
                executable.chmod(0o755)

            controlled_path = os.pathsep.join((str(bin_dir), os.environ["PATH"]))
            first = self.run_help(controlled_path)
            second = self.run_help(controlled_path)

            self.assertEqual(first, second)
            self.assertFalse(marker.exists())


class CommitMessageHookTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.repo = Path(self.temporary.name)
        self.bin_dir = self.repo / "bin"
        self.bin_dir.mkdir()
        self.cache = self.repo / "pre-commit-cache"

        shutil.copyfile(
            ROOT / ".pre-commit-config.yaml", self.repo / ".pre-commit-config.yaml"
        )
        tooling = self.repo / "tooling"
        tooling.mkdir()
        shutil.copyfile(
            ROOT / "tooling/check_commit_message.py",
            tooling / "check_commit_message.py",
        )

        git = shutil.which("git")
        self.assertIsNotNone(git)
        (self.bin_dir / "git").symlink_to(git)
        subprocess.run([git, "init", "-q"], cwd=self.repo, check=True)

        self.message_file = self.repo / "COMMIT_EDITMSG"
        self.environment = os.environ.copy()
        self.environment.update(
            {
                "PATH": str(self.bin_dir),
                "PRE_COMMIT_HOME": str(self.cache),
                "GIT_TERMINAL_PROMPT": "0",
                "PIP_NO_INDEX": "1",
                "UV_OFFLINE": "1",
            }
        )

        config = yaml.safe_load((self.repo / ".pre-commit-config.yaml").read_text())
        hook = next(
            item
            for item in config["repos"][0]["hooks"]
            if item["id"] == "conventional-commit"
        )
        self.assertEqual(hook["language"], "system")
        self.assertEqual(
            hook["entry"], "python3 tooling/check_commit_message.py --file"
        )
        self.hook_configuration = hook

    def tearDown(self):
        self.temporary.cleanup()

    def invoke_hook(self, message: str, *, provide_python3: bool = True):
        self.message_file.write_text(message, encoding="utf-8")
        python3 = self.bin_dir / "python3"
        if provide_python3:
            python3.symlink_to(Path(sys.executable).resolve())
        else:
            python3.unlink(missing_ok=True)

        return subprocess.run(
            [
                sys.executable,
                "-m",
                "pre_commit",
                "run",
                "conventional-commit",
                "--config",
                str(self.repo / ".pre-commit-config.yaml"),
                "--hook-stage",
                "commit-msg",
                "--commit-msg-filename",
                str(self.message_file),
            ],
            cwd=self.repo,
            env=self.environment,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_actual_pre_commit_entrypoint_accepts_valid_message_without_python_alias(
        self,
    ):
        result = self.invoke_hook("fix(devex): resolve commit hook interpreter\n")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Conventional Commit header", result.stdout)
        self.assertFalse((self.bin_dir / "python").exists())

    def test_actual_pre_commit_entrypoint_rejects_invalid_message_with_failure_status(
        self,
    ):
        result = self.invoke_hook("fix: missing explicit scope\n")

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(
            "expected '<type>(<scope>): <description>'", result.stdout + result.stderr
        )

    def test_missing_python3_has_actionable_pre_commit_diagnostic(self):
        result = self.invoke_hook(
            "fix(devex): check missing interpreter\n", provide_python3=False
        )

        self.assertEqual(result.returncode, 1)
        self.assertIn("Executable `python3` not found", result.stdout + result.stderr)

    def test_hook_is_system_python_and_does_not_require_uv_or_dependency_sync(self):
        result = self.invoke_hook("feat(devex): keep the hook offline\n")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse((self.bin_dir / "uv").exists())
        self.assertFalse((self.bin_dir / "python").exists())
        self.assertFalse(any(self.cache.glob("repo*")))


if __name__ == "__main__":
    unittest.main()
