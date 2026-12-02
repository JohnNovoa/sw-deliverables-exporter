from pathlib import Path
from tkinter import Tk, filedialog

from exporter.naming import is_valid_part_code
from exporter.sw.session import open_document, activate_document, close_document


def select_part_files():
    root = Tk()
    root.withdraw()
    root.attributes("-topmost", True)

    file_paths = filedialog.askopenfilenames(
        title="Select the SOLIDWORKS part files to export",
        filetypes=[
            ("SOLIDWORKS Part Files", "*.sldprt *.SLDPRT"),
            ("All files", "*.*")
        ]
    )

    root.destroy()

    return [Path(path) for path in file_paths]


def select_folder():
    root = Tk()
    root.withdraw()
    root.attributes("-topmost", True)

    folder_path = filedialog.askdirectory(
        title="Select the folder containing the SOLIDWORKS part files"
    )

    root.destroy()

    if not folder_path:
        return None

    return Path(folder_path)


def select_assembly_file():
    root = Tk()
    root.withdraw()
    root.attributes("-topmost", True)

    file_path = filedialog.askopenfilename(
        title="Select the SOLIDWORKS assembly",
        filetypes=[
            ("SOLIDWORKS Assembly Files", "*.sldasm *.SLDASM"),
            ("All files", "*.*")
        ]
    )

    root.destroy()

    if not file_path:
        return None

    return Path(file_path)


def get_valid_parts_from_folder(folder_path, part_code_regex):
    """
    Searches for .SLDPRT files only in the selected folder.
    Subfolders are not processed.
    Duplicate files are avoided on Windows.
    """

    all_parts = list(folder_path.glob("*.sldprt"))

    unique_parts = {}

    for part_path in all_parts:
        normalized_path = str(part_path.resolve()).lower()
        unique_parts[normalized_path] = part_path

    valid_parts = []

    for part_path in unique_parts.values():
        if is_valid_part_code(part_path, part_code_regex):
            valid_parts.append(part_path)

    valid_parts = sorted(valid_parts, key=lambda p: p.name.lower())

    return valid_parts


def get_valid_parts_from_assembly(sw_app, assembly_path, part_code_regex):
    """
    Opens a .SLDASM assembly, gets its components,
    excludes suppressed components, keeps only .SLDPRT files matching
    part_code_regex, removes duplicates, and returns the part paths.
    """

    assembly_path = Path(assembly_path)

    if not assembly_path.exists():
        print(f"Assembly file does not exist: {assembly_path}")
        return []

    swDocASSEMBLY = 2

    print("\nOpening assembly to read components:")
    print(assembly_path)

    assembly_model, open_errors, open_warnings = open_document(
        sw_app,
        assembly_path,
        swDocASSEMBLY
    )

    if assembly_model is None:
        print("Could not open the assembly.")
        print(f"Errors: {open_errors}")
        print(f"Warnings: {open_warnings}")
        return []

    try:
        activated_doc, activation_errors = activate_document(sw_app, assembly_model)

        if activated_doc is None:
            print("Could not activate the assembly.")
            print(f"Activation errors: {activation_errors}")
            close_document(sw_app, assembly_model)
            return []

        try:
            assembly_model.ResolveAllLightWeightComponents(False)
        except Exception:
            pass

        try:
            components = assembly_model.GetComponents(False)
        except Exception as e:
            print(f"Could not get assembly components: {e}")
            close_document(sw_app, assembly_model)
            return []

        if not components:
            print("No components were found in the assembly.")
            close_document(sw_app, assembly_model)
            return []

        swComponentSuppressed = 0

        unique_parts = {}

        for component in components:
            try:
                suppression_state = component.GetSuppression2

                if callable(suppression_state):
                    suppression_state = suppression_state()

                if suppression_state == swComponentSuppressed:
                    continue

                component_path = component.GetPathName

                if callable(component_path):
                    component_path = component_path()

                if not component_path:
                    continue

                part_path = Path(component_path)

                if part_path.suffix.lower() != ".sldprt":
                    continue

                if not is_valid_part_code(part_path, part_code_regex):
                    continue

                normalized_path = str(part_path.resolve()).lower()
                unique_parts[normalized_path] = part_path

            except Exception:
                continue

        valid_parts = sorted(unique_parts.values(), key=lambda p: p.name.lower())

        print("\nValid parts found in the assembly:")
        for part in valid_parts:
            print(f"- {part.name}")

        print(f"\nTotal unique valid parts: {len(valid_parts)}")

        close_document(sw_app, assembly_model)

        return valid_parts

    except Exception as e:
        print(f"Error while reading assembly components: {e}")
        close_document(sw_app, assembly_model)
        return []
