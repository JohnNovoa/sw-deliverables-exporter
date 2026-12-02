"""
Builds both executables and lays out a ready-to-copy folder:

    dist/sw-deliverables-exporter/
        sw-deliverables-exporter.exe        window
        sw-deliverables-exporter-cli.exe    console
        macros/                             STL and DXF macros
        config.example.json                 rename to config.json and edit

Usage:  .venv\Scripts\python build.py
"""

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
PACKAGE = DIST / "sw-deliverables-exporter"
SPECS = ["sw_deliverables_exporter_gui.spec", "sw_deliverables_exporter.spec"]


def main():
    for spec in SPECS:
        subprocess.run(
            [sys.executable, "-m", "PyInstaller", "--noconfirm", spec],
            cwd=ROOT,
            check=True,
        )

    if PACKAGE.exists():
        shutil.rmtree(PACKAGE)
    PACKAGE.mkdir(parents=True)

    for exe in ("sw-deliverables-exporter.exe", "sw-deliverables-exporter-cli.exe"):
        shutil.move(str(DIST / exe), PACKAGE / exe)

    shutil.copytree(ROOT / "macros", PACKAGE / "macros",
                    ignore=shutil.ignore_patterns("*.bas"))
    shutil.copy2(ROOT / "config.example.json", PACKAGE / "config.example.json")

    print(f"\nPackage ready: {PACKAGE}")


if __name__ == "__main__":
    main()
