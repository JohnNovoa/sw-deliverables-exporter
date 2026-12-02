def export_pdf(drawing_model, pdf_path, overwrite_existing_files):
    sw_save_as_current_version = 0
    sw_save_as_options_silent = 1

    try:
        if pdf_path.exists() and overwrite_existing_files:
            pdf_path.unlink()

        drawing_model.SaveAs3(
            str(pdf_path),
            sw_save_as_current_version,
            sw_save_as_options_silent
        )

        return pdf_path.exists(), ""

    except Exception as e:
        return False, str(e)
