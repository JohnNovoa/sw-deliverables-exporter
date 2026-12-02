"""
COM-free tests: config loading, naming patterns, folder classification and
.prtprp parsing. Run with:  .venv\\Scripts\\python -m unittest discover tests
"""

import json
import os
import tempfile
import unittest
from pathlib import Path

from exporter.config import ConfigError, load_config, save_config
from exporter.naming import (
    build_export_name,
    check_part_rule,
    is_valid_part_code,
    part_rule_error,
    pattern_property_names,
    preview_export_name,
)
from exporter.output_layout import get_classified_output_folder
from exporter.property_file import load_value_orders, read_property_file

PRTPRP = """<?xml version="1.0" encoding="utf-8"?>
<CPTemplate>
  <Control Type="TextBox" PropName="Description" Label="Description" />
  <Control Type="ComboBox" PropName="Material Type" Label="Material type">
    <Data SourceType="List" Path="">
      <Item>Plastic</Item><Item>Metal</Item><Item>Wood</Item>
    </Data>
  </Control>
  <Control Type="ComboBox" PropName="Process" Label="Process">
    <Data SourceType="Excel" Path="Z:\\missing.xlsx" SheetIndex="1" Range="A1:A5" />
  </Control>
</CPTemplate>
"""


def fake_reader(values):
    def read(_model, names):
        for name in names:
            if values.get(name):
                return values[name]
        return ""
    return read


class TempDirTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self._env = os.environ.pop("SWDE_CONFIG", None)

    def tearDown(self):
        self._tmp.cleanup()
        if self._env is not None:
            os.environ["SWDE_CONFIG"] = self._env


class ConfigTests(TempDirTest):
    def test_defaults_without_file(self):
        config = load_config(base_dir=self.tmp)
        self.assertIsNone(config.source_path)
        self.assertEqual(config.folder_levels, ())
        self.assertEqual(config.part_code_regex, "")
        self.assertTrue(config.output_folder.endswith("Deliverables"))
        self.assertTrue(config.stl_macro_path.endswith("ExportSTL.swp"))
        self.assertEqual(config.stl_module_name, "ExportSTL1")

    def test_partial_file_merges_with_defaults_and_ignores_comments(self):
        path = self.tmp / "config.json"
        path.write_text(json.dumps({
            "_comment": "ignored",
            "output_folder": "out",
            "classification": {"folder_levels": ["Material Type"], "_note": "x"},
            "dxf": {"rule": {"property": "Process", "values": ["Laser Cut"]}},
        }), encoding="utf-8")

        config = load_config(base_dir=self.tmp)
        self.assertEqual(config.source_path, path)
        self.assertEqual(Path(config.output_folder), self.tmp / "out")
        self.assertEqual(config.folder_levels, ("Material Type",))
        self.assertEqual(config.undefined_folder, "Undefined")
        self.assertEqual(config.dxf_rule.values, frozenset({"laser cut"}))
        self.assertTrue(config.exports["stl"])

    def test_example_config_is_valid(self):
        example = Path(__file__).resolve().parent.parent / "config.example.json"
        config = load_config(example)
        self.assertEqual(config.folder_levels, ())

    def test_env_var_and_explicit_path(self):
        path = self.tmp / "custom.json"
        path.write_text("{}", encoding="utf-8")
        os.environ["SWDE_CONFIG"] = str(path)
        try:
            self.assertEqual(load_config(base_dir=self.tmp).source_path, path)
        finally:
            del os.environ["SWDE_CONFIG"]

        with self.assertRaises(ConfigError):
            load_config(self.tmp / "nope.json")

    def test_invalid_values_raise_readable_errors(self):
        path = self.tmp / "config.json"
        path.write_text('{"exports": {"stl": "yes"}}', encoding="utf-8")
        with self.assertRaisesRegex(ConfigError, "exports.stl"):
            load_config(base_dir=self.tmp)

        path.write_text("{not json", encoding="utf-8")
        with self.assertRaisesRegex(ConfigError, "not valid JSON"):
            load_config(base_dir=self.tmp)

    def test_relative_macro_folder_follows_config_then_program(self):
        program = self.tmp / "program"
        (program / "macros").mkdir(parents=True)
        kit = self.tmp / "kit"
        (kit / "Macros").mkdir(parents=True)
        (kit / "Automation").mkdir()

        own = kit / "Automation" / "own.json"
        own.write_text(json.dumps({"macros": {"folder": "..\\Macros"}}), encoding="utf-8")
        config = load_config(own, base_dir=program)
        self.assertEqual(Path(config.stl_macro_path).parent.resolve(), (kit / "Macros").resolve())

        default = kit / "Automation" / "default.json"
        default.write_text("{}", encoding="utf-8")
        config = load_config(default, base_dir=program)
        self.assertEqual(Path(config.stl_macro_path).parent, program / "macros")

    def test_desktop_placeholder_and_save_roundtrip(self):
        config = load_config(base_dir=self.tmp)
        self.assertNotIn("{DESKTOP}", config.output_folder)

        path = save_config(config.data, self.tmp / "saved.json")
        again = load_config(path)
        self.assertEqual(again.data, config.data)


class NamingTests(unittest.TestCase):
    def test_empty_regex_accepts_everything(self):
        self.assertTrue(is_valid_part_code(Path("anything.SLDPRT"), ""))
        self.assertTrue(is_valid_part_code(Path("AB-001.sldprt"), r"^[A-Z]{2}-\d{3}\.SLDPRT$"))
        self.assertFalse(is_valid_part_code(Path("x.sldprt"), r"^[A-Z]{2}-\d{3}\.SLDPRT$"))

    def test_pattern_with_alternatives_and_defaults(self):
        reader = fake_reader({"Description 1": "Bracket / left", "Rev": ""})
        name, warnings = build_export_name(
            None, Path("C:/p/AB-001.SLDPRT"),
            "{filename} [{Description1|Description 1}]_{Revision|Rev:R00}",
            read_property=reader,
        )
        self.assertEqual(name, "AB-001 [Bracket - left]_R00")
        self.assertEqual(len(warnings), 1)

    def test_filename_only(self):
        name, warnings = build_export_name(None, Path("part.SLDPRT"), "{filename}",
                                           read_property=fake_reader({}))
        self.assertEqual((name, warnings), ("part", []))


class PartRuleTests(TempDirTest):
    """The part name rule tells manufactured parts from fasteners by file name."""

    PARTS = ["PRJ001.P001.SLDPRT", "PRJ001.P005.SLDPRT", "prj002.p010.sldprt"]
    FASTENERS = ["Hexa_Countersunk.SLDPRT", "Lock_Nut.SLDPRT", "ISO 4762 M6x20.SLDPRT",
                 "Flat washer M8.SLDPRT"]

    def matches(self, rule, names):
        return [check_part_rule(rule, n) for n in names]

    def test_empty_rule_accepts_every_part(self):
        self.assertEqual(set(self.matches("", self.PARTS + self.FASTENERS)), {"empty"})

    def test_project_code_rule(self):
        rule = r"^PRJ\d{3}\.P\d{3}\.SLDPRT$"
        self.assertEqual(set(self.matches(rule, self.PARTS)), {"match"})  # case is ignored
        self.assertEqual(set(self.matches(rule, self.FASTENERS)), {"no_match"})
        self.assertEqual(check_part_rule(rule, "PRJ001.P001.SLDPRT.bak"), "no_match")  # $ = whole name

    def test_prefix_rule_checks_the_start_only(self):
        self.assertEqual(check_part_rule("PRJ", "PRJ001.P001.SLDPRT"), "match")
        self.assertEqual(check_part_rule("PRJ", "OLD-PRJ001.SLDPRT"), "no_match")

    def test_exclude_fasteners_rule(self):
        rule = r"^(?!.*(screw|nut|washer|bolt|ISO|DIN)).*$"
        self.assertEqual(set(self.matches(rule, self.PARTS)), {"match"})
        self.assertEqual(self.matches(rule, self.FASTENERS)[1:], ["no_match"] * 3)
        # A name without any keyword passes: such a rule only catches what it lists.
        self.assertEqual(check_part_rule(rule, "Hexa_Countersunk.SLDPRT"), "match")

    def test_invalid_rule_is_reported_and_rejected_by_the_config(self):
        self.assertEqual(check_part_rule("PRJ(", "PRJ001.SLDPRT"), "invalid")
        self.assertTrue(part_rule_error("PRJ("))
        self.assertEqual(part_rule_error(""), "")
        path = self.tmp / "config.json"
        path.write_text(json.dumps({"part_code_regex": "PRJ("}), encoding="utf-8")
        with self.assertRaises(ConfigError):
            load_config(path)


class NamePreviewTests(unittest.TestCase):
    def test_property_names_of_a_pattern(self):
        names = pattern_property_names("{filename} [{Description}]_{Revision|Rev:A} {Description}")
        self.assertEqual(names, ["Description", "Revision", "Rev"])

    def test_preview_uses_values_and_defaults(self):
        values = {"description": "Sheet Support", "ProjectCode": "PRJ001"}
        name, warnings = preview_export_name("{ProjectCode}_{filename} [{Description}]_{Revision:A}",
                                             "P001", values)
        self.assertEqual(name, "PRJ001_P001 [Sheet Support]_A")
        self.assertEqual(len(warnings), 1)

    def test_preview_alternatives_and_invalid_characters(self):
        name, _ = preview_export_name("{filename} {Supplier|ProjectName}", "P002",
                                      {"ProjectName": "Frame: left/right"})
        self.assertEqual(name, "P002 Frame- left-right")


class OutputLayoutTests(TempDirTest):
    def test_no_levels_uses_root(self):
        self.assertEqual(get_classified_output_folder(self.tmp, []), self.tmp)

    def test_list_order_numbering(self):
        orders = {"Material Type": ["Plastic", "Metal"]}
        folder = get_classified_output_folder(
            self.tmp, ["metal", "Laser Cut"], orders, ("Material Type", "Process"))
        self.assertEqual(folder, self.tmp / "2.Metal" / "1.Laser Cut")

    def test_auto_numbering_reuses_and_skips_listed_numbers(self):
        orders = {"Material Type": ["Plastic", "Metal"]}
        levels = ("Material Type",)
        first = get_classified_output_folder(self.tmp, ["Carbon"], orders, levels)
        again = get_classified_output_folder(self.tmp, ["carbon"], orders, levels)
        other = get_classified_output_folder(self.tmp, ["Glass"], orders, levels)
        self.assertEqual(first.name, "3.Carbon")
        self.assertEqual(again, first)
        self.assertEqual(other.name, "4.Glass")

    def test_empty_value_goes_to_undefined(self):
        folder = get_classified_output_folder(self.tmp, ["", "x"], {}, ("A", "B"), "Undefined")
        self.assertEqual(folder, self.tmp / "Undefined" / "1.x")


class PropertyFileTests(TempDirTest):
    def test_read_list_and_broken_excel(self):
        path = self.tmp / "parts.prtprp"
        path.write_text(PRTPRP, encoding="utf-8")

        controls = read_property_file(path)
        self.assertEqual(list(controls), ["Description", "Material Type", "Process"])
        self.assertEqual(controls["Material Type"].values, ["Plastic", "Metal", "Wood"])
        self.assertTrue(controls["Process"].error)

        orders, warnings = load_value_orders(path, ("material type", "Process", "Missing"))
        self.assertEqual(orders, {"material type": ["Plastic", "Metal", "Wood"]})
        self.assertEqual(len(warnings), 2)

    def test_groups_come_from_group_boxes(self):
        path = self.tmp / "grouped.prtprp"
        path.write_text("""<?xml version="1.0" encoding="utf-8"?>
<CPTemplate>
  <GroupBox Label="Identification">
    <Control Type="TextBox" PropName="Description" Label="Description" />
  </GroupBox>
  <Control Type="TextBox" PropName="Notes" Label="Notes" />
</CPTemplate>
""", encoding="utf-8")
        controls = read_property_file(path)
        self.assertEqual(controls["Description"].group, "Identification")
        self.assertEqual(controls["Notes"].group, "")

    def test_missing_file_is_a_warning(self):
        orders, warnings = load_value_orders(self.tmp / "none.prtprp", ("A",))
        self.assertEqual(orders, {})
        self.assertEqual(len(warnings), 1)


if __name__ == "__main__":
    unittest.main()
