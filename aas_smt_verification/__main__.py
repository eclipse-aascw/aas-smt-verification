# SPDX-FileCopyrightText: 2026 aas-smt-verification AUTHORS
#
# SPDX-License-Identifier: MIT

"""Run aas-smt-verification as Python module."""

import sys

import aas_smt_verification.main

if __name__ == "__main__":
    # NOTE (mristin):
    # The ``prog`` needs to be set in the argparse. Otherwise, the program name in
    # the help shown to the user will be ``__main__``.
    sys.exit(aas_smt_verification.main.main(prog="aas_smt_verification"))
