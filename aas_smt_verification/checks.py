# SPDX-FileCopyrightText: 2026 aas-smt-verification AUTHORS
#
# SPDX-License-Identifier: MIT

"""Run the battery of checks on an AAS environment with submodel templates."""

import collections.abc
import enum
import json
import re
from typing import Final, List, Optional, Sequence, Tuple

import aas_core3.types
import aas_core3.verification
import aas_core3_1.types
import aas_core3_1.verification
import aas_core3_2.types
import aas_core3_2.verification
import aas_smt_lint.common
import aas_smt_lint.v3_0
import aas_smt_lint.v3_1
import aas_smt_lint.v3_2
import aas_smt_verification_with_llms.aasing_v3_0
import aas_smt_verification_with_llms.aasing_v3_1
import aas_smt_verification_with_llms.aasing_v3_2
import aas_smt_verification_with_llms.llm
import aas_smt_verification_with_llms.main
from icontract import ensure, require

from aas_smt_verification.loading import Environment


class Group(enum.Enum):
    """Group the checks so that the user can select or skip them together."""

    #: Rule-based checks of aas-smt-lint, including the meta-model verification
    LINT = "lint"

    #: Semantic checks of aas-smt-verification-with-llms using an LLM
    WITH_LLMS = "with-llms"


class Level(enum.Enum):
    """Define how severe a finding is."""

    ERROR = "ERROR"
    WARNING = "WARNING"

    #: The finding comes from an LLM, so it needs to be judged by a human
    SUGGESTION = "SUGGESTION"


class Finding:
    """Represent a single issue found by a check."""

    level: Final[Level]
    path: Final[str]
    message: Final[str]
    suggestion: Final[Optional[str]]

    def __init__(
        self, level: Level, path: str, message: str, suggestion: Optional[str] = None
    ) -> None:
        """Initialize with the given values."""
        self.level = level
        self.path = path
        self.message = message
        self.suggestion = suggestion


class Status(enum.Enum):
    """Represent the outcome of a check."""

    #: The check ran and found nothing.
    PASSED = "passed"

    #: The check ran and found one or more issues.
    FAILED = "failed"

    #: The check could not be executed, e.g., the LLM did not respond.
    ERROR = "error"

    #: The check is not applicable, e.g., there is nothing for the LLM to inspect.
    SKIPPED = "skipped"


class Outcome:
    """Represent the outcome of a single check."""

    group: Final[Group]
    name: Final[str]
    status: Final[Status]
    findings: Final[Sequence[Finding]]
    note: Final[Optional[str]]

    # fmt: off
    @require(
        lambda status, findings:
        (status == Status.FAILED) == (len(findings) > 0)
    )
    @require(
        lambda status, note:
        status not in (Status.ERROR, Status.SKIPPED) or note is not None,
        "The reason must be noted if a check errored or was skipped."
    )
    # fmt: on
    def __init__(
        self,
        group: Group,
        name: str,
        status: Status,
        findings: Sequence[Finding],
        note: Optional[str] = None,
    ) -> None:
        """Initialize with the given values."""
        self.group = group
        self.name = name
        self.status = status
        self.findings = findings
        self.note = note


def _outcome_from_findings(
    group: Group, name: str, findings: Sequence[Finding]
) -> Outcome:
    """Determine the status based on the ``findings``."""
    return Outcome(
        group=group,
        name=name,
        status=Status.FAILED if len(findings) > 0 else Status.PASSED,
        findings=findings,
    )


# region Lint


#: Names of the rule-based checks of aas-smt-lint.
#:
#: Each check ``name`` corresponds to the function ``verify_{name}`` in
#: :py:mod:`aas_smt_lint.v3_0`, :py:mod:`aas_smt_lint.v3_1` and
#: :py:mod:`aas_smt_lint.v3_2`. We list them
#: explicitly instead of calling ``verify`` so that each check is reported on
#: its own. The unit tests make sure that we do not miss a check when aas-smt-lint
#: grows.
LINT_CHECKS: Final[Sequence[str]] = [
    "all_submodels_are_templates",
    "redefinitions",
    "whitespace",
    "deprecated",
    "qualifier_kinds",
    "arbitraries",
    "cardinality",
    "id_shorts_for_plural_singular",
    "dangling_references",
    "no_xs_integer",
    "no_xs_decimal",
    "no_xs_float",
]


def run_lint(environment: Environment) -> List[Outcome]:
    """Run the meta-model verification and all the rule-based checks."""
    result: List[Outcome] = []

    findings: List[Finding]
    if isinstance(environment, aas_core3.types.Environment):
        lint_module = aas_smt_lint.v3_0
        findings = [
            Finding(
                level=Level.ERROR, path=str(violation.path), message=violation.cause
            )
            for violation in aas_core3.verification.verify(environment)
        ]
    elif isinstance(environment, aas_core3_1.types.Environment):
        lint_module = aas_smt_lint.v3_1
        findings = [
            Finding(
                level=Level.ERROR, path=str(violation.path), message=violation.cause
            )
            for violation in aas_core3_1.verification.verify(environment)
        ]
    elif isinstance(environment, aas_core3_2.types.Environment):
        lint_module = aas_smt_lint.v3_2
        findings = [
            Finding(
                level=Level.ERROR, path=str(violation.path), message=violation.cause
            )
            for violation in aas_core3_2.verification.verify(environment)
        ]
    else:
        raise AssertionError(f"Unexpected environment: {environment!r}")

    result.append(_outcome_from_findings(Group.LINT, "lint.meta_model", findings))

    for name in LINT_CHECKS:
        verify = getattr(lint_module, f"verify_{name}")

        findings = []
        for message in verify(environment):
            level = (
                Level.ERROR
                if message.level == aas_smt_lint.common.Level.ERROR
                else Level.WARNING
            )
            findings.append(
                Finding(level=level, path=str(message.path), message=message.text)
            )

        result.append(_outcome_from_findings(Group.LINT, f"lint.{name}", findings))

    return result


# endregion

# region With LLMs

_CODE_FENCE_RE: Final[re.Pattern[str]] = re.compile(
    r"^\s*```[a-zA-Z0-9_-]*\s*\n(?P<content>.*?)\n\s*```\s*$", re.DOTALL
)


@ensure(lambda result: (result[0] is not None) ^ (result[1] is not None))
def parse_llm_response(response: str) -> Tuple[Optional[List[Finding]], Optional[str]]:
    """
    Parse the LLM ``response`` as a JSON array of improvement suggestions.

    The LLMs often wrap JSON in a Markdown code fence, so we strip it if present.

    :return: the findings, or the error, if any
    """
    text = response
    mtch = _CODE_FENCE_RE.match(text)
    if mtch is not None:
        text = mtch.group("content")

    try:
        jsonable = json.loads(text)
    except json.JSONDecodeError as exception:
        return None, f"The response is not valid JSON: {exception}"

    if not isinstance(jsonable, list):
        return None, f"Expected a JSON array, but got {type(jsonable).__name__}"

    findings: List[Finding] = []
    for i, item in enumerate(jsonable):
        if not isinstance(item, collections.abc.Mapping):
            return None, f"Expected a JSON object at index {i}"

        values: List[str] = []
        for key in ("path", "explanation", "suggestion"):
            value = item.get(key, None)
            if not isinstance(value, str):
                return None, f"Expected a string property {key!r} at index {i}"
            values.append(value)

        path, explanation, suggestion = values
        findings.append(
            Finding(
                level=Level.SUGGESTION,
                path=path,
                message=explanation,
                suggestion=suggestion,
            )
        )

    return findings, None


def run_with_llms(
    environment: Environment,
    client: aas_smt_verification_with_llms.llm.Client,
) -> List[Outcome]:
    """Prompt the LLM over all the semantic checks."""
    if isinstance(environment, aas_core3.types.Environment):
        aas_version = aas_smt_verification_with_llms.main.AasVersion.V3_0
        relevant_details = aas_smt_verification_with_llms.aasing_v3_0.relevant_details(
            environment
        )
    elif isinstance(environment, aas_core3_1.types.Environment):
        aas_version = aas_smt_verification_with_llms.main.AasVersion.V3_1
        relevant_details = aas_smt_verification_with_llms.aasing_v3_1.relevant_details(
            environment
        )
    elif isinstance(environment, aas_core3_2.types.Environment):
        aas_version = aas_smt_verification_with_llms.main.AasVersion.V3_2
        relevant_details = aas_smt_verification_with_llms.aasing_v3_2.relevant_details(
            environment
        )
    else:
        raise AssertionError(f"Unexpected environment: {environment!r}")

    if relevant_details is None:
        return [
            Outcome(
                group=Group.WITH_LLMS,
                name=Group.WITH_LLMS.value,
                status=Status.SKIPPED,
                findings=[],
                note=(
                    "There are no properties, ranges, multi-language properties "
                    "or concept descriptions for the LLM to inspect."
                ),
            )
        ]

    result: List[Outcome] = []

    for (
        prompt_response,
        error,
    ) in aas_smt_verification_with_llms.main.request_over_prompts(
        client, relevant_details, aas_version
    ):
        if error is not None:
            # NOTE (mristin):
            # The iterator stops at the first failed request, so we can not
            # report the remaining checks individually.
            result.append(
                Outcome(
                    group=Group.WITH_LLMS,
                    name=Group.WITH_LLMS.value,
                    status=Status.ERROR,
                    findings=[],
                    note=error,
                )
            )
            break

        assert prompt_response is not None
        name = f"{Group.WITH_LLMS.value}.{prompt_response.name}"

        findings, parse_error = parse_llm_response(prompt_response.response)
        if parse_error is not None:
            result.append(
                Outcome(
                    group=Group.WITH_LLMS,
                    name=name,
                    status=Status.ERROR,
                    findings=[],
                    note=(
                        f"Failed to parse the response of the LLM: {parse_error}; "
                        f"the response was:\n{prompt_response.response}"
                    ),
                )
            )
            continue

        assert findings is not None
        result.append(_outcome_from_findings(Group.WITH_LLMS, name, findings))

    return result


# endregion


@require(
    lambda groups, client: Group.WITH_LLMS not in groups or client is not None,
    "The LLM client is necessary for the checks with LLMs.",
)
def run(
    environment: Environment,
    groups: Sequence[Group],
    client: Optional[aas_smt_verification_with_llms.llm.Client],
) -> List[Outcome]:
    """Run the selected ``groups`` of checks on the ``environment``."""
    result: List[Outcome] = []

    if Group.LINT in groups:
        result.extend(run_lint(environment))

    if Group.WITH_LLMS in groups:
        assert client is not None
        result.extend(run_with_llms(environment, client))

    return result
