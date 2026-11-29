# SPDX-FileCopyrightText: 2026 aas-smt-verification AUTHORS
#
# SPDX-License-Identifier: MIT

# pylint: disable=missing-docstring

import contextlib
import io
import json
import os
import pathlib
import tempfile
import unittest
import unittest.mock
from typing import Sequence, Tuple

import aas_smt_verification_with_llms.llm

import aas_smt_verification
from aas_smt_verification import checks, main
from tests import common


def run_main(argv: Sequence[str]) -> Tuple[int, str, str]:
    """Run the main routine in-process and capture (exit code, STDOUT, STDERR)."""
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        exit_code = main.main(prog="aas-smt-verification", argv=argv)

    return exit_code, stdout.getvalue(), stderr.getvalue()


class TestDetermineGroups(unittest.TestCase):
    def test_default(self) -> None:
        self.assertEqual(list(checks.Group), main._determine_groups(None, None))

    def test_select(self) -> None:
        self.assertEqual(
            [checks.Group.WITH_LLMS], main._determine_groups(["with-llms"], None)
        )

    def test_skip(self) -> None:
        self.assertEqual(
            [checks.Group.LINT], main._determine_groups(None, ["with-llms"])
        )

    def test_select_and_skip(self) -> None:
        self.assertEqual([], main._determine_groups(["lint"], ["lint"]))

    def test_order_is_deterministic(self) -> None:
        self.assertEqual(
            list(checks.Group), main._determine_groups(["with-llms", "lint"], None)
        )


class TestMain(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_dir = pathlib.Path(self._tmp_dir.name)

        self.clean_path = self.tmp_dir / "clean.json"
        self.clean_path.write_text(common.to_json(common.clean_environment()), "utf-8")

        self.issues_path = self.tmp_dir / "issues.json"
        self.issues_path.write_text(
            common.to_json(common.environment_with_lint_issues()), "utf-8"
        )

    def tearDown(self) -> None:
        self._tmp_dir.cleanup()

    def test_version(self) -> None:
        exit_code, stdout, _ = run_main(["--version"])
        self.assertEqual(0, exit_code)
        self.assertEqual(aas_smt_verification.__version__ + "\n", stdout)

    def test_clean_lint_to_stdout(self) -> None:
        exit_code, stdout, stderr = run_main(
            ["--path", str(self.clean_path), "--skip", "with-llms"]
        )
        self.assertEqual(0, exit_code, stderr)
        self.assertEqual("", stderr)
        self.assertIn(f"Verified: {self.clean_path}", stdout)
        self.assertIn("[PASSED] lint.cardinality", stdout)
        self.assertNotIn("with-llms", stdout.replace("Groups of checks: lint", ""))

    def test_aas_version(self) -> None:
        for aas_version in ("3.0", "3.1", "3.2"):
            with self.subTest(aas_version=aas_version):
                exit_code, stdout, stderr = run_main(
                    [
                        "--path",
                        str(self.clean_path),
                        "--aas_version",
                        aas_version,
                        "--skip",
                        "with-llms",
                    ]
                )
                self.assertEqual(0, exit_code, stderr)
                self.assertIn(f"AAS version: {aas_version}", stdout)

    def test_default_aas_version_is_3_1(self) -> None:
        _, stdout, _ = run_main(["--path", str(self.clean_path), "--skip", "with-llms"])
        self.assertIn("AAS version: 3.1", stdout)

    def test_issues_lead_to_exit_code_1(self) -> None:
        exit_code, stdout, _ = run_main(
            ["--path", str(self.issues_path), "--select", "lint"]
        )
        self.assertEqual(1, exit_code)
        self.assertIn("[FAILED] lint.all_submodels_are_templates", stdout)

    def test_report_path(self) -> None:
        report_path = self.tmp_dir / "report.json"
        exit_code, stdout, stderr = run_main(
            [
                "--path",
                str(self.clean_path),
                "--skip",
                "with-llms",
                "--report_format",
                "json",
                "--report_path",
                str(report_path),
            ]
        )
        self.assertEqual(0, exit_code, stderr)
        self.assertEqual("", stdout)

        jsonable = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(["lint"], jsonable["groups"])
        self.assertTrue(
            all(check["status"] == "passed" for check in jsonable["checks"])
        )

    def test_unwritable_report_path(self) -> None:
        exit_code, _, stderr = run_main(
            [
                "--path",
                str(self.clean_path),
                "--skip",
                "with-llms",
                "--report_path",
                str(self.tmp_dir / "non-existing" / "report.txt"),
            ]
        )
        self.assertEqual(1, exit_code)
        self.assertIn("Failed to write the report", stderr)

    def test_missing_file(self) -> None:
        exit_code, stdout, stderr = run_main(
            ["--path", str(self.tmp_dir / "missing.json"), "--skip", "with-llms"]
        )
        self.assertEqual(1, exit_code)
        self.assertEqual("", stdout)
        self.assertIn("The path does not exist", stderr)

    def test_nothing_selected(self) -> None:
        exit_code, _, stderr = run_main(
            ["--path", str(self.clean_path), "--select", "lint", "--skip", "lint"]
        )
        self.assertEqual(1, exit_code)
        self.assertIn("No checks to run", stderr)

    def test_with_llms_without_backend(self) -> None:
        exit_code, stdout, stderr = run_main(["--path", str(self.clean_path)])
        self.assertEqual(1, exit_code)
        self.assertEqual("", stdout)
        self.assertIn("--skip with-llms", stderr)

    def test_openai_without_key(self) -> None:
        with unittest.mock.patch.dict(os.environ, {}, clear=True):
            exit_code, _, stderr = run_main(
                ["--path", str(self.clean_path), "--llm", "openai"]
            )
        self.assertEqual(1, exit_code)
        self.assertIn("The OpenAI API key is missing", stderr)

    def test_openai_with_missing_key_file(self) -> None:
        exit_code, _, stderr = run_main(
            [
                "--path",
                str(self.clean_path),
                "--llm",
                "openai",
                "--openai_api_key_file",
                str(self.tmp_dir / "missing-key.txt"),
            ]
        )
        self.assertEqual(1, exit_code)
        self.assertIn("Failed to read --openai_api_key_file", stderr)

    def test_openai_client_is_created_from_key_file(self) -> None:
        key_path = self.tmp_dir / "key.txt"
        key_path.write_text("sk-test\n", encoding="utf-8")

        args = main._build_parser("test").parse_args(
            [
                "--path",
                "irrelevant.json",
                "--llm",
                "openai",
                "--openai_api_key_file",
                str(key_path),
                "--openai_model",
                "some-model",
            ]
        )
        client, error = main._create_llm_client(args)
        self.assertIsNone(error)
        self.assertIsInstance(client, aas_smt_verification_with_llms.llm.OpenAI)
        assert client is not None
        self.assertEqual("some-model", client.model)

    def test_ollama_model_with_tag(self) -> None:
        args = main._build_parser("test").parse_args(
            [
                "--path",
                "irrelevant.json",
                "--llm",
                "ollama",
                "--ollama_model",
                "qwen3:1.7b",
            ]
        )
        client, error = main._create_llm_client(args)

        self.assertIsNone(error)
        assert client is not None
        self.assertEqual("qwen3:1.7b", client.model)

    def test_ollama_host_from_environment(self) -> None:
        args = main._build_parser("test").parse_args(
            ["--path", "irrelevant.json", "--llm", "ollama"]
        )
        with unittest.mock.patch.dict(
            os.environ, {"OLLAMA_HOST": "http://somewhere:1234"}
        ):
            client, error = main._create_llm_client(args)

        self.assertIsNone(error)
        assert isinstance(client, aas_smt_verification_with_llms.llm.Ollama)
        self.assertEqual("http://somewhere:1234", client.host)


if __name__ == "__main__":
    unittest.main()
