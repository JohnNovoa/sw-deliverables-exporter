from pathlib import Path

from exporter.sw.session import activate_document
from exporter.sw.macros import STL_PATH_FILE, write_temp_path, run_macro


def export_stl_with_macro(
    sw_app,
    model,
    stl_path,
    macro_path,
    module_name,
    procedure_name,
    overwrite_existing_files,
):
    macro_path = Path(macro_path)

    if not macro_path.exists():
        return False, f"STL macro not found: {macro_path}"

    activated_doc, activation_errors = activate_document(sw_app, model)

    if activated_doc is None:
        return False, f"Could not activate part before STL export. Error: {activation_errors}"

    try:
        if stl_path.exists() and overwrite_existing_files:
            stl_path.unlink()
    except Exception:
        pass

    write_temp_path(STL_PATH_FILE, stl_path)

    result, macro_errors = run_macro(
        sw_app,
        macro_path,
        module_name,
        procedure_name
    )

    if not result:
        return False, f"STL macro failed. Error: {macro_errors}"

    return stl_path.exists(), "" if stl_path.exists() else "STL file was not created"
