# SPDX-FileCopyrightText: 2026 aas-smt-verification AUTHORS
#
# SPDX-License-Identifier: MIT

# pylint: disable=missing-docstring

import json
import unittest

import aas_smt_verification
from aas_smt_verification import reporting
from aas_smt_verification.checks import Finding, Group, Level, Outcome, Status
from aas_smt_verification.loading import AasVersion

OUTCOMES = [
    Outcome(
        group=Group.LINT, name="lint.meta_model", status=Status.PASSED, findings=[]
    ),
    Outcome(
        group=Group.LINT,
        name="lint.cardinality",
        status=Status.FAILED,
        findings=[Finding(level=Level.ERROR, path="urn:x.Y", message="Bad")],
    ),
    Outcome(
        group=Group.WITH_LLMS,
        name="with-llms.concept_description_to_unit",
        status=Status.FAILED,
        findings=[
            Finding(
                level=Level.SUGGESTION,
                path="X.Y",
                message="Line one\nline two",
                suggestion="kg",
            )
        ],
    ),
    Outcome(
        group=Group.WITH_LLMS,
        name="with-llms",
        status=Status.ERROR,
        findings=[],
        note="The server is down",
    ),
]


class TestRenderAsText(unittest.TestCase):
    def test_rendering(self) -> None:
        text = reporting.render(
            reporting.Format.TEXT,
            path="smt.aasx",
            aas_version=AasVersion.V3_1,
            groups=list(Group),
            outcomes=OUTCOMES,
        )

        self.assertEqual(
            """\
Verified: smt.aasx
AAS version: 3.1
Groups of checks: lint, with-llms

[PASSED] lint.meta_model

[FAILED] lint.cardinality
  * ERROR urn:x.Y: Bad

[FAILED] with-llms.concept_description_to_unit
  * SUGGESTION X.Y: Line one
    line two
    Suggestion: kg

[ERROR] with-llms
  The server is down

Summary: 1 passed, 2 failed, 1 error, 0 skipped; 2 finding(s)
""",
            text,
        )


class TestRenderAsJson(unittest.TestCase):
    def test_rendering(self) -> None:
        text = reporting.render(
            reporting.Format.JSON,
            path="smt.aasx",
            aas_version=AasVersion.V3_1,
            groups=[Group.LINT],
            outcomes=OUTCOMES[:2],
        )

        self.assertEqual(
            {
                "version": aas_smt_verification.__version__,
                "path": "smt.aasx",
                "aasVersion": "3.1",
                "groups": ["lint"],
                "checks": [
                    {
                        "group": "lint",
                        "name": "lint.meta_model",
                        "status": "passed",
                        "findings": [],
                    },
                    {
                        "group": "lint",
                        "name": "lint.cardinality",
                        "status": "failed",
                        "findings": [
                            {"level": "ERROR", "path": "urn:x.Y", "message": "Bad"}
                        ],
                    },
                ],
            },
            json.loads(text),
        )

    def test_suggestion_and_note(self) -> None:
        jsonable = json.loads(
            reporting.render_as_json(
                path="smt.json",
                aas_version=AasVersion.V3_0,
                groups=list(Group),
                outcomes=OUTCOMES[2:],
            )
        )

        self.assertEqual("kg", jsonable["checks"][0]["findings"][0]["suggestion"])
        self.assertEqual("The server is down", jsonable["checks"][1]["note"])


if __name__ == "__main__":
    unittest.main()
