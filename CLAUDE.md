# CLAUDE.md

Guidance for Claude Code when working in this repository.

## What this is

A Windows-only tool that drives SOLIDWORKS through COM (`win32com`) to batch-export manufacturing deliverables (STEP, STL, drawing PDF and sheet-metal DXF) from `.SLDPRT` files. Output is sorted into folders according to custom properties that the user configures. Two frontends share one engine: a console menu and a tkinter window (start, review with thumbnails and tick boxes, progress, summary, settings).

The tool is company-neutral: all company rules (property names, folder levels, naming, DXF trigger, branding) live in `config.json`, never in code. Do not hardcode company names, people, network drives or naming conventions.

## Commands

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt

.venv\Scripts\python sw_deliverables_exporter_gui.py [--config path]   # window
.venv\Scripts\python sw_deliverables_exporter.py [--config path]       # console

.venv\Scripts\python -m unittest discover tests     # COM-free tests
.venv\Scripts\python build.py                       # both .exe + macros/ + example config in dist/
```

Anything that touches SOLIDWORKS can only be verified against a live session.

## Architecture

```
exporter/
  paths.py          base dir (frozen or source), {DESKTOP}/%VAR%/~ resolution
  config.py         DEFAULTS + deep merge with the user file, validation (ConfigError),
                    lookup order (--config, SWDE_CONFIG, config.json next to the program),
                    save_config for the settings screen. Immutable Config dataclass.
  property_file.py  .prtprp parser (inline lists and Excel ranges, GroupBox label as `group`)
                    -> ordered values per property
  naming.py         part_code_regex (empty = all; part_rule_error / check_part_rule for validation and
                    the settings tester), export_name_pattern placeholders, preview_export_name
                    (same rules with sample values, no COM) and pattern_property_names
  output_layout.py  N folder levels; list-order numbering, else auto numbering (reuse or next free)
  selection.py      file/folder/assembly pickers; assembly scan skips suppressed components
  pipeline.py       validate_environment, prepare_run (loads value orders once per batch),
                    process_single_part (the per-part engine shared by both frontends;
                    apply_part_rule=False exports a part the user ticked by hand)
  logging_csv.py    per-run CSV log in <output>/Logs
  sw/session.py     connect, open, activate (with retries), close
  sw/properties.py  read_property (Get5, name match ignores case/spaces), is_sheet_metal, requires_dxf
  sw/macros.py      %TEMP%\sw-deliverables-exporter exchange file + RunMacro2
  exporters/        step.py pdf.py stl.py dxf.py
  previews/windows_thumbnail.py   Shell thumbnail of the file, then of a temp copy (PDM views);
                    copied from sw-property-manager (the repos share no package)
  ui/app.py         header + pages: start (summary card), review (tick boxes, filter, thumbnail),
                    progress (row per part and format, Stop between parts), summary (needs a look)
  ui/settings.py    settings in sections (scrollable): output, .prtprp + folder levels, exports +
                    DXF rule, file names (pattern builder from the .prtprp), part name rule (tester)
  ui/theme.py       graphite/teal palette shared with sw-property-manager; branding overrides
  ui/worker.py      single background thread that owns every COM call
assets/             app.ico (exe) and app.png (window icon, bundled by the GUI .spec)
```

### Rules

- **Threading:** every SOLIDWORKS call from the GUI goes through `SolidWorksWorker.submit`. The worker thread never touches Tk widgets, and the Tk thread never touches COM objects.
- **Config contract:** add new keys to `DEFAULTS` in `config.py`, validate them in `build_config`, document them in `config.example.json` (keys starting with `_` are comments) and in the README. A missing key must never crash the app.
- **Macro contract:** Python writes the target path to `%TEMP%\sw-deliverables-exporter\stl_output_path.txt` / `dxf_output_path.txt`, then runs `RunMacro2(<macro>, <module>, "main")`. The module name defaults to `<file stem>1`. If you change the macro, also update its `.bas` export in `macros/`.
- **Windowed builds:** `sw_deliverables_exporter_gui.py` redirects `sys.stdout`/`sys.stderr` to `os.devnull` before importing tkinter, because PyInstaller windowed builds leave them as `None`. Keep this redirect.
- **COM out-parameters** need `win32com.client.VARIANT(VT_BYREF | ...)`. See `get_custom_property_value`.
- **Part name rule:** the window never filters by `part_code_regex`. Scans return every part; the review list
  starts non-matching parts unticked, and the export passes `apply_part_rule=False`. The console keeps
  filtering. Keep both behaviours and the README section in sync.
- **Previews:** reviewing must never open SOLIDWORKS. Keep `SIIGBF_THUMBNAILONLY` in `windows_thumbnail.py`
  (without it the shell returns the generic SOLIDWORKS icon for PDM files).
- **Stop** is a `threading.Event` checked between parts in `_job_run_export`; a part already started always
  finishes, so no half-written deliverable is left.
- `.spec` files are ignored except the two tracked ones.
