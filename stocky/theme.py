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
    style.map("Ghost.TButton", background=[("active", COLORS["soft"])])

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
