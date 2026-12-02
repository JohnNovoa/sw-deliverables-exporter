import re
from pathlib import Path

_INVALID_CHARS = '<>:"/\\|?*'
_PLACEHOLDER = re.compile(r"\{([^{}]+)\}")


def is_valid_part_code(part_path, part_code_regex):
    """An empty regex accepts every file name."""
    if not part_code_regex:
        return True
    return re.match(part_code_regex, part_path.name, re.IGNORECASE) is not None


def part_rule_error(part_code_regex):
    """'' when the rule is empty or a valid regular expression, else the reason it is not."""
    if not part_code_regex:
        return ""
    try:
        re.compile(part_code_regex)
    except re.error as e:
        return str(e)
    return ""


def check_part_rule(part_code_regex, file_name):
    """For the settings tester: "empty", "match", "no_match" or "invalid"."""
    if not part_code_regex:
        return "empty"
    if part_rule_error(part_code_regex):
        return "invalid"
    return "match" if is_valid_part_code(Path(file_name), part_code_regex) else "no_match"


def clean_filename_text(text):
    for char in _INVALID_CHARS:
        text = text.replace(char, "-")
    return text.strip()


def clean_folder_name(text):
    if not text:
        return ""
    return clean_filename_text(text)


def _parse_placeholder(body):
    """'Description1|Description:NO_DESCRIPTION' -> (['Description1', 'Description'], 'NO_DESCRIPTION')"""
    names, _, default = body.partition(":")
    return [n.strip() for n in names.split("|") if n.strip()], default


def build_export_name(model, part_path, pattern, read_property=None):
    """
    Builds the deliverable file name (without extension) from a pattern.

    Placeholders:
        {filename}                      part file name without extension
        {Property}                      a custom property of the part
        {Prop A|Prop B}                 first non-empty alternative
        {Property:DEFAULT}              value used when the property is empty
    """
    if read_property is None:
        from exporter.sw.properties import read_property

    warnings = []

    def replace(match):
        names, default = _parse_placeholder(match.group(1))

        if names == ["filename"]:
            return part_path.stem

        value = read_property(model, names) if names else ""
        if not value:
            value = default
            label = " / ".join(names)
            if default:
                warnings.append(f"{label} not found. Default '{default}' used")
            else:
                warnings.append(f"{label} not found")

        return clean_filename_text(value)

    export_name = clean_filename_text(_PLACEHOLDER.sub(replace, pattern)) or part_path.stem
    return export_name, warnings


def pattern_property_names(pattern):
    """Every property name used by the placeholders of a pattern, in order, without {filename}."""
    names = []
    for body in _PLACEHOLDER.findall(pattern or ""):
        for name in _parse_placeholder(body)[0]:
            if name.lower() != "filename" and name not in names:
                names.append(name)
    return names


def preview_export_name(pattern, file_stem, values):
    """
    The name build_export_name would give a part whose custom properties are `values`
    ({name: value}; names match ignoring case). For the settings preview: no SOLIDWORKS needed.
    """
    lookup = {k.lower(): v for k, v in values.items()}

    def read(_model, names):
        for name in names if isinstance(names, (list, tuple)) else [names]:
            value = lookup.get(name.lower(), "")
            if value:
                return value
        return ""

    return build_export_name(None, Path(f"{file_stem}.SLDPRT"), pattern, read_property=read)
