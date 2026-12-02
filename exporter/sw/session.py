import time

import win32com.client
import pythoncom


def connect_solidworks():
    try:
        sw_app = win32com.client.Dispatch("SldWorks.Application")
        sw_app.Visible = True
        return sw_app
    except Exception as e:
        print("Could not connect to SOLIDWORKS.")
        print(e)
        return None


def open_document(sw_app, file_path, doc_type):
    swOpenDocOptions_Silent = 1

    errors = win32com.client.VARIANT(
        pythoncom.VT_BYREF | pythoncom.VT_I4,
        0
    )

    warnings = win32com.client.VARIANT(
        pythoncom.VT_BYREF | pythoncom.VT_I4,
        0
    )

    model = sw_app.OpenDoc6(
        str(file_path),
        doc_type,
        swOpenDocOptions_Silent,
        "",
        errors,
        warnings
    )

    return model, errors.value, warnings.value


def activate_document(sw_app, model, attempts=5, retry_delay=1.0):
    # The first time an assembly is opened from a SOLIDWORKS PDM vault,
    # ActivateDoc3 can return None (with error 0) while the document is
    # still loading; a later call succeeds. Retry a few times before
    # reporting failure.
    doc_title = model.GetTitle

    activated_doc = None
    error_value = 0

    for attempt in range(attempts):
        errors = win32com.client.VARIANT(
            pythoncom.VT_BYREF | pythoncom.VT_I4,
            0
        )

        activated_doc = sw_app.ActivateDoc3(
            doc_title,
            False,
            0,
            errors
        )
        error_value = errors.value

        if activated_doc is not None:
            break

        if attempt < attempts - 1:
            time.sleep(retry_delay)

    return activated_doc, error_value


def close_document(sw_app, model):
    try:
        title = model.GetTitle
        sw_app.CloseDoc(title)
    except Exception:
        pass
