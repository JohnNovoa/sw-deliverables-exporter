from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from exporter.naming import is_valid_part_code, build_export_name
from exporter.output_layout import get_classified_output_folder
from exporter.property_file import load_value_orders
from exporter.sw.session import open_document, activate_document, close_document
from exporter.sw.properties import read_property, requires_dxf
from exporter.exporters.step import export_step
from exporter.exporters.pdf import export_pdf
from exporter.exporters.stl import export_stl_with_macro
from exporter.exporters.dxf import export_dxf_with_macro

SW_DOC_PART = 1
SW_DOC_DRAWING = 3


@dataclass
class RunContext:
    """Data prepared once per batch and shared by every part."""
    value_orders: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)


def validate_environment(config):
    """Returns (ok, errors). Creates the output folder if needed."""
    errors = []

    try:
        Path(config.output_folder).mkdir(parents=True, exist_ok=True)
    except Exception as e:
        errors.append(f"Output folder cannot be created: {config.output_folder} ({e})")

    if config.exports["stl"] and not Path(config.stl_macro_path).exists():
        errors.append(f"STL macro was not found: {config.stl_macro_path}")

    if config.exports["dxf"] and not Path(config.dxf_macro_path).exists():
        errors.append(f"DXF macro was not found: {config.dxf_macro_path}")

    if config.property_file is not None and not config.property_file.is_file():
        errors.append(f"Property file was not found: {config.property_file}")

    return not errors, errors


def prepare_run(config):
    orders, warnings = load_value_orders(config.property_file, config.folder_levels)
    return RunContext(value_orders=orders, warnings=warnings)


def build_default_summary(part_path):
    return {
        "processed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "part": part_path.name,
        "part_path": str(part_path),
        "export_name": "",
        "classification": "",
        "output_folder": "",
        "STP": "NOT_RUN",
        "STL": "NOT_RUN",
        "PDF": "NOT_RUN",
        "DXF": "NOT_RUN",
        "status": "NOT_RUN",
        "warnings": [],
    }


def define_status(summary):
    values = [summary["STP"], summary["STL"], summary["PDF"], summary["DXF"]]

    if "FAILED" in values or summary["PDF"] == "MISSING_DRAWING":
        return "PARTIAL"

    return "COMPLETED"


def _record(summary, key, ok, error, report, failure_hint=""):
    if ok:
        summary[key] = "OK"
        report(f"{key} OK")
    else:
        summary[key] = "FAILED"
        summary["warnings"].append(f"{key} failed: {error}{failure_hint}")
        report(f"{key} FAILED: {error}")


def process_single_part(sw_app, part_path, config, on_progress=None, context=None,
                        apply_part_rule=True):
    """
    Exports one part. apply_part_rule=False exports it even when its name does not match
    part_code_regex (the window lets the user tick such parts by hand).
    """
    report = on_progress if on_progress is not None else print
    context = context or RunContext()

    part_path = Path(part_path)
    summary = build_default_summary(part_path)

    if not part_path.exists():
        summary["warnings"].append(f"Part file does not exist: {part_path}")
        summary["status"] = "FAILED"
        return summary

    if apply_part_rule and not is_valid_part_code(part_path, config.part_code_regex):
        summary["warnings"].append(
            f"Skipped. File name does not match part_code_regex: {config.part_code_regex}"
        )
        summary["status"] = "SKIPPED"
        return summary

    report("\n========================================")
    report(f"Processing: {part_path.name}")
    report("========================================")

    part_model = None
    drawing_model = None

    try:
        part_model, open_errors, open_warnings = open_document(sw_app, part_path, SW_DOC_PART)

        if part_model is None:
            summary["warnings"].append(
                f"Could not open part. Errors: {open_errors}, Warnings: {open_warnings}"
            )
            summary["status"] = "FAILED"
            return summary

        export_name, naming_warnings = build_export_name(
            part_model, part_path, config.export_name_pattern
        )
        summary["export_name"] = export_name
        summary["warnings"].extend(naming_warnings)

        level_values = []
        for prop_name in config.folder_levels:
            value = read_property(part_model, prop_name)
            if not value:
                summary["warnings"].append(f"{prop_name} not found")
            level_values.append(value)

        summary["classification"] = " / ".join(v or config.undefined_folder for v in level_values)

        output_folder = get_classified_output_folder(
            config.output_folder,
            level_values,
            context.value_orders,
            config.folder_levels,
            config.undefined_folder,
        )
        summary["output_folder"] = str(output_folder)

        report(f"Export name: {export_name}")
        for prop_name, value in zip(config.folder_levels, level_values):
            report(f"{prop_name}: {value or '(empty)'}")
        report(f"Output folder: {output_folder}")

        step_path = output_folder / f"{export_name}.STP"
        stl_path = output_folder / f"{export_name}.STL"
        pdf_path = output_folder / f"{export_name}.PDF"
        dxf_path = output_folder / f"{export_name}.DXF"

        # STP
        if not config.exports["step"]:
            summary["STP"] = "DISABLED"
        else:
            report("Exporting STP...")
            ok, error = export_step(part_model, step_path, config.overwrite_existing_files)
            _record(summary, "STP", ok, error, report)

        # STL
        if not config.exports["stl"]:
            summary["STL"] = "DISABLED"
        else:
            report("Exporting STL...")
            ok, error = export_stl_with_macro(
                sw_app,
                part_model,
                stl_path,
                config.stl_macro_path,
                config.stl_module_name,
                config.procedure_name,
                config.overwrite_existing_files,
            )
            _record(summary, "STL", ok, error, report)

        # PDF
        if not config.exports["pdf"]:
            summary["PDF"] = "DISABLED"
        else:
            report("Searching for associated drawing...")
            drawing_path = part_path.with_suffix(".slddrw")

            if not drawing_path.exists():
                summary["PDF"] = "MISSING_DRAWING"
                summary["warnings"].append(f"Drawing not found: {drawing_path}")
                report("PDF skipped: drawing not found.")
            else:
                drawing_model, drawing_errors, drawing_warnings = open_document(
                    sw_app, drawing_path, SW_DOC_DRAWING
                )

                if drawing_model is None:
                    _record(summary, "PDF", False,
                            f"could not open drawing. Errors: {drawing_errors}, "
                            f"Warnings: {drawing_warnings}", report)
                else:
                    activated_doc, activation_errors = activate_document(sw_app, drawing_model)

                    if activated_doc is None:
                        _record(summary, "PDF", False,
                                f"could not activate drawing. Error: {activation_errors}", report)
                    else:
                        report("Exporting PDF...")
                        ok, error = export_pdf(
                            drawing_model, pdf_path, config.overwrite_existing_files
                        )
                        _record(summary, "PDF", ok, error, report)

            if drawing_model is not None:
                close_document(sw_app, drawing_model)
                drawing_model = None

        # DXF
        if not config.exports["dxf"]:
            summary["DXF"] = "DISABLED"
        else:
            report("Checking if DXF is required...")
            dxf_required, reason = requires_dxf(part_model, config)

            if not dxf_required:
                summary["DXF"] = "NOT_APPLICABLE"
                report("DXF skipped: not applicable.")
            else:
                report(f"Exporting DXF flat pattern ({reason})...")
                ok, error = export_dxf_with_macro(
                    sw_app,
                    part_model,
                    dxf_path,
                    config.dxf_macro_path,
                    config.dxf_module_name,
                    config.procedure_name,
                    config.overwrite_existing_files,
                )
                _record(summary, "DXF", ok, error, report,
                        ". Check that the flat pattern exists and is valid.")

        summary["status"] = define_status(summary)
        return summary

    except KeyboardInterrupt:
        report("\nProcess interrupted by user.")
        raise

    except Exception as e:
        summary["warnings"].append(f"Unexpected error: {e}")
        summary["status"] = "FAILED"
        return summary

    finally:
        if drawing_model is not None:
            close_document(sw_app, drawing_model)

        if part_model is not None:
            close_document(sw_app, part_model)
