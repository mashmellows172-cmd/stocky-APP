"""Colores y estilos del panel."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

COLORS = {
    "bg": "#F2F2F7",
    "panel": "#FFFFFF",
    "ink": "#000000",
    "muted": "#8E8E93",
    "line": "#E5E5EA",
    "slate": "#1C1C1E",
    "accent": "#007AFF",
    "accent_ink": "#FFFFFF",
    "preview_bg": "#E5E5EA",
    "danger": "#FF3B30",
    "soft": "#F2F2F7",
    "grouped_bg": "#F2F2F7",
    "selected_wash": "#E2EFFF",
    "selected_hover": "#CEE3FF",
    "secondary_surface": "#F7F7FA",
    "hover_surface": "#EBEDF3",
    "focus_border": "#005BBF",
    "subdued_text": "#636366",
    "field_border": "#858590",
    "danger_ink": "#B42318",
    "danger_bg": "#FEF2F2",
    "success": "#15803D",
    "success_bg": "#ECFDF5",
    "warning": "#B45309",
    "warning_bg": "#FFFBEB",
    "info": "#005BBF",
    "info_bg": "#EFF6FF",
    "banner_border": "#BFDBFE",
}

FONT_STACK = ["Segoe UI Variable Text", "Segoe UI", "SF Pro Text", "Calibri", "Arial", "Tahoma"]


def apply(root: tk.Misc) -> None:
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:  # pragma: no cover - temas alternativos
        pass

    base = ("Segoe UI", 10)
    style.configure(".", font=base, background=COLORS["bg"], foreground=COLORS["ink"])

    style.configure("TFrame", background=COLORS["bg"])
    style.configure("Sidebar.TFrame", background=COLORS["panel"])
    style.configure("Top.TFrame", background=COLORS["panel"])
    style.configure("Bottom.TFrame", background=COLORS["panel"])

    style.configure("H1.TLabel", background=COLORS["panel"], foreground=COLORS["ink"], font=("Segoe UI Bold", 17))
    style.configure("TLabel", background=COLORS["bg"], foreground=COLORS["ink"])
    style.configure("Sidebar.TLabel", background=COLORS["panel"], foreground=COLORS["ink"])
    style.configure(
        "Section.TLabel", background=COLORS["panel"], foreground=COLORS["slate"], font=("Segoe UI Bold", 11)
    )
    style.configure("Muted.TLabel", background=COLORS["panel"], foreground=COLORS["muted"])
    style.configure("Bottom.TLabel", background=COLORS["panel"], foreground=COLORS["muted"])

    style.configure(
        "Accent.TButton",
        background=COLORS["accent"],
        foreground=COLORS["accent_ink"],
        padding=(14, 7),
        font=("Segoe UI Semibold", 10),
    )
    style.map(
        "Accent.TButton",
        background=[("active", "#0051A8"), ("disabled", "#B4D5FE")],
        foreground=[("disabled", "#F8FAFC")],
    )
    style.configure(
        "Ghost.TButton",
        background=COLORS["panel"],
        foreground=COLORS["accent"],
        padding=(10, 6),
        font=("Segoe UI Semibold", 9),
    )
    style.map(
        "Ghost.TButton",
        background=[("active", COLORS["soft"]), ("disabled", COLORS["panel"])],
        foreground=[("disabled", COLORS["muted"])],
    )

    style.configure(
        "Area.TCheckbutton",
        background=COLORS["panel"],
        foreground=COLORS["ink"],
        padding=(3, 3),
        indicatorbackground="#FFFFFF",
        indicatorforeground=COLORS["accent"],
        upperbordercolor=COLORS["line"],
        lowerbordercolor=COLORS["line"],
    )
    style.map(
        "Area.TCheckbutton",
        indicatorbackground=[("selected", COLORS["accent"]), ("active", COLORS["soft"])],
        indicatorforeground=[("selected", "#FFFFFF"), ("active", COLORS["accent"])],
        background=[("active", COLORS["panel"])],
    )

    style.configure("TNotebook", background=COLORS["bg"], borderwidth=0, tabmargins=[2, 5, 2, 0])
    style.configure(
        "TNotebook.Tab",
        background="#E5E5EA",
        foreground=COLORS["muted"],
        padding=(16, 7),
        font=("Segoe UI Semibold", 10),
        borderwidth=0,
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", COLORS["panel"]), ("active", "#D1D1D6")],
        foreground=[("selected", COLORS["accent"]), ("active", COLORS["ink"])],
        expand=[("selected", [0, 2, 0, 0])],
    )

    style.configure(
        "TCombobox",
        background=COLORS["panel"],
        fieldbackground=COLORS["panel"],
        foreground=COLORS["ink"],
        arrowcolor=COLORS["ink"],
        bordercolor=COLORS["line"],
        lightcolor=COLORS["line"],
        darkcolor=COLORS["line"],
    )
    style.map("TCombobox", fieldbackground=[("readonly", COLORS["panel"])], selectbackground=[("readonly", COLORS["accent"])])

    style.configure(
        "TSpinbox",
        background=COLORS["panel"],
        fieldbackground=COLORS["panel"],
        foreground=COLORS["ink"],
        bordercolor=COLORS["line"],
        lightcolor=COLORS["line"],
        darkcolor=COLORS["line"],
    )
    style.configure(
        "TEntry",
        fieldbackground=COLORS["panel"],
        foreground=COLORS["ink"],
        bordercolor=COLORS["line"],
        lightcolor=COLORS["line"],
        darkcolor=COLORS["line"],
    )

    _configure_inspector_styles(style)


def _configure_inspector_styles(style: ttk.Style) -> None:
    panel = COLORS["panel"]
    secondary = COLORS["secondary_surface"]
    hover = COLORS["hover_surface"]
    selected = COLORS["selected_wash"]
    focus = COLORS["focus_border"]
    subdued = COLORS["subdued_text"]
    disabled = COLORS["muted"]
    line = COLORS["line"]
    ink = COLORS["ink"]
    regular = ("Segoe UI", 10)
    bold = ("Segoe UI", 10, "bold")

    style.configure("Rail.TFrame", background=secondary)
    style.configure("Inspector.TFrame", background=panel)
    style.configure(
        "Group.TFrame",
        background=panel,
        relief="raised",
        borderwidth=1,
        bordercolor=line,
        lightcolor=panel,
        darkcolor=panel,
    )
    style.configure("Quickbar.TFrame", background=panel)
    style.configure("InspectorTitle.TLabel", background=panel, foreground=ink, font=("Segoe UI", 16, "bold"))
    style.configure("InspectorMeta.TLabel", background=panel, foreground=subdued, font=("Segoe UI", 9))
    style.configure("Count.TLabel", background=panel, foreground=subdued, font=("Segoe UI", 9, "bold"), anchor="e")

    buttons = (
        ("Rail.TButton", secondary, secondary, ink, (6, 8), regular, "center"),
        ("RailActive.TButton", selected, selected, focus, (6, 8), bold, "center"),
        ("GroupHeader.TButton", secondary, secondary, ink, (10, 6), bold, "w"),
        ("Quick.TButton", secondary, line, focus, (10, 5), bold, "center"),
        ("DangerGhost.TButton", panel, panel, COLORS["danger_ink"], (10, 6), bold, "w"),
    )
    for name, surface, border, foreground, padding, font, anchor in buttons:
        active = COLORS["selected_hover"] if name == "RailActive.TButton" else hover
        background = [("disabled", secondary), ("pressed", COLORS["grouped_bg"]), ("active", active)]
        # Clam draws two border pixels. Match the inner bevel to the fill for a hairline.
        style.configure(
            name,
            background=surface,
            foreground=foreground,
            bordercolor=border,
            lightcolor=surface,
            darkcolor=surface,
            borderwidth=1,
            relief="raised",
            focuscolor=focus,
            padding=padding,
            width=0,
            anchor=anchor,
            justify="center",
            font=font,
        )
        style.map(
            name,
            background=background,
            lightcolor=background,
            darkcolor=background,
            foreground=[("disabled", disabled)],
            bordercolor=[("disabled", secondary), ("focus", focus)],
        )

    for name, surface in (("Quick.TCombobox", secondary), ("Search.TEntry", panel)):
        style.configure(
            name,
            background=surface,
            fieldbackground=surface,
            foreground=ink,
            bordercolor=COLORS["field_border"],
            lightcolor=surface,
            darkcolor=surface,
            focuscolor=focus,
            focuswidth=1,
            padding=(8, 4),
        )
        style.map(
            name,
            fieldbackground=[("disabled", secondary), ("readonly", surface)],
            foreground=[("disabled", disabled)],
            bordercolor=[("disabled", line), ("focus", focus)],
            lightcolor=[("disabled", secondary), ("focus", surface)],
        )
    style.configure("Quick.TCombobox", arrowcolor=subdued)
    style.map(
        "Quick.TCombobox",
        background=[("disabled", secondary), ("pressed", hover), ("active", hover)],
        arrowcolor=[("disabled", disabled)],
        selectbackground=[("focus", focus), ("!focus", line)],
        selectforeground=[("focus", COLORS["accent_ink"]), ("!focus", ink)],
    )

    style.layout(
        "Row.TCheckbutton",
        [
            (
                "Checkbutton.padding",
                {
                    "sticky": "nsew",
                    "children": [
                        ("Checkbutton.indicator", {"side": "right", "sticky": ""}),
                        (
                            "Checkbutton.focus",
                            {"sticky": "nsew", "children": [("Checkbutton.label", {"sticky": "nsew"})]},
                        ),
                    ],
                },
            ),
        ],
    )
    style.configure(
        "Row.TCheckbutton",
        background=panel,
        foreground=ink,
        anchor="w",
        padding=(8, 5),
        focuscolor=focus,
        indicatorsize=12,
        indicatormargin=(6, 1, 1, 1),
        indicatorbackground=panel,
        upperbordercolor=COLORS["field_border"],
        lowerbordercolor=COLORS["field_border"],
    )
    style.map(
        "Row.TCheckbutton",
        background=[("disabled", panel), ("active", hover)],
        foreground=[("disabled", disabled)],
        indicatorbackground=[("disabled", secondary), ("selected", focus), ("pressed", hover), ("active", hover)],
        indicatorforeground=[("disabled", subdued), ("selected", COLORS["accent_ink"])],
    )

    style.configure(
        "Stocky.Horizontal.TProgressbar",
        troughcolor=COLORS["line"],
        background=COLORS["accent"],
        bordercolor=COLORS["line"],
        lightcolor=COLORS["accent"],
        darkcolor=COLORS["accent"],
        thickness=6,
    )
    style.configure(
        "TopMenu.TMenubutton",
        background=secondary,
        foreground=ink,
        bordercolor=line,
        lightcolor=secondary,
        darkcolor=secondary,
        arrowcolor=subdued,
        borderwidth=1,
        relief="raised",
        focuscolor=focus,
        padding=(10, 5),
        font=("Segoe UI Semibold", 9),
    )
    style.map(
        "TopMenu.TMenubutton",
        background=[("disabled", secondary), ("pressed", COLORS["grouped_bg"]), ("active", hover)],
        lightcolor=[("disabled", secondary), ("pressed", COLORS["grouped_bg"]), ("active", hover)],
        darkcolor=[("disabled", secondary), ("pressed", COLORS["grouped_bg"]), ("active", hover)],
        foreground=[("disabled", disabled)],
        arrowcolor=[("disabled", disabled)],
        bordercolor=[("disabled", line), ("focus", focus)],
    )
    style.configure(
        "Banner.TFrame",
        background=COLORS["info_bg"],
        relief="solid",
        borderwidth=1,
        bordercolor=COLORS["banner_border"],
    )
    style.configure("BannerTitle.TLabel", background=COLORS["info_bg"], foreground=COLORS["slate"], font=bold)
    style.configure("BannerMeta.TLabel", background=COLORS["info_bg"], foreground=COLORS["info"], font=("Segoe UI", 9))
    style.configure(
        "BannerSend.TButton",
        background=COLORS["accent"],
        foreground=COLORS["accent_ink"],
        bordercolor=COLORS["accent"],
        lightcolor=COLORS["accent"],
        darkcolor=COLORS["accent"],
        borderwidth=1,
        relief="raised",
        padding=(10, 4),
        font=("Segoe UI Semibold", 9),
    )
    style.map(
        "BannerSend.TButton",
        background=[("active", "#0051A8"), ("disabled", "#B4D5FE")],
        lightcolor=[("active", "#0051A8"), ("disabled", "#B4D5FE")],
        darkcolor=[("active", "#0051A8"), ("disabled", "#B4D5FE")],
        bordercolor=[("active", "#0051A8"), ("disabled", "#B4D5FE")],
        foreground=[("disabled", "#F8FAFC")],
    )
    style.configure(
        "BannerGhost.TButton",
        background=COLORS["info_bg"],
        foreground=COLORS["info"],
        bordercolor=COLORS["banner_border"],
        lightcolor=COLORS["info_bg"],
        darkcolor=COLORS["info_bg"],
        borderwidth=1,
        relief="raised",
        padding=(8, 4),
        font=("Segoe UI Semibold", 9),
    )
    style.map(
        "BannerGhost.TButton",
        background=[("active", COLORS["selected_wash"]), ("disabled", COLORS["info_bg"])],
        foreground=[("disabled", COLORS["muted"])],
    )
