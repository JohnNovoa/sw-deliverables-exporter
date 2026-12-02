import csv
from datetime import datetime
from pathlib import Path


def create_log_file(output_folder):
    logs_folder = Path(output_folder) / "Logs"
    logs_folder.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = logs_folder / f"batch_export_log_{timestamp}.csv"

    fieldnames = [
        "processed_at",
        "part",
        "part_path",
        "export_name",
        "classification",
        "output_folder",
        "STP",
        "STL",
        "PDF",
        "DXF",
        "status",
        "warnings"
    ]

    with log_path.open("w", newline="", encoding="utf-8-sig") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writeheader()

    return log_path, fieldnames


def append_log_row(log_path, fieldnames, result):
    row = result.copy()
    row["warnings"] = " | ".join(row["warnings"])

    with log_path.open("a", newline="", encoding="utf-8-sig") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writerow(row)
