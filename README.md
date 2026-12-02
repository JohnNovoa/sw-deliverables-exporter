# SW Deliverables Exporter

Batch-export manufacturing deliverables from SOLIDWORKS parts:

| Deliverable | How |
|---|---|
| **STEP** (`.STP`) | `SaveAs3` from the part |
| **STL** | VBA macro with high-quality mesh settings |
| **PDF** | the part's drawing (`<part>.SLDDRW` in the same folder) |
| **DXF** | flat pattern of sheet metal parts (VBA macro, `ExportToDWG2`) |

Parts can be picked as individual files, a whole folder, or every active part of an assembly. Before exporting you see every part found, with its Windows thumbnail, and untick the ones you do not want. Output is sorted into sub-folders driven by **your own custom properties**, so the tool adapts to any company's design rules **without touching code**.

![Review list: tick boxes, thumbnail of the focused part and what it will export](docs/screenshots/review.png)

Windows only. Needs a licensed SOLIDWORKS installation (tested with 2023).

## Quick start

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt

.venv\Scripts\python sw_deliverables_exporter_gui.py     # window
.venv\Scripts\python sw_deliverables_exporter.py         # console menu
```

Without a `config.json` the app runs with generic defaults: everything goes to `Desktop\Deliverables`, every `.SLDPRT` is accepted, and DXF is exported for sheet metal parts. Open **Settings** in the window to adapt it, or copy `config.example.json` to `config.json` and edit it.

## Using the window

1. **Start.** The card on the right says what the export will do: output folder, formats, folder levels, part name rule and file names. Pick a source:
   - **Open assembly**: every active part of the assembly, at any level and wherever it is saved. Suppressed parts are left out.
   - **Add part files**: one or more `.SLDPRT` files.
   - **Add folder**: the `.SLDPRT` files in that folder only (subfolders are not searched).
2. **Review.** Every part found, with a tick box. Click the box (or press Space on the selected rows) to tick or untick; *Tick all*, *Untick all* and the filter help with big assemblies. The panel on the right shows the Windows thumbnail of the part, what it will export and whether its drawing was found. SOLIDWORKS is not opened while you review.
3. **Progress.** One row per part with a mark per format (✓ done, ✗ failed, — not applicable) and the folder it went to. **Stop** finishes the current part and ends the run; nothing already saved is removed. The full log is under *Show log*.
4. **Summary.** Totals, and only the parts that need a look with the reason. *Open output folder* and *Open log* take you straight there.

## Configuration

`config.json` is looked up in this order:

1. `--config <path>` argument (both the window and the console accept it)
2. `SWDE_CONFIG` environment variable
3. `config.json` next to the `.exe` (or in the repository root when running from source)

Every key is optional. Paths accept `{DESKTOP}`, `%ENV_VARS%` and `~`. `config.example.json` documents each key.

### Folder classification from your property file

SOLIDWORKS companies usually define their custom properties with the **Property Tab Builder** (`.prtprp`). Point the app to that file and choose which properties become folder levels:

```json
"classification": {
  "property_file": "\\\\server\\SolidWorks\\Properties\\Part Properties.prtprp",
  "folder_levels": ["Material Type", "Manufacturing Process"],
  "undefined_folder": "Undefined"
}
```

Result: `Deliverables\2.Metal\5.Laser Cut\<part>.STP`

* When a level is a drop-down list in the `.prtprp` (inline list or Excel range), folders are numbered **in list order**, so the numbering is stable and decided by the company.
* Values that are not in the list, or properties without a list, get the next free number.
* No `property_file` → automatic numbering. Empty `folder_levels` → one flat folder.

### DXF rule

```json
"dxf": {
  "export_if_sheet_metal": true,
  "rule": {"property": "Manufacturing Process", "values": ["Laser Cut", "Waterjet"]}
}
```

### File names

```json
"export_name_pattern": "{filename} [{Description}]_{Revision|Rev:R00}"
```

`{filename}` is the part file name, `{Property}` a custom property, `{A|B}` the first non-empty one, `{Property:DEFAULT}` a fallback value. STEP, STL, PDF and DXF share the name; only the extension changes.

In the window, **Settings › File names** builds the pattern for you: the properties of your property file appear as buttons, grouped as in the file, and a live example shows the result. A property that is not in the property file is flagged, so a typo is caught before an export.

### Telling manufactured parts from fasteners (part name rule)

An assembly usually holds parts you make and parts you buy (screws, nuts, bearings). If your company names them differently, `part_code_regex` tells them apart by file name:

```json
"part_code_regex": "^PRJ\\d{3}\\.P\\d{3}\\.SLDPRT$"
```

* It is a [regular expression](https://docs.python.org/3/library/re.html#regular-expression-syntax), checked from the start of the file name, ignoring upper and lower case. End it with `$` to match the whole name.
* **Empty (the default): every part is accepted.**
* In the **window**, parts that do not match still appear in the review list, but **start unticked**, with the note *Does not match the part name rule*. Tick them to export them anyway.
* In the **console**, parts that do not match are left out.

| You want | Rule |
|---|---|
| Every part | *(empty)* |
| Only codes like `PRJ001.P001.SLDPRT` | `^PRJ\d{3}\.P\d{3}\.SLDPRT$` |
| Only names that start with `PRJ` | `PRJ` |
| Everything except names containing screw, nut, washer, bolt, ISO or DIN | `^(?!.*(screw\|nut\|washer\|bolt\|ISO\|DIN)).*$` |

(In `config.json` every backslash is written twice, as in the example above.) **Settings › Part name rule** has these examples one click away and a *Test a file name* box that says at once whether a name matches, does not match, or whether the rule itself is not valid. An invalid rule is also rejected when the config is loaded.

### Branding (optional)

```json
"branding": {
  "app_title": "ACME Deliverables",
  "logo_path": "branding/logo.png",
  "icon_path": "branding/icon.png",
  "font_family": "Segoe UI",
  "colors": {"accent": "#0B5FFF", "header": "#14213D"}
}
```

Without `icon_path` the window uses the built-in box icon. Colour keys are listed in `exporter/ui/theme.py`.

## STL / DXF macros

`macros/ExportSTL.swp` and `macros/ExportDXF.swp` do the STL and flat-pattern exports. The app writes the target path to `%TEMP%\sw-deliverables-exporter\{stl,dxf}_output_path.txt` and runs the macro with `RunMacro2`. The VBA source of each macro is next to it as a `.bas` file for review.

## Build

```powershell
.venv\Scripts\python build.py
```

Creates `dist\sw-deliverables-exporter\` with both executables, the `macros\` folder and `config.example.json`. Copy that folder to any machine with SOLIDWORKS.

## Tests

```powershell
.venv\Scripts\python -m unittest discover tests
```

These tests cover the parts that do not need SOLIDWORKS: config, file names and their preview, the part name rule, classification and `.prtprp` parsing. Exporting needs a live SOLIDWORKS session.

## License

[MIT](LICENSE)
