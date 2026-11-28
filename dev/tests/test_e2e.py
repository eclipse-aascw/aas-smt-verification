# SPDX-FileCopyrightText: 2026 aas-smt-verification AUTHORS
#
# SPDX-License-Identifier: MIT

"""Run the program end-to-end as a separate process."""

# pylint: disable=missing-docstring

import http.server
import json
import pathlib
import subprocess
import sys
import tempfile
import threading
import unittest
from typing import Any, ClassVar, List, Sequence

from tests import common


def run_program(argv: Sequence[str]) -> "subprocess.CompletedProcess[str]":
    return subprocess.run(
        [sys.executable, "-m", "aas_smt_verification", *argv],
        capture_output=True,
        encoding="utf-8",
        check=False,
    )


class TestLint(unittest.TestCase):
    def test_json_xml_and_aasx(self) -> None:
        environment = common.clean_environment()

        for aas_version, xml_text in (
            ("3.0", common.to_xml(environment)),
            ("3.1", common.to_xml_v3_1(environment)),
            ("3.2", common.to_xml_v3_2(environment)),
        ):
            with tempfile.TemporaryDirectory() as tmp_dir_str:
                tmp_dir = pathlib.Path(tmp_dir_str)

                json_path = tmp_dir / "smt.json"
                json_path.write_text(common.to_json(environment), encoding="utf-8")

                xml_path = tmp_dir / "smt.xml"
                xml_path.write_text(xml_text, encoding="utf-8")

                aasx_path = tmp_dir / "smt.aasx"
                common.write_aasx(aasx_path, [("/aasx/smt.xml", "text/xml", xml_text)])

                for path in (json_path, xml_path, aasx_path):
                    with self.subTest(aas_version=aas_version, path=path.name):
                        proc = run_program(
                            [
                                "--path",
                                str(path),
                                "--aas_version",
                                aas_version,
                                "--skip",
                                "with-llms",
                            ]
                        )
                        self.assertEqual(0, proc.returncode, proc.stderr)
                        self.assertEqual("", proc.stderr)
                        self.assertIn(f"Verified: {path}", proc.stdout)
                        self.assertIn(f"AAS version: {aas_version}", proc.stdout)
                        self.assertIn("Summary: 13 passed, 0 failed", proc.stdout)

    def test_xml_of_another_aas_version(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir_str:
            path = pathlib.Path(tmp_dir_str) / "smt.xml"
            path.write_text(common.to_xml(common.clean_environment()), encoding="utf-8")

            proc = run_program(["--path", str(path), "--skip", "with-llms"])

        self.assertEqual(1, proc.returncode)
        self.assertEqual("", proc.stdout)
        self.assertIn("did you specify the correct --aas_version?", proc.stderr)

    def test_aasx_with_issues_and_json_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir_str:
            tmp_dir = pathlib.Path(tmp_dir_str)

            aasx_path = tmp_dir / "smt.aasx"
            common.write_aasx(
                aasx_path,
                [
                    (
                        "/aasx/smt.json",
                        "application/json",
                        common.to_json(common.environment_with_lint_issues()),
                    )
                ],
            )

            report_path = tmp_dir / "report.json"
            proc = run_program(
                [
                    "--path",
                    str(aasx_path),
                    "--select",
                    "lint",
                    "--report_format",
                    "json",
                    "--report_path",
                    str(report_path),
                ]
            )
            self.assertEqual(1, proc.returncode, proc.stderr)
            self.assertEqual("", proc.stdout)

            jsonable = json.loads(report_path.read_text(encoding="utf-8"))
            failed = [
                check["name"]
                for check in jsonable["checks"]
                if check["status"] == "failed"
            ]
            self.assertIn("lint.all_submodels_are_templates", failed)

    def test_help(self) -> None:
        proc = run_program(["--help"])
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertIn("--select", proc.stdout)
        self.assertIn("--skip", proc.stdout)


SUGGESTIONS = [
    {
        "path": "Example.Weight",
        "explanation": "Weight is usually given in kilograms.",
        "suggestion": "kg",
    }
]


class _FakeOllamaHandler(http.server.BaseHTTPRequestHandler):
    """Mimic the ``/api/generate`` endpoint of Ollama."""

    prompts: ClassVar[List[str]] = []

    def do_POST(self) -> None:
        length = int(self.headers["Content-Length"])
        payload = json.loads(self.rfile.read(length))
        _FakeOllamaHandler.prompts.append(payload["prompt"])

        body = json.dumps({"response": json.dumps(SUGGESTIONS)}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        # NOTE (mristin):
        # We silence the logging to keep the test output clean.
        pass


class TestWithLlms(unittest.TestCase):
    def test_against_fake_ollama(self) -> None:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _FakeOllamaHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        try:
            with tempfile.TemporaryDirectory() as tmp_dir_str:
                path = pathlib.Path(tmp_dir_str) / "smt.json"
                path.write_text(
                    common.to_json(common.clean_environment()), encoding="utf-8"
                )

                proc = run_program(
                    [
                        "--path",
                        str(path),
                        "--select",
                        "with-llms",
                        "--llm",
                        "ollama",
                        "--ollama_host",
                        f"http://127.0.0.1:{server.server_address[1]}",
                        "--report_format",
                        "json",
                    ]
                )
        finally:
            server.shutdown()
            server.server_close()

        self.assertEqual(1, proc.returncode, proc.stderr)

        jsonable = json.loads(proc.stdout)
        self.assertEqual(["with-llms"], jsonable["groups"])
        self.assertEqual(5, len(jsonable["checks"]))
        for check in jsonable["checks"]:
            self.assertEqual("failed", check["status"])
            self.assertEqual(
                [
                    {
                        "level": "SUGGESTION",
                        "path": "Example.Weight",
                        "message": SUGGESTIONS[0]["explanation"],
                        "suggestion": "kg",
                    }
                ],
                check["findings"],
            )

        self.assertEqual(5, len(_FakeOllamaHandler.prompts))

    def test_unreachable_ollama(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir_str:
            path = pathlib.Path(tmp_dir_str) / "smt.json"
            path.write_text(
                common.to_json(common.clean_environment()), encoding="utf-8"
            )

            # NOTE (mristin):
            # Port 9 is the discard port which is practically never served.
            proc = run_program(
                [
                    "--path",
                    str(path),
                    "--llm",
                    "ollama",
                    "--ollama_host",
                    "http://127.0.0.1:9",
                    "--ollama_timeout",
                    "5",
                ]
            )

        self.assertEqual(1, proc.returncode, proc.stderr)
        self.assertIn("[PASSED] lint.meta_model", proc.stdout)
        self.assertIn("[ERROR] with-llms", proc.stdout)


if __name__ == "__main__":
    unittest.main()
