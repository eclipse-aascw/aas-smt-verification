# SPDX-FileCopyrightText: 2026 aas-smt-verification AUTHORS
#
# SPDX-License-Identifier: MIT

# pylint: disable=missing-docstring

import inspect
import json
import unittest
from typing import List

import aas_smt_lint.v3_0
import aas_smt_lint.v3_1
import aas_smt_lint.v3_2
import aas_smt_verification_with_llms.llm
from aas_core3 import types as aas_types

from aas_smt_verification import checks
from tests import common


class FakeClient(aas_smt_verification_with_llms.llm.Client):  # type: ignore[misc]
    """Answer every prompt with the same response and record the prompts."""

    def __init__(self, response: str) -> None:
        super().__init__("fake")
        self.response = response
        self.prompts: List[str] = []

    def generate(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.response


class FailingClient(aas_smt_verification_with_llms.llm.Client):  # type: ignore[misc]
    def __init__(self) -> None:
        super().__init__("failing")

    def generate(self, prompt: str) -> str:
        raise ConnectionError("the server is down")


class TestLintChecks(unittest.TestCase):
    def test_all_lint_functions_are_covered(self) -> None:
        for module in (aas_smt_lint.v3_0, aas_smt_lint.v3_1, aas_smt_lint.v3_2):
            with self.subTest(module=module.__name__):
                expected = {
                    name
                    for name, value in inspect.getmembers(module)
                    if name.startswith("verify_") and inspect.isfunction(value)
                }

                got = {f"verify_{name}" for name in checks.LINT_CHECKS}

                self.assertSetEqual(expected, got)


class TestRunLint(unittest.TestCase):
    def test_clean(self) -> None:
        outcomes = checks.run_lint(common.clean_environment())

        self.assertEqual(
            ["lint.meta_model"] + [f"lint.{name}" for name in checks.LINT_CHECKS],
            [outcome.name for outcome in outcomes],
        )
        for outcome in outcomes:
            self.assertEqual(checks.Status.PASSED, outcome.status, outcome.name)

    def test_clean_v3_1_and_v3_2(self) -> None:
        environment = common.clean_environment()
        for converted in (common.to_v3_1(environment), common.to_v3_2(environment)):
            with self.subTest(environment=type(converted).__module__):
                for outcome in checks.run_lint(converted):
                    self.assertEqual(checks.Status.PASSED, outcome.status, outcome.name)

    def test_submodel_is_not_a_template_v3_1_and_v3_2(self) -> None:
        environment = common.environment_with_lint_issues()
        for converted in (common.to_v3_1(environment), common.to_v3_2(environment)):
            with self.subTest(environment=type(converted).__module__):
                failed = [
                    outcome.name
                    for outcome in checks.run_lint(converted)
                    if outcome.status == checks.Status.FAILED
                ]
                self.assertIn("lint.all_submodels_are_templates", failed)

    def test_submodel_is_not_a_template(self) -> None:
        outcomes = checks.run_lint(common.environment_with_lint_issues())

        outcome = next(
            outcome
            for outcome in outcomes
            if outcome.name == "lint.all_submodels_are_templates"
        )
        self.assertEqual(checks.Status.FAILED, outcome.status)
        self.assertEqual(1, len(outcome.findings))

        finding = outcome.findings[0]
        self.assertEqual("urn:example:submodel", finding.path)
        self.assertIn(finding.level, (checks.Level.ERROR, checks.Level.WARNING))

    def test_meta_model_violation(self) -> None:
        environment = common.clean_environment()
        assert environment.submodels is not None
        environment.submodels[0].id_short = "invalid id-short"

        outcomes = checks.run_lint(environment)

        meta_model = outcomes[0]
        self.assertEqual("lint.meta_model", meta_model.name)
        self.assertEqual(checks.Status.FAILED, meta_model.status)
        self.assertEqual(checks.Level.ERROR, meta_model.findings[0].level)


class TestParseLlmResponse(unittest.TestCase):
    def test_empty_array(self) -> None:
        findings, error = checks.parse_llm_response("[]")
        self.assertIsNone(error)
        self.assertEqual([], findings)

    def test_suggestion(self) -> None:
        findings, error = checks.parse_llm_response(
            json.dumps(
                [{"path": "Example.Weight", "explanation": "Odd", "suggestion": "kg"}]
            )
        )
        self.assertIsNone(error)
        assert findings is not None
        self.assertEqual(1, len(findings))
        self.assertEqual(checks.Level.SUGGESTION, findings[0].level)
        self.assertEqual("Example.Weight", findings[0].path)
        self.assertEqual("Odd", findings[0].message)
        self.assertEqual("kg", findings[0].suggestion)

    def test_code_fence(self) -> None:
        findings, error = checks.parse_llm_response(
            '```json\n[{"path": "p", "explanation": "e", "suggestion": "s"}]\n```\n'
        )
        self.assertIsNone(error)
        assert findings is not None
        self.assertEqual(1, len(findings))

    def test_not_json(self) -> None:
        _, error = checks.parse_llm_response("There are no issues.")
        assert error is not None
        self.assertTrue(error.startswith("The response is not valid JSON"), error)

    def test_not_an_array(self) -> None:
        _, error = checks.parse_llm_response("{}")
        self.assertEqual("Expected a JSON array, but got dict", error)

    def test_not_an_object(self) -> None:
        _, error = checks.parse_llm_response("[1]")
        self.assertEqual("Expected a JSON object at index 0", error)

    def test_missing_property(self) -> None:
        _, error = checks.parse_llm_response('[{"path": "p", "explanation": "e"}]')
        self.assertEqual("Expected a string property 'suggestion' at index 0", error)


class TestRunWithLlms(unittest.TestCase):
    def test_no_suggestions(self) -> None:
        client = FakeClient("[]")
        outcomes = checks.run_with_llms(common.clean_environment(), client)

        self.assertEqual(5, len(outcomes))
        self.assertEqual(5, len(client.prompts))
        for outcome in outcomes:
            self.assertTrue(outcome.name.startswith("with-llms."), outcome.name)
            self.assertEqual(checks.Status.PASSED, outcome.status)

        # NOTE (mristin):
        # The relevant details of the environment must be sent to the LLM.
        self.assertIn("Weight of the product", client.prompts[0])

    def test_suggestions(self) -> None:
        client = FakeClient(
            json.dumps(
                [{"path": "Example.Weight", "explanation": "e", "suggestion": "s"}]
            )
        )
        outcomes = checks.run_with_llms(common.clean_environment(), client)

        for outcome in outcomes:
            self.assertEqual(checks.Status.FAILED, outcome.status)
            self.assertEqual(1, len(outcome.findings))

    def test_unparsable_response(self) -> None:
        outcomes = checks.run_with_llms(
            common.clean_environment(), FakeClient("Looks good to me!")
        )

        self.assertEqual(5, len(outcomes))
        for outcome in outcomes:
            self.assertEqual(checks.Status.ERROR, outcome.status)
            assert outcome.note is not None
            self.assertIn("Looks good to me!", outcome.note)

    def test_failing_client(self) -> None:
        outcomes = checks.run_with_llms(common.clean_environment(), FailingClient())

        self.assertEqual(1, len(outcomes))
        self.assertEqual("with-llms", outcomes[0].name)
        self.assertEqual(checks.Status.ERROR, outcomes[0].status)
        assert outcomes[0].note is not None
        self.assertIn("the server is down", outcomes[0].note)

    def test_model_reference_as_semantic_id(self) -> None:
        environment = common.clean_environment()
        assert environment.submodels is not None
        assert environment.submodels[0].submodel_elements is not None
        environment.submodels[0].submodel_elements[0].semantic_id = aas_types.Reference(
            type=aas_types.ReferenceTypes.MODEL_REFERENCE,
            keys=[
                aas_types.Key(
                    type=aas_types.KeyTypes.CONCEPT_DESCRIPTION,
                    value="urn:example:cd:weight",
                )
            ],
        )

        client = FakeClient("[]")
        outcomes = checks.run_with_llms(environment, client)

        self.assertEqual(5, len(outcomes))
        for outcome in outcomes:
            self.assertEqual(checks.Status.PASSED, outcome.status, outcome.note)

        self.assertIn("urn:example:cd:weight", client.prompts[0])

    def test_v3_1_and_v3_2(self) -> None:
        environment = common.clean_environment()
        for converted in (common.to_v3_1(environment), common.to_v3_2(environment)):
            with self.subTest(environment=type(converted).__module__):
                client = FakeClient("[]")
                outcomes = checks.run_with_llms(converted, client)

                self.assertEqual(5, len(outcomes))
                for outcome in outcomes:
                    self.assertEqual(checks.Status.PASSED, outcome.status, outcome.note)

                self.assertIn("Weight of the product", client.prompts[0])

    def test_nothing_relevant(self) -> None:
        client = FakeClient("[]")
        outcomes = checks.run_with_llms(aas_types.Environment(), client)

        self.assertEqual(1, len(outcomes))
        self.assertEqual(checks.Status.SKIPPED, outcomes[0].status)
        self.assertEqual([], client.prompts)


class TestRun(unittest.TestCase):
    def test_only_lint(self) -> None:
        outcomes = checks.run(
            common.clean_environment(), groups=[checks.Group.LINT], client=None
        )
        self.assertTrue(all(outcome.group == checks.Group.LINT for outcome in outcomes))

    def test_only_with_llms(self) -> None:
        outcomes = checks.run(
            common.clean_environment(),
            groups=[checks.Group.WITH_LLMS],
            client=FakeClient("[]"),
        )
        self.assertTrue(
            all(outcome.group == checks.Group.WITH_LLMS for outcome in outcomes)
        )

    def test_both(self) -> None:
        outcomes = checks.run(
            common.clean_environment(),
            groups=list(checks.Group),
            client=FakeClient("[]"),
        )
        self.assertEqual(
            {checks.Group.LINT, checks.Group.WITH_LLMS},
            {outcome.group for outcome in outcomes},
        )


if __name__ == "__main__":
    unittest.main()
