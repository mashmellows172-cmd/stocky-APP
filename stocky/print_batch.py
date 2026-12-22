"""Núcleo de la impresión por lote: copias, totales y vistas previas.

La ventana de lote vive en este mismo módulo; este núcleo no depende de Tk
para poder probarse sin pantalla.
"""

from __future__ import annotations

import io
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import messagebox, ttk

import pypdfium2 as pdfium
from PIL import Image, ImageTk

from . import printing as printing_api
from .areas import area_name
from .feedback import StatusFeedback, Tone
from .layout import build_document
from .mail_ui import MailConfigDialog, short_recipient_label, smtp_from_config
from .models import StockReport
from .outlook_csv import send_csv, source_signature, valid_address
from .pdfgen import write_pdf
from .presets import Config, DEFAULT_MAIL_RECIPIENT, Formato
from .theme import COLORS

DEFAULT_COPIES = {9: 5, 8: 2, 46: 2, 99: 3}


def copies_for(cfg: Config, area: int) -> int:
    """Copias configuradas para el área, con los valores habituales de la caja."""
    return max(1, int(cfg.copies_by_area.get(area, DEFAULT_COPIES.get(area, 1))))


def barcode_for(cfg: Config, area: int) -> bool:
    """El código viene activado salvo que se apague para esa área."""
    return bool(cfg.barcode_by_area.get(area, True))


@dataclass(slots=True)
class AreaPreview:
    """Estado de una fila del lote."""

    area: int
    pages: int = 0
    pdf: Path | None = None
    thumbnail: bytes = b""
    barcode: bool = False
    copies: int = 1
    include: bool = True
    preparing: bool = False
    skipped: int = 0
    error: str = ""
    dirty: bool = False


def total_sheets(rows: list[AreaPreview]) -> int:
    """Hojas del lote: solo filas incluidas, listas y sin error."""
    return sum(
        row.pages * row.copies
        for row in rows
        if row.include and not row.preparing and not row.error
    )


def render_thumbnail(pdf: Path, width: int = 180) -> bytes:
    """PNG de la primera página, escalado al ancho pedido."""
    target = max(1, int(width))
    document = pdfium.PdfDocument(str(pdf))
    try:
        page = document[0]
        page_width = page.get_size()[0]
        scale = max(0.05, target / page_width) if page_width else 1.0
        bitmap = page.render(scale=scale)
        try:
            image = bitmap.to_pil().convert("RGB")
        finally:
            bitmap.close()
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()
    finally:
        document.close()


def build_preview(
    report: StockReport,
    area: int,
    fmt: Formato,
    barcode: bool,
    folder: Path,
    seq: int,
) -> AreaPreview:
    """Genera el PDF del área y su miniatura, listos para el lote."""
    document = build_document(report, area, fmt, barcode)
    if document is None:
        return AreaPreview(
            area=area,
            barcode=barcode,
            include=False,
            error="Sin ítems con stock",
        )
    path = Path(folder) / f"lote-{area:02d}-{seq}.pdf"
    write_pdf(document, path)
    return AreaPreview(
        area=area,
        pages=len(document.pages),
        pdf=path,
        thumbnail=render_thumbnail(path),
        barcode=barcode,
        skipped=document.barcode_skipped,
    )

class BatchWindow:
    """Ventana modal para imprimir las áreas marcadas con copias y códigos."""

    def __init__(self, app, parent=None, runner=None) -> None:
        self.app = app
        self.report: StockReport = app.report
        self.fmt = Formato.from_dict(app.fmt.to_dict())
        self.cfg: Config = app.cfg
        self.runner = runner if runner is not None else app._runner
        self.folder = Path(app.temp_dir)
        self.rows = [
            AreaPreview(
                area=area,
                copies=copies_for(self.cfg, area),
                barcode=barcode_for(self.cfg, area),
                include=True,
                preparing=True,
            )
            for area in app.selection
        ]
        self.seq = 0
        self.printing = False
        self.mailing = False
        self._mail_request: tuple[tuple[int, int], str, str] | None = None
        self._mail_source = Path(app.source)
        self.canceled = False
        self._closed = False
        self._rebuild_active = False
        self._rebuild_queue: list[int] = []
        self._rebuild_index = 0
        self._rebuild_seq = 0
        self._job_areas: list[int] = []
        self._widgets: dict[int, dict] = {}
        self._images: dict[int, ImageTk.PhotoImage] = {}
        self._queue: list[tuple[int, Path, int]] = []
        self._index = 0
        self._errors: list[str] = []
        self._warnings: list[str] = []
        self._printed_pages = 0

        self.window = tk.Toplevel(parent or app.root)
        self.window.title("Imprimir por lote")
        self.window.geometry("860x640")
        self.window.minsize(720, 480)
        self.window.transient(parent or app.root)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.bind("<Escape>", lambda _event: self.close())
        self.window.bind("<Return>", lambda _event: self._print())
        self.window.columnconfigure(0, weight=1)
        self.window.rowconfigure(1, weight=1)

        self._build_top()
        self._build_list()
        self._build_footer()
        self._update_totals()
        if self.rows:
            self._submit_rebuild()
        else:
            self._set_status("No hay áreas marcadas", tone="warning")
        self.window.after_idle(self._grab)

    def _grab(self) -> None:
        if self._closed:
            return
        try:
            self.window.grab_set()
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ armado
    def _build_top(self) -> None:
        top = ttk.Frame(self.window, padding=(14, 12, 14, 4))
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(1, weight=1)
        ttk.Label(top, text="Impresora").grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.printer_var = tk.StringVar()
        self.printer_combo = ttk.Combobox(top, textvariable=self.printer_var, state="readonly")
        self.printer_combo.grid(row=0, column=1, sticky="ew")
        self.printer_combo.bind("<<ComboboxSelected>>", lambda _event: self._on_printer())
        self._refresh_printers_btn = ttk.Button(
            top, text="Actualizar", style="Ghost.TButton", command=lambda: self._refresh_printers(notify=True)
        )
        self._refresh_printers_btn.grid(row=0, column=2, padx=(8, 0))
        self.printer_note = ttk.Label(top, text="", style="Muted.TLabel")
        self.printer_note.grid(row=1, column=0, columnspan=3, sticky="w", pady=(6, 0))
        self._refresh_printers()
        self._build_mail_controls(top)

    def _build_mail_controls(self, parent: ttk.Frame) -> None:
        panel = ttk.Frame(parent, padding=(0, 8, 0, 0))
        panel.grid(row=2, column=0, columnspan=3, sticky="ew")
        panel.columnconfigure(1, weight=1)
        is_csv = self._mail_source.suffix.lower() == ".csv"
        self._mail_enabled = tk.BooleanVar(
            master=panel, value=bool(self.cfg.batch_mail_after_print and is_csv)
        )
        habitual = self._habitual_recipient()
        self._mail_to = tk.StringVar(master=panel, value=habitual)
        self._mail_status = tk.StringVar(
            master=panel, value=f"Adjunto: {self._mail_source.name}" if is_csv else "El envío requiere un CSV original."
        )
        check = ttk.Checkbutton(
            panel,
            text="Enviar CSV al terminar",
            variable=self._mail_enabled,
            command=self._on_mail_toggle,
        )
        check.grid(row=0, column=0, columnspan=2, sticky="w")
        setup = ttk.Button(panel, text="Configurar correo", style="Ghost.TButton", command=self._configure_mail)
        setup.grid(row=0, column=2, sticky="e")
        ttk.Label(panel, text="Para").grid(row=1, column=0, sticky="w", padx=(0, 8))
        entry = ttk.Entry(panel, textvariable=self._mail_to)
        entry.grid(row=1, column=1, sticky="ew")
        self._quick_mail_button = ttk.Button(
            panel,
            text=f"Usar {short_recipient_label(habitual)}",
            style="Ghost.TButton",
            command=self._choose_habitual_recipient,
        )
        self._quick_mail_button.grid(row=1, column=2, sticky="e", padx=(8, 0))
        self._mail_status_label = ttk.Label(panel, textvariable=self._mail_status, style="Muted.TLabel")
        self._mail_status_label.grid(row=2, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self._mail_controls = (check, setup, entry, self._quick_mail_button)
        self._mail_is_csv = is_csv

    def _on_mail_toggle(self) -> None:
        self.cfg.batch_mail_after_print = bool(self._mail_enabled.get())
        self.app._save_config()

    def _habitual_recipient(self) -> str:
        return (self.cfg.mail_recipient or self.cfg.mail_bryan or DEFAULT_MAIL_RECIPIENT).strip()

    def _set_mail_feedback(self, text: str, tone: Tone = "idle") -> None:
        self._mail_status.set(text)
        color = {
            "idle": COLORS["muted"],
            "progress": COLORS["info"],
            "success": COLORS["success"],
            "warning": COLORS["warning"],
            "error": COLORS["danger_ink"],
        }.get(tone, COLORS["muted"])
        try:
            self._mail_status_label.configure(foreground=color)
        except tk.TclError:
            pass

    def _configure_mail(self) -> bool:
        previous = self._habitual_recipient()
        dialog = MailConfigDialog(self.window, self.cfg, self.app._save_config)
        if not dialog.show():
            return False
        habitual = self._habitual_recipient()
        self._quick_mail_button.configure(text=f"Usar {short_recipient_label(habitual)}")
        if not self._mail_to.get().strip() or self._mail_to.get().strip() == previous:
            self._mail_to.set(habitual)
        self._set_mail_feedback(f"Configuración guardada · Destino habitual: {habitual}", tone="success")
        return True

    def _choose_habitual_recipient(self) -> None:
        habitual = self._habitual_recipient()
        if not valid_address(habitual) and not self._configure_mail():
            return
        self._mail_to.set(self._habitual_recipient())
        self._mail_enabled.set(True)
        self._set_mail_feedback(f"Adjunto: {self._mail_source.name} → {self._mail_to.get().strip()}", tone="idle")

    def _build_list(self) -> None:
        holder = ttk.Frame(self.window, padding=(14, 4))
        holder.grid(row=1, column=0, sticky="nsew")
        holder.columnconfigure(0, weight=1)
        holder.rowconfigure(1, weight=1)

        bulk = ttk.Frame(holder, padding=(0, 0, 0, 6))
        bulk.grid(row=0, column=0, columnspan=2, sticky="ew")
        ttk.Button(
            bulk, text="Todas con barras", style="Quick.TButton", command=lambda: self._set_all_barcodes(True)
        ).pack(side="left", padx=(0, 6))
        ttk.Button(
            bulk, text="Sin barras", style="Quick.TButton", command=lambda: self._set_all_barcodes(False)
        ).pack(side="left", padx=(0, 6))
        ttk.Button(
            bulk, text="Aplicar copias a todas", style="Quick.TButton", command=self._apply_first_copies_to_all
        ).pack(side="left")

        self._canvas = tk.Canvas(holder, bg="#F8FAFC", highlightthickness=0)
        self._canvas.grid(row=1, column=0, sticky="nsew")
        bar = ttk.Scrollbar(holder, orient="vertical", command=self._canvas.yview)
        bar.grid(row=1, column=1, sticky="ns")
        self._canvas.configure(yscrollcommand=bar.set)
        self._list = ttk.Frame(self._canvas)
        self._window_id = self._canvas.create_window((0, 0), window=self._list, anchor="nw")
        self._list.bind(
            "<Configure>",
            lambda _event: self._canvas.configure(scrollregion=self._canvas.bbox("all")),
        )
        self._canvas.bind(
            "<Configure>",
            lambda event: self._canvas.itemconfigure(self._window_id, width=event.width),
        )
        self._canvas.bind(
            "<MouseWheel>",
            lambda event: self._canvas.yview_scroll(-int(event.delta / 120), "units"),
        )
        self._list.columnconfigure(0, weight=1)
        for index, row in enumerate(self.rows):
            self._add_row(row, index)

    def _add_row(self, row: AreaPreview, index: int) -> None:
        frame = ttk.Frame(self._list, padding=(8, 6))
        frame.grid(row=index, column=0, sticky="ew", pady=(0, 2))
        frame.columnconfigure(2, weight=1)

        include = tk.BooleanVar(value=row.include)
        include_check = ttk.Checkbutton(
            frame, variable=include, command=lambda: self._on_include(row, include)
        )
        include_check.grid(row=0, column=0, rowspan=3, sticky="n", padx=(0, 8))

        thumb = ttk.Label(frame, text="…", anchor="center")
        thumb.grid(row=0, column=1, rowspan=3, sticky="n", padx=(0, 10))

        name = area_name(row.area) or "SIN NOMBRE"
        ttk.Label(frame, text=f"{row.area:02d} · {name}", style="Section.TLabel").grid(
            row=0, column=2, sticky="w"
        )
        detail = ttk.Label(frame, text="Preparando…", style="Muted.TLabel")
        detail.grid(row=1, column=2, sticky="w")

        controls = ttk.Frame(frame)
        controls.grid(row=2, column=2, sticky="w", pady=(4, 0))
        ttk.Label(controls, text="Copias").grid(row=0, column=0, padx=(0, 4))
        copies = tk.StringVar(value=str(row.copies))
        copies_box = ttk.Spinbox(
            controls, from_=1, to=99, width=5, textvariable=copies,
            command=lambda: self._on_copies(row, copies),
        )
        copies_box.grid(row=0, column=1, padx=(0, 16))
        copies_box.bind("<FocusOut>", lambda _event: copies.set(str(row.copies)))
        copies.trace_add("write", lambda *_args: self._on_copies(row, copies))
        barcode = tk.BooleanVar(value=row.barcode)
        barcode_check = ttk.Checkbutton(
            controls, text="Código de barras", variable=barcode,
            command=lambda: self._on_barcode(row, barcode),
        )
        barcode_check.grid(row=0, column=2)

        self._widgets[row.area] = {
            "include": include,
            "include_check": include_check,
            "copies": copies,
            "copies_box": copies_box,
            "barcode": barcode,
            "barcode_check": barcode_check,
            "thumb": thumb,
            "detail": detail,
        }

    def _build_footer(self) -> None:
        footer = ttk.Frame(self.window, padding=(14, 8, 14, 12))
        footer.grid(row=2, column=0, sticky="ew")
        footer.columnconfigure(1, weight=1)
        self.total_var = tk.StringVar(value="Total: 0 hojas")
        ttk.Label(footer, textvariable=self.total_var, style="Section.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        self.status_var = tk.StringVar(value="Preparando…")
        self._feedback = StatusFeedback(
            footer, initial_text="Preparando…", surface=COLORS["bg"], show_history_button=True
        )
        self._feedback.widget().grid(row=0, column=1, sticky="ew", padx=(16, 8))
        self.status_label = self._feedback.label
        self.cancel_button = ttk.Button(footer, text="Cerrar", style="Ghost.TButton", command=self.close)
        self.cancel_button.grid(row=0, column=2, padx=(8, 0))
        self.print_button = ttk.Button(
            footer, text="Imprimir", style="Accent.TButton", command=self._print
        )
        self.print_button.grid(row=0, column=3, padx=(8, 0))

    # ------------------------------------------------------------------ estado
    def _row(self, area: int) -> AreaPreview | None:
        return next((row for row in self.rows if row.area == area), None)

    def _needs_build(self, row: AreaPreview) -> bool:
        if not row.include:
            return False
        return row.preparing or row.dirty or (row.pdf is None and not row.error)

    def _set_status(
        self,
        text: str,
        error: bool = False,
        *,
        tone: Tone | None = None,
        progress: tuple[int, int] | None = None,
        busy: bool = False,
    ) -> None:
        if self._closed:
            return
        resolved_tone: Tone = tone if tone is not None else ("error" if error else "idle")
        try:
            self.status_var.set(text)
            self._feedback.set(text, tone=resolved_tone, progress=progress, busy=busy)
        except tk.TclError:
            pass

    def _refresh_row(self, row: AreaPreview) -> None:
        widgets = self._widgets.get(row.area)
        if widgets is None:
            return
        try:
            if row.error:
                text = row.error
            elif row.preparing:
                text = "Actualizando…"
            else:
                text = f"{row.pages} página{'s' if row.pages != 1 else ''}"
                if row.skipped:
                    text += f" · {row.skipped} código(s) sin barras"
            widgets["detail"].configure(text=text)
            if row.thumbnail:
                image = Image.open(io.BytesIO(row.thumbnail)).convert("RGB")
                image.thumbnail((150, 200), Image.Resampling.LANCZOS)
                photo = ImageTk.PhotoImage(image)
                self._images[row.area] = photo
                widgets["thumb"].configure(image=photo, text="")
        except (tk.TclError, OSError):
            pass

    def _update_totals(self) -> None:
        if self._closed:
            return
        total = total_sheets(self.rows)
        self.total_var.set(f"Total: {total} hoja{'s' if total != 1 else ''}")
        preparing = any(row.preparing for row in self.rows)
        ready = any(row.include and not row.error and row.pdf is not None for row in self.rows)
        enabled = ready and not preparing and not self.printing and not self.mailing
        try:
            self.print_button.state(["!disabled"] if enabled else ["disabled"])
        except tk.TclError:
            pass
        self._set_rows_enabled(not (self.printing or self.mailing))
        mail_state = ["!disabled"] if self._mail_is_csv and not (self.printing or self.mailing) else ["disabled"]
        for control in self._mail_controls:
            control.state(mail_state)

    def _set_rows_enabled(self, enabled: bool) -> None:
        state = ["!disabled"] if enabled else ["disabled"]
        for widgets in self._widgets.values():
            for key in ("include_check", "copies_box", "barcode_check"):
                try:
                    widgets[key].state(state)
                except tk.TclError:
                    pass
        try:
            self.printer_combo.state(["!disabled", "readonly"] if enabled else ["disabled"])
            self._refresh_printers_btn.state(["!disabled"] if enabled else ["disabled"])
        except tk.TclError:
            pass
        try:
            self.cancel_button.configure(text="Cancelar" if (self.printing or self.mailing) else "Cerrar")
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ lote
    def _submit_rebuild(self) -> None:
        if self._closed:
            return
        areas = [row.area for row in self.rows if self._needs_build(row)]
        if not areas:
            self._rebuild_active = False
            self._update_totals()
            return
        self._rebuild_active = True
        self._rebuild_seq += 1
        self._rebuild_queue = areas
        self._rebuild_index = 0
        self._job_areas = areas
        self._update_totals()
        self._rebuild_next()

    def _rebuild_next(self) -> None:
        if self._closed:
            return
        if self._rebuild_index >= len(self._rebuild_queue):
            self._finish_rebuild()
            return
        area = self._rebuild_queue[self._rebuild_index]
        row = self._row(area)
        if row is None or not self._needs_build(row):
            self._rebuild_index += 1
            self._rebuild_next()
            return

        total = len(self._rebuild_queue)
        self._set_status(
            f"Preparando vista previa {self._rebuild_index + 1} de {total} (Área {area:02d})…",
            tone="progress",
            progress=(self._rebuild_index + 1, total),
        )
        fmt = self.fmt
        folder = self.folder
        self.seq += 1
        seq = self.seq
        rebuild_seq = self._rebuild_seq
        barcode = row.barcode

        cached = self.app._previews.get(area)
        cached_ok = (
            cached is not None
            and cached.fmt_hash == self.app._fmt_hash(area)
            and barcode == barcode_for(self.cfg, area)
            and cached.pdf.exists()
        )

        def work():
            try:
                if cached_ok and cached is not None:
                    doc = build_document(self.report, area, fmt, barcode)
                    skipped = doc.skipped_barcodes if doc is not None else 0
                    return AreaPreview(
                        area=area,
                        pages=cached.pages,
                        pdf=cached.pdf,
                        thumbnail=render_thumbnail(cached.pdf),
                        copies=row.copies,
                        barcode=barcode,
                        include=row.include,
                        skipped=skipped,
                    )
                return build_preview(self.report, area, fmt, barcode, folder, seq)
            except Exception as exc:
                return AreaPreview(area=area, barcode=barcode, error=str(exc))

        def done(result) -> None:
            if self._closed or rebuild_seq != self._rebuild_seq:
                return
            if isinstance(result, Exception):
                built = AreaPreview(area=area, barcode=barcode, error=str(result))
            else:
                built = result
            target = self._row(built.area)
            if target is not None:
                target.pages = built.pages
                target.pdf = built.pdf
                target.thumbnail = built.thumbnail
                target.skipped = built.skipped
                target.barcode = built.barcode
                target.error = built.error
                target.preparing = False
                target.dirty = False
                if built.error:
                    target.include = False
                    widgets = self._widgets.get(target.area)
                    if widgets is not None:
                        widgets["include"].set(False)
                self._refresh_row(target)
            self._update_totals()
            self._rebuild_index += 1
            self._rebuild_next()

        try:
            self.runner.submit(work, done)
        except RuntimeError as exc:
            self._rebuild_active = False
            for pending_area in self._rebuild_queue[self._rebuild_index :]:
                pending_row = self._row(pending_area)
                if pending_row is not None:
                    pending_row.preparing = False
                    pending_row.error = str(exc)
                    self._refresh_row(pending_row)
            self._update_totals()
            self._set_status(f"No se pudo preparar el lote: {exc}", tone="error")

    def _finish_rebuild(self) -> None:
        if self._closed:
            return
        self._rebuild_active = False
        self._update_totals()
        if any(self._needs_build(row) for row in self.rows):
            self._submit_rebuild()
            return
        skipped = sum(row.skipped for row in self.rows if row.include)
        if skipped:
            self._set_status(f"Listo con aviso: {skipped} código(s) sin barras", tone="warning")
        else:
            self._set_status("Listo para imprimir", tone="success")

    def _on_include(self, row: AreaPreview, variable: tk.BooleanVar) -> None:
        if self._closed or self.printing or self.mailing:
            return
        row.include = bool(variable.get())
        if not row.include:
            row.preparing = False
        self._update_totals()
        if self._needs_build(row):
            self._submit_rebuild()

    def _set_all_barcodes(self, enabled: bool) -> None:
        if self._closed or self.printing or self.mailing:
            return
        changed = False
        for row in self.rows:
            if row.barcode != enabled:
                row.barcode = enabled
                row.dirty = True
                self.cfg.barcode_by_area[row.area] = enabled
                widgets = self._widgets.get(row.area)
                if widgets is not None:
                    widgets["barcode"].set(enabled)
                changed = True
        if changed:
            self.app._save_config()
            self._update_totals()
            self._submit_rebuild()

    def _apply_first_copies_to_all(self) -> None:
        if self._closed or not self.rows:
            return
        target_copies = self.rows[0].copies
        for row in self.rows:
            row.copies = target_copies
            self.cfg.copies_by_area[row.area] = target_copies
            widgets = self._widgets.get(row.area)
            if widgets is not None:
                widgets["copies"].set(str(target_copies))
        self.app._save_config()
        self._update_totals()

    def _on_copies(self, row: AreaPreview, variable: tk.StringVar) -> None:
        if self._closed:
            return
        try:
            value = int(variable.get())
        except (TypeError, ValueError):
            return
        row.copies = max(1, min(99, value))
        self._update_totals()

    def _on_barcode(self, row: AreaPreview, variable: tk.BooleanVar) -> None:
        if self._closed or self.printing or self.mailing:
            return
        row.barcode = bool(variable.get())
        row.dirty = True
        row.preparing = True
        row.error = ""
        self._refresh_row(row)
        self._update_totals()
        self._submit_rebuild()

    # --------------------------------------------------------------- impresora
    def _refresh_printers(self, notify: bool = False) -> None:
        printers = printing_api.list_printers()
        self.printer_combo.configure(values=printers)
        current = self.printer_var.get().strip()
        if not current or current not in printers:
            last = self.cfg.last_printer
            default = printing_api.default_printer()
            if last in printers:
                current = last
            elif default in printers:
                current = default
            elif printers:
                current = printers[0]
            else:
                current = ""
            self.printer_var.set(current)
        self._on_printer()
        if notify:
            if printers:
                self._set_status(f"Impresoras actualizadas ({len(printers)} disponibles)", tone="success")
            else:
                self._set_status("No se detectaron impresoras instaladas", tone="warning")

    def _on_printer(self) -> None:
        name = self.printer_var.get().strip()
        if name and printing_api._is_virtual(name):
            self.printer_note.configure(
                text="Aviso: esta impresora virtual pide un nombre de archivo por trabajo."
            )
        else:
            self.printer_note.configure(text="")

    # ------------------------------------------------------------------ imprimir
    def _print(self) -> None:
        if self._closed or self.printing or self.mailing:
            return
        if any(row.preparing for row in self.rows):
            self._set_status("Esperá a que terminen las vistas previas", tone="warning")
            return
        included = [
            row for row in self.rows
            if row.include and not row.error and row.pdf is not None
        ]
        if not included:
            self._set_status("No hay áreas listas para imprimir", tone="warning")
            return
        printer = self.printer_var.get().strip()
        if not printer:
            self._set_status("Elegí una impresora", tone="warning")
            return
        self._mail_request = None
        if self._mail_enabled.get():
            recipient = self._mail_to.get().strip()
            sender = self.cfg.mail_sender.strip()
            mode = self.cfg.mail_mode
            smtp = smtp_from_config(self.cfg)
            if not self._mail_is_csv or not valid_address(recipient):
                self._set_mail_feedback("Completá una dirección válida en «Para» o desmarcá el envío.", tone="error")
                return
            if mode == "outlook" and not valid_address(sender):
                self._set_mail_feedback("Configurá la cuenta emisora de Outlook en «Configurar correo».", tone="error")
                return
            if mode == "smtp" and not smtp.is_configured():
                self._set_mail_feedback("Completá los datos SMTP en «Configurar correo».", tone="error")
                return
            if any(row.include and row.error for row in self.rows):
                self._set_mail_feedback(
                    "Hay áreas incluidas con error; corregilas o desmarcalas antes de enviar.", tone="error"
                )
                return
            try:
                signature = source_signature(self._mail_source)
                self._mail_request = (signature, sender, recipient)
                self._set_mail_feedback(f"Adjunto listo: {self._mail_source.name} → {recipient}", tone="idle")
            except OSError:
                self._set_mail_feedback("No se pudo leer el CSV. Desmarcá el envío para imprimir igual.", tone="error")
                return
        self._queue = [
            (row.area, row.pdf, max(1, int(row.copies))) for row in included
        ]
        self._index = 0
        self._errors = []
        self._warnings = []
        self._printed_pages = 0
        self.printing = True
        self._update_totals()
        self._print_next()

    def _print_next(self) -> None:
        if self._closed:
            return
        if self.canceled or self._index >= len(self._queue):
            self._finish_print()
            return
        area, pdf, copies = self._queue[self._index]
        total = len(self._queue)
        self._set_status(
            f"Imprimiendo área {area:02d} ({self._index + 1} de {total})…",
            tone="progress",
            progress=(self._index + 1, total),
        )
        printer = self.printer_var.get().strip()

        def work():
            pages = printing_api.print_pdf(
                pdf,
                printer=printer,
                copies=copies,
                doc_title=f"Stocky · Área {area:02d}",
            )
            return area, pages, getattr(printing_api, "last_orientation_warning", "")

        def done(result) -> None:
            if self._closed:
                return
            if isinstance(result, Exception):
                self._errors.append(f"{area:02d}: {result}")
            else:
                self._printed_pages += result[1]
                if result[2] and result[2] not in self._warnings:
                    self._warnings.append(result[2])
            self._index += 1
            self._print_next()

        try:
            self.runner.submit(work, done)
        except RuntimeError as exc:
            self._errors.append(f"{area:02d}: {exc}")
            self._index += 1
            self._print_next()

    def _finish_print(self) -> None:
        if self._closed:
            return
        self.printing = False
        self._update_totals()
        warning = " · ".join(self._warnings) or getattr(printing_api, "last_orientation_warning", "")
        if self.canceled:
            print_text = f"Impresión cancelada ({self._index} de {len(self._queue)})"
            print_tone: Tone = "warning"
        elif self._errors:
            print_text = "No se pudo imprimir: " + " | ".join(self._errors)
            print_tone = "error"
        else:
            print_text = f"Listo: {self._printed_pages} página(s) enviadas"
            print_tone = "success"
        if warning:
            print_text = f"{print_text} · {warning}"
            if print_tone != "error":
                print_tone = "warning"
        self._set_status(print_text, tone=print_tone)
        request, self._mail_request = self._mail_request, None
        if request is None:
            return
        if self.canceled or self._errors or not self._printed_pages:
            self._set_mail_feedback("El CSV no se envió porque la impresión no se completó.", tone="warning")
            return
        signature, sender, recipient = request
        folder = self.app.config_path.parent
        mode = self.cfg.mail_mode
        smtp = smtp_from_config(self.cfg)
        self.mailing = True
        self._update_totals()
        self._set_mail_feedback(f"Enviando CSV a {recipient}…", tone="progress")
        self._set_status(f"{print_text} · Enviando CSV a {recipient}…", tone="progress", busy=True)

        def on_mail_step(msg: str) -> None:
            def apply() -> None:
                if not self._closed and self.mailing:
                    self._set_mail_feedback(msg, tone="progress")

            try:
                if not self._closed and self.mailing:
                    self.window.after(0, apply)
            except tk.TclError:
                pass

        def done(result) -> None:
            if self._closed:
                return
            self.mailing = False
            self._mail_enabled.set(False)
            self._update_totals()
            if isinstance(result, (ValueError, RuntimeError)):
                self._set_mail_feedback(str(result), tone="error")
                self._set_status(f"{print_text} · Correo: {result}", tone="error")
            elif isinstance(result, Exception):
                msg = f"No se pudo preparar el envío del CSV ({result})."
                self._set_mail_feedback(msg, tone="error")
                self._set_status(f"{print_text} · {msg}", tone="error")
            else:
                tone: Tone = "warning" if "ya se envió" in str(result).lower() else "success"
                final_tone: Tone = "warning" if (print_tone == "warning" or tone == "warning") else "success"
                self._set_mail_feedback(str(result), tone=tone)
                self._set_status(f"{print_text} · {result}", tone=final_tone)

        try:
            self.runner.submit(
                lambda: send_csv(
                    self._mail_source,
                    signature,
                    sender,
                    recipient,
                    folder,
                    mode=mode,
                    smtp=smtp,
                    on_step=on_mail_step,
                ),
                done,
            )
        except RuntimeError as exc:
            done(exc)

    # ------------------------------------------------------------------- cierre
    def _save_settings(self) -> None:
        for row in self.rows:
            self.cfg.copies_by_area[row.area] = row.copies
            self.cfg.barcode_by_area[row.area] = row.barcode
        self.cfg.last_printer = self.printer_var.get().strip()
        try:
            self.app._save_config()
        except Exception:
            pass

    def close(self, silent: bool = False) -> bool:
        if self._closed:
            return True
        if self.mailing and not silent:
            self._set_mail_feedback("Esperá a que termine el envío del CSV.", tone="warning")
            self._set_status("Esperá a que termine el envío del CSV", tone="warning")
            return False
        if self.printing and not silent:
            try:
                if not messagebox.askokcancel(
                    "Stocky",
                    "Todavía se está imprimiendo.\n\n"
                    "Si cerrás ahora, la impresión puede quedar incompleta.\n"
                    "¿Cerrar igual?",
                    parent=self.window,
                ):
                    return False
            except tk.TclError:
                pass
        self._closed = True
        self.canceled = True
        try:
            self.runner.cancel_pending()
        except Exception:
            pass
        self._save_settings()
        try:
            self.window.grab_release()
        except tk.TclError:
            pass
        try:
            self.window.destroy()
        except tk.TclError:
            pass
        if not self.printing:
            for path in self.folder.glob("lote-*.pdf"):
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
        self.app._batch_closed()
        return True
