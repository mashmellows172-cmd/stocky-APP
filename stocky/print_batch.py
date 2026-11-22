"""Núcleo de la impresión por lote: copias, totales y vistas previas.

La ventana de lote vive en este mismo módulo; este núcleo no depende de Tk
para poder probarse sin pantalla.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

import pypdfium2 as pdfium

from .layout import build_document
from .models import StockReport
from .pdfgen import write_pdf
from .presets import Config, Formato

DEFAULT_COPIES = {9: 5, 8: 2, 46: 2, 99: 3}


def copies_for(cfg: Config, area: int) -> int:
    """Copias configuradas para el área, con los valores habituales de la caja."""
    return max(1, int(cfg.copies_by_area.get(area, DEFAULT_COPIES.get(area, 1))))


def barcode_for(cfg: Config, area: int) -> bool:
    """El código de barras es opt-in por área; ausente significa apagado."""
    return bool(cfg.barcode_by_area.get(area, False))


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
