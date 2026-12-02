"""
Reader for SolidWorks Property Tab Builder files (.prtprp / .asmprp).

The file is XML. Each <Control> has a PropName; ComboBox controls carry their
allowed values either inline (<Data SourceType="List"><Item>..</Item></Data>)
or in an Excel range (<Data SourceType="Excel" Path=".." SheetIndex=".." Range="..">).

The order of those values is what numbers the classification folders
(1.<first value>, 2.<second value>, ...).
"""

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class PropertyControl:
    prop_name: str
    label: str
    control_type: str
    source_type: str = ""
    values: list = field(default_factory=list)
    error: str = ""
    group: str = ""  # label of the enclosing <GroupBox>, "" when there is none


def _read_excel_range(excel_path, sheet_index, cell_range):
    from openpyxl import load_workbook

    excel_file = Path(excel_path.strip())
    if not excel_file.exists():
        raise FileNotFoundError(f"Excel source not found: {excel_file}")

    workbook = load_workbook(excel_file, data_only=True, read_only=True)
    try:
        sheet_names = workbook.sheetnames
        # Property Tab Builder uses a 1-based sheet index.
        index = sheet_index - 1
        if index < 0 or index >= len(sheet_names):
            raise IndexError(
                f"Sheet index {sheet_index} is out of range. Sheets: {sheet_names}"
            )

        values = []
        for row in workbook[sheet_names[index]][cell_range]:
            for cell in row:
                if cell.value is not None:
                    text = str(cell.value).strip()
                    if text and text not in values:
                        values.append(text)
        return values
    finally:
        workbook.close()


def read_property_file(property_file):
    """
    Returns {prop_name: PropertyControl} in file order.
    Excel-backed lists that cannot be read keep an `error` and no values.
    """
    property_file = Path(property_file)
    if not property_file.is_file():
        raise FileNotFoundError(f"Property file not found: {property_file}")

    root = ET.parse(property_file).getroot()
    controls = {}
    group_of = {
        id(control): group.attrib.get("Label", "").strip()
        for group in root.iter("GroupBox")
        for control in group.iter("Control")
    }

    for control in root.iter("Control"):
        prop_name = control.attrib.get("PropName", "").strip()
        if not prop_name:
            continue

        item = PropertyControl(
            prop_name=prop_name,
            label=control.attrib.get("Label", "").strip(),
            control_type=control.attrib.get("Type", "").strip(),
            group=group_of.get(id(control), ""),
        )

        data = control.find("Data")
        if data is not None:
            item.source_type = data.attrib.get("SourceType", "").strip()

            if item.source_type == "List":
                item.values = [
                    i.text.strip() for i in data.findall("Item") if i.text and i.text.strip()
                ]
            elif item.source_type == "Excel":
                try:
                    item.values = _read_excel_range(
                        data.attrib.get("Path", ""),
                        int(data.attrib.get("SheetIndex", "0") or 0),
                        data.attrib.get("Range", "").strip(),
                    )
                except Exception as e:
                    item.error = str(e)

        controls.setdefault(prop_name, item)

    return controls


def load_value_orders(property_file, prop_names):
    """
    Returns ({prop_name: [ordered values]}, [warnings]) for the requested
    properties. A property without a list in the file is simply omitted,
    so its folders fall back to automatic numbering.
    """
    orders = {}
    warnings = []

    if property_file is None:
        return orders, warnings

    try:
        controls = read_property_file(property_file)
    except Exception as e:
        warnings.append(f"Could not read property file, using automatic numbering: {e}")
        return orders, warnings

    lowered = {name.lower(): control for name, control in controls.items()}

    for name in prop_names:
        control = lowered.get(name.lower())
        if control is None:
            warnings.append(f"'{name}' is not in the property file; automatic numbering used.")
        elif control.error:
            warnings.append(f"Values of '{name}' could not be read ({control.error}); "
                            "automatic numbering used.")
        elif control.values:
            orders[name] = control.values

    return orders, warnings
