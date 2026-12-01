"""Panel de Stocky: ajustes a la izquierda, vista previa real a la derecha."""

from __future__ import annotations

import hashlib
import json
import os
import queue
import shutil
import sys
import tempfile
import threading
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

from .areas import area_name, file_stem, header_label
from .export import output_dir, write_area_xlsx
from .fonts import available_pdf_fonts
from .jobs import JobRunner
from .layout import build_document
from .models import StockReport
from .pdfgen import write_pdf
from .presets import DEFAULT_CONFIG_PATH, Formato, load_config, save_config
from .preview import PreviewCanvas
from .print_batch import BatchWindow, barcode_for
from .printing import PrintError, ask_print_settings, print_pdf
from .theme import COLORS, apply as apply_theme
from .tempfiles import cleanup_stale
from . import updater
from .ui_state import DEFAULT_AREAS, _miles, initial_selection, resolve_font, status_text

DENSITIES = {"Compacta": "compacta", "Normal": "normal", "Amplia": "amplia"}
FILLS = {"Sin color": "ninguna", "Gris": "gris", "Verde": "verde"}
BORDERS = {
    "Ninguno": "ninguno",
    "Fino": "fino",
    "Medio": "medio",
    "Grueso": "grueso",
    "Punteado": "punteado",
}
MARGINS = {"0,8 cm": 0.8, "1,0 cm": 1.0, "1,5 cm": 1.5, "2,0 cm": 2.0}
ORIENTATIONS = {"Vertical": "vertical", "Horizontal": "horizontal"}
INSPECTOR_DESTINATIONS = {
    "formato": "Formato",
    "areas": "Áreas",
    "presets": "Presets",
}
RAIL_ICON_STROKES = {
    "formato": ((3, 3, 13, 5), (7, 5, 9, 13), (5, 12, 11, 14)),
    "areas": ((2, 3, 6, 7), (8, 3, 12, 7), (2, 9, 6, 13), (8, 9, 12, 13)),
    "presets": ((3, 2, 13, 4), (3, 4, 5, 14), (11, 4, 13, 14), (5, 12, 11, 14), (6, 7, 10, 9)),
}

DEBOUNCE_MS = 150


@dataclass(slots=True)
class PreviewState:
    pdf: Path
    pages: int
    fmt_hash: str
    canvas: PreviewCanvas | None


def _label(mapping: dict[str, object], value) -> str:
    for text, item in mapping.items():
        if item == value:
            return text
    return next(iter(mapping))


class App:
    def __init__(self, report: StockReport, source: Path, root: tk.Tk) -> None:
        self.report = report
        self.source = Path(source)
        self.root = root
        self.config_path = self._config_path()
        self.cfg = load_config(self.config_path)
        self.fmt = Formato.from_dict(self.cfg.last_format.to_dict())

        self.selection = initial_selection(sorted(report.areas()), self.cfg.last_areas)
        areas = sorted(report.areas())
        self.current_area = self.selection[0] if self.selection else (areas[0] if areas else 0)

        cleanup_stale()
        self.temp_dir = Path(tempfile.mkdtemp(prefix="stocky_"))
        self._after: str | None = None
        self._loading_format = False
        self._runner = JobRunner(root)
        self._tabs: dict[int, ttk.Frame] = {}
        self._area_of_tab: dict[ttk.Frame, int] = {}
        self._canvases: dict[int, PreviewCanvas] = {}
        self._previews: dict[int, PreviewState] = {}
        self._printing = False
        self._preview_pending = False
        self._held_status: tuple[str, bool] | None = None
        self._preview_seq = 0
        self._status_seq = 0
        self._last_status: tuple[str, bool] = ("Listo", False)
        self._job_seq: dict[int, int] = {}
        self._open_pdf_request: tuple[int, str] | None = None
        self._area_widgets: list[tk.Widget] = []
        self._seq = 0
        self._rebuilding_tabs = False
        self._batch_active = False
        self._batch_canceled = False
        self._batch_areas: list[int] = []
        self._batch_index = 0
        self._batch_made = 0
        self._batch_errors: list[str] = []
        self._batch_folder = output_dir(report, self.source)
        self._batch_window: BatchWindow | None = None
        self._update_release: updater.Release | None = None
        self._update_stage: tuple[Path, str] | None = None
        self._update_downloading = False

        self._configure_window()
        self.fonts = available_pdf_fonts()
        apply_theme(root)
        self._init_format_vars()
        self._build()
        self._update_batch_button()
        if getattr(sys, "frozen", False):
            self._check_update()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._schedule()

    @property
    def _busy(self) -> bool:
        return self._batch_active or self._runner.busy

    # ------------------------------------------------------------------ setup

    @staticmethod
    def _config_path() -> Path:
        base = os.environ.get("APPDATA")
        return Path(base) / "Stocky" / "config.json" if base else DEFAULT_CONFIG_PATH

    def _configure_window(self) -> None:
        self.root.title(f"Stocky - {self.report.fecha or self.source.stem}")
        icon_ico = Path(__file__).resolve().parents[1] / "assets" / "stocky.ico"
        icon_png = Path(__file__).resolve().parents[1] / "assets" / "stocky.png"
        if icon_ico.exists():
            try:
                self.root.iconbitmap(str(icon_ico))
            except Exception:
                pass
        if icon_png.exists():
            try:
                self._icon_photo = tk.PhotoImage(file=str(icon_png))
                self.root.iconphoto(True, self._icon_photo)
            except Exception:
                pass
        width = min(1180, self.root.winfo_screenwidth() - 40)
        height = min(760, self.root.winfo_screenheight() - 90)
        x = max(0, (self.root.winfo_screenwidth() - width) // 2)
        y = max(0, (self.root.winfo_screenheight() - height) // 2 - 20)
        self.root.geometry(f"{width}x{height}+{x}+{y}")
        self.root.minsize(940, 600)
        self.root.configure(bg=COLORS["bg"])

    def _build(self) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        self._build_top()
        body = ttk.Frame(self.root, padding=(14, 10, 14, 6))
        body.grid(row=1, column=0, sticky="nsew")
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)
        self._build_sidebar(body)
        workspace = ttk.Frame(body)
        workspace.grid(row=0, column=1, sticky="nsew")
        workspace.columnconfigure(0, weight=1)
        workspace.rowconfigure(1, weight=1)
        self._build_quickbar(workspace)
        self._show_inspector("formato")
        self._build_notebook(workspace)
        self._build_bottom()

    def _build_top(self) -> None:
        top = ttk.Frame(self.root, style="Top.TFrame", padding=(16, 12))
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(0, weight=1)
        ttk.Label(top, text=self.source.name, style="H1.TLabel").grid(row=0, column=0, sticky="w")
        self.summary = ttk.Label(top, text=status_text(self.report, self.selection), style="Muted.TLabel")
        self.summary.grid(row=1, column=0, sticky="w", pady=(2, 0))
        ttk.Button(top, text="Abrir carpeta", style="Ghost.TButton", command=self._open_folder).grid(
            row=0, column=1, rowspan=2, sticky="e"
        )
        if getattr(sys, "frozen", False):
            self._update_button = ttk.Button(
                top, text="Buscar actualizaciones", style="Ghost.TButton", command=self._check_update,
            )
            self._update_button.grid(row=0, column=2, rowspan=2, sticky="e", padx=(8, 0))

    def _update_in_background(self, work, done) -> None:
        results = queue.SimpleQueue()

        def worker() -> None:
            try:
                results.put(work())
            except Exception as error:
                results.put(error)

        def poll() -> None:
            try:
                result = results.get_nowait()
            except queue.Empty:
                self.root.after(100, poll)
                return
            done(result)

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(100, poll)

    def _check_update(self) -> None:
        self._update_button.configure(text="Buscando…", state="disabled")

        def done(result) -> None:
            if isinstance(result, updater.Release):
                self._update_release = result
                self._update_button.configure(
                    text=f"Actualizar al cerrar · {result.tag}", command=self._download_update, state="normal",
                )
            else:
                self._update_button.configure(
                    text="Reintentar actualización" if isinstance(result, Exception) else f"Stocky {updater.VERSION}",
                    state="normal",
                )

        self._update_in_background(updater.check_release, done)

    def _download_update(self) -> None:
        release = self._update_release
        if release is None or self._update_downloading:
            return
        target = Path(sys.executable).resolve()
        self._update_downloading = True
        self._update_button.configure(text="Descargando…", state="disabled")

        def work() -> tuple[Path, str]:
            with target.open("rb") as stream:
                running_hash = hashlib.file_digest(stream, "sha256").hexdigest()
            return updater.download_release(release, target), running_hash

        def done(result) -> None:
            self._update_downloading = False
            if isinstance(result, Exception):
                self._update_button.configure(text="Reintentar descarga", state="normal")
                messagebox.showwarning("Actualizar Stocky", str(result), parent=self.root)
            else:
                self._update_stage = result
                self._update_button.configure(text="Lista para aplicar al cerrar")

        self._update_in_background(work, done)

    def _build_sidebar(self, body: ttk.Frame) -> None:
        shell = ttk.Frame(body)
        shell.grid(row=0, column=0, sticky="nsw", padx=(0, 12))
        shell.rowconfigure(0, weight=1)
        shell.columnconfigure(0, minsize=92)
        rail = ttk.Frame(shell, style="Rail.TFrame", padding=(4, 8))
        rail.grid(row=0, column=0, sticky="nsew")
        self._rail_buttons: dict[str, ttk.Button] = {}
        self._rail_icons: dict[tuple[str, bool], tk.PhotoImage] = {}
        for key, strokes in RAIL_ICON_STROKES.items():
            for active, color in ((False, COLORS["ink"]), (True, COLORS["focus_border"])):
                icon = tk.PhotoImage(master=self.root, width=16, height=16)
                for x1, y1, x2, y2 in strokes:
                    icon.put(color, to=(x1, y1, x2, y2))
                self._rail_icons[key, active] = icon
        for row, (key, label) in enumerate(INSPECTOR_DESTINATIONS.items()):
            button = ttk.Button(
                rail, text=label, image=self._rail_icons[key, False], compound="top", style="RailActive.TButton",
                command=lambda destination=key: self._show_inspector(destination),
            )
            button.grid(row=row, column=0, sticky="ew", pady=(0, 4))
            self._rail_buttons[key] = button
        # Reservar el ancho en negrita mantiene el rail estable al cambiar de destino.
        rail_min = max(button.winfo_reqwidth() for button in self._rail_buttons.values())
        rail.columnconfigure(0, weight=1, minsize=rail_min)

        self._inspector_collapsed = False
        self._inspector_destination = "formato"
        self._inspector_frame = inspector = ttk.Frame(shell, style="Inspector.TFrame", width=264)
        inspector.grid(row=0, column=1, sticky="ns")
        inspector.grid_propagate(False)
        inspector.columnconfigure(0, weight=1)
        inspector.rowconfigure(2, weight=1)

        header = ttk.Frame(inspector, style="Inspector.TFrame", padding=(12, 8))
        header.grid(row=0, column=0, columnspan=2, sticky="ew")
        header.columnconfigure(0, weight=1)
        self._inspector_title = ttk.Label(header, style="InspectorTitle.TLabel")
        self._inspector_title.grid(row=0, column=0, sticky="w")
        ttk.Button(
            header, text="Plegar", style="Quick.TButton",
            command=lambda: self._set_inspector_collapsed(True),
        ).grid(row=0, column=1, sticky="e")
        self._inspector_meta = ttk.Label(header, style="InspectorMeta.TLabel")
        self._inspector_meta.grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 0))

        inset = 12
        self._area_toolbar = ttk.Frame(inspector, style="Inspector.TFrame", padding=(inset, 4, inset, 6))
        self._area_toolbar.grid(row=1, column=0, columnspan=2, sticky="ew")
        self._inspector_canvas = canvas = tk.Canvas(inspector, bg=COLORS["panel"], highlightthickness=0)
        canvas.grid(row=2, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(inspector, orient="vertical", command=canvas.yview)
        scroll.grid(row=2, column=1, sticky="ns")
        canvas.configure(yscrollcommand=scroll.set)
        self._inspector_content = content = ttk.Frame(canvas, style="Inspector.TFrame", padding=(inset, 4, inset, 12))
        content.columnconfigure(0, weight=1)
        window = canvas.create_window((0, 0), window=content, anchor="nw")
        content.bind("<Configure>", lambda _event: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(window, width=event.width))
        self._wheel(canvas, inspector)
        self.root.bind("<FocusIn>", self._reveal_inspector_focus, add="+")

        self._inspector_panels: dict[str, ttk.Frame] = {}
        for key, build in (
            ("formato", self._build_format_inspector),
            ("areas", self._build_areas_inspector),
            ("presets", self._build_presets_inspector),
        ):
            panel = ttk.Frame(content, style="Inspector.TFrame")
            panel.columnconfigure(0, weight=1)
            build(panel)
            self._inspector_panels[key] = panel

        def fit_inspector() -> None:
            # Al terminar el grid, Tk ya midió las fuentes, los bordes y el relleno.
            presets_width = self._inspector_panels["presets"].winfo_reqwidth() + 2 * inset + scroll.winfo_reqwidth()
            inspector.configure(width=max(264, self._area_toolbar.winfo_reqwidth(), presets_width))

        inspector.after_idle(fit_inspector)

    def _reveal_inspector_focus(self, event: tk.Event) -> None:
        widget = event.widget
        ancestor = widget
        while ancestor is not None and ancestor is not self._inspector_content:
            ancestor = ancestor.master
        if ancestor is None or not widget.winfo_viewable():
            return
        canvas = self._inspector_canvas
        top = widget.winfo_rooty() - canvas.winfo_rooty()
        bottom = top + widget.winfo_height()
        delta = min(top, 0) if top < 0 else max(bottom - canvas.winfo_height(), 0)
        bounds = canvas.bbox("all")
        if delta and bounds and bounds[3] > 0:
            canvas.yview_moveto((canvas.canvasy(0) + delta) / bounds[3])

    def _show_inspector(self, destination: str) -> None:
        if destination not in self._rail_buttons:
            raise ValueError(f"Destino de inspector desconocido: {destination}")
        if destination != self._inspector_destination:
            self._inspector_panels[self._inspector_destination].grid_remove()
            self._inspector_canvas.yview_moveto(0)
        self._inspector_destination = destination
        if destination == "areas":
            self._area_toolbar.grid()
        else:
            self._area_toolbar.grid_remove()
        self._inspector_panels[destination].grid(row=0, column=0, sticky="ew")
        self._inspector_title.configure(text=INSPECTOR_DESTINATIONS[destination])
        for key, button in self._rail_buttons.items():
            active = key == destination
            button.configure(
                style="RailActive.TButton" if active else "Rail.TButton", image=self._rail_icons[key, active],
            )
        self._set_inspector_collapsed(False)
        self._update_ui_summary()

    def _set_inspector_collapsed(self, collapsed: bool) -> None:
        self._inspector_collapsed = collapsed
        if collapsed:
            self._inspector_frame.grid_remove()
            self._rail_buttons[self._inspector_destination].focus_set()
        else:
            self._inspector_frame.grid()

    def _build_quickbar(self, parent: ttk.Frame) -> None:
        gap = 10
        bar = ttk.Frame(parent, style="Quickbar.TFrame", padding=(gap, 6))
        bar.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        bar.columnconfigure(2, weight=1)
        selectors = (
            ("Densidad", self.v_density, DENSITIES),
            ("Orientación", self.v_orientation, ORIENTATIONS),
        )
        selectors_width = 2 * gap
        for column, (label, variable, choices) in enumerate(selectors):
            ttk.Label(bar, text=label, style="InspectorMeta.TLabel").grid(row=0, column=column, sticky="w")
            control = self._summary_selector(
                bar, variable, choices, style="Quick.TCombobox", width=max(map(len, choices)) + 1,
            )
            control.grid(row=1, column=column, sticky="w", padx=(0, gap))
            selectors_width += control.winfo_reqwidth() + gap
        self.quick_areas_button = ttk.Button(
            bar, text=f"{len(self.area_vars)} áreas", style="Quick.TButton",
            command=lambda: self._show_inspector("areas"),
        )
        self.quick_areas_button.grid(row=0, column=2, rowspan=2, sticky="e")
        for sequence in ("<space>", "<Return>", "<<Invoke>>"):
            self.quick_areas_button.bind(sequence, self._open_area_search)

        one_row_width = selectors_width + self.quick_areas_button.winfo_reqwidth()

        def fit_shortcut(event: tk.Event) -> None:
            if event.width < one_row_width:
                self.quick_areas_button.grid_configure(row=2, column=0, columnspan=3, rowspan=1, pady=(4, 0))
            else:
                self.quick_areas_button.grid_configure(row=0, column=2, columnspan=1, rowspan=2, pady=0)

        bar.bind("<Configure>", fit_shortcut)

    def _open_area_search(self, event: tk.Event) -> str:
        if event.widget.instate(["!disabled"]):
            event.widget.invoke()
            if self._area_search.instate(["!disabled"]):
                self._area_search.focus_set()
        return "break"

    def _summary_selector(
        self, parent: ttk.Frame, variable: tk.StringVar, choices: dict[str, str], **options,
    ) -> ttk.Combobox:
        control = ttk.Combobox(parent, textvariable=variable, values=list(choices), state="readonly", **options)
        control.bind("<<ComboboxSelected>>", lambda _event: self._update_ui_summary())
        return control

    def _update_ui_summary(self) -> None:
        count = len(self.selection)
        self.quick_areas_button.configure(text=f"{count} {'área' if count == 1 else 'áreas'}")
        if self._inspector_destination == "formato":
            meta = f"{self.v_density.get()} · {self.v_orientation.get()}"
        elif self._inspector_destination == "areas":
            meta = f"{count} de {len(self.area_vars)} seleccionadas"
        else:
            saved = len(self.cfg.presets)
            meta = f"{saved} preset guardado" if saved == 1 else f"{saved} presets guardados"
        self._inspector_meta.configure(text=meta)

    def _init_format_vars(self) -> None:
        self.v_font = tk.StringVar()
        self._font_notice = tk.StringVar()
        self._load_font_choice()
        self.v_size = tk.IntVar(value=self.fmt.font_size)
        self.v_title = tk.IntVar(value=self.fmt.title_size)
        self.v_density = tk.StringVar(value=_label(DENSITIES, self.fmt.density))
        self.v_zebra = tk.BooleanVar(value=self.fmt.zebra)
        self.v_fill = tk.StringVar(value=_label(FILLS, self.fmt.header_fill))
        self.v_cell_border = tk.StringVar(value=_label(BORDERS, self.fmt.cell_border))
        self.v_table_border = tk.StringVar(value=_label(BORDERS, self.fmt.table_border))
        self.v_margin = tk.StringVar(value=_label(MARGINS, self.fmt.margin_cm))
        self.v_orientation = tk.StringVar(value=_label(ORIENTATIONS, self.fmt.orientation))
        self.v_wide = tk.BooleanVar(value=self.fmt.wide_desc)
        self.v_rubro = tk.BooleanVar(value=self.fmt.show_rubro)
        self.v_thousands = tk.BooleanVar(value=self.fmt.thousands)
        self.v_extra = tk.StringVar(value=self.fmt.extra_header)

        for variable in (
            self.v_font,
            self.v_size,
            self.v_title,
            self.v_density,
            self.v_zebra,
            self.v_fill,
            self.v_cell_border,
            self.v_table_border,
            self.v_margin,
            self.v_orientation,
            self.v_wide,
            self.v_rubro,
            self.v_thousands,
            self.v_extra,
        ):
            variable.trace_add("write", self._schedule)

    def _build_format_inspector(self, parent: ttk.Frame) -> None:
        self._format_groups: dict[str, tuple[ttk.Button, ttk.Frame]] = {}
        for index, group in enumerate(("Tipografía", "Tabla", "Página")):
            header = ttk.Button(
                parent, style="GroupHeader.TButton", command=lambda name=group: self._show_format_group(name),
            )
            header.grid(row=index * 2, column=0, sticky="ew", pady=(4, 0))
            body = ttk.Frame(parent, style="Group.TFrame", padding=(8, 0, 8, 8))
            body.columnconfigure(0, weight=1)
            body.grid(row=index * 2 + 1, column=0, sticky="ew")
            self._format_groups[group] = (header, body)

        typography = self._format_groups["Tipografía"][1]
        table = self._format_groups["Tabla"][1]
        page = self._format_groups["Página"][1]
        font_picker = ttk.Combobox(typography, textvariable=self.v_font, values=self.fonts, state="readonly")
        font_picker.bind("<<ComboboxSelected>>", lambda _event: self._font_notice.set(""))
        typography_fields = (
            ("Fuente", font_picker),
            ("Tamaño del cuerpo", ttk.Spinbox(typography, from_=8, to=16, textvariable=self.v_size, width=6)),
            ("Tamaño del título", ttk.Spinbox(typography, from_=8, to=24, textvariable=self.v_title, width=6)),
            ("Encabezado extra", ttk.Entry(typography, textvariable=self.v_extra)),
        )
        table_fields = (
            ("Densidad", self._summary_selector(table, self.v_density, DENSITIES)),
            ("Color del encabezado", ttk.Combobox(table, textvariable=self.v_fill, values=list(FILLS), state="readonly")),
            ("Líneas de celdas", ttk.Combobox(table, textvariable=self.v_cell_border, values=list(BORDERS), state="readonly")),
            ("Contorno de la tabla", ttk.Combobox(table, textvariable=self.v_table_border, values=list(BORDERS), state="readonly")),
        )
        page_fields = (
            ("Orientación", self._summary_selector(page, self.v_orientation, ORIENTATIONS)),
            ("Márgenes", ttk.Combobox(page, textvariable=self.v_margin, values=list(MARGINS), state="readonly")),
        )
        for body, fields in ((typography, typography_fields), (table, table_fields), (page, page_fields)):
            for index, (label, widget) in enumerate(fields):
                self._field(body, index * 2, label, widget)
        ttk.Label(typography, textvariable=self._font_notice, style="InspectorMeta.TLabel",
                  wraplength=215).grid(row=len(typography_fields) * 2, column=0, sticky="w")

        for row, (label, variable) in enumerate((
            ("Filas alternadas", self.v_zebra),
            ("Descripción ancha", self.v_wide),
            ("Mostrar rubro", self.v_rubro),
            ("Separador de miles", self.v_thousands),
        ), start=len(table_fields) * 2):
            ttk.Checkbutton(table, text=label, variable=variable, style="Row.TCheckbutton").grid(
                row=row, column=0, columnspan=2, sticky="ew", pady=(2, 0),
            )
        self._show_format_group("Tabla")

    def _show_format_group(self, group: str) -> None:
        if group not in self._format_groups:
            raise ValueError(f"Grupo de formato desconocido: {group}")
        self._format_group = group
        for name, (header, body) in self._format_groups.items():
            if name == group:
                header.configure(text=f"{name} (abierto)")
                body.grid()
            else:
                header.configure(text=name)
                body.grid_remove()

    def _build_areas_inspector(self, parent: ttk.Frame) -> None:
        toolbar = self._area_toolbar
        toolbar.columnconfigure((0, 1), weight=1)
        ttk.Label(toolbar, text="Buscar número o nombre", style="InspectorMeta.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w",
        )
        self.v_area_filter = tk.StringVar()
        self._area_search = ttk.Entry(toolbar, textvariable=self.v_area_filter, style="Search.TEntry")
        self._area_search.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(2, 6))
        self._area_widgets.append(self._area_search)
        for column, (label, action) in enumerate((("Todas", self._select_all), ("Las de siempre", self._select_default))):
            button = ttk.Button(toolbar, text=label, style="Quick.TButton", command=action)
            button.grid(row=2, column=column, sticky="ew", padx=(4 if column else 0, 0))
            self._area_widgets.append(button)

        self.area_vars: dict[int, tk.BooleanVar] = {}
        self._area_rows: dict[int, ttk.Frame] = {}
        for index, (area, count) in enumerate(self.report.areas().items()):
            row = ttk.Frame(parent, style="Inspector.TFrame")
            row.grid(row=index, column=0, sticky="ew", pady=(0, 2))
            row.columnconfigure(1, weight=1)
            self._area_rows[area] = row
            self.area_vars[area] = tk.BooleanVar(value=area in self.selection)
            check = ttk.Checkbutton(
                row, text=f"{area:02d}", variable=self.area_vars[area], style="Area.TCheckbutton",
                command=self._on_area_toggle,
            )
            check.grid(row=0, column=0, sticky="w")
            self._area_widgets.append(check)
            name = ttk.Label(row, text=area_name(area) or "SIN NOMBRE", style="Sidebar.TLabel", wraplength=110)
            name.grid(row=0, column=1, sticky="ew", padx=(4, 3))
            name.bind("<Configure>", lambda event: event.widget.configure(wraplength=max(1, event.width)))
            quantity = ttk.Label(row, text=_miles(count), style="Count.TLabel")
            quantity.grid(row=0, column=2, sticky="e")
            for label in (name, quantity):
                label.bind("<Button-1>", lambda _event, button=check: button.invoke())

        self._area_empty = ttk.Frame(parent, style="Inspector.TFrame", padding=(0, 8))
        self._area_empty.columnconfigure(0, weight=1)
        ttk.Label(self._area_empty, text="Sin áreas coincidentes", style="InspectorMeta.TLabel").grid(row=0, column=0)
        clear_search = ttk.Button(
            self._area_empty, text="Limpiar búsqueda", style="Ghost.TButton", command=lambda: self.v_area_filter.set(""),
        )
        clear_search.grid(row=1, column=0, pady=(4, 0))
        self._area_widgets.append(clear_search)
        self.v_area_filter.trace_add("write", self._filter_area_rows)
        self._filter_area_rows()

    def _filter_area_rows(self, *_) -> None:
        query = self.v_area_filter.get().strip().casefold()
        matches = False
        for area, row in self._area_rows.items():
            if query in f"{area:02d}" or query in (area_name(area) or "SIN NOMBRE").casefold():
                row.grid()
                matches = True
            else:
                row.grid_remove()
        if matches:
            self._area_empty.grid_remove()
        else:
            self._area_empty.grid(row=0, column=0, sticky="ew")
        self._inspector_canvas.yview_moveto(0)

    def _build_presets_inspector(self, parent: ttk.Frame) -> None:
        ttk.Button(
            parent, text="Guardar configuración\nactual", style="Quick.TButton", command=self._save_preset,
        ).grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self._preset_list_host = ttk.Frame(parent, style="Inspector.TFrame")
        self._preset_list_host.grid(row=1, column=0, sticky="ew")
        self._preset_list_host.columnconfigure(0, weight=1)
        self._refresh_presets_inspector()
        ttk.Separator(parent).grid(row=2, column=0, sticky="ew", pady=(12, 6))
        ttk.Button(
            parent, text="Restablecer formato", style="DangerGhost.TButton", command=self._reset_format,
        ).grid(row=3, column=0, sticky="ew")

    def _refresh_presets_inspector(self) -> None:
        host = self._preset_list_host
        for widget in host.winfo_children():
            widget.destroy()
        if not self.cfg.presets:
            ttk.Label(host, text="Sin presets guardados", style="InspectorMeta.TLabel").grid(row=0, column=0, sticky="w")
            return
        for row, name in enumerate(sorted(self.cfg.presets, key=str.casefold)):
            label = ttk.Label(host, text=name, style="Sidebar.TLabel", wraplength=130)
            label.grid(row=row, column=0, sticky="ew", padx=(0, 6), pady=3)
            label.bind("<Configure>", lambda event: event.widget.configure(wraplength=max(1, event.width)))
            ttk.Button(
                host, text="Aplicar", style="Quick.TButton", command=lambda preset=name: self._apply_preset(preset),
            ).grid(row=row, column=1, sticky="e", pady=3)

    def _field(self, parent: ttk.Frame, row: int, text: str, widget: tk.Widget) -> int:
        ttk.Label(parent, text=text, style="Sidebar.TLabel").grid(
            row=row, column=0, columnspan=2, sticky="w", pady=(8, 2)
        )
        widget.grid(row=row + 1, column=0, columnspan=2, sticky="ew")
        return row + 2

    def _build_notebook(self, parent: ttk.Frame) -> None:
        self.notebook = ttk.Notebook(parent)
        self.notebook.grid(row=1, column=0, sticky="nsew")
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)
        self._rebuild_tabs()

    def _build_bottom(self) -> None:
        inset, gap = 16, 8
        bottom = ttk.Frame(self.root, style="Bottom.TFrame", padding=(inset, 10))
        bottom.grid(row=2, column=0, sticky="ew")
        bottom.columnconfigure(0, weight=1)
        self.status_render = ttk.Label(bottom, text="Listo", style="Bottom.TLabel")
        self.status_render.grid(row=0, column=0, sticky="w")
        self.open_button = ttk.Button(bottom, text="Abrir PDF", style="Ghost.TButton", command=self._open_pdf)
        self.excel_button = ttk.Button(
            bottom, text="Guardar Excel", style="Ghost.TButton", command=self._save_excel
        )
        self.print_button = ttk.Button(bottom, text="Imprimir", style="Ghost.TButton", command=self._print)
        self.batch_print_button = ttk.Button(
            bottom, text="Imprimir seleccionadas", style="Ghost.TButton", command=self._print_batch
        )
        self.generate_button = ttk.Button(
            bottom, text="Generar todos", style="Accent.TButton", command=self._generate_all
        )
        actions = (self.open_button, self.excel_button, self.print_button, self.batch_print_button, self.generate_button)
        for column, button in enumerate(actions, start=1):
            button.grid(row=0, column=column, padx=(gap, 0))

        one_row_width = 2 * inset + sum(button.winfo_reqwidth() + gap for button in actions)

        def fit_actions(event: tk.Event) -> None:
            row, column = (1, 2) if event.width < one_row_width else (0, 4)
            for offset, button in enumerate((self.batch_print_button, self.generate_button)):
                button.grid_configure(row=row, column=column + offset, pady=(4, 0) if row else 0)

        bottom.bind("<Configure>", fit_actions)

    def _set_actions_enabled(self, enabled: bool, include_generate: bool = True) -> None:
        state = ["!disabled"] if enabled else ["disabled"]
        for button in (
            self.open_button,
            self.excel_button,
            self.print_button,
            self.batch_print_button,
        ):
            button.state(state)
        for widget in self._area_widgets:
            widget.state(state)
        if include_generate:
            self.generate_button.state(state)

    def _update_batch_button(self) -> None:
        enabled = bool(self.selection) and not self._batch_active and not self._printing
        self.batch_print_button.state(["!disabled"] if enabled else ["disabled"])

    # -------------------------------------------------------------- utilidades

    def _wheel(self, canvas: tk.Canvas, hover: tk.Widget) -> None:
        def scroll(event: tk.Event) -> None:
            canvas.yview_scroll(-int(event.delta / 120), "units")

        hover.bind("<Enter>", lambda _event: canvas.bind_all("<MouseWheel>", scroll))
        hover.bind("<Leave>", lambda _event: canvas.unbind_all("<MouseWheel>"))

    def _set_status(self, text: str, error: bool = False) -> None:
        self._status_seq += 1
        self._last_status = (text, error)
        self.status_render.configure(text=text, foreground=COLORS["danger"] if error else COLORS["muted"])

    def _sync_format(self) -> None:
        def as_int(variable: tk.IntVar, fallback: int) -> int:
            try:
                return int(variable.get())
            except (tk.TclError, ValueError):
                return fallback

        self.fmt.font_family = resolve_font(self.v_font.get(), self.fonts)
        self.fmt.font_size = max(8, min(16, as_int(self.v_size, self.fmt.font_size)))
        self.fmt.title_size = max(8, min(24, as_int(self.v_title, self.fmt.title_size)))
        self.fmt.density = DENSITIES.get(self.v_density.get(), "normal")
        self.fmt.zebra = bool(self.v_zebra.get())
        self.fmt.header_fill = FILLS.get(self.v_fill.get(), "gris")
        self.fmt.cell_border = BORDERS.get(self.v_cell_border.get(), "ninguno")
        self.fmt.table_border = BORDERS.get(self.v_table_border.get(), "ninguno")
        self.fmt.margin_cm = MARGINS.get(self.v_margin.get(), 1.5)
        self.fmt.orientation = ORIENTATIONS.get(self.v_orientation.get(), "vertical")
        self.fmt.wide_desc = bool(self.v_wide.get())
        self.fmt.show_rubro = bool(self.v_rubro.get())
        self.fmt.thousands = bool(self.v_thousands.get())
        self.fmt.extra_header = self.v_extra.get().strip()

    def _load_vars_from_format(self) -> None:
        self._loading_format = True
        try:
            self._load_font_choice()
            self.v_size.set(self.fmt.font_size)
            self.v_title.set(self.fmt.title_size)
            self.v_density.set(_label(DENSITIES, self.fmt.density))
            self.v_zebra.set(self.fmt.zebra)
            self.v_fill.set(_label(FILLS, self.fmt.header_fill))
            self.v_cell_border.set(_label(BORDERS, self.fmt.cell_border))
            self.v_table_border.set(_label(BORDERS, self.fmt.table_border))
            self.v_margin.set(_label(MARGINS, self.fmt.margin_cm))
            self.v_orientation.set(_label(ORIENTATIONS, self.fmt.orientation))
            self.v_wide.set(self.fmt.wide_desc)
            self.v_rubro.set(self.fmt.show_rubro)
            self.v_thousands.set(self.fmt.thousands)
            self.v_extra.set(self.fmt.extra_header)
        finally:
            self._loading_format = False
        self._update_ui_summary()

    def _load_font_choice(self) -> None:
        family = self.fmt.font_family
        effective = resolve_font(family, self.fonts)
        self.v_font.set(effective)
        self._font_notice.set(
            f"{family} no disponible para PDF. Se usa {effective}."
            if family.casefold() != effective.casefold() else ""
        )

    # ------------------------------------------------------------------ áreas

    def _select_all(self) -> None:
        for variable in self.area_vars.values():
            variable.set(True)
        self._on_area_toggle()

    def _select_default(self) -> None:
        for area, variable in self.area_vars.items():
            variable.set(area in DEFAULT_AREAS)
        self._on_area_toggle()

    def _on_area_toggle(self) -> None:
        if self._batch_active or self._printing:
            # Los controles están deshabilitados; si algo los tocó, se revierte.
            for area, variable in self.area_vars.items():
                variable.set(area in self.selection)
            return
        self.selection = [area for area, variable in self.area_vars.items() if variable.get()]
        if self.selection and self.current_area not in self.selection:
            self.current_area = self.selection[0]
        self.summary.configure(text=status_text(self.report, self.selection))
        self._update_ui_summary()
        self._update_batch_button()
        self._rebuild_tabs()
        self._schedule()

    def _rebuild_tabs(self) -> None:
        self._rebuilding_tabs = True
        try:
            wanted = list(self.selection)
            for area, frame in list(self._tabs.items()):
                if area in wanted:
                    continue
                canvas = self._canvases.pop(area, None)
                if canvas is not None:
                    try:
                        canvas.clear()  # suelta el PDF antes de borrarlo
                    except tk.TclError:
                        pass
                self._area_of_tab.pop(frame, None)
                try:
                    self.notebook.forget(frame)
                except tk.TclError:
                    pass
                try:
                    frame.destroy()
                except tk.TclError:
                    pass
                self._tabs.pop(area, None)
                self._previews.pop(area, None)
                self._drop_old_pdfs(area)

            for position, area in enumerate(wanted):
                if area in self._tabs:
                    continue
                frame = ttk.Frame(self.notebook)
                frame.rowconfigure(0, weight=1)
                frame.columnconfigure(0, weight=1)
                canvas = PreviewCanvas(frame)
                bar = ttk.Scrollbar(frame, orient="vertical", command=canvas.yview)
                canvas.configure(yscrollcommand=bar.set)
                canvas.grid(row=0, column=0, sticky="nsew")
                bar.grid(row=0, column=1, sticky="ns")
                self._wheel(canvas, canvas)
                name = area_name(area) or "SIN NOMBRE"
                label = f"{area:02d} · {name[:12]}"
                if position >= len(self.notebook.tabs()):
                    self.notebook.add(frame, text=label)
                else:
                    self.notebook.insert(position, frame, text=label)
                self._tabs[area] = frame
                self._area_of_tab[frame] = area
                self._canvases[area] = canvas

            if self.selection:
                target = self.current_area if self.current_area in self.selection else self.selection[0]
                self.current_area = target
                self.notebook.select(self._tabs[target])
        finally:
            self._rebuilding_tabs = False

    def _on_tab_changed(self, _event=None) -> None:
        if self._rebuilding_tabs or not self.selection:
            return
        try:
            frame = self.root.nametowidget(self.notebook.select())
        except (tk.TclError, KeyError):
            return
        area = self._area_of_tab.get(frame)
        if area is None:
            return
        if area != self.current_area:
            self.current_area = area
            self._open_pdf_request = None
            self._refresh_preview()

    # ------------------------------------------------------------- vista previa

    def _schedule(self, *_args) -> None:
        if self._loading_format:
            return
        self._open_pdf_request = None
        if self._batch_active or self._printing:
            # El cambio no se pierde: se refresca cuando termine el trabajo.
            self._preview_pending = True
            return
        if self._after is not None:
            try:
                self.root.after_cancel(self._after)
            except tk.TclError:
                pass
        self._after = self.root.after(DEBOUNCE_MS, self._refresh_preview)

    def _cancel_scheduled(self) -> None:
        if self._after is None:
            return
        try:
            self.root.after_cancel(self._after)
        except tk.TclError:
            pass
        self._after = None

    def _schedule_after_job(self) -> None:
        """Reprograma el refresco pendiente sin tapar el mensaje final del trabajo."""
        if not self._preview_pending and self._after is None:
            return
        self._preview_pending = True
        self._held_status = self._last_status
        self._schedule()

    def _fmt_hash(self, area: int) -> str:
        return json.dumps(
            {**self.fmt.to_dict(), "barcode": barcode_for(self.cfg, area)}, sort_keys=True
        )

    def _current_preview(self) -> PreviewState | None:
        return self._previews.get(self.current_area)

    def _refresh_preview(self) -> None:
        self._cancel_scheduled()
        if self._batch_active or self._printing:
            self._preview_pending = True
            return
        self._preview_pending = False
        self._sync_format()
        if not self.selection:
            self._held_status = None
            self._set_status("Marca al menos un área para ver la vista previa")
            return
        if self.current_area not in self.selection:
            self.current_area = self.selection[0]
        area = self.current_area
        fmt_hash = self._fmt_hash(area)
        state = self._previews.get(area)
        if state is not None and state.fmt_hash == fmt_hash and state.pdf.is_file():
            self._show_preview_status(area, state)
            self._open_requested_pdf(area, state)
            return

        fmt = Formato.from_dict(self.fmt.to_dict())
        barcode = barcode_for(self.cfg, area)
        self._seq += 1
        seq = self._seq
        # Solo el último trabajo enviado puede entregar su resultado.
        self._job_seq = {area: seq}
        path = self.temp_dir / f"area-{area:02d}-{seq}.pdf"
        self._set_status(f"Actualizando el área {area:02d}…")
        self._preview_seq = self._status_seq

        def work():
            document = build_document(self.report, area, fmt, barcode)
            if document is None:
                return area, None, path, 0, fmt_hash, seq
            try:
                pdf = write_pdf(document, path)
            except Exception:
                # No dejar un PDF a medias si la escritura falló.
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
            return area, document, Path(pdf), len(document.pages), fmt_hash, seq

        self._runner.submit(work, self._on_preview)

    def _drop_old_pdfs(self, area: int, keep: Path | None = None) -> None:
        """Borra generaciones viejas del área; los trabajos cancelados dejan archivos."""
        protected = set()
        if keep is not None:
            protected.add(keep)
        pending = self._job_seq.get(area)
        if pending is not None:
            # Un trabajo en vuelo todavía puede entregar este archivo.
            protected.add(self.temp_dir / f"area-{area:02d}-{pending}.pdf")
        for path in self.temp_dir.glob(f"area-{area:02d}-*.pdf"):
            if path in protected:
                continue
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass

    def _on_preview(self, result) -> None:
        if isinstance(result, Exception):
            self._open_pdf_request = None
            self._job_seq.clear()
            self._held_status = None
            self._set_status(f"No se pudo generar la vista previa: {result}", error=True)
            return
        area, document, pdf, pages, fmt_hash, seq = result
        self._sync_format()
        if self._job_seq.get(area) != seq or area != self.current_area or fmt_hash != self._fmt_hash(area):
            if self._job_seq.get(area) == seq:
                self._job_seq.pop(area)
            try:
                pdf.unlink(missing_ok=True)
            except OSError:
                pass
            return
        canvas = self._canvases.get(area)
        if document is None:
            self._open_pdf_request = None
            self._held_status = None
            if self._job_seq.get(area) == seq:
                self._job_seq.pop(area, None)
            self._previews.pop(area, None)
            if canvas is not None:
                canvas.clear()
            self._drop_old_pdfs(area)
            self._set_status(f"El área {area:02d} no tiene ítems con stock", error=True)
            return
        if canvas is None:
            self._held_status = None
            if self._job_seq.get(area) == seq:
                self._job_seq.pop(area, None)
            self._drop_old_pdfs(area)
            return
        if self._job_seq.get(area) == seq:
            self._job_seq.pop(area, None)
        canvas.set_document(pdf, pages)  # cierra el PDF anterior antes de abrir el nuevo
        state = PreviewState(pdf=pdf, pages=pages, fmt_hash=fmt_hash, canvas=canvas)
        self._previews[area] = state
        self._drop_old_pdfs(area, keep=pdf)
        if area == self.current_area:
            self._show_preview_status(area, state)
            self._open_requested_pdf(area, state)

    def _show_preview_status(self, area: int, state: PreviewState) -> None:
        if self._held_status is not None:
            text, error = self._held_status
            self._held_status = None
            # Solo se restaura si nadie escribió un mensaje más nuevo mientras
            # tanto; el «Actualizando…» del propio refresco sí se puede pisar.
            if self._status_seq == self._preview_seq:
                self._set_status(text, error=error)
            return
        pages = state.pages
        self._set_status(
            f"Área {area:02d} · {pages} página{'s' if pages != 1 else ''} · {header_label(area)}"
        )

    # ------------------------------------------------------------------ preset

    def _save_preset(self) -> None:
        name = simpledialog.askstring("Guardar preset", "Nombre del preset:", parent=self.root)
        if not name or not name.strip():
            return
        self._sync_format()
        name = name.strip()
        self.cfg.presets[name] = Formato.from_dict(self.fmt.to_dict())
        self._refresh_presets_inspector()
        self._update_ui_summary()
        self._save_config()
        self._set_status(f"Preset «{name}» guardado")

    def _apply_preset(self, name: str) -> None:
        preset = self.cfg.presets.get(name)
        if preset is None:
            return
        self.fmt = Formato.from_dict(preset.to_dict())
        self._load_vars_from_format()
        self._set_status(f"Preset «{name}» aplicado")
        self._schedule()

    def _reset_format(self) -> None:
        self.fmt = Formato()
        self._load_vars_from_format()
        self._set_status("Formato restablecido")
        self._schedule()

    # ----------------------------------------------------------------- acciones

    def _open_folder(self) -> None:
        folder = output_dir(self.report, self.source)
        try:
            folder.mkdir(parents=True, exist_ok=True)
            os.startfile(str(folder))
        except OSError as error:
            self._set_status(f"No se pudo abrir la carpeta: {error}", error=True)

    def _open_pdf(self) -> None:
        if self._printing or self._batch_active or not self.selection:
            self._set_status("Selecciona un área y espera a que termine el trabajo en curso", error=True)
            return
        self._sync_format()
        area = self.current_area if self.current_area in self.selection else self.selection[0]
        self._open_pdf_request = (area, self._fmt_hash(area))
        self._refresh_preview()

    def _open_requested_pdf(self, area: int, state: PreviewState) -> None:
        if self._open_pdf_request != (area, state.fmt_hash):
            return
        self._open_pdf_request = None
        try:
            os.startfile(str(state.pdf))
        except OSError as error:
            self._set_status(f"No se pudo abrir el PDF: {error}", error=True)

    def _save_excel(self) -> None:
        if self._batch_active or self._printing:
            self._set_status("Esperá a que termine el trabajo en curso", error=True)
            return
        self._sync_format()
        if not self.selection:
            self._set_status("Marca al menos un área para guardar el Excel", error=True)
            return
        area = self.current_area
        folder = output_dir(self.report, self.source)
        try:
            path = write_area_xlsx(self.report, area, self.fmt, folder)
        except Exception as error:
            self._set_status(f"No se pudo guardar el Excel: {error}", error=True)
            return
        if path is None:
            self._set_status(f"El área {area:02d} no tiene ítems con stock", error=True)
            return
        self._set_status(f"Excel guardado en {path}")

    def _print(self) -> None:
        if self._batch_active:
            self._set_status("Esperá a que termine la generación o cancelala", error=True)
            return
        if self._printing:
            self._set_status("Ya hay una impresión en curso", error=True)
            return
        if not self.selection:
            self._set_status("Marca al menos un área para imprimir", error=True)
            return
        area = self.current_area
        state = self._previews.get(area)
        if state is None:
            self._set_status("Todavía no hay PDF de esta área", error=True)
            return
        self._sync_format()
        if state.fmt_hash != self._fmt_hash(area):
            self._set_status("El formato cambió; actualizando la vista previa…")
            self._refresh_preview()
            return
        try:
            owner = int(self.root.wm_frame(), 16)
        except (tk.TclError, ValueError):
            owner = 0
        try:
            settings = ask_print_settings(state.pages, owner)
        except PrintError as error:
            self._set_status(f"No se pudo imprimir: {error}", error=True)
            self._schedule_after_job()
            return
        if settings is None:
            self._set_status("Impresión cancelada")
            self._schedule_after_job()
            return

        self._set_status(f"Preparando el área {area:02d} para imprimir…")
        self._printing = True
        self._job_seq.clear()  # la impresión suplanta cualquier preview en vuelo
        self._set_actions_enabled(False)

        def work():
            return area, print_pdf(state.pdf, settings=settings)

        def done(result) -> None:
            self._printing = False
            self._set_actions_enabled(True)
            settings.release()
            if isinstance(result, Exception):
                self._set_status(f"No se pudo imprimir: {result}", error=True)
            else:
                printed_area, printed = result
                self._set_status(
                    f"Área {printed_area:02d} enviada a la impresora"
                    + (f" ({printed} página{'s' if printed != 1 else ''})" if printed else "")
                )
            # También cubre un debounce que ya estaba armado antes de imprimir.
            self._schedule_after_job()

        try:
            self._runner.submit(work, done)
        except RuntimeError as error:
            self._printing = False
            self._set_actions_enabled(True)
            settings.release()
            self._set_status(f"No se pudo imprimir: {error}", error=True)
            self._schedule_after_job()

    def _print_batch(self) -> None:
        if self._batch_active:
            self._set_status("Esperá a que termine la generación o cancelala", error=True)
            return
        if self._printing:
            self._set_status("Ya hay una impresión en curso", error=True)
            return
        self._sync_format()
        if not self.selection:
            self._set_status("Marca al menos un área para imprimir", error=True)
            return
        self._preview_pending = self._preview_pending or self._after is not None
        self._cancel_scheduled()
        self._job_seq.clear()  # la ventana de lote suplanta la vista previa en vuelo
        self._printing = True
        self._set_actions_enabled(False)
        try:
            self._batch_window = BatchWindow(self)
        except Exception as error:
            self._batch_window = None
            self._printing = False
            self._set_actions_enabled(True)
            self._set_status(f"No se pudo abrir la impresión por lote: {error}", error=True)

    def _batch_closed(self) -> None:
        self._batch_window = None
        self._printing = False
        self._set_actions_enabled(True)
        self._preview_pending = True
        self._schedule_after_job()

    def _generate_all(self) -> None:
        if self._batch_active:
            self._batch_cancel()
            return
        if self._printing:
            self._set_status("Esperá a que termine la impresión", error=True)
            return
        self._sync_format()
        if not self.selection:
            self._set_status("Marca al menos un área", error=True)
            return

        self._preview_pending = self._preview_pending or self._after is not None
        self._cancel_scheduled()
        self._job_seq.clear()  # el lote suplanta cualquier preview en vuelo
        self._batch_active = True
        self._batch_canceled = False
        self._batch_areas = list(self.selection)
        self._batch_index = 0
        self._batch_made = 0
        self._batch_errors = []
        self._batch_folder = output_dir(self.report, self.source)
        self._batch_fmt = Formato.from_dict(self.fmt.to_dict())
        self.generate_button.configure(text="Cancelar")
        self._set_actions_enabled(False, include_generate=False)
        self._batch_next()

    def _batch_next(self) -> None:
        if not self._batch_active:
            return
        if self._batch_canceled or self._batch_index >= len(self._batch_areas):
            self._batch_finish()
            return
        area = self._batch_areas[self._batch_index]
        total = len(self._batch_areas)
        self._set_status(f"Generando área {self._batch_index + 1} de {total}…")
        folder = self._batch_folder
        fmt = self._batch_fmt
        barcode = barcode_for(self.cfg, area)

        def work():
            document = build_document(self.report, area, fmt, barcode)
            if document is None:
                return None
            folder.mkdir(parents=True, exist_ok=True)
            return write_pdf(document, folder / f"{file_stem(area)}.pdf")

        self._runner.submit(work, self._batch_step)

    def _batch_step(self, result) -> None:
        if not self._batch_active:
            return
        area = self._batch_areas[self._batch_index]
        if isinstance(result, Exception):
            self._batch_errors.append(f"{file_stem(area)}: {result}")
        elif result is not None:
            self._batch_made += 1
        self._batch_index += 1
        if self._batch_canceled:
            self._batch_finish()
        else:
            self._batch_next()

    def _batch_cancel(self) -> None:
        if not self._batch_active:
            return
        self._batch_canceled = True
        self._runner.cancel_pending()
        self._batch_finish()

    def _batch_finish(self) -> None:
        if not self._batch_active:
            return
        self._batch_active = False
        self.generate_button.configure(text="Generar todos")
        self._set_actions_enabled(True)
        total = len(self._batch_areas)
        folder = self._batch_folder
        if self._batch_canceled:
            self._set_status(f"Generación cancelada ({self._batch_made} de {total})", error=True)
        elif self._batch_errors:
            self._set_status(
                f"Listo: {self._batch_made} de {total} área(s) en {folder.name}. Avisos: "
                + " | ".join(self._batch_errors),
                error=True,
            )
        elif self._batch_made:
            self._set_status(f"Listo: {self._batch_made} de {total} área(s) en {folder.name}")
        else:
            self._set_status("Ningún área seleccionada tiene ítems con stock", error=True)
        if self._batch_made and not self._batch_canceled:
            try:
                os.startfile(str(folder))
            except OSError:
                pass
        # Un preview en vuelo quedó suplantado por el lote: hay que regenerarlo,
        # y también si el usuario cambió el formato mientras se generaba.
        state = self._previews.get(self.current_area)
        if state is None or state.fmt_hash != self._fmt_hash(self.current_area):
            self._preview_pending = True
        self._schedule_after_job()

    # ------------------------------------------------------------------- cierre

    def _save_config(self) -> None:
        try:
            save_config(self.cfg, self.config_path)
        except OSError as error:
            self._set_status(f"No se pudo guardar la configuración: {error}", error=True)

    def _on_close(self) -> None:
        if self._update_downloading:
            messagebox.showinfo("Actualizar Stocky", "Espera a que termine la descarga.", parent=self.root)
            return
        if self._update_stage and self._update_release:
            if self._printing or self._batch_active:
                messagebox.showinfo("Actualizar Stocky", "Espera a que termine el trabajo en curso.", parent=self.root)
                return
            stage, running_hash = self._update_stage
            try:
                updater.schedule_install(Path(sys.executable).resolve(), stage, self._update_release, running_hash)
            except OSError as error:
                messagebox.showerror("Actualizar Stocky", str(error), parent=self.root)
                return
        if self._printing:
            try:
                if not messagebox.askokcancel(
                    "Stocky",
                    "Todavía se está imprimiendo.\n\n"
                    "Si cerrás ahora, la impresión puede quedar incompleta.\n"
                    "¿Cerrar igual?",
                    parent=self.root,
                ):
                    return
            except tk.TclError:
                pass
        if self._batch_window is not None:
            self._batch_window.close(silent=True)
        self._cancel_scheduled()
        try:
            self._sync_format()
        except tk.TclError:
            pass
        self.cfg.last_format = Formato.from_dict(self.fmt.to_dict())
        self.cfg.last_areas = list(self.selection)
        self.cfg.last_folder = str(output_dir(self.report, self.source))
        self._save_config()
        self._runner.shutdown(timeout=30.0 if self._printing else 3.0)
        # PDFium mantiene abierto el PDF: hay que soltarlo antes de borrar.
        for canvas in self._canvases.values():
            try:
                canvas.clear()
            except tk.TclError:
                pass
        # Si la impresión sigue en vuelo, no se borra el PDF que está leyendo.
        if not self._runner.is_alive:
            shutil.rmtree(self.temp_dir, ignore_errors=True)
        try:
            self.root.destroy()
        except tk.TclError:
            pass


def _enable_dpi_awareness() -> None:
    """Evita que Windows estire la ventana en pantallas con escala."""
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # pragma: no cover - Windows antiguo o sin shcore
        pass


def run(report: StockReport, source: Path) -> None:
    _enable_dpi_awareness()
    root = tk.Tk()
    App(report, source, root)
    root.mainloop()
