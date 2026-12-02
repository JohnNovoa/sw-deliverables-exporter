import argparse
import time
from tkinter import Tk, messagebox

from exporter.config import ConfigError, load_config
from exporter.selection import (
    select_part_files,
    select_folder,
    select_assembly_file,
    get_valid_parts_from_folder,
    get_valid_parts_from_assembly,
)
from exporter.sw.session import connect_solidworks
from exporter.pipeline import validate_environment, prepare_run, process_single_part
from exporter.logging_csv import create_log_file, append_log_row

DEFAULT_TITLE = "SW Deliverables Exporter"


def show_menu(title):
    print("\n========================================")
    print(f" {title.upper()}")
    print("========================================")
    print("1. Select specific .SLDPRT files")
    print("2. Select a complete folder")
    print("3. Select a .SLDASM assembly")
    print("4. Exit")
    print("========================================")

    return input("Select an option: ").strip()


def confirm_processing(part_files):
    total = len(part_files)

    if total == 0:
        print("No valid parts were found.")
        return False

    print("\nValid parts found:")
    for part in part_files:
        print(f"- {part.name}")

    print(f"\nTotal valid parts: {total}")

    if total >= 10:
        answer = input("You are about to process many parts. Do you want to continue? Y/N: ")
    else:
        answer = input("Do you want to continue? Y/N: ")

    return answer.strip().lower() == "y"


def count_statuses(results):
    return {
        status: sum(1 for r in results if r["status"] == status)
        for status in ("COMPLETED", "PARTIAL", "FAILED", "SKIPPED")
    }


def print_final_summary(results, log_path, elapsed_time):
    print("\n========================================")
    print(" GENERAL SUMMARY")
    print("========================================")

    counts = count_statuses(results)
    print(f"Total: {len(results)}")
    print(f"Completed: {counts['COMPLETED']}")
    print(f"Partial: {counts['PARTIAL']}")
    print(f"Failed: {counts['FAILED']}")
    print(f"Skipped: {counts['SKIPPED']}")
    print(f"Total time: {elapsed_time:.1f} seconds")

    print("\nLog file:")
    print(log_path)

    print("\nDetails:")
    for result in results:
        print(
            f"- {result['part']} | "
            f"Classification: {result['classification'] or '-'} | "
            f"STP: {result['STP']} | "
            f"STL: {result['STL']} | "
            f"PDF: {result['PDF']} | "
            f"DXF: {result['DXF']} | "
            f"Status: {result['status']}"
        )


def show_finished_message(results, log_path, title):
    counts = count_statuses(results)
    message = (
        "Process completed.\n\n"
        f"Total: {len(results)}\n"
        f"Completed: {counts['COMPLETED']}\n"
        f"Partial: {counts['PARTIAL']}\n"
        f"Failed: {counts['FAILED']}\n"
        f"Skipped: {counts['SKIPPED']}\n\n"
        f"Log:\n{log_path}"
    )

    root = Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    messagebox.showinfo(title, message)
    root.destroy()


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Batch-export STEP, STL, PDF and DXF deliverables from SolidWorks parts."
    )
    parser.add_argument(
        "--config",
        help="Path to a config.json (default: SWDE_CONFIG or config.json next to the program).",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)

    try:
        config = load_config(args.config)
    except ConfigError as e:
        print(f"\nConfiguration error: {e}")
        return

    title = config.branding.get("app_title") or DEFAULT_TITLE

    if config.source_path is None:
        print("\nNo config.json found: using the generic defaults.")
    else:
        print(f"\nConfig: {config.source_path}")

    ok, errors = validate_environment(config)
    if not ok:
        print("\nConfiguration errors:")
        for error in errors:
            print(f"- {error}")
        return

    context = prepare_run(config)
    for warning in context.warnings:
        print(f"Warning: {warning}")

    option = show_menu(title)

    sw_app = None

    if option == "1":
        part_files = select_part_files()

    elif option == "2":
        folder_path = select_folder()

        if folder_path is None:
            print("No folder was selected.")
            return

        print("\nSelected folder:")
        print(folder_path)

        part_files = get_valid_parts_from_folder(folder_path, config.part_code_regex)

    elif option == "3":
        assembly_path = select_assembly_file()

        if assembly_path is None:
            print("No assembly was selected.")
            return

        print("\nSelected assembly:")
        print(assembly_path)

        sw_app = connect_solidworks()

        if sw_app is None:
            return

        part_files = get_valid_parts_from_assembly(sw_app, assembly_path, config.part_code_regex)

    elif option == "4":
        print("Exiting.")
        return

    else:
        print("Invalid option.")
        return

    if not part_files:
        print("No valid parts were selected.")
        return

    if not confirm_processing(part_files):
        print("Process cancelled by user.")
        return

    if sw_app is None:
        sw_app = connect_solidworks()

        if sw_app is None:
            return

    log_path, fieldnames = create_log_file(config.output_folder)

    results = []
    start_time = time.time()

    try:
        for index, part_path in enumerate(part_files, start=1):
            print(f"\n[{index}/{len(part_files)}]")

            result = process_single_part(sw_app, part_path, config, context=context)
            results.append(result)

            append_log_row(log_path, fieldnames, result)

            print(f"Part result: {result['status']}")
            print("Log updated.")

    except KeyboardInterrupt:
        print("\nProcess manually stopped with Ctrl + C.")
        print("The partial log was saved.")

    elapsed_time = time.time() - start_time

    print_final_summary(results, log_path, elapsed_time)
    show_finished_message(results, log_path, title)
