import json
import tempfile
import unittest
from pathlib import Path

from tooling.check_environment_contracts import validate_contracts


class EnvironmentContractTests(unittest.TestCase):
    def make_repository(self, root: Path) -> None:
        consumer = root / "tooling/consumer.py"
        consumer.parent.mkdir(parents=True)
        consumer.write_text(
            'value = os.environ.get("BC04_DATABASE_URL")\n', encoding="utf-8"
        )
        (root / ".env.execution-coordination.example").write_text(
            "# synthetic\nBC04_DATABASE_URL=replace-with-local-value\n",
            encoding="utf-8",
        )
        (root / "config/development").mkdir(parents=True)
        contract = {
            "schema_version": 1,
            "contracts": [
                {
                    "owner": "BC04 Execution Coordination",
                    "template": ".env.execution-coordination.example",
                    "settings": [
                        {
                            "key": "BC04_DATABASE_URL",
                            "consumer": "tooling/consumer.py",
                            "sensitivity": "database credential",
                        }
                    ],
                }
            ],
        }
        (root / "config/development/environment-contracts.json").write_text(
            json.dumps(contract), encoding="utf-8"
        )

    def test_valid_template_matches_contract_and_consumer(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_repository(root)
            self.assertEqual(validate_contracts(root), [])

    def test_duplicate_template_key_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_repository(root)
            template = root / ".env.execution-coordination.example"
            template.write_text(
                "BC04_DATABASE_URL=replace-with-local-value\n"
                "BC04_DATABASE_URL=replace-with-another-value\n",
                encoding="utf-8",
            )
            self.assertTrue(
                any(
                    "duplicate key BC04_DATABASE_URL" in error
                    for error in validate_contracts(root)
                )
            )

    def test_missing_or_unexpected_template_key_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_repository(root)
            (root / ".env.execution-coordination.example").write_text(
                "OTHER_URL=replace-with-local-value\n", encoding="utf-8"
            )
            self.assertTrue(
                any("keys must match" in error for error in validate_contracts(root))
            )

    def test_owner_metadata_must_match_key_prefix(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_repository(root)
            contract_path = root / "config/development/environment-contracts.json"
            document = json.loads(contract_path.read_text(encoding="utf-8"))
            document["contracts"][0]["owner"] = "BC13 Work Intake"
            contract_path.write_text(json.dumps(document), encoding="utf-8")
            errors = validate_contracts(root)
            self.assertTrue(any("must own" in error for error in errors))

    def test_declared_source_must_read_key_from_process_environment(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_repository(root)
            consumer = root / "tooling/consumer.py"
            consumer.write_text(
                'DATABASE_URL = "BC04_DATABASE_URL"\n', encoding="utf-8"
            )
            self.assertTrue(
                any(
                    "does not directly read BC04_DATABASE_URL" in error
                    for error in validate_contracts(root)
                )
            )

    def test_declared_consumer_cannot_escape_repository_root(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_repository(root)
            contract_path = root / "config/development/environment-contracts.json"
            document = json.loads(contract_path.read_text(encoding="utf-8"))
            document["contracts"][0]["settings"][0]["consumer"] = "../outside.py"
            contract_path.write_text(json.dumps(document), encoding="utf-8")
            errors = validate_contracts(root)
            self.assertTrue(
                any("must be inside the repository" in error for error in errors)
            )

    def test_non_synthetic_literal_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_repository(root)
            (root / ".env.execution-coordination.example").write_text(
                "BC04_DATABASE_URL=postgresql://user:real-looking@db:5432/app\n",
                encoding="utf-8",
            )
            self.assertTrue(
                any(
                    "synthetic placeholder" in error
                    for error in validate_contracts(root)
                )
            )


if __name__ == "__main__":
    unittest.main()
