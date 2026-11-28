# SPDX-FileCopyrightText: 2026 aas-smt-verification AUTHORS
#
# SPDX-License-Identifier: MIT

"""Run a battery of checks on an AAS Submodel Template."""

import argparse
import os
import pathlib
import sys
from typing import List, Optional, Sequence, Tuple

import aas_smt_verification_with_llms.llm
from icontract import ensure

import aas_smt_verification
from aas_smt_verification import checks, loading, reporting

assert aas_smt_verification.__doc__ == __doc__

_DEFAULT_OPENAI_MODEL = "gpt-5-2025-08-07"
_DEFAULT_OLLAMA_MODEL = "llama3.1"
_DEFAULT_OLLAMA_HOST = "http://localhost:11434"


def _build_parser(prog: str) -> argparse.ArgumentParser:
    """Build the parser of the command-line arguments."""
    parser = argparse.ArgumentParser(prog=prog, description=__doc__)

    group_choices = [group.value for group in checks.Group]

    parser.add_argument(
        "--path",
        help=(
            "Path to the submodel template as an AAS environment in JSON (.json), "
            "XML (.xml) or as an AAS package (.aasx)"
        ),
        required=True,
    )
    parser.add_argument(
        "--aas_version",
        help=(
            "Version of the AAS meta-model of the submodel template "
            f"(default: {loading.DEFAULT_AAS_VERSION.value}); XML files are checked "
            "to be in the namespace of this version, while JSON files do not "
            "indicate the version, so they are simply assumed to be of this version"
        ),
        choices=[aas_version.value for aas_version in loading.AasVersion],
        default=loading.DEFAULT_AAS_VERSION.value,
    )
    parser.add_argument(
        "--report_path",
        help="If set, write the report to this file instead of STDOUT",
    )
    parser.add_argument(
        "--report_format",
        help="Format of the report",
        choices=[report_format.value for report_format in reporting.Format],
        default=reporting.Format.TEXT.value,
    )
    parser.add_argument(
        "--select",
        help=(
            "If set, run only the selected groups of checks, given as "
            "a space-separated list of: " + " ".join(group_choices)
        ),
        metavar="",
        nargs="+",
        choices=group_choices,
    )
    parser.add_argument(
        "--skip",
        help=(
            "If set, skip the given groups of checks, given as "
            "a space-separated list of: " + " ".join(group_choices)
        ),
        metavar="",
        nargs="+",
        choices=group_choices,
    )
    parser.add_argument(
        "--llm",
        help=(
            "LLM backend for the checks with LLMs; "
            "required unless you skip with-llms"
        ),
        choices=["openai", "ollama"],
    )
    parser.add_argument(
        "--openai_api_key_file",
        help=(
            "Path to the file containing the OpenAI API key; "
            "if not set, the environment variable OPENAI_API_KEY is used"
        ),
    )
    parser.add_argument(
        "--openai_model",
        help=f"OpenAI model name (default: {_DEFAULT_OPENAI_MODEL})",
        default=_DEFAULT_OPENAI_MODEL,
    )
    parser.add_argument(
        "--ollama_model",
        help=f"Ollama model name (default: {_DEFAULT_OLLAMA_MODEL})",
        default=_DEFAULT_OLLAMA_MODEL,
    )
    parser.add_argument(
        "--ollama_host",
        help=(
            "Ollama host URL; if not set, the environment variable OLLAMA_HOST "
            f"is used, or {_DEFAULT_OLLAMA_HOST} if the variable is not set"
        ),
    )
    parser.add_argument(
        "--ollama_timeout",
        help="HTTP timeout in seconds for Ollama (default: 60)",
        type=float,
        default=60.0,
    )
    parser.add_argument(
        "--version", help="Show the current version and exit", action="store_true"
    )

    return parser


def _determine_groups(
    select: Optional[Sequence[str]], skip: Optional[Sequence[str]]
) -> List[checks.Group]:
    """Determine the groups of checks to be run based on ``--select`` and ``--skip``."""
    selected = (
        [checks.Group(value) for value in select]
        if select is not None
        else list(checks.Group)
    )
    skipped = {checks.Group(value) for value in skip} if skip is not None else set()

    # NOTE (mristin):
    # We keep the order of the enumeration so that the report is deterministic.
    return [
        group for group in checks.Group if group in selected and group not in skipped
    ]


@ensure(lambda result: (result[0] is not None) ^ (result[1] is not None))
def _create_llm_client(
    args: argparse.Namespace,
) -> Tuple[Optional[aas_smt_verification_with_llms.llm.Client], Optional[str]]:
    """
    Create the LLM client based on the command-line arguments.

    :return: the client, or the error, if any
    """
    if args.llm is None:
        return None, (
            "The checks with LLMs need an LLM backend: specify --llm, "
            "or skip these checks with --skip with-llms"
        )

    if args.llm == "openai":
        api_key: Optional[str]
        if args.openai_api_key_file is not None:
            api_key_file = pathlib.Path(args.openai_api_key_file)
            try:
                api_key = api_key_file.read_text(encoding="utf-8").strip()
            except Exception as exception:
                return None, (
                    f"Failed to read --openai_api_key_file {api_key_file}: {exception}"
                )
        else:
            api_key = os.environ.get("OPENAI_API_KEY", None)

        if api_key is None or len(api_key) == 0:
            return None, (
                "The OpenAI API key is missing: specify --openai_api_key_file "
                "or set the environment variable OPENAI_API_KEY"
            )

        return (
            aas_smt_verification_with_llms.llm.OpenAI(
                api_key=api_key, model=args.openai_model
            ),
            None,
        )

    if args.llm == "ollama":
        host = (
            args.ollama_host
            if args.ollama_host is not None
            else os.environ.get("OLLAMA_HOST", _DEFAULT_OLLAMA_HOST)
        )

        return (
            aas_smt_verification_with_llms.llm.Ollama(
                host=host,
                model=args.ollama_model,
                timeout=float(args.ollama_timeout),
            ),
            None,
        )

    raise AssertionError(f"Unhandled --llm: {args.llm!r}")


def main(prog: str, argv: Optional[Sequence[str]] = None) -> int:
    """
    Execute the main routine.

    :param prog: name of the program to be displayed in the help
    :param argv: command-line arguments; if None, taken from :py:data:`sys.argv`
    :return: exit code: 0 if all the checks passed, 1 otherwise
    """
    parser = _build_parser(prog=prog)

    actual_argv = list(argv) if argv is not None else sys.argv[1:]

    # NOTE (mristin):
    # The module ``argparse`` is not flexible enough to understand special options
    # such as ``--version`` so we manually hard-wire.
    if "--version" in actual_argv and "--help" not in actual_argv:
        print(aas_smt_verification.__version__)
        return 0

    args = parser.parse_args(actual_argv)

    groups = _determine_groups(select=args.select, skip=args.skip)
    if len(groups) == 0:
        print(
            "No checks to run, as all the groups of checks were skipped or none "
            "were selected.",
            file=sys.stderr,
        )
        return 1

    client: Optional[aas_smt_verification_with_llms.llm.Client] = None
    if checks.Group.WITH_LLMS in groups:
        client, client_error = _create_llm_client(args)
        if client_error is not None:
            print(client_error, file=sys.stderr)
            return 1

    path = pathlib.Path(args.path)
    aas_version = loading.AasVersion(args.aas_version)

    environment, load_error = loading.load(path, aas_version)
    if load_error is not None:
        print(load_error, file=sys.stderr)
        return 1

    assert environment is not None

    outcomes = checks.run(environment=environment, groups=groups, client=client)

    report = reporting.render(
        report_format=reporting.Format(args.report_format),
        path=str(path),
        aas_version=aas_version,
        groups=groups,
        outcomes=outcomes,
    )

    if args.report_path is None:
        sys.stdout.write(report)
    else:
        report_path = pathlib.Path(args.report_path)
        try:
            report_path.write_text(report, encoding="utf-8")
        except Exception as exception:
            print(
                f"Failed to write the report to {report_path}: {exception}",
                file=sys.stderr,
            )
            return 1

    if all(
        outcome.status in (checks.Status.PASSED, checks.Status.SKIPPED)
        for outcome in outcomes
    ):
        return 0

    return 1


def entry_point() -> int:
    """Provide an entry point for a console script."""
    return main(prog="aas-smt-verification")


if __name__ == "__main__":
    sys.exit(main(prog="aas-smt-verification"))
