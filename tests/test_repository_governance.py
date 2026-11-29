import ast
import unittest

from tooling.check_architecture import (
    acceptance_import_violations,
    dependency_violations,
    imported_modules,
)
from tooling.check_architecture import violations as architecture_violations
from tooling.check_commit_message import validate
from tooling.check_naming import violations as naming_violations


class RepositoryGovernanceTests(unittest.TestCase):
    def test_commit_header_requires_conventional_type_and_scope(self):
        self.assertIsNone(validate("feat(scout): add proposal replay"))
        self.assertIsNotNone(validate("add proposal replay"))
        self.assertIsNotNone(validate("feat: add proposal replay"))

    def test_architecture_checker_resolves_relative_imports_and_rejects_inward_edge(
        self,
    ):
        tree = ast.parse("from ...application import ScoutApplication")
        imports = imported_modules(tree, "scout.adapters.postgres.repository")
        self.assertEqual(imports, {"scout.application"})
        errors = dependency_violations(imports, "scout.adapters", "repository.py")
        self.assertEqual(
            errors, ["repository.py: scout.adapters may not import scout.application"]
        )

    def test_production_acceptance_import_boundary_has_positive_and_negative_cases(
        self,
    ):
        valid_first_party = {"scout.domain"}
        valid_external = {"pytest", "requests"}
        forbidden_root = {"tests.integration.test_postgres_scout"}
        forbidden_component = {"acquisition_output.integration_tests.helpers"}

        self.assertEqual(
            acceptance_import_violations(
                valid_first_party, "apps/scout/scout/adapter.py"
            ),
            [],
        )
        self.assertEqual(acceptance_import_violations(valid_external, "adapter.py"), [])
        self.assertEqual(
            acceptance_import_violations(forbidden_root, "apps/scout/scout/adapter.py"),
            [
                (
                    "apps/scout/scout/adapter.py: ARCH-ACCEPTANCE-IMPORT-001: "
                    "production module may not import acceptance package "
                    "tests.integration.test_postgres_scout"
                )
            ],
        )
        self.assertEqual(
            acceptance_import_violations(
                forbidden_component,
                "apps/acquisition-output/src/acquisition_output/adapter.py",
            ),
            [
                (
                    "apps/acquisition-output/src/acquisition_output/adapter.py: "
                    "ARCH-ACCEPTANCE-IMPORT-001: production module may not import "
                    "acceptance package acquisition_output.integration_tests.helpers"
                )
            ],
        )

    def test_current_source_graph_and_names_are_valid(self):
        self.assertEqual(architecture_violations(), [])
        self.assertEqual(naming_violations(), [])


if __name__ == "__main__":
    unittest.main()
