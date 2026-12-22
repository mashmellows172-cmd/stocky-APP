"""Impresión nativa de un PDF: diálogo de Windows y rasterizado por página."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

import pypdfium2 as pdfium
import win32con
import win32print
import win32ui
from PIL import Image, ImageWin

PD_NOSELECTION = 0x00000004
PD_PAGENUMS = 0x00000002
PD_RETURNDC = 0x00000100
PD_NOCURRENTPAGE = 0x00800000
PD_USEDEVMODECOPIESANDCOLLATE = 0x00040000

DM_ORIENTATION = 0x00000001
DM_IN_BUFFER = 0x00000008
DM_OUT_BUFFER = 0x00000002

# Se llena cuando el driver rechaza el DEVMODE y la orientación queda a cargo
# del controlador; la ventana de lote lo muestra al terminar.
last_orientation_warning = ""


class PrintError(Exception):
    """Error controlado al imprimir; la UI lo muestra en la barra de estado."""


@dataclass(slots=True)
class PrintSettings:
    """Resultado del diálogo: DC ya configurado y páginas a enviar."""

    hdc: int
    first_page: int
    last_page: int
    copies: int

    def release(self) -> None:
        """Libera el DC si la impresión nunca llegó a ejecutarse."""
        handle, self.hdc = self.hdc, 0
        if not handle:
            return
        try:
            gdi32 = ctypes.windll.gdi32
            gdi32.DeleteDC.argtypes = [wintypes.HDC]
            gdi32.DeleteDC.restype = wintypes.BOOL
            gdi32.DeleteDC(wintypes.HDC(handle))
        except Exception:
            pass


class PRINTDLGW(ctypes.Structure):
    _fields_ = [
        ("lStructSize", wintypes.DWORD),
        ("hwndOwner", wintypes.HWND),
        ("hDevMode", wintypes.HGLOBAL),
        ("hDevNames", wintypes.HGLOBAL),
        ("hDC", wintypes.HDC),
        ("Flags", wintypes.DWORD),
        ("nFromPage", wintypes.WORD),
        ("nToPage", wintypes.WORD),
        ("nMinPage", wintypes.WORD),
        ("nMaxPage", wintypes.WORD),
        ("nCopies", wintypes.WORD),
        ("hInstance", wintypes.HINSTANCE),
        ("lCustData", wintypes.LPARAM),
        ("lpfnPrintHook", ctypes.c_void_p),
        ("lpfnSetupHook", ctypes.c_void_p),
        ("lpPrintTemplateName", wintypes.LPCWSTR),
        ("lpSetupTemplateName", wintypes.LPCWSTR),
        ("hPrintTemplate", wintypes.HGLOBAL),
        ("hSetupTemplate", wintypes.HGLOBAL),
    ]


@dataclass(slots=True)
class _DialogResult:
    hdc: int
    first_page: int
    last_page: int
    copies: int
    use_range: bool


_DIALOG_ERRORS = {
    0x1004: "No se pudo cargar el controlador de la impresora",
    0x1005: "La impresora no devolvió su configuración",
    0x1006: "La impresora no pudo inicializarse",
    0x1007: "No hay ninguna impresora instalada",
    0x1008: "No hay una impresora predeterminada configurada",
    0x100B: "No se encontró la impresora elegida",
}


def _dialog_error(code: int) -> str:
    message = _DIALOG_ERRORS.get(code)
    if message:
        return f"{message} (código {code})"
    return f"El diálogo de impresión falló (código {code})"


def _print_dlg(owner: int, page_count: int) -> _DialogResult | None:
    """Abre el diálogo de impresión de Windows; None si el usuario cancela."""
    dialog = PRINTDLGW()
    dialog.lStructSize = ctypes.sizeof(PRINTDLGW)
    dialog.hwndOwner = owner
    dialog.Flags = (
        PD_RETURNDC | PD_NOSELECTION | PD_NOCURRENTPAGE | PD_USEDEVMODECOPIESANDCOLLATE
    )
    dialog.nMinPage = 1
    dialog.nMaxPage = max(1, page_count)
    dialog.nFromPage = 1
    dialog.nToPage = max(1, page_count)
    dialog.nCopies = 1

    comdlg32 = ctypes.windll.comdlg32
    comdlg32.PrintDlgW.argtypes = [ctypes.POINTER(PRINTDLGW)]
    comdlg32.PrintDlgW.restype = wintypes.BOOL
    comdlg32.CommDlgExtendedError.restype = wintypes.DWORD

    accepted = bool(comdlg32.PrintDlgW(ctypes.byref(dialog)))
    error = 0 if accepted else int(comdlg32.CommDlgExtendedError())

    # El diálogo puede haber reservado DEVMODE/DEVNAMES incluso al fallar.
    kernel32 = ctypes.windll.kernel32
    kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalFree.restype = wintypes.HGLOBAL
    for attribute in ("hDevMode", "hDevNames"):
        handle = getattr(dialog, attribute)
        if handle:
            kernel32.GlobalFree(handle)
            setattr(dialog, attribute, None)

    if not accepted:
        if error:
            raise PrintError(_dialog_error(error))
        return None

    return _DialogResult(
        hdc=int(dialog.hDC or 0),
        first_page=int(dialog.nFromPage),
        last_page=int(dialog.nToPage),
        copies=int(dialog.nCopies),
        use_range=bool(dialog.Flags & PD_PAGENUMS),
    )


def ask_print_settings(page_count: int, owner: int = 0) -> PrintSettings | None:
    """Pide impresora, copias y rango; devuelve None si se cancela."""
    total = max(1, int(page_count))
    result = _print_dlg(owner, total)
    if result is None:
        return None
    if not result.hdc:
        raise PrintError("El diálogo no devolvió una impresora disponible")
    if result.use_range:
        first = max(1, min(result.first_page, total))
        last = max(first, min(result.last_page, total))
    else:
        first, last = 1, total
    return PrintSettings(
        hdc=result.hdc,
        first_page=first,
        last_page=last,
        copies=max(1, result.copies),
    )


def _fit_rect(paper_w: int, paper_h: int, image_w: int, image_h: int) -> tuple[int, int, int, int]:
    """Centra la imagen en el papel sin deformarla ni recortarla."""
    if min(paper_w, paper_h, image_w, image_h) <= 0:
        return (0, 0, image_w, image_h)
    scale = min(paper_w / image_w, paper_h / image_h)
    width = max(1, round(image_w * scale))
    height = max(1, round(image_h * scale))
    left = (paper_w - width) // 2
    top = (paper_h - height) // 2
    return (left, top, left + width, top + height)


def _printer_dc(printer: str, landscape: bool = False):
    """DC de la impresora con la orientación fijada, sin abrir diálogos."""
    global last_orientation_warning
    buffer = _devmode(printer, landscape)
    if buffer is not None:
        gdi32 = ctypes.windll.gdi32
        gdi32.CreateDCW.argtypes = [
            wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p
        ]
        gdi32.CreateDCW.restype = wintypes.HDC
        handle = gdi32.CreateDCW(None, printer, None, ctypes.cast(buffer, ctypes.c_void_p))
        if handle:
            return win32ui.CreateDCFromHandle(handle)
    last_orientation_warning = (
        "La impresora no aceptó la orientación; puede salir girada. "
        "Revisá la configuración del controlador."
    )
    dc = win32ui.CreateDC()
    dc.CreatePrinterDC(printer)
    return dc


class DEVMODEW(ctypes.Structure):
    """DEVMODEW de Windows; solo se usa para fijar ``dmOrientation``."""

    _fields_ = [
        ("dmDeviceName", wintypes.WCHAR * 32),
        ("dmSpecVersion", wintypes.WORD),
        ("dmDriverVersion", wintypes.WORD),
        ("dmSize", wintypes.WORD),
        ("dmDriverExtra", wintypes.WORD),
        ("dmFields", wintypes.DWORD),
        ("dmOrientation", ctypes.c_short),
        ("dmPaperSize", ctypes.c_short),
        ("dmPaperLength", ctypes.c_short),
        ("dmPaperWidth", ctypes.c_short),
        ("dmScale", ctypes.c_short),
        ("dmCopies", ctypes.c_short),
        ("dmDefaultSource", ctypes.c_short),
        ("dmPrintQuality", ctypes.c_short),
        ("dmColor", ctypes.c_short),
        ("dmDuplex", ctypes.c_short),
        ("dmYResolution", ctypes.c_short),
        ("dmTTOption", ctypes.c_short),
        ("dmCollate", ctypes.c_short),
        ("dmFormName", wintypes.WCHAR * 32),
        ("dmLogPixels", wintypes.WORD),
        ("dmBitsPerPel", wintypes.DWORD),
        ("dmPelsWidth", wintypes.DWORD),
        ("dmPelsHeight", wintypes.DWORD),
        ("dmDisplayFlags", wintypes.DWORD),
        ("dmDisplayFrequency", wintypes.DWORD),
        ("dmICMMethod", wintypes.DWORD),
        ("dmICMIntent", wintypes.DWORD),
        ("dmMediaType", wintypes.DWORD),
        ("dmDitherType", wintypes.DWORD),
        ("dmReserved1", wintypes.DWORD),
        ("dmReserved2", wintypes.DWORD),
        ("dmPanningWidth", wintypes.DWORD),
        ("dmPanningHeight", wintypes.DWORD),
    ]


def _devmode(printer: str, landscape: bool):
    """Buffer DEVMODE con la orientación pedida, o ``None`` si el driver falla."""
    try:
        hprinter = win32print.OpenPrinter(printer)
    except Exception:
        return None
    try:
        properties = ctypes.WinDLL("winspool.drv", use_last_error=True).DocumentPropertiesW
        properties.argtypes = [
            wintypes.HWND,
            wintypes.HANDLE,
            wintypes.LPWSTR,
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        properties.restype = ctypes.c_long
        handle = wintypes.HANDLE(int(hprinter))
        needed = properties(None, handle, printer, None, None, 0)
        if needed <= 0:
            return None
        buffer = ctypes.create_string_buffer(needed)
        address = ctypes.cast(buffer, ctypes.c_void_p)
        if properties(None, handle, printer, address, None, DM_OUT_BUFFER) < 0:
            return None
        devmode = ctypes.cast(buffer, ctypes.POINTER(DEVMODEW)).contents
        devmode.dmOrientation = 2 if landscape else 1
        devmode.dmFields |= DM_ORIENTATION
        mode = properties(None, handle, printer, address, address, DM_IN_BUFFER | DM_OUT_BUFFER)
        if mode < 0:
            return None
        return buffer
    except Exception:
        return None
    finally:
        try:
            win32print.ClosePrinter(hprinter)
        except Exception:
            pass


def _is_virtual(name: str) -> bool:
    """Impresoras que piden un archivo en vez de sacar papel."""
    lowered = name.lower()
    return any(word in lowered for word in ("pdf", "onenote", "xps", "fax"))


def list_printers() -> list[str]:
    """Nombres instalados, físicas primero; lista vacía si el spooler falla."""
    try:
        entries = win32print.EnumPrinters(2)
    except Exception:
        return []
    names = {entry[2] for entry in entries if len(entry) >= 3}
    return sorted(names, key=lambda name: (_is_virtual(name), name.lower()))


def default_printer() -> str:
    try:
        return win32print.GetDefaultPrinter()
    except Exception:
        return ""


def _dc_from_hdc(handle: int):
    return win32ui.CreateDCFromHandle(handle)


def _page_rect(dc, image) -> tuple[int, int, int, int]:
    return _fit_rect(
        dc.GetDeviceCaps(win32con.HORZRES),
        dc.GetDeviceCaps(win32con.VERTRES),
        image.width,
        image.height,
    )


_MAX_CACHED_PAGES = 24


def _render_page(document, index: int, scale: float) -> Image.Image:
    """Rasteriza una página del PDF a imagen PIL RGB."""
    page = document[index]
    try:
        bitmap = page.render(scale=scale)
        try:
            return bitmap.to_pil().convert("RGB")
        finally:
            bitmap.close()
    finally:
        if hasattr(page, "close"):
            page.close()


def _send_page(dc, image, rect: tuple[int, int, int, int] | None = None) -> None:
    if rect is None:
        rect = (0, 0, image.width, image.height)
    width = max(1, rect[2] - rect[0])
    height = max(1, rect[3] - rect[1])
    # Reducir en PIL da mejor calidad; ampliar lo deja a GDI para no gastar memoria.
    if width * height < image.width * image.height:
        image = image.resize((width, height), Image.Resampling.LANCZOS)
        rect = (rect[0], rect[1], rect[0] + width, rect[1] + height)
    ImageWin.Dib(image).draw(dc.GetHandleOutput(), rect)


@dataclass(frozen=True, slots=True)
class PrintResult:
    """Resultado de imprimir un PDF con posible advertencia del controlador."""

    pages: int
    orientation_warning: str = ""


def print_pdf_with_report(
    pdf: Path,
    dpi: int = 300,
    printer: str | None = None,
    settings: PrintSettings | None = None,
    copies: int = 1,
    doc_title: str = "Stocky",
) -> PrintResult:
    """Imprime un PDF y devuelve páginas impresas junto a cualquier aviso de orientación."""
    pages = print_pdf(
        pdf,
        dpi=dpi,
        printer=printer,
        settings=settings,
        copies=copies,
        doc_title=doc_title,
    )
    return PrintResult(pages=pages, orientation_warning=last_orientation_warning)


def print_pdf(
    pdf: Path,
    dpi: int = 300,
    printer: str | None = None,
    settings: PrintSettings | None = None,
    copies: int = 1,
    doc_title: str = "Stocky",
) -> int:
    """Imprime las páginas pedidas y devuelve cuántas se enviaron.

    Con ``settings`` usa el DC y el rango elegidos en el diálogo; sin él
    crea el DC de ``printer`` con la orientación del PDF y repite el trabajo
    ``copies`` veces, compaginado y sin diálogo.
    """
    global last_orientation_warning
    last_orientation_warning = ""
    path = Path(pdf)
    if not path.exists():
        raise PrintError(f"El PDF no existe: {path}")
    if settings is not None and not settings.hdc:
        raise PrintError("No hay una impresora seleccionada")

    dc = None
    document = None
    started = finished = False
    printed = 0
    try:
        document = pdfium.PdfDocument(str(path))
        total = len(document)
        if total == 0:
            return 0
        last_page = total if settings is None else min(settings.last_page, total)
        first_page = 1 if settings is None else min(max(1, settings.first_page), last_page)

        if settings is None:
            landscape = False
            first_doc_page = document[0]
            try:
                width, height = first_doc_page.get_size()
            finally:
                if hasattr(first_doc_page, "close"):
                    first_doc_page.close()
            landscape = width > height
            dc = _printer_dc(printer or default_printer(), landscape)
        else:
            dc = _dc_from_hdc(settings.hdc)
        dc.SetMapMode(win32con.MM_TEXT)
        dc.StartDoc((doc_title or "Stocky").strip() or "Stocky")
        started = True

        rounds = max(1, int(copies)) if settings is None else 1
        page_indices = range(first_page - 1, last_page)
        cache_pages = rounds > 1 and len(page_indices) <= _MAX_CACHED_PAGES
        rendered: dict[int, Image.Image] = {}
        scale = dpi / 72
        try:
            for _ in range(rounds):
                for index in page_indices:
                    image = rendered.get(index) if cache_pages else None
                    if image is None:
                        image = _render_page(document, index, scale)
                        if cache_pages:
                            rendered[index] = image
                    dc.StartPage()
                    _send_page(dc, image, _page_rect(dc, image))
                    dc.EndPage()
                    printed += 1
        finally:
            rendered.clear()

        dc.EndDoc()
        finished = True
        return printed
    except Exception as exc:
        if started and not finished and dc is not None:
            try:
                dc.AbortDoc()
            except Exception:
                pass
        raise PrintError(f"No se pudo imprimir en la impresora: {exc}") from exc
    finally:
        if dc is not None:
            try:
                dc.DeleteDC()
            except Exception:
                pass
            if settings is not None:
                settings.hdc = 0
        if document is not None:
            document.close()
