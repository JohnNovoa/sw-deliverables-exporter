"""
Default theme: graphite header, cool grey ground, teal accent, amber for
parts that need a look. A company can brand the window from config.json:

    "branding": {
        "app_title": "Deliverables Exporter",
        "logo_path": "branding/logo.png",      # PNG/GIF, shown in the header
        "icon_path": "branding/icon.png",      # PNG/GIF window icon
        "font_family": "Segoe UI",             # must be installed on the machine
        "colors": {"accent": "#0B5FFF", "header": "#14213D"}
    }

Any missing key keeps the default. The "warning" and "danger" colours carry
meaning (partial / failed parts), so keep them distinguishable if you
override them.
"""

import tkinter.font as tkfont

DEFAULT_COLORS = {
    "background": "#E9EDF1",   # window ground
    "surface": "#FFFFFF",      # panels and fields
    "raised": "#F6F8FA",       # table headings, side lists
    "text": "#1C2730",
    "heading": "#1C2730",
    "muted": "#52616E",
    "border": "#CBD3DB",
    "header": "#1C2730",       # title bar
    "header_text": "#FFFFFF",
    "header_muted": "#B8C5CF",
    "accent": "#0D6B66",
    "accent_hover": "#09504C",
    "accent_text": "#FFFFFF",
    "selection": "#D7ECEA",
    "warning": "#FFF1D6",      # partial part, parts outside the name rule
    "warning_text": "#6B3F00",
    "danger": "#8A2A1F",       # failed part, Stop
    "danger_bg": "#FBE8E5",
}

HEADING_FAMILIES = ("Bahnschrift SemiBold", "Bahnschrift", "Segoe UI Semibold", "Segoe UI")
DEFAULT_FONT_FAMILY = "Segoe UI"
MONO_FAMILIES = ("Cascadia Mono", "Consolas", "Courier New")

COLORS = dict(DEFAULT_COLORS)
_font_family = DEFAULT_FONT_FAMILY
_heading_family = "Segoe UI"
_mono_family = "Courier New"


def configure(branding):
    """Applies the branding section of the config. Call after the Tk root exists, before building widgets."""
    global _font_family, _heading_family, _mono_family

    COLORS.clear()
    COLORS.update(DEFAULT_COLORS)

    branding = branding or {}
    for key, value in (branding.get("colors") or {}).items():
        if key in DEFAULT_COLORS and isinstance(value, str) and value.strip():
            COLORS[key] = value.strip()

    try:
        installed = set(tkfont.families())
    except Exception:
        installed = set()

    family = (branding.get("font_family") or "").strip()
    _font_family = family if family and family in installed else DEFAULT_FONT_FAMILY
    if family and family in installed:
        _heading_family = family
    else:
        _heading_family = next((f for f in HEADING_FAMILIES if f in installed), DEFAULT_FONT_FAMILY)
    _mono_family = next((f for f in MONO_FAMILIES if f in installed), "Courier New")


def font(size=10, bold=False):
    return (_font_family, size, "bold" if bold else "normal")


def heading_font(size=13):
    # "Bahnschrift SemiBold" is its own family; other families need the bold flag.
    bold = "semibold" not in _heading_family.lower()
    return (_heading_family, size, "bold" if bold else "normal")


def mono_font(size=10):
    return (_mono_family, size)


def apply_style(style):
    style.theme_use("clam")
    c = COLORS

    style.configure(".", background=c["background"], foreground=c["text"], font=font(10),
                    bordercolor=c["border"], lightcolor=c["surface"], darkcolor=c["border"],
                    troughcolor=c["background"], focuscolor=c["accent"])
    style.configure("TFrame", background=c["background"])
    style.configure("Surface.TFrame", background=c["surface"])
    style.configure("Raised.TFrame", background=c["raised"])
    style.configure("Card.TFrame", background=c["surface"], bordercolor=c["border"], relief="solid",
                    borderwidth=1)
    style.configure("Header.TFrame", background=c["header"])
    style.configure("Footer.TFrame", background=c["surface"])
    style.configure("Warning.TFrame", background=c["warning"])

    for prefix, bg in (("", c["background"]), ("Surface.", c["surface"]), ("Raised.", c["raised"])):
        style.configure(f"{prefix}TLabel", background=bg, foreground=c["text"])
        style.configure(f"{prefix}Muted.TLabel", background=bg, foreground=c["muted"], font=font(9))
        style.configure(f"{prefix}Heading.TLabel", background=bg, foreground=c["heading"],
                        font=heading_font(18))
        style.configure(f"{prefix}Group.TLabel", background=bg, foreground=c["heading"],
                        font=heading_font(12))
        style.configure(f"{prefix}Mono.TLabel", background=bg, foreground=c["text"], font=mono_font(11))
        style.configure(f"{prefix}Ok.TLabel", background=bg, foreground=c["accent"], font=font(10, bold=True))
        style.configure(f"{prefix}WarningText.TLabel", background=bg, foreground=c["warning_text"],
                        font=font(10, bold=True))
        style.configure(f"{prefix}DangerText.TLabel", background=bg, foreground=c["danger"],
                        font=font(10, bold=True))
    style.configure("Big.TLabel", background=c["surface"], foreground=c["heading"], font=heading_font(24))
    style.configure("BigWarning.TLabel", background=c["warning"], foreground=c["warning_text"],
                    font=heading_font(24))
    style.configure("Warning.TLabel", background=c["warning"], foreground=c["warning_text"])
    style.configure("Chip.TLabel", background=c["selection"], foreground=c["accent_hover"], font=font(9),
                    padding=(8, 2))
    style.configure("Header.TLabel", background=c["header"], foreground=c["header_text"],
                    font=heading_font(15))
    style.configure("HeaderMuted.TLabel", background=c["header"], foreground=c["header_muted"],
                    font=font(9))
    style.configure("Footer.TLabel", background=c["surface"], foreground=c["text"], font=font(10, bold=True))
    style.configure("FooterMuted.TLabel", background=c["surface"], foreground=c["muted"], font=font(9))

    style.configure("TCheckbutton", background=c["background"], foreground=c["text"])
    style.map("TCheckbutton", background=[("active", c["background"])])
    style.configure("Surface.TCheckbutton", background=c["surface"])
    style.map("Surface.TCheckbutton", background=[("active", c["surface"])])

    # Buttons
    style.configure("TButton", font=font(9), background=c["surface"], foreground=c["text"],
                    bordercolor="#B9C3CC", lightcolor=c["surface"], darkcolor=c["surface"],
                    relief="solid", borderwidth=1, padding=(12, 5), focuscolor=c["accent"])
    style.map("TButton", background=[("disabled", c["raised"]), ("active", "#EEF2F5")],
              foreground=[("disabled", "#8C98A3")])
    style.configure("Primary.TButton", font=font(10, bold=True), background=c["accent"],
                    foreground=c["accent_text"], bordercolor=c["accent"], lightcolor=c["accent"],
                    darkcolor=c["accent"], padding=(18, 8))
    style.map("Primary.TButton",
              background=[("disabled", "#A9C9C6"), ("active", c["accent_hover"])],
              foreground=[("disabled", c["accent_text"])])
    style.configure("Danger.TButton", font=font(10, bold=True), background=c["surface"],
                    foreground=c["danger"], bordercolor=c["danger"], padding=(18, 8))
    style.map("Danger.TButton", background=[("disabled", c["raised"]), ("active", c["danger_bg"])],
              foreground=[("disabled", "#8C98A3")])
    style.configure("Source.TButton", font=heading_font(13), background=c["surface"], foreground=c["heading"],
                    padding=(18, 12), anchor="w", width=18)
    style.configure("Header.TButton", font=font(9), background=c["header"], foreground=c["header_text"],
                    bordercolor="#4A5A67", lightcolor=c["header"], darkcolor=c["header"], padding=(12, 5))
    style.map("Header.TButton", background=[("disabled", c["header"]), ("active", "#2A3742")],
              foreground=[("disabled", "#6F7E8A")])
    style.configure("Chip.TButton", font=font(9), background=c["selection"], foreground=c["accent_hover"],
                    bordercolor=c["selection"], lightcolor=c["selection"], darkcolor=c["selection"],
                    padding=(8, 3))
    style.map("Chip.TButton", background=[("active", "#C3E2DF")])
    style.configure("Small.TButton", font=mono_font(10), padding=(8, 3))
    style.configure("Link.TButton", font=font(9), background=c["surface"], foreground=c["accent"],
                    borderwidth=0, relief="flat", padding=(4, 2))
    style.map("Link.TButton", background=[("active", c["surface"])])
    style.configure("PageLink.TButton", font=font(9), background=c["background"], foreground=c["accent"],
                    borderwidth=0, relief="flat", padding=(4, 2))
    style.map("PageLink.TButton", background=[("active", c["background"])])
    style.configure("Nav.TButton", font=font(10), background=c["background"], foreground=c["muted"],
                    borderwidth=0, relief="flat", anchor="w", padding=(12, 8))
    style.map("Nav.TButton", background=[("active", "#DFE5EA")])
    style.configure("NavActive.TButton", font=font(10, bold=True), background=c["selection"],
                    foreground=c["accent_hover"], borderwidth=0, relief="flat", anchor="w", padding=(12, 8))
    style.map("NavActive.TButton", background=[("active", c["selection"])])

    # Fields
    style.configure("TEntry", fieldbackground=c["surface"], foreground=c["text"], padding=(6, 4),
                    bordercolor="#B9C3CC")
    style.configure("Mono.TEntry", fieldbackground=c["surface"], foreground=c["text"], padding=(6, 4),
                    bordercolor="#B9C3CC")
    style.configure("TCombobox", fieldbackground=c["surface"], foreground=c["text"], padding=(6, 3),
                    arrowcolor=c["muted"], bordercolor="#B9C3CC")

    # Tables
    style.configure("Treeview", background=c["surface"], fieldbackground=c["surface"], foreground=c["text"],
                    rowheight=30, borderwidth=0, font=font(10))
    style.map("Treeview", background=[("selected", c["selection"])], foreground=[("selected", c["text"])])
    style.configure("Treeview.Heading", background=c["raised"], foreground=c["muted"], font=font(9),
                    relief="flat")

    style.configure("TLabelframe", background=c["surface"], bordercolor=c["border"])
    style.configure("TLabelframe.Label", background=c["surface"], foreground=c["heading"],
                    font=heading_font(11))
    style.configure("TSeparator", background=c["border"])
    style.configure("Horizontal.TProgressbar", background=c["accent"], troughcolor="#D5DCE2",
                    bordercolor="#D5DCE2", lightcolor=c["accent"], darkcolor=c["accent"], thickness=10)
    style.configure("Vertical.TScrollbar", background=c["raised"], troughcolor=c["background"],
                    bordercolor=c["background"], arrowcolor=c["muted"])
