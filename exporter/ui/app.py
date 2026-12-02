"""
The window: start -> review -> progress -> summary, plus settings.

Start shows what the export will do and the three sources. Review lists every
part found with a tick box and the Windows thumbnail of the focused part
(SOLIDWORKS is not opened). Progress shows one row per part and format and can
stop between parts. Summary lists only the parts that need a look.

Every SOLIDWORKS call runs on SolidWorksWorker; thumbnails come from the Windows
shell on short-lived threads. The Tk thread never touches COM.
"""

import argparse
import os
import queue
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import ImageTk

from exporter.config import ConfigError, load_config
from exporter.logging_csv import append_log_row, create_log_file
from exporter.naming import is_valid_part_code
from exporter.paths import get_resource_dir, resolve_path
from exporter.pipeline import prepare_run, process_single_part, validate_environment
from exporter.previews.windows_thumbnail import (
    cleanup_leftover_temp_copies,
    get_windows_thumbnail,
    get_windows_thumbnail_via_copy,
)
from exporter.selection import get_valid_parts_from_assembly, get_valid_parts_from_folder
from exporter.sw.session import connect_solidworks
from exporter.ui import theme
from exporter.ui.settings import SettingsPage
from exporter.ui.worker import SolidWorksWorker

DEFAULT_TITLE = "SW Deliverables Exporter"
PREVIEW_WIDTH, PREVIEW_HEIGHT = 300, 230
MARKS = {"OK": "✓", "FAILED": "✗", "MISSING_DRAWING": "✗", "NOT_APPLICABLE": "—"}
STATUS_TEXT = {"COMPLETED": "Done", "PARTIAL": "Partial", "FAILED": "Failed", "SKIPPED": "Skipped"}


def format_duration(seconds):
    seconds = int(round(seconds))
    if seconds < 60:
        return f"{seconds} s"
    return f"{seconds // 60} min {seconds % 60} s"


def plural(count, word):
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def open_in_explorer(path):
    try:
        os.startfile(str(path))
    except Exception as e:
        messagebox.showerror(DEFAULT_TITLE, f"Could not open:\n{path}\n\n{e}")


# ---------------------------------------------------------------- COM jobs (worker thread)

def _connect(state):
    if state["sw_app"] is None:
        state["sw_app"] = connect_solidworks()
    if state["sw_app"] is None:
        raise RuntimeError("Could not connect to SOLIDWORKS.")
    return state["sw_app"]


def _job_scan_assembly(state, assembly_path):
    # Every active part: the review list applies the part name rule as ticks, not as a filter.
    return get_valid_parts_from_assembly(_connect(state), assembly_path, "")


def _job_run_export(state, part_files, ui_queue, stop_event):
    config = state["config"]
    sw_app = _connect(state)

    log_path, fieldnames = create_log_file(config.output_folder)
    results = []
    total = len(part_files)
    start_time = time.time()

    def report(message):
        ui_queue.put(("log", message))

    context = prepare_run(config)
    for warning in context.warnings:
        report(f"Warning: {warning}")

    for index, part_path in enumerate(part_files, start=1):
        if stop_event.is_set():
            break
        ui_queue.put(("part_start", index, total))
        report(f"\n[{index}/{total}]")

        # The user ticked this part in the review list, so it is exported even if its name
        # does not match the part name rule.
        result = process_single_part(sw_app, part_path, config, on_progress=report, context=context,
                                     apply_part_rule=False)
        results.append(result)
        append_log_row(log_path, fieldnames, result)

        report(f"Part result: {result['status']}")
        ui_queue.put(("part_done", index, total, result))

    stopped = len(results) < total
    ui_queue.put(("batch_done", results, log_path, time.time() - start_time, stopped))


# ---------------------------------------------------------------- start

class StartPage(ttk.Frame):
    SOURCES = (
        ("Open assembly", "Every active part of the assembly, at any level and wherever it is saved. "
                          "Suppressed parts are left out.", "_select_assembly"),
        ("Add part files", "Choose one or more .SLDPRT files.", "_select_files"),
        ("Add folder", "The .SLDPRT files in that folder only (subfolders are not searched).",
         "_select_folder"),
    )

    def __init__(self, parent, controller):
        super().__init__(parent, padding=(32, 28))
        self.controller = controller
        self.columnconfigure(0, weight=3)
        self.columnconfigure(1, weight=2)

        left = ttk.Frame(self)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 28))
        ttk.Label(left, text="What do you want to export?", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(left, text="Pick a source. You will see every part found, with its thumbnail, "
                             "and can untick any before exporting.", style="Muted.TLabel",
                  wraplength=560, justify="left").pack(anchor="w", pady=(4, 18))

        self.source_buttons = []
        for title, description, method in self.SOURCES:
            card = ttk.Frame(left, style="Card.TFrame", padding=(14, 12))
            card.pack(fill="x", pady=6)
            button = ttk.Button(card, text=title, style="Source.TButton", command=getattr(self, method))
            button.pack(side="left")
            ttk.Label(card, text=description, style="Surface.Muted.TLabel", wraplength=360,
                      justify="left").pack(side="left", padx=(16, 0), fill="x", expand=True)
            self.source_buttons.append(button)

        self.status_label = ttk.Label(left, text="", style="Muted.TLabel")
        self.status_label.pack(anchor="w", pady=(14, 0))

        self.summary_card = ttk.Frame(self, style="Card.TFrame", padding=(22, 18))
        self.summary_card.grid(row=0, column=1, sticky="new")

    def refresh(self):
        """Rebuilds the 'This export will' card from the current config."""
        for child in self.summary_card.winfo_children():
            child.destroy()
        config = self.controller.state["config"]
        card = self.summary_card

        ttk.Label(card, text="This export will", style="Surface.Group.TLabel").pack(anchor="w", pady=(0, 10))

        def fact(label, value):
            ttk.Label(card, text=label, style="Surface.Muted.TLabel").pack(anchor="w", pady=(8, 0))
            ttk.Label(card, text=value, style="Surface.TLabel", wraplength=380, justify="left").pack(anchor="w")

        fact("Save to", str(config.output_folder))

        ttk.Label(card, text="Formats", style="Surface.Muted.TLabel").pack(anchor="w", pady=(8, 2))
        chips = ttk.Frame(card, style="Surface.TFrame")
        chips.pack(anchor="w")
        names = (("step", "STEP"), ("stl", "STL"), ("pdf", "Drawing PDF"), ("dxf", "DXF for sheet metal"))
        active = [label for key, label in names if config.exports[key]]
        for label in active:
            ttk.Label(chips, text=label, style="Chip.TLabel").pack(side="left", padx=(0, 6))
        if not active:
            ttk.Label(chips, text="None: turn some on in Settings", style="Surface.TLabel").pack(side="left")

        fact("Sorted into folders by", " › ".join(config.folder_levels) or "No folder levels: all in one folder")
        fact("Part name rule", config.part_code_regex or "None: every part is ticked")
        fact("File names", config.export_name_pattern)

        ttk.Button(card, text="Change in Settings", style="Link.TButton",
                   command=self.controller.go_to_settings).pack(anchor="w", pady=(14, 0))

    def _set_busy(self, busy, status=""):
        for button in self.source_buttons:
            button.state(["disabled"] if busy else ["!disabled"])
        self.controller.set_header_busy(busy)
        self.status_label.configure(text=status)

    def _select_files(self):
        paths = filedialog.askopenfilenames(
            parent=self, title="Select the SOLIDWORKS part files to export",
            filetypes=[("SOLIDWORKS parts", "*.sldprt *.SLDPRT"), ("All files", "*.*")])
        unique = {str(Path(p).resolve()).lower(): Path(p) for p in paths}
        parts = sorted(unique.values(), key=lambda p: p.name.lower())
        self.controller.go_to_review(parts, f"{plural(len(parts), 'file')} chosen")

    def _select_folder(self):
        folder = filedialog.askdirectory(parent=self, title="Select the folder with the part files")
        if not folder:
            return
        parts = get_valid_parts_from_folder(Path(folder), "")
        self.controller.go_to_review(parts, f"Folder {Path(folder).name}")

    def _select_assembly(self):
        path = filedialog.askopenfilename(
            parent=self, title="Select the SOLIDWORKS assembly",
            filetypes=[("SOLIDWORKS assemblies", "*.sldasm *.SLDASM"), ("All files", "*.*")])
        if not path:
            return
        assembly = Path(path)
        self._set_busy(True, f"Opening {assembly.name} in SOLIDWORKS ...")
        result_queue = self.controller.worker.submit(_job_scan_assembly, self.controller.state, assembly)
        self._poll_assembly(result_queue, assembly)

    def _poll_assembly(self, result_queue, assembly):
        try:
            status, value = result_queue.get_nowait()
        except queue.Empty:
            self.after(80, lambda: self._poll_assembly(result_queue, assembly))
            return
        self._set_busy(False)
        if status == "error":
            messagebox.showerror(self.controller.title_text, str(value))
            return
        self.controller.go_to_review(value, assembly.name)


# ---------------------------------------------------------------- review

def _checkbox_image(ticked, size=18):
    """A crisp tick box drawn with Pillow (tick characters render too small in a Treeview)."""
    from PIL import Image, ImageDraw

    scale = 4
    big = size * scale
    image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    c = theme.COLORS
    box = [scale, scale, big - scale - 1, big - scale - 1]
    if ticked:
        draw.rounded_rectangle(box, radius=3 * scale, fill=c["accent"])
        draw.line([(big * 0.27, big * 0.52), (big * 0.44, big * 0.69), (big * 0.75, big * 0.33)],
                  fill=c["accent_text"], width=int(2.2 * scale), joint="curve")
    else:
        draw.rounded_rectangle(box, radius=3 * scale, fill=c["surface"], outline=c["muted"],
                               width=int(1.5 * scale))
    return ImageTk.PhotoImage(image.resize((size, size), Image.LANCZOS))


class PartRow:
    def __init__(self, path, rule):
        self.path = Path(path)
        self.key = str(self.path).lower()
        self.name = self.path.name
        self.matches = is_valid_part_code(self.path, rule)
        self.drawing = self.path.with_suffix(".SLDDRW").exists()
        self.ticked = self.matches


class ReviewPage(ttk.Frame):
    def __init__(self, parent, controller):
        super().__init__(parent, padding=(24, 20, 24, 0))
        self.controller = controller
        self.rows = {}
        self.order = []
        self.preview_cache = {}
        self.preview_failed = set()
        self.thumb_requests = set()
        self.thumb_results = queue.Queue()
        self.preview_ref = None
        self.preview_job = None

        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        top = ttk.Frame(self)
        top.grid(row=0, column=0, columnspan=2, sticky="ew")
        top.columnconfigure(0, weight=1)
        title_box = ttk.Frame(top)
        title_box.grid(row=0, column=0, sticky="w")
        ttk.Label(title_box, text="Parts to export", style="Heading.TLabel").pack(anchor="w")
        self.source_label = ttk.Label(title_box, text="", style="Muted.TLabel")
        self.source_label.pack(anchor="w")
        ttk.Label(top, text="Filter").grid(row=0, column=1, sticky="e", padx=(0, 6))
        self.filter_var = tk.StringVar()
        self.filter_var.trace_add("write", lambda *_: self._fill_tree())
        ttk.Entry(top, textvariable=self.filter_var, width=26).grid(row=0, column=2, padx=(0, 10))
        ttk.Button(top, text="Tick all", command=lambda: self._set_all(True)).grid(row=0, column=3, padx=(0, 6))
        ttk.Button(top, text="Untick all", command=lambda: self._set_all(False)).grid(row=0, column=4)

        self.banner = ttk.Frame(self, style="Warning.TFrame", padding=(12, 8))
        self.banner_label = ttk.Label(self.banner, text="", style="Warning.TLabel", wraplength=760,
                                      justify="left")
        self.banner_label.pack(anchor="w")

        table = ttk.Frame(self, style="Card.TFrame", padding=1)
        table.grid(row=2, column=0, sticky="nsew", pady=(12, 0))
        table.rowconfigure(0, weight=1)
        table.columnconfigure(0, weight=1)
        self.box_images = {True: _checkbox_image(True), False: _checkbox_image(False)}
        self.tree = ttk.Treeview(table, columns=("part", "note"), show="tree headings",
                                 selectmode="extended")
        self.tree.heading("#0", text="Export")
        self.tree.heading("part", text="Part", anchor="w")
        self.tree.heading("note", text="Note", anchor="w")
        self.tree.column("#0", width=70, stretch=False, anchor="center")
        self.tree.column("part", width=340, anchor="w")
        self.tree.column("note", width=280, anchor="w")
        self.tree.tag_configure("off", foreground=theme.COLORS["muted"])
        self.tree.tag_configure("outside", foreground=theme.COLORS["warning_text"])
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<Button-1>", self._on_click)
        self.tree.bind("<space>", self._on_space)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._show_focused())

        side = ttk.Frame(self)
        side.grid(row=1, column=1, rowspan=2, sticky="nsew", padx=(20, 0), pady=(12, 0))
        card = ttk.Frame(side, style="Card.TFrame", padding=(18, 16))
        card.pack(fill="x")
        self.preview_title = ttk.Label(card, text="No part", style="Surface.Group.TLabel",
                                       wraplength=PREVIEW_WIDTH)
        self.preview_title.pack(anchor="w")
        box = ttk.Frame(card, style="Raised.TFrame", width=PREVIEW_WIDTH, height=PREVIEW_HEIGHT)
        box.pack(pady=10)
        box.pack_propagate(False)
        self.preview_label = tk.Label(box, text="Select a part to see it", bg=theme.COLORS["raised"],
                                      fg=theme.COLORS["muted"], font=theme.font(9), justify="center")
        self.preview_label.pack(fill="both", expand=True)
        facts = ttk.Frame(card, style="Surface.TFrame")
        facts.pack(fill="x")
        self.facts = {}
        for row, label in enumerate(("Will export", "Drawing", "Name rule", "Folder")):
            ttk.Label(facts, text=label, style="Surface.Muted.TLabel").grid(row=row, column=0, sticky="nw",
                                                                            pady=3, padx=(0, 12))
            value = ttk.Label(facts, text="—", style="Surface.TLabel", wraplength=230, justify="left")
            value.grid(row=row, column=1, sticky="w", pady=3)
            self.facts[label] = value
        ttk.Label(side, text="Thumbnails come from Windows: SOLIDWORKS is not opened until you export.",
                  style="Muted.TLabel", wraplength=PREVIEW_WIDTH + 36, justify="left").pack(anchor="w", pady=(12, 0))

        footer = ttk.Frame(self, style="Footer.TFrame", padding=(0, 12))
        footer.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(16, 0))
        self.count_label = ttk.Label(footer, text="", style="Footer.TLabel")
        self.count_label.pack(side="left", padx=(4, 0))
        self.export_button = ttk.Button(footer, text="Export", style="Primary.TButton",
                                        command=self._confirm)
        self.export_button.pack(side="right")
        ttk.Button(footer, text="Back", command=self.controller.go_to_start).pack(side="right", padx=10)

        self.after(120, self._drain_thumbnails)

    # ---------- data

    def load(self, part_files, source_text):
        rule = self.controller.state["config"].part_code_regex
        self.rows = {}
        self.order = []
        for path in part_files:
            row = PartRow(path, rule)
            if row.key not in self.rows:
                self.rows[row.key] = row
                self.order.append(row.key)
        self.source_label.configure(text=f"{source_text} · {plural(len(self.order), 'part')} found")
        self.filter_var.set("")

        outside = sum(1 for r in self.rows.values() if not r.matches)
        if rule and outside:
            self.banner_label.configure(
                text=f"Part name rule  {rule}  — {plural(outside, 'part')} "
                     f"{'does' if outside == 1 else 'do'} not match and start unticked. "
                     "Tick them to export them anyway.")
            self.banner.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        else:
            self.banner.grid_remove()

        self._fill_tree()
        if self.order:
            first = self.tree.get_children()
            if first:
                self.tree.selection_set(first[0])
                self.tree.focus(first[0])
        self._update_count()

    def selected_parts(self):
        return [self.rows[k].path for k in self.order if self.rows[k].ticked]

    def _note(self, row):
        if not row.matches:
            return "Does not match the part name rule"
        if self.controller.state["config"].exports["pdf"] and not row.drawing:
            return "No drawing: no PDF"
        if row.key in self.preview_failed:
            return "No thumbnail"
        return ""

    def _values(self, row):
        return (row.name, self._note(row))

    def _tags(self, row):
        tags = []
        if not row.ticked:
            tags.append("off")
        if not row.matches:
            tags.append("outside")
        return tags

    def _fill_tree(self):
        text = self.filter_var.get().strip().lower()
        self.tree.delete(*self.tree.get_children())
        for key in self.order:
            row = self.rows[key]
            if text and text not in row.name.lower():
                continue
            self.tree.insert("", "end", iid=key, image=self.box_images[row.ticked], values=self._values(row),
                             tags=self._tags(row))

    def _refresh_row(self, key):
        if self.tree.exists(key):
            row = self.rows[key]
            self.tree.item(key, image=self.box_images[row.ticked], values=self._values(row), tags=self._tags(row))

    def _toggle(self, keys):
        keys = [k for k in keys if k in self.rows]
        if not keys:
            return
        value = not all(self.rows[k].ticked for k in keys)
        for key in keys:
            self.rows[key].ticked = value
            self._refresh_row(key)
        self._update_count()
        self._show_focused()

    def _set_all(self, value):
        visible = self.tree.get_children()
        for key in visible:
            self.rows[key].ticked = value
            self._refresh_row(key)
        self._update_count()
        self._show_focused()

    def _update_count(self):
        ticked = len(self.selected_parts())
        self.count_label.configure(text=f"{ticked} of {plural(len(self.order), 'part')} ticked")
        self.export_button.configure(text=f"Export {plural(ticked, 'part')}")
        self.export_button.state(["!disabled"] if ticked else ["disabled"])

    # ---------- events

    def _on_click(self, event):
        if self.tree.identify_region(event.x, event.y) in ("tree", "cell") and self.tree.identify_column(event.x) == "#0":
            key = self.tree.identify_row(event.y)
            if key:
                self._toggle([key])
                return "break"
        return None

    def _on_space(self, _event):
        self._toggle(list(self.tree.selection()))
        return "break"

    def _confirm(self):
        parts = self.selected_parts()
        if parts:
            self.controller.start_export(parts)

    # ---------- preview and facts

    def _show_focused(self):
        key = self.tree.focus() or next(iter(self.tree.selection()), "")
        row = self.rows.get(key)
        if row is None:
            self.preview_title.configure(text="No part")
            self.preview_label.configure(image="", text="Select a part to see it")
            self.preview_ref = None
            for value in self.facts.values():
                value.configure(text="—")
            return

        config = self.controller.state["config"]
        self.preview_title.configure(text=row.name)
        if row.ticked:
            formats = []
            if config.exports["step"]:
                formats.append("STEP")
            if config.exports["stl"]:
                formats.append("STL")
            if config.exports["pdf"] and row.drawing:
                formats.append("PDF")
            text = " · ".join(formats) or "Nothing"
            if config.exports["dxf"]:
                text += "\nDXF if it is sheet metal or the DXF rule applies"
        else:
            text = "Nothing: unticked"
        self.facts["Will export"].configure(text=text)
        drawing = row.path.with_suffix(".SLDDRW").name
        self.facts["Drawing"].configure(text=f"{drawing} found" if row.drawing else "None next to the part")
        rule = config.part_code_regex
        self.facts["Name rule"].configure(text="No rule" if not rule else ("Matches" if row.matches else "Does not match"))
        self.facts["Folder"].configure(text=str(row.path.parent))

        if self.preview_job is not None:
            self.after_cancel(self.preview_job)
            self.preview_job = None
        image = self.preview_cache.get(key)
        if image is not None:
            self._show_image(image)
        elif key in self.preview_failed:
            self._no_thumbnail()
        else:
            self.preview_label.configure(image="", text="Loading thumbnail…")
            self.preview_ref = None
            self.preview_job = self.after(150, lambda: self._request_thumbnail(row))

    def _request_thumbnail(self, row):
        self.preview_job = None
        if row.key in self.thumb_requests:
            return
        self.thumb_requests.add(row.key)
        threading.Thread(target=self._thumbnail_thread, args=(row.key, str(row.path)), daemon=True).start()

    def _thumbnail_thread(self, key, path):
        image = None
        for getter in (get_windows_thumbnail, get_windows_thumbnail_via_copy):
            try:
                image = getter(path, size=320)  # initialises COM on this thread itself
                break
            except Exception:
                continue
        self.thumb_results.put((key, image))

    def _drain_thumbnails(self):
        while True:
            try:
                key, image = self.thumb_results.get_nowait()
            except queue.Empty:
                break
            self.thumb_requests.discard(key)
            if image is not None:
                image = image.copy()
                image.thumbnail((PREVIEW_WIDTH - 10, PREVIEW_HEIGHT - 10))
                self.preview_cache[key] = image
                if self.tree.focus() == key:
                    self._show_image(image)
            else:
                self.preview_failed.add(key)
                if key in self.rows:
                    self._refresh_row(key)
                if self.tree.focus() == key:
                    self._no_thumbnail()
        self.after(120, self._drain_thumbnails)

    def _show_image(self, image):
        self.preview_ref = ImageTk.PhotoImage(image)
        self.preview_label.configure(image=self.preview_ref, text="")

    def _no_thumbnail(self):
        self.preview_ref = None
        self.preview_label.configure(image="", text="No thumbnail saved in this file.\n"
                                                    "Save it once in SOLIDWORKS to get one.")


# ---------------------------------------------------------------- progress

class ProgressPage(ttk.Frame):
    COLUMNS = ("part", "STP", "STL", "PDF", "DXF", "folder", "status")

    def __init__(self, parent, controller):
        super().__init__(parent, padding=(24, 20, 24, 0))
        self.controller = controller
        self.start_time = None
        self.current_name = ""
        self.keys = []
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)

        self.title_label = ttk.Label(self, text="Exporting", style="Heading.TLabel")
        self.title_label.grid(row=0, column=0, sticky="w")
        self.detail_label = ttk.Label(self, text="", style="Muted.TLabel")
        self.detail_label.grid(row=1, column=0, sticky="w")
        self.progress = ttk.Progressbar(self, mode="determinate")
        self.progress.grid(row=2, column=0, sticky="ew", pady=(12, 12))

        table = ttk.Frame(self, style="Card.TFrame", padding=1)
        table.grid(row=3, column=0, sticky="nsew")
        table.rowconfigure(0, weight=1)
        table.columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(table, columns=self.COLUMNS, show="headings", selectmode="none")
        for column, text, width, anchor, stretch in (
                ("part", "Part", 300, "w", True), ("STP", "STEP", 64, "center", False),
                ("STL", "STL", 64, "center", False), ("PDF", "PDF", 64, "center", False),
                ("DXF", "DXF", 64, "center", False), ("folder", "Folder", 260, "w", True),
                ("status", "Status", 110, "w", False)):
            self.tree.heading(column, text=text, anchor=anchor)
            self.tree.column(column, width=width, anchor=anchor, stretch=stretch)
        c = theme.COLORS
        self.tree.tag_configure("waiting", foreground=c["muted"])
        self.tree.tag_configure("current", background=c["selection"])
        self.tree.tag_configure("partial", background=c["warning"], foreground=c["warning_text"])
        self.tree.tag_configure("failed", background=c["danger_bg"], foreground=c["danger"])
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")

        log_box = ttk.Frame(self)
        log_box.grid(row=4, column=0, sticky="ew", pady=(10, 0))
        self.log_button = ttk.Button(log_box, text="Show log", style="PageLink.TButton", command=self._toggle_log)
        self.log_button.pack(anchor="w")
        self.log_frame = ttk.Frame(log_box)
        self.log_text = tk.Text(self.log_frame, height=8, font=theme.mono_font(9), background=theme.COLORS["surface"],
                                foreground=theme.COLORS["muted"], relief="flat", state="disabled", wrap="word")
        log_scroll = ttk.Scrollbar(self.log_frame, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        log_scroll.pack(side="right", fill="y")

        footer = ttk.Frame(self, style="Footer.TFrame", padding=(0, 12))
        footer.grid(row=5, column=0, sticky="ew", pady=(12, 0))
        ttk.Label(footer, text="Stop finishes the current part, then ends the run. Nothing already saved "
                               "is removed.", style="FooterMuted.TLabel").pack(side="left", padx=(4, 0))
        self.stop_button = ttk.Button(footer, text="Stop", style="Danger.TButton", command=self._stop)
        self.stop_button.pack(side="right")

    def reset(self, part_files):
        self.tree.delete(*self.tree.get_children())
        self.keys = []
        for index, path in enumerate(part_files):
            key = str(index)
            self.keys.append(key)
            self.tree.insert("", "end", iid=key, values=(Path(path).name, "", "", "", "", "", "Waiting"),
                             tags=("waiting",))
        self.progress.configure(maximum=max(len(part_files), 1), value=0)
        self.title_label.configure(text=f"Exporting 0 of {len(part_files)}")
        self.current_name = ""
        self.start_time = time.time()
        self.stop_button.configure(text="Stop")
        self.stop_button.state(["!disabled"])
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")
        self._tick()

    def _tick(self):
        if self.start_time is None:
            return
        elapsed = format_duration(time.time() - self.start_time)
        prefix = f"{self.current_name} · " if self.current_name else ""
        self.detail_label.configure(text=f"{prefix}{elapsed} elapsed")
        self.after(1000, self._tick)

    def finish(self):
        self.start_time = None

    def part_started(self, index, total):
        key = self.keys[index - 1]
        self.current_name = self.tree.set(key, "part")
        self.title_label.configure(text=f"Exporting {index} of {total}")
        self.tree.set(key, "status", "Exporting")
        self.tree.item(key, tags=("current",))
        self.tree.see(key)

    def part_done(self, index, total, result):
        key = self.keys[index - 1]
        output_root = Path(self.controller.state["config"].output_folder)
        folder = result.get("output_folder", "")
        if folder:
            try:
                folder = str(Path(folder).relative_to(output_root)) or "."
            except ValueError:
                pass
        for column in ("STP", "STL", "PDF", "DXF"):
            self.tree.set(key, column, MARKS.get(result.get(column, ""), ""))
        self.tree.set(key, "folder", folder)
        status = result.get("status", "")
        self.tree.set(key, "status", STATUS_TEXT.get(status, status.title()))
        tag = {"PARTIAL": "partial", "FAILED": "failed", "SKIPPED": "waiting"}.get(status, "")
        self.tree.item(key, tags=(tag,) if tag else ())
        self.progress.configure(value=index)

    def append_log(self, message):
        self.log_text.configure(state="normal")
        self.log_text.insert("end", message + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _toggle_log(self):
        if self.log_frame.winfo_ismapped():
            self.log_frame.pack_forget()
            self.log_button.configure(text="Show log")
        else:
            self.log_frame.pack(fill="x", pady=(6, 0))
            self.log_button.configure(text="Hide log")

    def _stop(self):
        self.controller.stop_event.set()
        self.stop_button.configure(text="Stopping after this part…")
        self.stop_button.state(["disabled"])


# ---------------------------------------------------------------- summary

class SummaryPage(ttk.Frame):
    def __init__(self, parent, controller):
        super().__init__(parent, padding=(32, 28))
        self.controller = controller
        self.log_path = None
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)

        self.title_label = ttk.Label(self, text="Export finished", style="Heading.TLabel")
        self.title_label.grid(row=0, column=0, sticky="w")
        self.detail_label = ttk.Label(self, text="", style="Muted.TLabel")
        self.detail_label.grid(row=1, column=0, sticky="w", pady=(2, 16))

        tiles = ttk.Frame(self)
        tiles.grid(row=2, column=0, sticky="ew")
        self.tiles = {}
        for index, (status, label) in enumerate((("COMPLETED", "Completed"), ("PARTIAL", "Partial"),
                                                 ("FAILED", "Failed"), ("SKIPPED", "Skipped"))):
            tiles.columnconfigure(index, weight=1, uniform="tile")
            tile = ttk.Frame(tiles, style="Card.TFrame", padding=(18, 12))
            tile.grid(row=0, column=index, sticky="ew", padx=(0 if index == 0 else 12, 0))
            number = ttk.Label(tile, text="0", style="Big.TLabel")
            number.pack(anchor="w")
            caption = ttk.Label(tile, text=label, style="Surface.Muted.TLabel")
            caption.pack(anchor="w")
            self.tiles[status] = (tile, number, caption)

        look = ttk.Frame(self, style="Card.TFrame", padding=(18, 16))
        look.grid(row=3, column=0, sticky="nsew", pady=(16, 0))
        look.columnconfigure(0, weight=1)
        look.rowconfigure(1, weight=1)
        ttk.Label(look, text="Needs a look", style="Surface.Group.TLabel").grid(row=0, column=0, sticky="w")
        self.issues = ttk.Treeview(look, columns=("part", "reason"), show="headings", selectmode="none", height=6)
        self.issues.heading("part", text="Part", anchor="w")
        self.issues.heading("reason", text="What happened", anchor="w")
        self.issues.column("part", width=260, stretch=False, anchor="w")
        self.issues.column("reason", width=600, anchor="w")
        self.issues.tag_configure("partial", foreground=theme.COLORS["warning_text"])
        self.issues.tag_configure("failed", foreground=theme.COLORS["danger"])
        self.issues.grid(row=1, column=0, sticky="nsew", pady=(8, 0))
        self.issues_note = ttk.Label(look, text="", style="Surface.Muted.TLabel")
        self.issues_note.grid(row=2, column=0, sticky="w", pady=(8, 0))

        actions = ttk.Frame(self)
        actions.grid(row=4, column=0, sticky="ew", pady=(16, 0))
        ttk.Button(actions, text="Open output folder", style="Primary.TButton",
                   command=lambda: open_in_explorer(self.controller.state["config"].output_folder)).pack(side="left")
        ttk.Button(actions, text="Open log (CSV)", command=self._open_log).pack(side="left", padx=10)
        ttk.Button(actions, text="Close", command=self.controller.on_close).pack(side="right")
        ttk.Button(actions, text="Export more", command=self.controller.go_to_start).pack(side="right", padx=10)

    def load(self, results, total, log_path, elapsed, stopped):
        self.log_path = log_path
        config = self.controller.state["config"]
        self.title_label.configure(text="Export stopped" if stopped else "Export finished")
        done = len(results)
        detail = (f"{done} of {plural(total, 'part')}" if stopped else plural(done, "part"))
        self.detail_label.configure(text=f"{detail} in {format_duration(elapsed)} · saved to {config.output_folder}")

        for status, (tile, number, caption) in self.tiles.items():
            count = sum(1 for r in results if r["status"] == status)
            number.configure(text=str(count))
            warn = status == "PARTIAL" and count
            tile.configure(style="Warning.TFrame" if warn else "Card.TFrame")
            number.configure(style="BigWarning.TLabel" if warn else "Big.TLabel")
            caption.configure(style="Warning.TLabel" if warn else "Surface.Muted.TLabel")

        self.issues.delete(*self.issues.get_children())
        for result in results:
            if result["status"] == "COMPLETED":
                continue
            reason = " · ".join(result.get("warnings") or []) or result["status"].title()
            tag = "failed" if result["status"] == "FAILED" else "partial"
            self.issues.insert("", "end", values=(result["part"], reason), tags=(tag,))
        not_run = total - done
        if not_run:
            self.issues.insert("", "end", values=(plural(not_run, "part"), "Not exported: the run was stopped"),
                               tags=("partial",))
        self.issues_note.configure(
            text="Parts that completed are not listed. Every detail is also in the log."
            if self.issues.get_children() else "Every part completed.")

    def _open_log(self):
        if self.log_path:
            open_in_explorer(self.log_path)


# ---------------------------------------------------------------- window

class App(tk.Tk):
    def __init__(self, config_path=None):
        super().__init__()
        self.withdraw()

        self.worker = SolidWorksWorker()
        self.ui_queue = queue.Queue()
        self.stop_event = threading.Event()
        self.state = {"sw_app": None, "config": None}
        self.title_text = DEFAULT_TITLE
        self.protocol("WM_DELETE_WINDOW", self.on_close)

        try:
            self.state["config"] = load_config(config_path)
        except ConfigError as e:
            messagebox.showerror(DEFAULT_TITLE, f"Configuration error:\n\n{e}")
            self.after(1, self.on_close)
            return

        config = self.state["config"]
        branding = config.branding or {}
        self.title_text = (branding.get("app_title") or "").strip() or DEFAULT_TITLE
        self.title(self.title_text)
        self.geometry("1280x820")
        self.minsize(1040, 680)

        theme.configure(branding)
        theme.apply_style(ttk.Style(self))
        self.configure(background=theme.COLORS["background"])

        relative_root = config.source_path.parent if config.source_path else config.base_dir
        default_icon = str(get_resource_dir() / "assets" / "app.png")
        self.logo_image = (self._load_image(branding.get("logo_path"), relative_root, 30)
                           or self._load_image(default_icon, relative_root, 30))
        icon = (self._load_image(branding.get("icon_path"), relative_root, 64)
                or self._load_image(default_icon, relative_root, 64))
        if icon is not None:
            self._icon_image = icon
            self.iconphoto(True, icon)

        cleanup_leftover_temp_copies()
        self._build_header()

        self.container = ttk.Frame(self)
        self.container.pack(fill="both", expand=True)
        self.pages = {
            "start": StartPage(self.container, self),
            "review": ReviewPage(self.container, self),
            "progress": ProgressPage(self.container, self),
            "summary": SummaryPage(self.container, self),
            "settings": SettingsPage(self.container, self),
        }
        for page in self.pages.values():
            page.place(relx=0, rely=0, relwidth=1, relheight=1)

        self._export_parts = []
        self.deiconify()
        self.go_to_start()

        ok, errors = validate_environment(config)
        if not ok:
            messagebox.showwarning(
                self.title_text,
                "Configuration problems:\n\n" + "\n".join(errors)
                + "\n\nFix them in Settings or in the config file before exporting.")

    def _build_header(self):
        header = ttk.Frame(self, style="Header.TFrame", padding=(20, 12))
        header.pack(fill="x")
        if self.logo_image is not None:
            ttk.Label(header, image=self.logo_image, style="Header.TLabel").pack(side="left", padx=(0, 12))
        ttk.Label(header, text=self.title_text, style="Header.TLabel").pack(side="left")
        self.settings_button = ttk.Button(header, text="Settings", style="Header.TButton",
                                          command=self.go_to_settings)
        self.settings_button.pack(side="right")
        self.header_info = ttk.Label(header, text="", style="HeaderMuted.TLabel")
        self.header_info.pack(side="right", padx=(0, 16))
        self._update_header_info()

    def _update_header_info(self):
        config = self.state["config"]
        self.header_info.configure(text=config.source_path.name if config.source_path else "Default settings")

    def set_header_busy(self, busy):
        self.settings_button.state(["disabled"] if busy else ["!disabled"])

    @staticmethod
    def _load_image(raw_path, relative_root, max_height):
        path = resolve_path(raw_path, relative_root)
        if path is None or not path.is_file():
            return None
        try:
            image = tk.PhotoImage(file=str(path))
            factor = max(1, image.height() // max_height)
            return image.subsample(factor, factor) if factor > 1 else image
        except Exception:
            return None

    # ---------- navigation

    def _show(self, name):
        self.pages[name].tkraise()

    def go_to_start(self):
        self.state["sw_app"] = None
        self.set_header_busy(False)
        self._update_header_info()
        self.pages["start"].refresh()
        self._show("start")

    def go_to_settings(self):
        self.pages["settings"].load()
        self._show("settings")

    def go_to_review(self, part_files, source_text):
        if not part_files:
            messagebox.showinfo(self.title_text, "No SOLIDWORKS parts were found.")
            return
        self.pages["review"].load(part_files, source_text)
        self._show("review")

    def start_export(self, part_files):
        ok, errors = validate_environment(self.state["config"])
        if not ok:
            messagebox.showerror(self.title_text, "Configuration errors:\n\n" + "\n".join(errors))
            return

        self._export_parts = list(part_files)
        self.stop_event.clear()
        self.set_header_busy(True)
        self.pages["progress"].reset(self._export_parts)
        self._show("progress")
        result_queue = self.worker.submit(_job_run_export, self.state, self._export_parts, self.ui_queue,
                                          self.stop_event)
        self._poll_ui_queue(result_queue)

    def _poll_ui_queue(self, result_queue):
        progress = self.pages["progress"]
        try:
            while True:
                item = self.ui_queue.get_nowait()
                kind = item[0]
                if kind == "log":
                    progress.append_log(item[1])
                elif kind == "part_start":
                    progress.part_started(item[1], item[2])
                elif kind == "part_done":
                    progress.part_done(item[1], item[2], item[3])
                elif kind == "batch_done":
                    _, results, log_path, elapsed, stopped = item
                    progress.finish()
                    self.set_header_busy(False)
                    self.pages["summary"].load(results, len(self._export_parts), log_path, elapsed, stopped)
                    self._show("summary")
        except queue.Empty:
            pass

        try:
            status, value = result_queue.get_nowait()
        except queue.Empty:
            self.after(80, lambda: self._poll_ui_queue(result_queue))
            return

        if status == "error":
            progress.finish()
            messagebox.showerror(self.title_text, str(value))
            self.go_to_start()

    def on_close(self):
        self.stop_event.set()
        self.worker.shutdown()
        self.destroy()


def run(argv=None):
    parser = argparse.ArgumentParser(description="SW Deliverables Exporter (window)")
    parser.add_argument("--config", help="Path to a config.json")
    args, _unknown = parser.parse_known_args(sys.argv[1:] if argv is None else argv)

    app = App(args.config)
    app.mainloop()
