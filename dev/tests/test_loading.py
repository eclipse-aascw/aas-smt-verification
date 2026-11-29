# SPDX-FileCopyrightText: 2026 aas-smt-verification AUTHORS
#
# SPDX-License-Identifier: MIT

# pylint: disable=missing-docstring

import pathlib
import tempfile
import unittest

import aas_core3_1.types
import aas_core3_2.types

from aas_smt_verification import loading
from aas_smt_verification.loading import AasVersion
from tests import common


class TestDeserializeEnvironment(unittest.TestCase):
    def test_json(self) -> None:
        environment, error = loading.deserialize_environment(
            common.to_json(common.clean_environment()), AasVersion.V3_0
        )
        self.assertIsNone(error)
        assert environment is not None
        self.assertEqual(1, len(list(environment.over_submodels_or_empty())))

    def test_xml(self) -> None:
        environment, error = loading.deserialize_environment(
            "\n  " + common.to_xml(common.clean_environment()), AasVersion.V3_0
        )
        self.assertIsNone(error)
        assert environment is not None
        self.assertEqual(1, len(list(environment.over_submodels_or_empty())))

    def test_empty(self) -> None:
        _, error = loading.deserialize_environment("  \n", AasVersion.V3_0)
        self.assertEqual("There is no text to be de-serialized", error)

    def test_unrecognized(self) -> None:
        _, error = loading.deserialize_environment("something", AasVersion.V3_0)
        assert error is not None
        self.assertIn("Unrecognized first non-whitespace character 's'", error)

    def test_invalid_json(self) -> None:
        _, error = loading.deserialize_environment("{", AasVersion.V3_0)
        assert error is not None
        self.assertTrue(error.startswith("Failed to parse JSON"), error)

    def test_json_not_an_environment(self) -> None:
        _, error = loading.deserialize_environment('{"submodels": 1}', AasVersion.V3_0)
        assert error is not None
        self.assertTrue(error.startswith("Failed to de-serialize from JSON"), error)

    def test_json_as_v3_1(self) -> None:
        environment, error = loading.deserialize_environment(
            common.to_json(common.clean_environment()), AasVersion.V3_1
        )
        self.assertIsNone(error)
        self.assertIsInstance(environment, aas_core3_1.types.Environment)

    def test_xml_as_v3_1(self) -> None:
        environment, error = loading.deserialize_environment(
            common.to_xml_v3_1(common.clean_environment()), AasVersion.V3_1
        )
        self.assertIsNone(error)
        self.assertIsInstance(environment, aas_core3_1.types.Environment)

    def test_xml_as_v3_2(self) -> None:
        environment, error = loading.deserialize_environment(
            common.to_xml_v3_2(common.clean_environment()), AasVersion.V3_2
        )
        self.assertIsNone(error)
        self.assertIsInstance(environment, aas_core3_2.types.Environment)

    def test_xml_in_namespace_of_another_version(self) -> None:
        for text, aas_version in (
            (common.to_xml(common.clean_environment()), AasVersion.V3_1),
            (common.to_xml_v3_1(common.clean_environment()), AasVersion.V3_0),
            (common.to_xml_v3_1(common.clean_environment()), AasVersion.V3_2),
        ):
            with self.subTest(aas_version=aas_version):
                _, error = loading.deserialize_environment(text, aas_version)
                assert error is not None
                self.assertIn("did you specify the correct --aas_version?", error)

    def test_invalid_xml(self) -> None:
        _, error = loading.deserialize_environment("<something/>", AasVersion.V3_0)
        assert error is not None
        self.assertTrue(error.startswith("Failed to de-serialize from XML"), error)


class TestLoad(unittest.TestCase):
    def test_json_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = pathlib.Path(tmp_dir) / "smt.json"
            path.write_text(common.to_json(common.clean_environment()), "utf-8")

            environment, error = loading.load(path, AasVersion.V3_0)
            self.assertIsNone(error)
            self.assertIsNotNone(environment)

    def test_json_file_with_bom(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = pathlib.Path(tmp_dir) / "smt.json"
            path.write_text("﻿" + common.to_json(common.clean_environment()), "utf-8")

            _, error = loading.load(path, AasVersion.V3_0)
            self.assertIsNone(error)

    def test_xml_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = pathlib.Path(tmp_dir) / "smt.xml"
            path.write_text(common.to_xml(common.clean_environment()), "utf-8")

            environment, error = loading.load(path, AasVersion.V3_0)
            self.assertIsNone(error)
            self.assertIsNotNone(environment)

    def test_non_existing(self) -> None:
        _, error = loading.load(pathlib.Path("/non-existing/smt.json"), AasVersion.V3_0)
        self.assertEqual("The path does not exist: /non-existing/smt.json", error)

    def test_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            _, error = loading.load(pathlib.Path(tmp_dir), AasVersion.V3_0)
            assert error is not None
            self.assertTrue(error.startswith("The path is not a file"), error)

    def test_invalid_content(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = pathlib.Path(tmp_dir) / "smt.json"
            path.write_text("{", "utf-8")

            _, error = loading.load(path, AasVersion.V3_0)
            assert error is not None
            self.assertTrue(error.startswith(f"Failed to de-serialize {path}"), error)


class TestLoadAasx(unittest.TestCase):
    def test_single_xml_spec(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = pathlib.Path(tmp_dir) / "smt.aasx"
            common.write_aasx(
                path,
                [
                    (
                        "/aasx/smt.xml",
                        "text/xml",
                        common.to_xml(common.clean_environment()),
                    )
                ],
            )

            environment, error = loading.load(path, AasVersion.V3_0)
            self.assertIsNone(error)
            assert environment is not None
            self.assertEqual(
                ["urn:example:submodel"],
                [submodel.id for submodel in environment.over_submodels_or_empty()],
            )

    def test_single_json_spec(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = pathlib.Path(tmp_dir) / "smt.AASX"
            common.write_aasx(
                path,
                [
                    (
                        "/aasx/smt.json",
                        "application/json",
                        common.to_json(common.clean_environment()),
                    )
                ],
            )

            _, error = loading.load(path, AasVersion.V3_0)
            self.assertIsNone(error)

    def test_multiple_specs_are_merged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = pathlib.Path(tmp_dir) / "smt.aasx"
            first = common.clean_environment(
                submodel_id="urn:example:first", concept_description_id="urn:cd:1"
            )
            second = common.clean_environment(
                submodel_id="urn:example:second", concept_description_id="urn:cd:2"
            )
            common.write_aasx(
                path,
                [
                    ("/aasx/first.xml", "text/xml", common.to_xml(first)),
                    ("/aasx/second.json", "application/json", common.to_json(second)),
                ],
            )

            environment, error = loading.load(path, AasVersion.V3_0)
            self.assertIsNone(error)
            assert environment is not None
            self.assertEqual(
                {"urn:example:first", "urn:example:second"},
                {submodel.id for submodel in environment.over_submodels_or_empty()},
            )

    def test_multiple_specs_are_merged_v3_1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = pathlib.Path(tmp_dir) / "smt.aasx"
            first = common.clean_environment(
                submodel_id="urn:example:first", concept_description_id="urn:cd:1"
            )
            second = common.clean_environment(
                submodel_id="urn:example:second", concept_description_id="urn:cd:2"
            )
            common.write_aasx(
                path,
                [
                    ("/aasx/first.xml", "text/xml", common.to_xml_v3_1(first)),
                    ("/aasx/second.json", "application/json", common.to_json(second)),
                ],
            )

            environment, error = loading.load(path, AasVersion.V3_1)
            self.assertIsNone(error)
            self.assertIsInstance(environment, aas_core3_1.types.Environment)
            assert environment is not None
            self.assertEqual(2, len(list(environment.over_submodels_or_empty())))

    def test_multiple_specs_are_merged_v3_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = pathlib.Path(tmp_dir) / "smt.aasx"
            first = common.clean_environment(
                submodel_id="urn:example:first", concept_description_id="urn:cd:1"
            )
            second = common.clean_environment(
                submodel_id="urn:example:second", concept_description_id="urn:cd:2"
            )
            common.write_aasx(
                path,
                [
                    ("/aasx/first.xml", "text/xml", common.to_xml_v3_2(first)),
                    ("/aasx/second.json", "application/json", common.to_json(second)),
                ],
            )

            environment, error = loading.load(path, AasVersion.V3_2)
            self.assertIsNone(error)
            self.assertIsInstance(environment, aas_core3_2.types.Environment)

    def test_conflicting_specs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = pathlib.Path(tmp_dir) / "smt.aasx"
            text = common.to_xml(common.clean_environment())
            common.write_aasx(
                path,
                [
                    ("/aasx/first.xml", "text/xml", text),
                    ("/aasx/second.xml", "text/xml", text),
                ],
            )

            _, error = loading.load(path, AasVersion.V3_0)
            assert error is not None
            self.assertTrue(
                error.startswith("Failed to merge the specs of the AASX package"), error
            )

    def test_no_specs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = pathlib.Path(tmp_dir) / "smt.aasx"
            common.write_aasx(path, [])

            _, error = loading.load(path, AasVersion.V3_0)
            self.assertEqual(f"The AASX package {path} contains no AAS specs", error)

    def test_invalid_spec(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = pathlib.Path(tmp_dir) / "smt.aasx"
            common.write_aasx(path, [("/aasx/smt.xml", "text/xml", "<broken")])

            _, error = loading.load(path, AasVersion.V3_0)
            assert error is not None
            self.assertTrue(
                error.startswith(f"Failed to de-serialize {path / 'aasx/smt.xml'}"),
                error,
            )

    def test_not_a_zip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = pathlib.Path(tmp_dir) / "smt.aasx"
            path.write_bytes(b"not a zip")

            environment, error = loading.load(path, AasVersion.V3_0)
            self.assertIsNone(environment)
            self.assertIsNotNone(error)


if __name__ == "__main__":
    unittest.main()
