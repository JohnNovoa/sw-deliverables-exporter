"""
Settings page: lets a user build config.json without editing JSON by hand.

Sections (menu on the left): output folder, property file and folder levels,
deliverables and the DXF rule, file names (built from the properties of the
property file, with a live preview) and the part name rule (with a tester).
The JSON file stays editable by hand.
"""

import copy
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from exporter.config import ConfigError, build_config, default_config_path, save_config
from exporter.naming import check_part_rule, pattern_property_names, preview_export_name
from exporter.paths import resolve_path
from exporter.property_file import read_property_file
from exporter.ui import theme

SECTIONS = (
    ("output", "Output folder"),
    ("levels", "Property file and folder levels"),
    ("exports", "Deliverables and DXF rule"),
    ("names", "File names"),
    ("rule", "Part name rule"),
)

RULE_EXAMPLES = (
    ("Every part", ""),
    ("Project code like PRJ001.P001", r"^PRJ\d{3}\.P\d{3}\.SLDPRT$"),
    ("Everything except fasteners", r"^(?!.*(screw|nut|washer|bolt|ISO|DIN)).*$"),
)

NAME_SEPARATORS = ((" ", "space"), ("_", "_"), ("-", "-"), (" [", "["), ("]", "]"))
SAMPLE_STEM = "PART-001"
CHIPS_PER_LINE = 5


def _listbox(parent, height=6):
    c = theme.COLORS
    return tk.Listbox(
        parent, height=height, exportselection=False, font=theme.font(10),
        background=c["surface"], foreground=c["text"], relief="flat", highlightthickness=1,
        highlightbackground=c["border"], selectbackground=c["selection"], selectforeground=c["text"],
    )


class SettingsPage(ttk.Frame):
    def __init__(self, parent, controller):
        super().__init__(parent, padding=(24, 20, 24, 0))
        self.controller = controller
        self.controls = {}
        self.nav_buttons = {}
        self.sections = {}
        self.current = None

        self.columnconfigure(1, weight=1)
        self.rowconfigure(1, weight=1)

        top = ttk.Frame(self)
        top.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        ttk.Label(top, text="Settings", style="Heading.TLabel").pack(anchor="w")
        self.source_label = ttk.Label(top, text="", style="Muted.TLabel")
        self.source_label.pack(anchor="w")

        nav = ttk.Frame(self, width=250)
        nav.grid(row=1, column=0, sticky="nsw", padx=(0, 20))
        for key, title in SECTIONS:
            button = ttk.Button(nav, text=title, style="Nav.TButton", width=30,
                                command=lambda k=key: self.show_section(k))
            button.pack(fill="x", pady=1)
            self.nav_buttons[key] = button

        outer = ttk.Frame(self, style="Card.TFrame", padding=1)
        outer.grid(row=1, column=1, sticky="nsew")
        outer.rowconfigure(0, weight=1)
        outer.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(outer, background=theme.COLORS["surface"], highlightthickness=0, borderwidth=0)
        scroll = ttk.Scrollbar(outer, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scroll.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self.card = ttk.Frame(self.canvas, style="Surface.TFrame", padding=(24, 20))
        self.card.columnconfigure(0, weight=1)
        card_window = self.canvas.create_window(0, 0, window=self.card, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(card_window, width=e.width))
        self.card.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Enter>", lambda _e: self.canvas.bind_all("<MouseWheel>", self._on_wheel))
        self.canvas.bind("<Leave>", lambda _e: self.canvas.unbind_all("<MouseWheel>"))

        self._build_output()
        self._build_levels()
        self._build_exports()
        self._build_names()
        self._build_rule()

        footer = ttk.Frame(self, style="Footer.TFrame", padding=(0, 12))
        footer.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(16, 0))
        ttk.Button(footer, text="Save", style="Primary.TButton", command=self._save).pack(side="right")
        ttk.Button(footer, text="Back", command=self.controller.go_to_start).pack(side="right", padx=10)

        self.show_section("output")

    # ---------- layout helpers

    def _section(self, key, title, description):
        frame = ttk.Frame(self.card, style="Surface.TFrame")
        frame.grid(row=0, column=0, sticky="nsew")
        frame.columnconfigure(1, weight=1)
        ttk.Label(frame, text=title, style="Surface.Heading.TLabel").grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(frame, text=description, style="Surface.Muted.TLabel", wraplength=760, justify="left").grid(
            row=1, column=0, columnspan=3, sticky="w", pady=(4, 16))
        self.sections[key] = frame
        return frame

    def show_section(self, key):
        for name, frame in self.sections.items():
            if name == key:
                frame.grid()
            else:
                frame.grid_remove()
        for name, button in self.nav_buttons.items():
            button.configure(style="NavActive.TButton" if name == key else "Nav.TButton")
        self.current = key
        self.canvas.yview_moveto(0)

    def _on_wheel(self, event):
        # Comboboxes keep the wheel for themselves; only scroll when the content is taller than the view.
        if isinstance(event.widget, (ttk.Combobox, tk.Listbox)):
            return
        top, bottom = self.canvas.yview()
        if top > 0 or bottom < 1:
            self.canvas.yview_scroll(int(-event.delta / 120), "units")

    def _path_row(self, parent, row, label, variable, browse, extra=None):
        ttk.Label(parent, text=label, style="Surface.TLabel").grid(row=row, column=0, sticky="w", pady=4)
        ttk.Entry(parent, textvariable=variable).grid(row=row, column=1, sticky="ew", padx=8)
        buttons = ttk.Frame(parent, style="Surface.TFrame")
        buttons.grid(row=row, column=2, sticky="e")
        ttk.Button(buttons, text="Browse", command=browse).pack(side="left")
        if extra:
            ttk.Button(buttons, text=extra[0], command=extra[1]).pack(side="left", padx=(6, 0))

    # ---------- sections

    def _build_output(self):
        frame = self._section("output", "Output folder",
                              "Where the deliverables are saved. Folders by property are created inside it, "
                              "and a Logs folder with one CSV per run.")
        self.output_var = tk.StringVar()
        self._path_row(frame, 2, "Output folder", self.output_var, self._browse_output)
        self.overwrite_var = tk.BooleanVar()
        ttk.Checkbutton(frame, text="Overwrite files that already exist", variable=self.overwrite_var,
                        style="Surface.TCheckbutton").grid(row=3, column=1, sticky="w", padx=8, pady=(10, 0))

    def _build_levels(self):
        frame = self._section("levels", "Property file and folder levels",
                              "The property file (.prtprp) of your company lists the custom properties and "
                              "their values. Each folder level sorts the deliverables by one property, in order; "
                              "folders are numbered in the order of the values in the file.")
        self.property_file_var = tk.StringVar()
        self._path_row(frame, 2, "Property file", self.property_file_var, self._browse_property_file,
                       extra=("Load", self._load_property_file))

        levels = ttk.Frame(frame, style="Surface.TFrame")
        levels.grid(row=3, column=0, columnspan=3, sticky="nsew", pady=(16, 0))
        levels.columnconfigure(0, weight=1)
        levels.columnconfigure(2, weight=1)
        ttk.Label(levels, text="Properties in the file", style="Surface.Muted.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(levels, text="Folder levels, in order", style="Surface.Muted.TLabel").grid(row=0, column=2, sticky="w")
        self.available_list = _listbox(levels, height=9)
        self.available_list.grid(row=1, column=0, sticky="nsew")
        self.available_list.bind("<<ListboxSelect>>", self._show_values)
        middle = ttk.Frame(levels, style="Surface.TFrame")
        middle.grid(row=1, column=1, padx=10)
        for text, command in (("Add  ›", self._add_level), ("Remove", self._remove_level),
                              ("Up", lambda: self._move_level(-1)), ("Down", lambda: self._move_level(1))):
            ttk.Button(middle, text=text, width=9, command=command).pack(fill="x", pady=2)
        self.levels_list = _listbox(levels, height=9)
        self.levels_list.grid(row=1, column=2, sticky="nsew")
        self.levels_list.bind("<<ListboxSelect>>", self._show_values)

        manual = ttk.Frame(levels, style="Surface.TFrame")
        manual.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        manual.columnconfigure(1, weight=1)
        ttk.Label(manual, text="Or type a property name", style="Surface.Muted.TLabel").grid(row=0, column=0, sticky="w")
        self.manual_var = tk.StringVar()
        ttk.Entry(manual, textvariable=self.manual_var).grid(row=0, column=1, sticky="ew", padx=6)
        ttk.Button(manual, text="Add", command=self._add_manual_level).grid(row=0, column=2)

        self.values_label = ttk.Label(levels, text="", style="Surface.Muted.TLabel", wraplength=760, justify="left")
        self.values_label.grid(row=3, column=0, columnspan=3, sticky="w", pady=(10, 0))

    def _build_exports(self):
        frame = self._section("exports", "Deliverables and DXF rule",
                              "Formats exported for every part. The PDF comes from the drawing saved next to "
                              "the part with the same name; parts without one get no PDF.")
        self.export_vars = {key: tk.BooleanVar() for key in ("step", "stl", "pdf", "dxf")}
        boxes = ttk.Frame(frame, style="Surface.TFrame")
        boxes.grid(row=2, column=0, columnspan=3, sticky="w")
        for key, text in (("step", "STEP"), ("stl", "STL"), ("pdf", "Drawing PDF"), ("dxf", "DXF flat pattern")):
            ttk.Checkbutton(boxes, text=text, variable=self.export_vars[key],
                            style="Surface.TCheckbutton").pack(side="left", padx=(0, 18))

        ttk.Label(frame, text="When to export the DXF", style="Surface.Group.TLabel").grid(
            row=3, column=0, columnspan=3, sticky="w", pady=(20, 6))
        self.sheet_metal_var = tk.BooleanVar()
        ttk.Checkbutton(frame, text="Every part with sheet metal features", variable=self.sheet_metal_var,
                        style="Surface.TCheckbutton").grid(row=4, column=0, columnspan=3, sticky="w")
        rule = ttk.Frame(frame, style="Surface.TFrame")
        rule.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        rule.columnconfigure(3, weight=1)
        ttk.Label(rule, text="Also when property", style="Surface.TLabel").grid(row=0, column=0)
        self.rule_property_var = tk.StringVar()
        self.rule_property_combo = ttk.Combobox(rule, textvariable=self.rule_property_var, width=24)
        self.rule_property_combo.grid(row=0, column=1, padx=6)
        ttk.Label(rule, text="is one of (comma separated)", style="Surface.TLabel").grid(row=0, column=2)
        self.rule_values_var = tk.StringVar()
        ttk.Entry(rule, textvariable=self.rule_values_var).grid(row=0, column=3, sticky="ew", padx=(6, 0))

    def _build_names(self):
        frame = self._section("names", "File names",
                              "How every deliverable is named (STEP, STL, PDF and DXF share the name; only the "
                              "extension changes). Click a property of your property file to add it where the "
                              "cursor is, or type in the box.")
        self.pattern_var = tk.StringVar()
        self.pattern_var.trace_add("write", lambda *_: self._update_name_preview())
        ttk.Label(frame, text="Pattern", style="Surface.TLabel").grid(row=2, column=0, sticky="w")
        self.pattern_entry = ttk.Entry(frame, textvariable=self.pattern_var, font=theme.mono_font(11))
        self.pattern_entry.grid(row=2, column=1, columnspan=2, sticky="ew", padx=(8, 0))

        texts = ttk.Frame(frame, style="Surface.TFrame")
        texts.grid(row=3, column=1, columnspan=2, sticky="ew", padx=(8, 0), pady=(8, 0))
        ttk.Label(texts, text="Add text", style="Surface.Muted.TLabel").pack(side="left", padx=(0, 8))
        for text, label in NAME_SEPARATORS:
            ttk.Button(texts, text=label, style="Small.TButton", width=6 if label == "space" else 3,
                       command=lambda t=text: self._insert_in_pattern(t)).pack(side="left", padx=(0, 6))
        ttk.Button(texts, text="Clear", command=lambda: self.pattern_var.set("")).pack(side="right")

        preview = ttk.Frame(frame, style="Raised.TFrame", padding=(14, 12))
        preview.grid(row=4, column=1, columnspan=2, sticky="ew", padx=(8, 0), pady=(12, 0))
        ttk.Label(preview, text="Example", style="Raised.Muted.TLabel").pack(anchor="w")
        self.name_preview = ttk.Label(preview, text="", style="Raised.Mono.TLabel", wraplength=760)
        self.name_preview.pack(anchor="w", pady=(2, 4))
        self.name_warnings = ttk.Frame(preview, style="Raised.TFrame")
        self.name_warnings.pack(anchor="w", fill="x")
        ttk.Label(preview, text="Example values: the first value of each list in the property file; other "
                                "properties show their own name.", style="Raised.Muted.TLabel").pack(anchor="w", pady=(6, 0))

        ttk.Label(frame, text="Properties", style="Surface.TLabel").grid(row=5, column=0, sticky="nw", pady=(16, 0))
        self.chips_frame = ttk.Frame(frame, style="Surface.TFrame")
        self.chips_frame.grid(row=5, column=1, columnspan=2, sticky="ew", padx=(8, 0), pady=(16, 0))

        ttk.Label(frame, style="Surface.Muted.TLabel", wraplength=760, justify="left",
                  text="Advanced: {Revision:A} uses A when the part has no Revision; {Supplier|ProjectName} uses "
                       "the first one that has a value. Characters Windows does not allow in file names are "
                       "replaced by '-'.").grid(row=6, column=0, columnspan=3, sticky="w", pady=(12, 0))

    def _build_rule(self):
        frame = self._section("rule", "Part name rule",
                              "Tells your manufactured parts apart from fasteners and bought parts by their file "
                              "name. Parts whose name does not match still appear in the review list, but start "
                              "unticked, so you can tick them by hand. Leave it empty to tick every part.")
        ttk.Label(frame, text="Rule", style="Surface.TLabel").grid(row=2, column=0, sticky="w")
        self.regex_var = tk.StringVar()
        self.regex_var.trace_add("write", lambda *_: self._update_rule_test())
        ttk.Entry(frame, textvariable=self.regex_var, font=theme.mono_font(11)).grid(
            row=2, column=1, columnspan=2, sticky="ew", padx=(8, 0))
        ttk.Label(frame, text="A regular expression, checked from the start of the file name; upper and lower "
                              "case are the same.", style="Surface.Muted.TLabel").grid(
            row=3, column=1, columnspan=2, sticky="w", padx=(8, 0), pady=(4, 0))

        ttk.Label(frame, text="Examples", style="Surface.TLabel").grid(row=4, column=0, sticky="nw", pady=(16, 0))
        examples = ttk.Frame(frame, style="Surface.TFrame")
        examples.grid(row=4, column=1, columnspan=2, sticky="w", padx=(8, 0), pady=(16, 0))
        for index, (label, value) in enumerate(RULE_EXAMPLES):
            ttk.Button(examples, text=label, command=lambda v=value: self.regex_var.set(v)).grid(
                row=index, column=0, sticky="ew", pady=2)
            ttk.Label(examples, text=value or "(empty)", style="Surface.Mono.TLabel").grid(
                row=index, column=1, sticky="w", padx=(12, 0))

        tester = ttk.Frame(frame, style="Raised.TFrame", padding=(14, 12))
        tester.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(20, 0))
        tester.columnconfigure(1, weight=1)
        ttk.Label(tester, text="Test a file name", style="Raised.TLabel").grid(row=0, column=0, sticky="w")
        self.test_name_var = tk.StringVar(value="Bracket-001.SLDPRT")
        self.test_name_var.trace_add("write", lambda *_: self._update_rule_test())
        ttk.Entry(tester, textvariable=self.test_name_var).grid(row=0, column=1, sticky="ew", padx=(10, 0))
        self.rule_result = ttk.Label(tester, text="", style="Raised.Ok.TLabel")
        self.rule_result.grid(row=1, column=0, columnspan=2, sticky="w", pady=(10, 0))

    # ---------- load / save

    def load(self):
        config = self.controller.state["config"]
        data = config.data

        path = config.source_path or default_config_path(config.base_dir)
        prefix = "Editing" if config.source_path else "No config file yet. Saving creates"
        self.source_label.configure(text=f"{prefix}: {path}")

        self.output_var.set(data["output_folder"])
        self.overwrite_var.set(bool(data["overwrite_existing_files"]))
        self.property_file_var.set(data["classification"]["property_file"])
        self.pattern_var.set(data["export_name_pattern"])
        self.regex_var.set(data["part_code_regex"])

        for key, var in self.export_vars.items():
            var.set(bool(data["exports"][key]))

        self.sheet_metal_var.set(bool(data["dxf"]["export_if_sheet_metal"]))
        rule = data["dxf"].get("rule") or {}
        self.rule_property_var.set(rule.get("property", ""))
        self.rule_values_var.set(", ".join(rule.get("values", [])))

        self.levels_list.delete(0, "end")
        for name in data["classification"]["folder_levels"]:
            self.levels_list.insert("end", name)

        self.controls = {}
        self.available_list.delete(0, "end")
        self.values_label.configure(text="")
        if self.property_file_var.get().strip():
            self._load_property_file(silent=True)
        else:
            self._fill_chips()
        self._update_name_preview()
        self._update_rule_test()
        self.show_section(self.current or "output")

    def _relative_root(self):
        config = self.controller.state["config"]
        return config.source_path.parent if config.source_path else config.base_dir

    def _load_property_file(self, silent=False):
        path = resolve_path(self.property_file_var.get(), self._relative_root())
        self.controls = {}
        self.available_list.delete(0, "end")

        if path is None:
            if not silent:
                messagebox.showinfo(self.controller.title_text, "Choose a .prtprp file first.")
            self._fill_chips()
            return

        try:
            self.controls = read_property_file(path)
        except Exception as e:
            self.values_label.configure(text=f"Could not read the property file: {e}")
            self._fill_chips()
            return

        for name in self.controls:
            self.available_list.insert("end", name)
        self.rule_property_combo.configure(values=list(self.controls))
        self.values_label.configure(text=f"{len(self.controls)} properties found. Select one to see its values.")
        self._fill_chips()
        self._update_name_preview()

    def _save(self):
        config = self.controller.state["config"]
        data = copy.deepcopy(config.data)

        data["output_folder"] = self.output_var.get().strip()
        data["overwrite_existing_files"] = self.overwrite_var.get()
        data["classification"]["property_file"] = self.property_file_var.get().strip()
        data["classification"]["folder_levels"] = list(self.levels_list.get(0, "end"))
        data["export_name_pattern"] = self.pattern_var.get().strip() or "{filename}"
        data["part_code_regex"] = self.regex_var.get().strip()

        for key, var in self.export_vars.items():
            data["exports"][key] = var.get()

        data["dxf"]["export_if_sheet_metal"] = self.sheet_metal_var.get()
        rule_property = self.rule_property_var.get().strip()
        rule_values = [v.strip() for v in self.rule_values_var.get().split(",") if v.strip()]
        data["dxf"]["rule"] = (
            {"property": rule_property, "values": rule_values} if rule_property and rule_values else None
        )

        path = config.source_path or default_config_path(config.base_dir)
        try:
            new_config = build_config(data, path, config.base_dir)
        except ConfigError as e:
            messagebox.showerror(self.controller.title_text, str(e))
            return
        try:
            save_config(data, path)
        except Exception as e:
            messagebox.showerror(self.controller.title_text, f"Could not save {path}:\n{e}")
            return

        self.controller.state["config"] = new_config
        messagebox.showinfo(self.controller.title_text, f"Settings saved to:\n{path}")
        self.controller.go_to_start()

    # ---------- file names

    def _fill_chips(self):
        for child in self.chips_frame.winfo_children():
            child.destroy()

        groups = [("File", ["filename"])]
        for name, control in self.controls.items():
            group = control.group or "Other"
            for title, names in groups:
                if title == group:
                    names.append(name)
                    break
            else:
                groups.append((group, [name]))

        for row, (title, names) in enumerate(groups):
            ttk.Label(self.chips_frame, text=title, style="Surface.Muted.TLabel", wraplength=150,
                      justify="left").grid(row=row, column=0, sticky="nw", pady=5, padx=(0, 12))
            line = ttk.Frame(self.chips_frame, style="Surface.TFrame")
            line.grid(row=row, column=1, sticky="w", pady=2)
            for index, name in enumerate(names):
                ttk.Button(line, text=name, style="Chip.TButton",
                           command=lambda n=name: self._insert_in_pattern("{" + n + "}")).grid(
                    row=index // CHIPS_PER_LINE, column=index % CHIPS_PER_LINE, sticky="w", padx=(0, 6), pady=2)

        if not self.controls:
            ttk.Label(self.chips_frame, style="Surface.Muted.TLabel",
                      text="Load a property file (section 'Property file and folder levels') to see its "
                           "properties here.").grid(row=len(groups), column=0, columnspan=2, sticky="w", pady=(6, 0))

    def _insert_in_pattern(self, text):
        self.pattern_entry.insert("insert", text)
        self.pattern_entry.focus_set()

    def _sample_values(self):
        return {name: (control.values[0] if control.values else name) for name, control in self.controls.items()}

    def _update_name_preview(self):
        if not hasattr(self, "name_preview"):
            return
        pattern = self.pattern_var.get().strip() or "{filename}"
        name, warnings = preview_export_name(pattern, SAMPLE_STEM, self._sample_values())
        self.name_preview.configure(text=f"{name}.STP")

        for child in self.name_warnings.winfo_children():
            child.destroy()
        messages = []
        if self.controls:
            known = {n.lower() for n in self.controls}
            for prop in pattern_property_names(pattern):
                if prop.lower() not in known:
                    messages.append((f"{prop} is not in the property file: check the spelling", "Raised.DangerText.TLabel"))
        else:
            messages.append(("Load a property file to check the property names.", "Raised.Muted.TLabel"))
        for text, style in messages:
            ttk.Label(self.name_warnings, text=text, style=style).pack(anchor="w")

    # ---------- part name rule

    def _update_rule_test(self):
        if not hasattr(self, "rule_result"):
            return
        result = check_part_rule(self.regex_var.get().strip(), self.test_name_var.get().strip())
        text, style = {
            "empty": ("No rule: every part is ticked", "Raised.Ok.TLabel"),
            "match": ("Matches: ticked in the review list", "Raised.Ok.TLabel"),
            "no_match": ("Does not match: unticked in the review list", "Raised.WarningText.TLabel"),
            "invalid": ("The rule is not a valid regular expression", "Raised.DangerText.TLabel"),
        }[result]
        self.rule_result.configure(text=text, style=style)

    # ---------- folder levels

    def _show_values(self, event):
        widget = event.widget
        selection = widget.curselection()
        if not selection:
            return

        name = widget.get(selection[0])
        control = self.controls.get(name)
        if control is None:
            text = f"'{name}': not in the property file, folders use automatic numbering."
        elif control.error:
            text = f"'{name}': values could not be read ({control.error})."
        elif control.values:
            numbered = ", ".join(f"{i}.{v}" for i, v in enumerate(control.values, start=1))
            text = f"'{name}' folders: {numbered}"
        else:
            text = f"'{name}' is free text: folders use automatic numbering."
        self.values_label.configure(text=text)

    def _levels(self):
        return list(self.levels_list.get(0, "end"))

    def _insert_level(self, name):
        name = name.strip()
        if name and name.lower() not in (n.lower() for n in self._levels()):
            self.levels_list.insert("end", name)

    def _add_level(self):
        for index in self.available_list.curselection():
            self._insert_level(self.available_list.get(index))

    def _add_manual_level(self):
        self._insert_level(self.manual_var.get())
        self.manual_var.set("")

    def _remove_level(self):
        for index in reversed(self.levels_list.curselection()):
            self.levels_list.delete(index)

    def _move_level(self, step):
        selection = self.levels_list.curselection()
        if not selection:
            return
        index = selection[0]
        target = index + step
        if target < 0 or target >= self.levels_list.size():
            return
        name = self.levels_list.get(index)
        self.levels_list.delete(index)
        self.levels_list.insert(target, name)
        self.levels_list.selection_set(target)

    # ---------- browse

    def _browse_output(self):
        folder = filedialog.askdirectory(parent=self, title="Select the output folder")
        if folder:
            self.output_var.set(folder)

    def _browse_property_file(self):
        file_path = filedialog.askopenfilename(
            parent=self, title="Select the SOLIDWORKS property file",
            filetypes=[("Property Tab Builder files", "*.prtprp *.asmprp"), ("All files", "*.*")],
        )
        if file_path:
            self.property_file_var.set(file_path)
            self._load_property_file()
