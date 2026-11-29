************
Contributing
************

Coordinate First
================
Before you create a pull request, please `create a new issue`_ first to coordinate.

.. _create a new issue: https://github.com/eclipse-aascw/aas-smt-verification/issues/new

Create a Development Environment
================================
We usually develop in a `virtual environment`_.
To create one, change to the root directory of the repository and invoke:

.. code-block::

    python -m venv venv

Activate it on *nix (Linux, Mac, *etc.*):

.. code-block::

    source venv/bin/activate

and on Windows:

.. code-block::

    venv\Scripts\activate

.. _virtual environment: https://docs.python.org/3/tutorial/venv.html

Install the package in editable mode together with the development dependencies:

.. code-block::

    pip3 install --editable .
    pip3 install --editable dev

Structure
=========

.. code-block::

    aas-smt-verification/
    ├── aas_smt_verification/       Main Python package
    │   ├── main.py                 Entry point (aas-smt-verification console command)
    │   ├── loading.py              Loading of JSON, XML and AASX
    │   ├── checks.py               The battery of checks
    │   └── reporting.py            Rendering of the report
    ├── dev/                        Development tooling (separate installable package)
    │   ├── continuous_integration/ Pre-commit and CI scripts
    │   └── tests/                  Unit and end-to-end tests
    └── pyproject.toml              Package configuration

Pre-commit Checks
=================
Run the pre-commit checks from the repository root:

.. code-block::

    python dev/continuous_integration/precommit.py

Many checks can fix the code automatically:

.. code-block::

    python dev/continuous_integration/precommit.py --overwrite

Use ``--select`` and ``--skip`` to run only a part of the checks.
The ``--help`` snippets in the README are checked only on Python 3.12, as the output of ``argparse`` differs between the versions.

Commit Messages
===============
Follow `the guidelines on commit messages`_: imperative mood, subject line of at most 50 characters, no trailing period, and an empty line between the subject and the body.

.. _the guidelines on commit messages: https://chris.beams.io/posts/git-commit/
