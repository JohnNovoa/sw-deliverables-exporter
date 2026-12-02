import re
from pathlib import Path

from exporter.naming import clean_folder_name

_NUMBERED_FOLDER = re.compile(r"^(\d+)\.(.+)$")


def _auto_numbered_folder(parent, clean_value, reserved_count):
    """
    Reuses an existing "<N>.<value>" folder, or picks the next free number.
    Numbers 1..reserved_count belong to the values listed in the property file.
    """
    target = clean_value.lower()
    numbers = [reserved_count]

    if parent.exists():
        for folder in parent.iterdir():
            if not folder.is_dir():
                continue
            match = _NUMBERED_FOLDER.match(folder.name)
            if not match:
                continue
            if match.group(2).strip().lower() == target:
                return folder.name
            numbers.append(int(match.group(1)))

    return f"{max(numbers) + 1}.{clean_value}"


def get_classified_output_folder(output_root, level_values, value_orders=None,
                                 level_names=(), undefined_folder="Undefined"):
    """
    Builds <output_root>/<level 1>/<level 2>/... and creates it.

    level_values: the part's value for each configured property, in order.
    value_orders: {property name: [allowed values in order]} read from the
                  property file. A listed value is numbered by its position
                  (1.Plastic, 2.Metal). Unlisted values get the next free number.
    An empty value goes to `undefined_folder`. No levels = output_root.
    """
    value_orders = value_orders or {}
    folder = Path(output_root)

    for index, raw_value in enumerate(level_values):
        value = clean_folder_name((raw_value or "").strip())

        if not value:
            folder = folder / undefined_folder
            continue

        level_name = level_names[index] if index < len(level_names) else ""
        ordered = value_orders.get(level_name, [])
        lowered = [v.lower() for v in ordered]

        if value.lower() in lowered:
            position = lowered.index(value.lower())
            name = f"{position + 1}.{clean_folder_name(ordered[position])}"
        else:
            name = _auto_numbered_folder(folder, value, len(ordered))

        folder = folder / name

    folder.mkdir(parents=True, exist_ok=True)
    return folder
