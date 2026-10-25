"""Impresión nativa de un PDF: rasteriza cada página y la envía a Windows."""

from __future__ import annotations

from pathlib import Path

import pypdfium2 as pdfium
import win32con
import win32print
import win32ui
from PIL import ImageWin


class PrintError(Exception):
    """Error controlado al imprimir; la UI lo muestra en la barra de estado."""


def _printer_dc(printer: str):
    dc = win32ui.CreateDC()
    dc.CreatePrinterDC(printer)
    return dc


def _send_page(dc, image) -> None:
    dib = ImageWin.Dib(image.convert("RGB"))
    dib.draw(dc.GetHandleOutput(), (0, 0, image.width, image.height))


def print_pdf(pdf: Path, dpi: int = 300, printer: str | None = None) -> int:
    """Imprime todas las páginas y devuelve cuántas se enviaron."""
    path = Path(pdf)
    if not path.exists():
        raise PrintError(f"El PDF no existe: {path}")

    dc = None
    document = None
    started = finished = False
    printed = 0
    try:
        document = pdfium.PdfDocument(str(path))
        name = printer or win32print.GetDefaultPrinter()
        dc = _printer_dc(name)
        dc.SetMapMode(win32con.MM_TEXT)
        dc.StartDoc("Stocky")
        started = True

        for page in document:
            bitmap = page.render(scale=dpi / 72)
            try:
                image = bitmap.to_pil().convert("RGB")
            finally:
                bitmap.close()
            dc.StartPage()
            _send_page(dc, image)
            dc.EndPage()
            printed += 1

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
        if document is not None:
            document.close()
