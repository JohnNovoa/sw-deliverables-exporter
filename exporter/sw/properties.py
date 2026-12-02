import win32com.client
import pythoncom

SHEET_METAL_FEATURE_TYPES = {"SheetMetal", "FlatPattern"}


def _value(attr):
    # win32com may return either the value or a bound method.
    return attr() if callable(attr) else attr


def _normalize(name):
    return " ".join(str(name).lower().split())


def get_prop_names(custom_prop_manager):
    return _value(custom_prop_manager.GetNames)


def get_custom_property_value(custom_prop_manager, prop_name):
    val_out = win32com.client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_BSTR, "")
    resolved_val_out = win32com.client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_BSTR, "")
    was_resolved = win32com.client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_BOOL, False)

    try:
        custom_prop_manager.Get5(prop_name, False, val_out, resolved_val_out, was_resolved)
        return resolved_val_out.value or val_out.value or ""
    except Exception:
        return ""


def read_property(model, names):
    """
    Reads a file-level custom property. `names` is one property name or a
    list of alternatives; the first non-empty match wins. Matching ignores
    case and repeated spaces.
    """
    if isinstance(names, str):
        names = [names]

    custom_prop_manager = model.Extension.CustomPropertyManager("")
    property_names = get_prop_names(custom_prop_manager)

    if not property_names:
        return ""

    normalized = {_normalize(name): name for name in property_names}

    for name in names:
        real_name = normalized.get(_normalize(name))
        if real_name:
            value = get_custom_property_value(custom_prop_manager, real_name)
            if value:
                return value.strip()

    return ""


def is_sheet_metal(model):
    """True when the part has a Sheet-Metal or Flat-Pattern feature."""
    try:
        feature = _value(model.FirstFeature)
        while feature is not None:
            if _value(feature.GetTypeName2) in SHEET_METAL_FEATURE_TYPES:
                return True
            feature = _value(feature.GetNextFeature)
    except Exception:
        return False
    return False


def requires_dxf(model, config):
    """
    Returns (required, reason). DXF is exported when the part is sheet metal
    (if enabled) or when it matches the optional property rule.
    """
    if config.dxf_export_if_sheet_metal and is_sheet_metal(model):
        return True, "sheet metal part"

    rule = config.dxf_rule
    if rule is not None:
        value = read_property(model, rule.property)
        if value and value.lower() in rule.values:
            return True, f"{rule.property} = {value}"

    return False, ""
