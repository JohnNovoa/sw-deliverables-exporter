"""
Configuration loading.

The config file is optional: every key has a generic default, so the app
runs out of the box and a company only writes the keys it wants to change.

Search order:
    1. explicit path (--config argument)
    2. SWDE_CONFIG environment variable
    3. config.json next to the .exe (or the repository root when running from source)

Nothing runs at import time, so a broken config can be reported in a dialog.
"""

import copy
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from exporter.naming import part_rule_error
from exporter.paths import get_base_dir, resolve_path

CONFIG_ENV_VAR = "SWDE_CONFIG"
CONFIG_FILE_NAME = "config.json"

DEFAULTS = {
    "output_folder": "{DESKTOP}\\Deliverables",
    "overwrite_existing_files": True,
    "part_code_regex": "",
    "export_name_pattern": "{filename}",
    "exports": {
        "step": True,
        "stl": True,
        "pdf": True,
        "dxf": True,
    },
    "classification": {
        "property_file": "",
        "folder_levels": [],
        "undefined_folder": "Undefined",
    },
    "dxf": {
        "export_if_sheet_metal": True,
        "rule": None,
    },
    "macros": {
        "folder": "macros",
        "stl": "ExportSTL.swp",
        "dxf": "ExportDXF.swp",
        "stl_module": "",
        "dxf_module": "",
        "procedure": "main",
    },
    "branding": {
        "app_title": "SW Deliverables Exporter",
        "logo_path": "",
        "icon_path": "",
        "font_family": "",
        "colors": {},
    },
}


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class DxfRule:
    property: str
    values: frozenset


@dataclass(frozen=True)
class Config:
    data: dict
    source_path: Path | None
    base_dir: Path

    output_folder: str
    overwrite_existing_files: bool
    part_code_regex: str
    export_name_pattern: str
    exports: dict

    property_file: Path | None
    folder_levels: tuple
    undefined_folder: str

    dxf_export_if_sheet_metal: bool
    dxf_rule: DxfRule | None

    stl_macro_path: str
    dxf_macro_path: str
    stl_module_name: str
    dxf_module_name: str
    procedure_name: str

    branding: dict = field(default_factory=dict)


def find_config_file(explicit_path=None, base_dir=None):
    """Returns the config file to use, or None when there is none."""
    if explicit_path:
        path = Path(explicit_path)
        if not path.is_file():
            raise ConfigError(f"Configuration file was not found: {path}")
        return path

    env_value = os.environ.get(CONFIG_ENV_VAR, "").strip()
    if env_value:
        path = Path(env_value)
        if not path.is_file():
            raise ConfigError(
                f"{CONFIG_ENV_VAR} points to a file that does not exist: {path}"
            )
        return path

    path = Path(base_dir or get_base_dir()) / CONFIG_FILE_NAME
    return path if path.is_file() else None


def default_config_path(base_dir=None):
    """Where the settings screen saves a new config when none was loaded."""
    return Path(base_dir or get_base_dir()) / CONFIG_FILE_NAME


def _deep_merge(base, override):
    result = copy.deepcopy(base)
    for key, value in override.items():
        if key.startswith("_"):
            continue
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _strip_comments(raw):
    if isinstance(raw, dict):
        return {k: _strip_comments(v) for k, v in raw.items() if not k.startswith("_")}
    return raw


def _expect(condition, key, expected):
    if not condition:
        raise ConfigError(f"Invalid value for '{key}': expected {expected}.")


def _module_name(macro_file, explicit):
    # SolidWorks names the first VBA module of "Foo.swp" as "Foo1".
    if explicit:
        return explicit
    return f"{Path(macro_file).stem}1"


def build_config(data, source_path=None, base_dir=None):
    """Validates a merged config dict and builds the immutable Config."""
    base_dir = Path(base_dir or get_base_dir())
    relative_root = Path(source_path).parent if source_path else base_dir

    _expect(isinstance(data["output_folder"], str) and data["output_folder"].strip(),
            "output_folder", "a non-empty folder path")
    _expect(isinstance(data["overwrite_existing_files"], bool),
            "overwrite_existing_files", "true or false")
    _expect(isinstance(data["part_code_regex"], str),
            "part_code_regex", "a regular expression string (empty = accept any name)")
    rule_error = part_rule_error(data["part_code_regex"].strip())
    _expect(not rule_error, "part_code_regex",
            f"a valid regular expression (empty = accept any name); this one fails: {rule_error}")
    _expect(isinstance(data["export_name_pattern"], str) and data["export_name_pattern"].strip(),
            "export_name_pattern", "a pattern such as \"{filename}\"")

    exports = data["exports"]
    for key in ("step", "stl", "pdf", "dxf"):
        _expect(isinstance(exports.get(key), bool), f"exports.{key}", "true or false")

    classification = data["classification"]
    levels = classification["folder_levels"]
    _expect(isinstance(levels, list) and all(isinstance(x, str) and x.strip() for x in levels),
            "classification.folder_levels", "a list of custom property names")
    _expect(isinstance(classification["undefined_folder"], str)
            and classification["undefined_folder"].strip(),
            "classification.undefined_folder", "a folder name")

    property_file = resolve_path(classification["property_file"], relative_root)

    dxf = data["dxf"]
    _expect(isinstance(dxf["export_if_sheet_metal"], bool),
            "dxf.export_if_sheet_metal", "true or false")

    dxf_rule = None
    rule = dxf.get("rule")
    if rule:
        _expect(isinstance(rule, dict) and isinstance(rule.get("property"), str)
                and rule["property"].strip() and isinstance(rule.get("values"), list),
                "dxf.rule", "null or {\"property\": \"...\", \"values\": [\"...\"]}")
        dxf_rule = DxfRule(
            property=rule["property"].strip(),
            values=frozenset(str(v).strip().lower() for v in rule["values"] if str(v).strip()),
        )

    macros = data["macros"]
    # Relative macro folders follow the config file like every other path; if the
    # folder is not there, fall back to the program folder (where the bundled
    # macros/ folder ships next to the .exe).
    macros_folder = resolve_path(macros["folder"], relative_root)
    if macros_folder is None or not macros_folder.is_dir():
        macros_folder = resolve_path(macros["folder"], base_dir) or base_dir

    return Config(
        data=data,
        source_path=Path(source_path) if source_path else None,
        base_dir=base_dir,
        output_folder=str(resolve_path(data["output_folder"], relative_root)),
        overwrite_existing_files=data["overwrite_existing_files"],
        part_code_regex=data["part_code_regex"].strip(),
        export_name_pattern=data["export_name_pattern"],
        exports=dict(exports),
        property_file=property_file,
        folder_levels=tuple(x.strip() for x in levels),
        undefined_folder=classification["undefined_folder"].strip(),
        dxf_export_if_sheet_metal=dxf["export_if_sheet_metal"],
        dxf_rule=dxf_rule,
        stl_macro_path=str(macros_folder / macros["stl"]),
        dxf_macro_path=str(macros_folder / macros["dxf"]),
        stl_module_name=_module_name(macros["stl"], macros.get("stl_module")),
        dxf_module_name=_module_name(macros["dxf"], macros.get("dxf_module")),
        procedure_name=macros.get("procedure") or "main",
        branding=data["branding"],
    )


def load_config(explicit_path=None, base_dir=None):
    """
    Loads the config (or the defaults when no file exists).
    Raises ConfigError with a readable message when the file is invalid.
    """
    source_path = find_config_file(explicit_path, base_dir)

    user_data = {}
    if source_path is not None:
        try:
            with source_path.open("r", encoding="utf-8-sig") as config_file:
                user_data = json.load(config_file)
        except json.JSONDecodeError as e:
            raise ConfigError(
                f"{source_path} is not valid JSON (line {e.lineno}, column {e.colno}): {e.msg}"
            ) from e

        if not isinstance(user_data, dict):
            raise ConfigError(f"{source_path} must contain a JSON object.")

    data = _deep_merge(DEFAULTS, user_data)
    return build_config(data, source_path, base_dir)


def save_config(data, path):
    """Writes the config dict (without defaults-only noise) to disk."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as config_file:
        json.dump(_strip_comments(data), config_file, indent=2, ensure_ascii=False)
        config_file.write("\n")
    return path
