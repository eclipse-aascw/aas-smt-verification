# SPDX-FileCopyrightText: 2026 aas-smt-verification AUTHORS
#
# SPDX-License-Identifier: MIT

"""Render the outcomes of the checks as a report."""

import collections
import enum
import json
from typing import Any, List, Mapping, Sequence

import aas_smt_verification
from aas_smt_verification.checks import Finding, Group, Outcome, Status
from aas_smt_verification.loading import AasVersion


class Format(enum.Enum):
    """List the available formats of the report."""

    TEXT = "text"
    JSON = "json"


def _indent(text: str, indent: str = "  ") -> str:
    """Indent all the lines of ``text`` except the first one."""
    return text.replace("\n", "\n" + indent)


def _render_finding_as_text(finding: Finding) -> str:
    """Render a single finding as a human-readable line."""
    result = f"{finding.level.value} {finding.path}: {finding.message}"
    if finding.suggestion is not None:
        result += f"\nSuggestion: {finding.suggestion}"

    return _indent(result, "    ")


def render_as_text(
    path: str,
    aas_version: AasVersion,
    groups: Sequence[Group],
    outcomes: Sequence[Outcome],
) -> str:
    """Render the report in a human-readable form."""
    groups_joined = ", ".join(group.value for group in groups)
    header = (
        f"Verified: {path}\n"
        f"AAS version: {aas_version.value}\n"
        f"Groups of checks: {groups_joined}"
    )
    blocks: List[str] = [header]

    for outcome in outcomes:
        lines = [f"[{outcome.status.value.upper()}] {outcome.name}"]

        if outcome.note is not None:
            lines.append("  " + _indent(outcome.note, "  "))

        for finding in outcome.findings:
            lines.append("  * " + _render_finding_as_text(finding))

        blocks.append("\n".join(lines))

    counter = collections.Counter(outcome.status for outcome in outcomes)
    blocks.append(
        "Summary: "
        + ", ".join(f"{counter[status]} {status.value}" for status in Status)
        + f"; {sum(len(outcome.findings) for outcome in outcomes)} finding(s)"
    )

    return "\n\n".join(blocks) + "\n"


def _finding_to_jsonable(finding: Finding) -> Mapping[str, Any]:
    """Convert the ``finding`` to a JSON-able structure."""
    result: collections.OrderedDict[str, Any] = collections.OrderedDict(
        [
            ("level", finding.level.value),
            ("path", finding.path),
            ("message", finding.message),
        ]
    )

    if finding.suggestion is not None:
        result["suggestion"] = finding.suggestion

    return result


def _outcome_to_jsonable(outcome: Outcome) -> Mapping[str, Any]:
    """Convert the ``outcome`` to a JSON-able structure."""
    result: collections.OrderedDict[str, Any] = collections.OrderedDict(
        [
            ("group", outcome.group.value),
            ("name", outcome.name),
            ("status", outcome.status.value),
        ]
    )

    if outcome.note is not None:
        result["note"] = outcome.note

    result["findings"] = [_finding_to_jsonable(finding) for finding in outcome.findings]

    return result


def render_as_json(
    path: str,
    aas_version: AasVersion,
    groups: Sequence[Group],
    outcomes: Sequence[Outcome],
) -> str:
    """Render the report as JSON to be processed by other tools."""
    jsonable = collections.OrderedDict(
        [
            ("version", aas_smt_verification.__version__),
            ("path", path),
            ("aasVersion", aas_version.value),
            ("groups", [group.value for group in groups]),
            ("checks", [_outcome_to_jsonable(outcome) for outcome in outcomes]),
        ]
    )

    return json.dumps(jsonable, indent=2, ensure_ascii=False) + "\n"


def render(
    report_format: Format,
    path: str,
    aas_version: AasVersion,
    groups: Sequence[Group],
    outcomes: Sequence[Outcome],
) -> str:
    """Render the report in the given ``report_format``."""
    if report_format is Format.TEXT:
        return render_as_text(
            path=path, aas_version=aas_version, groups=groups, outcomes=outcomes
        )

    if report_format is Format.JSON:
        return render_as_json(
            path=path, aas_version=aas_version, groups=groups, outcomes=outcomes
        )

    raise AssertionError(f"Unhandled report format: {report_format}")
