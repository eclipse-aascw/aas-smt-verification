# SPDX-FileCopyrightText: 2026 aas-smt-verification AUTHORS
#
# SPDX-License-Identifier: MIT

"""Load the AAS environment holding the submodel template from JSON, XML or AASX."""

import enum
import json
import pathlib
from typing import List, Optional, Tuple, Union

import aas_core3.jsonization
import aas_core3.types
import aas_core3.xmlization
import aas_core3_1.jsonization
import aas_core3_1.types
import aas_core3_1.xmlization
import aas_core3_2.jsonization
import aas_core3_2.types
import aas_core3_2.xmlization
import aas_package3
import aas_smt_lint.common
import aas_smt_lint.v3_0
import aas_smt_lint.v3_1
import aas_smt_lint.v3_2
from icontract import ensure


class AasVersion(enum.Enum):
    """Enumerate the supported versions of the AAS meta-model."""

    V3_0 = "3.0"
    V3_1 = "3.1"
    V3_2 = "3.2"


DEFAULT_AAS_VERSION = AasVersion.V3_1

#: AAS environment in one of the supported versions of the meta-model
Environment = Union[
    aas_core3.types.Environment,
    aas_core3_1.types.Environment,
    aas_core3_2.types.Environment,
]


@ensure(lambda result: (result[0] is not None) ^ (result[1] is not None))
def deserialize_environment(
    text: str, aas_version: AasVersion
) -> Tuple[Optional[Environment], Optional[str]]:
    """
    De-serialize the AAS environment from the ``text`` either as JSON or XML.

    We determine the format based on the first non-whitespace character.

    :return: the environment, or the error, if any
    """
    stripped = text.lstrip()
    if len(stripped) == 0:
        return None, "There is no text to be de-serialized"

    if stripped[0] == "{":
        try:
            jsonable = json.loads(stripped)
        except json.JSONDecodeError as exception:
            return None, f"Failed to parse JSON: {exception}"

        # NOTE (mristin):
        # JSON does not tell the version of the meta-model, so we simply assume
        # the version given by the user.
        try:
            if aas_version is AasVersion.V3_0:
                return aas_core3.jsonization.environment_from_jsonable(jsonable), None
            if aas_version is AasVersion.V3_1:
                return aas_core3_1.jsonization.environment_from_jsonable(jsonable), None
            if aas_version is AasVersion.V3_2:
                return aas_core3_2.jsonization.environment_from_jsonable(jsonable), None
        except (
            aas_core3.jsonization.DeserializationException,
            aas_core3_1.jsonization.DeserializationException,
            aas_core3_2.jsonization.DeserializationException,
        ) as exception:
            return None, f"Failed to de-serialize from JSON: {exception}"

        raise AssertionError(f"Unhandled AAS version: {aas_version}")

    if stripped[0] == "<":
        expected_namespace = {
            AasVersion.V3_0: aas_core3.xmlization.NAMESPACE,
            AasVersion.V3_1: aas_core3_1.xmlization.NAMESPACE,
            AasVersion.V3_2: aas_core3_2.xmlization.NAMESPACE,
        }[aas_version]

        namespace = aas_smt_lint.common.sniff_xml_namespace(stripped)
        if namespace is not None and namespace != expected_namespace:
            return None, (
                f"The root element is in the XML namespace {namespace!r}, "
                f"but expected the namespace {expected_namespace!r} "
                f"of the AAS version {aas_version.value}; "
                f"did you specify the correct --aas_version?"
            )

        try:
            if aas_version is AasVersion.V3_0:
                return aas_core3.xmlization.environment_from_str(stripped), None
            if aas_version is AasVersion.V3_1:
                return aas_core3_1.xmlization.environment_from_str(stripped), None
            if aas_version is AasVersion.V3_2:
                return aas_core3_2.xmlization.environment_from_str(stripped), None
        except Exception as exception:
            # NOTE (mristin):
            # The XML parser raises its own exceptions on malformed XML, so we
            # catch them all here.
            return None, f"Failed to de-serialize from XML: {exception}"

        raise AssertionError(f"Unhandled AAS version: {aas_version}")

    return None, (
        f"Unrecognized first non-whitespace character {stripped[0]!r}, "
        f"so we do not know whether to de-serialize from JSON or XML"
    )


@ensure(lambda result: (result[0] is not None) ^ (result[1] is not None))
def _load_from_aasx(
    path: pathlib.Path, aas_version: AasVersion
) -> Tuple[Optional[Environment], Optional[str]]:
    """
    Load the AAS environment from all the specs in the AASX package at ``path``.

    If there are multiple specs in the package, we merge them into a single
    environment.

    :return: the environment, or the error, if any
    """
    try:
        with aas_package3.Packaging().open_read(path) as package:
            specs = package.specs()

            if len(specs) == 0:
                return None, f"The AASX package {path} contains no AAS specs"

            environments: List[Environment] = []
            spec_paths: List[pathlib.Path] = []

            for spec in specs:
                # NOTE (mristin):
                # The spec URI is absolute within the package (e.g., ``/aasx/x.xml``).
                # We report it as if it were a path nested in the AASX.
                spec_path = path / spec.uri.lstrip("/")

                try:
                    text = spec.read_all_text()
                except UnicodeDecodeError as exception:
                    return None, f"Failed to decode {spec_path} as UTF-8: {exception}"

                environment, error = deserialize_environment(text, aas_version)
                if error is not None:
                    return None, f"Failed to de-serialize {spec_path}: {error}"

                assert environment is not None
                environments.append(environment)
                spec_paths.append(spec_path)

    except aas_package3.InvalidPackageError as exception:
        return None, f"Invalid AASX package {path}: {exception}"
    except Exception as exception:
        return None, f"Failed to read the AASX package {path}: {exception}"

    if len(environments) == 1:
        return environments[0], None

    if aas_version is AasVersion.V3_0:
        merged, _, merge_errors = aas_smt_lint.v3_0.merge_environments(
            environments=environments, paths=spec_paths
        )
    elif aas_version is AasVersion.V3_1:
        merged, _, merge_errors = aas_smt_lint.v3_1.merge_environments(
            environments=environments, paths=spec_paths
        )
    elif aas_version is AasVersion.V3_2:
        merged, _, merge_errors = aas_smt_lint.v3_2.merge_environments(
            environments=environments, paths=spec_paths
        )
    else:
        raise AssertionError(f"Unhandled AAS version: {aas_version}")

    if merge_errors is not None:
        joined = "\n".join(f"* {error}" for error in merge_errors)
        return None, f"Failed to merge the specs of the AASX package {path}:\n{joined}"

    assert merged is not None
    return merged, None


@ensure(lambda result: (result[0] is not None) ^ (result[1] is not None))
def load(
    path: pathlib.Path, aas_version: AasVersion
) -> Tuple[Optional[Environment], Optional[str]]:
    """
    Load the AAS environment with the submodel template(s) from ``path``.

    If ``path`` ends with ``.aasx``, we read it as an AAS package. Otherwise, we read
    it as a text file and de-serialize it either from JSON or XML.

    :return: the environment, or the error, if any
    """
    if not path.exists():
        return None, f"The path does not exist: {path}"

    if not path.is_file():
        return None, f"The path is not a file: {path}"

    if path.suffix.lower() == ".aasx":
        return _load_from_aasx(path, aas_version)

    try:
        text = path.read_text(encoding="utf-8-sig")
    except Exception as exception:
        return None, f"Failed to read {path}: {exception}"

    environment, error = deserialize_environment(text, aas_version)
    if error is not None:
        return None, f"Failed to de-serialize {path}: {error}"

    return environment, None
