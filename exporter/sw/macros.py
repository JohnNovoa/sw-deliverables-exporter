"""
Contract with the STL/DXF VBA macros in macros/.

Python writes the target file path into a small text file and runs the macro
with RunMacro2; the macro reads that text file and performs the export.
Both sides use the same folder: %TEMP%\\sw-deliverables-exporter\\
(SolidWorks and this app run as the same user, so they share %TEMP%).
"""

import tempfile
from pathlib import Path

import pythoncom
import win32com.client

TEMP_SUBFOLDER = "sw-deliverables-exporter"
STL_PATH_FILE = "stl_output_path.txt"
DXF_PATH_FILE = "dxf_output_path.txt"


def get_exchange_folder():
    return Path(tempfile.gettempdir()) / TEMP_SUBFOLDER


def write_temp_path(file_name, output_path):
    txt_path = get_exchange_folder() / file_name
    txt_path.parent.mkdir(parents=True, exist_ok=True)
    txt_path.write_text(str(output_path), encoding="utf-8")
    return txt_path


def run_macro(sw_app, macro_path, module_name, procedure_name):
    sw_run_macro_unload_after_run = 1

    errors = win32com.client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)

    try:
        result = sw_app.RunMacro2(
            str(macro_path),
            module_name,
            procedure_name,
            sw_run_macro_unload_after_run,
            errors,
        )
        return result, errors.value

    except Exception as e:
        return False, f"Exception: {e}"
