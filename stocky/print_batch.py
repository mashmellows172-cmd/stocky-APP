"""Núcleo de la impresión por lote: copias, totales y vistas previas.

La ventana de lote vive en este mismo módulo; este núcleo no depende de Tk
para poder probarse sin pantalla.
"""

from __future__ import annotations

import io
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

import pypdfium2 as pdfium
from PIL import Image, ImageTk

from . import printing as printing_api
from .areas import area_name
from .layout import build_document
from .models import StockReport
from .outlook_csv import send_csv, source_signature, valid_address
from .pdfgen import write_pdf
from .presets import Config, Formato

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
        self._job_areas: list[int] = []
        self._widgets: dict[int, dict] = {}
        self._images: dict[int, ImageTk.PhotoImage] = {}
        self._queue: list[tuple[int, Path, int]] = []
        self._index = 0
        self._errors: list[str] = []
        self._printed_pages = 0

        self.window = tk.Toplevel(parent or app.root)
        self.window.title("Imprimir por lote")
        self.window.geometry("860x640")
        self.window.minsize(720, 480)
        self.window.transient(parent or app.root)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.columnconfigure(0, weight=1)
        self.window.rowconfigure(1, weight=1)

        self._build_top()
        self._build_list()
        self._build_footer()
        self._update_totals()
        if self.rows:
            self._submit_rebuild()
        else:
            self._set_status("No hay áreas marcadas", error=True)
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
        ttk.Button(top, text="Actualizar", style="Ghost.TButton", command=self._refresh_printers).grid(
            row=0, column=2, padx=(8, 0)
        )
        self.printer_note = ttk.Label(top, text="", style="Muted.TLabel")
        self.printer_note.grid(row=1, column=0, columnspan=3, sticky="w", pady=(6, 0))
        self._refresh_printers()
        self._build_mail_controls(top)

    def _build_mail_controls(self, parent: ttk.Frame) -> None:
        panel = ttk.Frame(parent, padding=(0, 8, 0, 0))
        panel.grid(row=2, column=0, columnspan=3, sticky="ew")
        panel.columnconfigure(1, weight=1)
        self._mail_enabled = tk.BooleanVar(master=panel, value=False)
        self._mail_to = tk.StringVar(master=panel)
        is_csv = self._mail_source.suffix.lower() == ".csv"
        self._mail_status = tk.StringVar(
            master=panel, value=f"Adjunto: {self._mail_source.name}" if is_csv else "El envío requiere un CSV original."
        )
        check = ttk.Checkbutton(panel, text="Enviar CSV al terminar", variable=self._mail_enabled)
        check.grid(row=0, column=0, columnspan=2, sticky="w")
        setup = ttk.Button(panel, text="Configurar correo", style="Ghost.TButton", command=self._configure_mail)
        setup.grid(row=0, column=2, sticky="e")
        ttk.Label(panel, text="Para").grid(row=1, column=0, sticky="w", padx=(0, 8))
        entry = ttk.Entry(panel, textvariable=self._mail_to)
        entry.grid(row=1, column=1, sticky="ew")
        bryan = ttk.Button(panel, text="Enviar a Bryan J.", style="Ghost.TButton", command=self._choose_bryan)
        bryan.grid(row=1, column=2, sticky="e", padx=(8, 0))
        ttk.Label(panel, textvariable=self._mail_status).grid(row=2, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self._mail_controls = (check, setup, entry, bryan)
        self._mail_is_csv = is_csv

    def _configure_mail(self) -> bool:
        sender = simpledialog.askstring("Correo de Stocky", "Cuenta emisora en Outlook clásico",
                                        initialvalue=self.cfg.mail_sender, parent=self.window)
        if sender is None:
            return False
        bryan = simpledialog.askstring("Correo de Stocky", "Dirección para «Enviar a Bryan J.» (opcional)",
                                       initialvalue=self.cfg.mail_bryan, parent=self.window)
        if bryan is None:
            return False
        sender, bryan = sender.strip(), bryan.strip()
        if not valid_address(sender) or (bryan and not valid_address(bryan)):
            self._mail_status.set("Revisa las direcciones de correo.")
            return False
        self.cfg.mail_sender, self.cfg.mail_bryan = sender, bryan
        self.app._save_config()
        return True

    def _choose_bryan(self) -> None:
        if not self.cfg.mail_bryan and (not self._configure_mail() or not self.cfg.mail_bryan):
            return
        self._mail_to.set(self.cfg.mail_bryan)
        self._mail_enabled.set(True)

    def _build_list(self) -> None:
        holder = ttk.Frame(self.window, padding=(14, 4))
        holder.grid(row=1, column=0, sticky="nsew")
        holder.columnconfigure(0, weight=1)
        holder.rowconfigure(0, weight=1)
        self._canvas = tk.Canvas(holder, bg="#F8FAFC", highlightthickness=0)
        self._canvas.grid(row=0, column=0, sticky="nsew")
        bar = ttk.Scrollbar(holder, orient="vertical", command=self._canvas.yview)
        bar.grid(row=0, column=1, sticky="ns")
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
        self.status_label = ttk.Label(footer, textvariable=self.status_var, style="Muted.TLabel")
        self.status_label.grid(row=0, column=1, sticky="w", padx=(16, 8))
        ttk.Button(footer, text="Cancelar", style="Ghost.TButton", command=self.close).grid(
            row=0, column=2, padx=(8, 0)
        )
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

    def _set_status(self, text: str, error: bool = False) -> None:
        if self._closed:
            return
        try:
            self.status_var.set(text)
            self.status_label.configure(
                foreground="#B91C1C" if error else "#64748B"
            )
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
        flags = {row.area: row.barcode for row in self.rows}
        fmt = self.fmt
        folder = self.folder
        self.seq += 1
        seq = self.seq
        self._job_areas = areas
        self._set_status("Actualizando las vistas previas…")
        self._update_totals()

        def work():
            built: list[AreaPreview] = []
            for area in areas:
                try:
                    built.append(build_preview(self.report, area, fmt, flags[area], folder, seq))
                except Exception as exc:
                    built.append(AreaPreview(area=area, barcode=flags[area], error=str(exc)))
            return built

        try:
            self.runner.submit(work, self._on_rebuilt)
        except RuntimeError as exc:
            self._rebuild_active = False
            for area in areas:
                row = self._row(area)
                if row is not None:
                    row.preparing = False
                    row.error = str(exc)
                    self._refresh_row(row)
            self._update_totals()
            self._set_status(f"No se pudo preparar el lote: {exc}", error=True)

    def _on_rebuilt(self, result) -> None:
        if self._closed:
            return
        self._rebuild_active = False
        if isinstance(result, Exception):
            for area in self._job_areas:
                row = self._row(area)
                if row is not None:
                    row.preparing = False
                    row.error = str(result)
                    self._refresh_row(row)
            self._update_totals()
            self._set_status(f"No se pudo preparar el lote: {result}", error=True)
            return
        for built in result:
            row = self._row(built.area)
            if row is None:
                continue
            row.pages = built.pages
            row.pdf = built.pdf
            row.thumbnail = built.thumbnail
            row.skipped = built.skipped
            row.barcode = built.barcode
            row.error = built.error
            row.preparing = False
            row.dirty = False
            if built.error:
                row.include = False
                widgets = self._widgets.get(row.area)
                if widgets is not None:
                    widgets["include"].set(False)
            self._refresh_row(row)
        self._update_totals()
        if any(self._needs_build(row) for row in self.rows):
            self._submit_rebuild()
            return
        skipped = sum(row.skipped for row in self.rows if row.include)
        if skipped:
            self._set_status(f"Listo con aviso: {skipped} código(s) sin barras")
        else:
            self._set_status("Listo para imprimir")

    def _on_include(self, row: AreaPreview, variable: tk.BooleanVar) -> None:
        if self._closed or self.printing or self.mailing:
            return
        row.include = bool(variable.get())
        self._update_totals()
        if self._needs_build(row):
            self._submit_rebuild()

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
    def _refresh_printers(self) -> None:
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
            self._set_status("Esperá a que terminen las vistas previas", error=True)
            return
        included = [
            row for row in self.rows
            if row.include and not row.error and row.pdf is not None
        ]
        if not included:
            self._set_status("No hay áreas listas para imprimir", error=True)
            return
        printer = self.printer_var.get().strip()
        if not printer:
            self._set_status("Elegí una impresora", error=True)
            return
        self._mail_request = None
        if self._mail_enabled.get():
            recipient = self._mail_to.get().strip()
            sender = self.cfg.mail_sender.strip()
            if not self._mail_is_csv or not valid_address(sender) or not valid_address(recipient):
                self._mail_status.set("Completa la cuenta emisora y Para, o desmarca el envío para imprimir.")
                return
            if any(row.error for row in self.rows):
                self._mail_status.set("El CSV no se enviará porque hay áreas con errores de preparación.")
            else:
                try:
                    signature = source_signature(self._mail_source)
                    self._mail_request = (signature, sender, recipient)
                    self._mail_status.set(f"Adjunto: {self._mail_source.name}")
                except OSError:
                    self._mail_status.set("No se pudo leer el CSV. Solo se realizará la impresión.")
        self._queue = [
            (row.area, row.pdf, max(1, int(row.copies))) for row in included
        ]
        self._index = 0
        self._errors = []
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
        self._set_status(f"Imprimiendo área {area:02d} ({self._index + 1} de {total})…")
        printer = self.printer_var.get().strip()

        def work():
            return area, printing_api.print_pdf(pdf, printer=printer, copies=copies)

        def done(result) -> None:
            if self._closed:
                return
            if isinstance(result, Exception):
                self._errors.append(f"{area:02d}: {result}")
            else:
                self._printed_pages += result[1]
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
        warning = printing_api.last_orientation_warning
        if self.canceled:
            self._set_status(
                f"Impresión cancelada ({self._index} de {len(self._queue)})", error=True
            )
        elif self._errors:
            self._set_status("No se pudo imprimir: " + " | ".join(self._errors), error=True)
        else:
            self._set_status(f"Listo: {self._printed_pages} página(s) enviadas")
        if warning:
            self._set_status(f"{self.status_var.get()} · {warning}", error=True)
        request, self._mail_request = self._mail_request, None
        if request is None:
            return
        if self.canceled or self._errors or not self._printed_pages:
            self._mail_status.set("El CSV no se envió porque la impresión no se completó.")
            return
        signature, sender, recipient = request
        folder = self.app.config_path.parent
        self.mailing = True
        self._update_totals()
        self._mail_status.set("Entregando CSV a Outlook…")

        def done(result) -> None:
            if self._closed:
                return
            self.mailing = False
            self._mail_enabled.set(False)
            self._update_totals()
            if isinstance(result, (ValueError, RuntimeError)):
                self._mail_status.set(str(result))
            elif isinstance(result, Exception):
                self._mail_status.set("No se pudo preparar el envío del CSV.")
            else:
                self._mail_status.set(result)

        try:
            self.runner.submit(lambda: send_csv(self._mail_source, signature, sender, recipient, folder), done)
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
            self._mail_status.set("Espera a que Outlook confirme el estado del CSV.")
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
