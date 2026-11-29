# SPDX-FileCopyrightText: 2026 aas-smt-verification AUTHORS
#
# SPDX-License-Identifier: MIT

"""Provide test fixtures shared across the tests."""

import json
import pathlib

import aas_core3_1.jsonization
import aas_core3_1.types
import aas_core3_1.xmlization
import aas_core3_2.jsonization
import aas_core3_2.types
import aas_core3_2.xmlization
import aas_package3
from aas_core3 import (
    jsonization as aas_jsonization,
    types as aas_types,
    xmlization as aas_xmlization,
)


def _external_reference(value: str) -> aas_types.Reference:
    return aas_types.Reference(
        type=aas_types.ReferenceTypes.EXTERNAL_REFERENCE,
        keys=[aas_types.Key(type=aas_types.KeyTypes.GLOBAL_REFERENCE, value=value)],
    )


def clean_environment(
    submodel_id: str = "urn:example:submodel",
    concept_description_id: str = "urn:example:cd:weight",
) -> aas_types.Environment:
    """Create a minimal submodel template which passes all the lint checks."""
    return aas_types.Environment(
        submodels=[
            aas_types.Submodel(
                id=submodel_id,
                id_short="Example",
                kind=aas_types.ModellingKind.TEMPLATE,
                semantic_id=_external_reference("urn:example:semantic:submodel"),
                submodel_elements=[
                    aas_types.Property(
                        id_short="Weight",
                        value_type=aas_types.DataTypeDefXSD.DOUBLE,
                        semantic_id=_external_reference(concept_description_id),
                        description=[
                            aas_types.LangStringTextType("en", "Weight of the product")
                        ],
                        qualifiers=[
                            aas_types.Qualifier(
                                type="SMT/Cardinality",
                                value_type=aas_types.DataTypeDefXSD.STRING,
                                value="One",
                                kind=aas_types.QualifierKind.TEMPLATE_QUALIFIER,
                            )
                        ],
                    )
                ],
            )
        ],
        concept_descriptions=[
            aas_types.ConceptDescription(id=concept_description_id, id_short="Weight")
        ],
    )


def environment_with_lint_issues() -> aas_types.Environment:
    """Create a submodel which is an instance instead of a template."""
    environment = clean_environment()
    assert environment.submodels is not None
    environment.submodels[0].kind = aas_types.ModellingKind.INSTANCE
    return environment


def to_json(environment: aas_types.Environment) -> str:
    """Serialize the ``environment`` to JSON text."""
    return json.dumps(aas_jsonization.to_jsonable(environment), indent=2)


def to_xml(environment: aas_types.Environment) -> str:
    """Serialize the ``environment`` to XML text."""
    return aas_xmlization.to_str(environment)


def to_v3_1(environment: aas_types.Environment) -> aas_core3_1.types.Environment:
    """Convert the ``environment`` to the version 3.1 of the meta-model."""
    return aas_core3_1.jsonization.environment_from_jsonable(
        aas_jsonization.to_jsonable(environment)
    )


def to_xml_v3_1(environment: aas_types.Environment) -> str:
    """Serialize the ``environment`` to XML text of the version 3.1."""
    return aas_core3_1.xmlization.to_str(to_v3_1(environment))


def to_v3_2(environment: aas_types.Environment) -> aas_core3_2.types.Environment:
    """Convert the ``environment`` to the version 3.2 of the meta-model."""
    return aas_core3_2.jsonization.environment_from_jsonable(
        aas_jsonization.to_jsonable(environment)
    )


def to_xml_v3_2(environment: aas_types.Environment) -> str:
    """Serialize the ``environment`` to XML text of the version 3.2."""
    return aas_core3_2.xmlization.to_str(to_v3_2(environment))


def write_aasx(path: pathlib.Path, specs: list[tuple[str, str, str]]) -> None:
    """
    Write an AAS package at ``path`` with the given ``specs``.

    Each spec is given as (part URI, content type, text).
    """
    with aas_package3.Packaging().create(path) as package:
        for uri, content_type, text in specs:
            part = package.put_part(uri, content_type, text.encode("utf-8"))
            package.make_spec(part)

        package.flush()
