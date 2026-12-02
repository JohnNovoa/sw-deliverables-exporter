def export_step(model, step_path, overwrite_existing_files):
    sw_save_as_current_version = 0
    sw_save_as_options_silent = 1

    try:
        if step_path.exists() and overwrite_existing_files:
            step_path.unlink()

        model.SaveAs3(
            str(step_path),
            sw_save_as_current_version,
            sw_save_as_options_silent
        )

        return step_path.exists(), ""

    except Exception as e:
        return False, str(e)
