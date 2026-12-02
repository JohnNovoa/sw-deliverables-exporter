from pathlib import Path

from exporter.sw.session import activate_document
from exporter.sw.macros import DXF_PATH_FILE, write_temp_path, run_macro


def export_dxf_with_macro(
    sw_app,
    model,
    dxf_path,
    macro_path,
    module_name,
    procedure_name,
    overwrite_existing_files,
):
    macro_path = Path(macro_path)

    if not macro_path.exists():
        return False, f"DXF macro not found: {macro_path}"

    activated_doc, activation_errors = activate_document(sw_app, model)

    if activated_doc is None:
        return False, f"Could not activate part before DXF export. Error: {activation_errors}"

    try:
        if dxf_path.exists() and overwrite_existing_files:
            dxf_path.unlink()
    except Exception:
        pass

    write_temp_path(DXF_PATH_FILE, dxf_path)

    result, macro_errors = run_macro(
        sw_app,
        macro_path,
        module_name,
        procedure_name
    )

    if not result:
        return False, f"DXF macro failed. Error: {macro_errors}"

    return dxf_path.exists(), "" if dxf_path.exists() else "DXF file was not created"
