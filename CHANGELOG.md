# Changelog

## 1.0.0 (unreleased)

First public, company-neutral release.

- Optional `config.json` with generic defaults; lookup via `--config`, `SWDE_CONFIG` or next to the program.
- Folder classification from user-chosen custom properties, numbered in the order of the `.prtprp` drop-down lists.
- DXF export for sheet metal parts, plus an optional property rule.
- Export file name pattern with property placeholders.
- New window, same four steps (start, review, progress, summary):
  - Start shows what the export will do (folder, formats, folder levels, part name rule, file names).
  - Review lists every part with a tick box, a filter and the Windows thumbnail of the focused part; SOLIDWORKS is not opened.
  - Progress shows one row per part and format and can stop between parts.
  - Summary lists only the parts that need a look, and opens the output folder or the log.
- Settings screen in the window to build `config.json`, in sections. *File names* builds the pattern from the properties of the property file, with a live example and a warning for unknown properties. *Part name rule* has examples and a tester.
- Part name rule (`part_code_regex`): in the window, parts that do not match start unticked instead of being left out; an invalid rule is rejected when the config is loaded.
- Graphite and teal theme shared with SW Property Manager, own box icon; branding (title, logo, icon, colors, font) from the config.
- STL/DXF macros exchange paths through `%TEMP%\sw-deliverables-exporter`.
- Relative paths in the config (output, property file, macros folder) follow the config file, so a shared standards folder can hold its own config and macros.
