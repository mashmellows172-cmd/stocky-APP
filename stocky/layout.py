"""Motor de layout: convierte un reporte en un documento paginado en milímetros.

El modelo no depende de la librería que lo dibuja: ``pdfgen`` lo escribe en PDF y
la vista previa renderiza ese mismo PDF, así que lo que se ve es lo que se imprime.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

from PIL import ImageFont

from .areas import header_label
from .ean13 import gtin14_to_ean13
from .export import rows_for
from .fonts import font_files
from .models import StockReport
from .presets import Formato

# Carta en milímetros.
PORTRAIT = (215.9, 279.4)
LANDSCAPE = (279.4, 215.9)

TITLE_H = 12.0
META_H = 5.0
HEADER_H = 7.5
FOOTER_H = 6.0
CELL_PADDING = 1.2
LINE_FACTOR = 1.15
BARCODE_HEIGHT = 6.0
BARCODE_HEIGHT_TACTICAL = 7.2
BARCODE_GAP = 0.6
BARCODE_COLUMN_MIN = 32.9
DENSITY_FACTORS = {"compacta": 1.2, "normal": 1.5, "amplia": 1.8}
DENSITY_PADDING = {"compacta": 0.8, "normal": 1.2, "amplia": 1.8}
BASE_WEIGHTS = {"plu": 11.0, "codigo": 17.0, "rubro": 24.0, "descripcion": 44.0,
                "disponible": 11.0, "precio": 13.0, "conteo": 11.0}
WIDE_DESC_WEIGHT = 56.0
HEADERS = {"plu": "PLU", "codigo": "CÓDIGO", "rubro": "RUBRO",
           "descripcion": "DESCRIPCIÓN", "disponible": "DISPONIBLE", "precio": "PRECIO",
           "conteo": "CONTEO"}
ALIGNS = {"plu": "center", "codigo": "center", "rubro": "left",
          "descripcion": "left", "disponible": "right", "precio": "right",
          "conteo": "center"}


@dataclass(slots=True)
class TextLine:
    text: str
    size: float


@dataclass(slots=True)
class Cell:
    lines: list[TextLine]
    align: str = "left"
    barcode: str = ""


@dataclass(slots=True)
class Row:
    cells: list[Cell]
    height: float
    zebra: bool = False


@dataclass(slots=True)
class Page:
    rows: list[Row] = field(default_factory=list)


@dataclass(slots=True)
class Column:
    key: str
    header: str
    width: float
    align: str = "left"


@dataclass(slots=True)
class Document:
    area: int
    fmt: Formato
    columns: list[Column]
    pages: list[Page]
    title: str
    meta: str
    footer_left: str
    page_width: float
    page_height: float
    margin: float
    title_h: float = TITLE_H
    meta_h: float = META_H
    header_h: float = HEADER_H
    footer_h: float = FOOTER_H
    body_size: float = 10.0
    title_size: float = 14.0
    meta_size: float = 8.5
    barcode_enabled: bool = False
    barcode_skipped: int = 0
    barcode_height: float = BARCODE_HEIGHT


def _mm(points: float) -> float:
    """Puntos tipográficos a milímetros."""
    return points * 25.4 / 72.0


def _miles(number: int) -> str:
    return f"{number:,}".replace(",", ".")


def _number(value: int, fmt: Formato) -> str:
    return _miles(value) if fmt.thousands else str(value)


@lru_cache(maxsize=32)
def _system_font(path: str):
    return ImageFont.truetype(path, 100)


@lru_cache(maxsize=8192)
def _text_width(text: str, size: float, family: str, bold: bool) -> float:
    """Ancho del texto en milímetros para el tamaño pedido."""
    regular, bold_path = font_files(family)
    try:
        font = _system_font(str(bold_path if bold else regular))
        # La fuente se carga a 100 px; se escala al tamaño en puntos y a mm.
        return font.getlength(text) * size * (25.4 / 72.0) / 100.0
    except OSError:
        return len(text) * size * (25.4 / 72.0) * 0.5


def _split_word(word: str, width: float, size: float, family: str, bold: bool) -> list[str]:
    chunks: list[str] = []
    current = ""
    for char in word:
        candidate = current + char
        if current and _text_width(candidate, size, family, bold) > width:
            chunks.append(current)
            current = char
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks or [""]


def _wrap_at(text: str, width: float, size: float, family: str, bold: bool) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in text.split():
        candidate = f"{current} {word}" if current else word
        if _text_width(candidate, size, family, bold) <= width:
            current = candidate
            continue
        if current:
            lines.append(current)
        pieces = _split_word(word, width, size, family, bold)
        lines.extend(pieces[:-1])
        current = pieces[-1] if pieces else ""
    if current:
        lines.append(current)
    return lines or [""]


def wrap_text(
    text: str,
    width_mm: float,
    size: float,
    family: str,
    bold: bool = False,
    min_size: float = 7.0,
) -> list[TextLine]:
    """Ajusta el texto al ancho: achica la fuente y, si hace falta, envuelve.

    Nunca recorta: todas las palabras quedan en alguna línea, y una palabra más
    ancha que la columna se parte por caracteres.
    """
    raw = " ".join(str(text).replace("\r", " ").replace("\n", " ").split())
    if not raw:
        return [TextLine("", float(size))]
    if width_mm <= 0:
        return [TextLine(raw, float(size))]
    if _text_width(raw, size, family, bold) <= width_mm:
        return [TextLine(raw, float(size))]

    candidate = float(size)
    while candidate > min_size:
        lines = _wrap_at(raw, width_mm, candidate, family, bold)
        if len(lines) <= 2:
            return [TextLine(line, candidate) for line in lines]
        candidate = max(min_size, candidate - 0.5)

    return [TextLine(line, float(min_size)) for line in _wrap_at(raw, width_mm, min_size, family, bold)]


def _fit_line(text: str, width: float, size: float, family: str, bold: bool = False,
              min_size: float = 7.0) -> TextLine:
    """Una sola línea: achica la fuente en vez de partir números o códigos."""
    candidate = float(size)
    while candidate > min_size and _text_width(text, candidate, family, bold) > width:
        candidate = max(min_size, round(candidate - 0.5, 2))
    return TextLine(text, candidate)


def _columns(fmt: Formato, content_width: float, barcode: bool = False) -> list[Column]:
    keys = ["plu", "codigo"]
    if fmt.show_rubro:
        keys.append("rubro")
    keys += ["descripcion", "disponible", "precio"]
    if fmt.show_checklist:
        keys.append("conteo")

    weights = []
    for key in keys:
        weight = BASE_WEIGHTS[key]
        if key == "descripcion" and fmt.wide_desc:
            weight = WIDE_DESC_WEIGHT
        weights.append(weight)

    total = sum(weights)
    widths = [content_width * weight / total for weight in weights]
    if barcode:
        # El EAN-13 al 80 % necesita 30,36 mm de contenido; con el relleno de
        # celda, 32,9 mm de columna. Las demás columnas absorben la diferencia.
        index = keys.index("codigo")
        floor = min(BARCODE_COLUMN_MIN, content_width)
        if widths[index] < floor:
            rest_old = content_width - widths[index]
            rest_new = content_width - floor
            widths[index] = floor
            if rest_old > 0:
                for position, width in enumerate(widths):
                    if position != index:
                        widths[position] = width * rest_new / rest_old
    widths[-1] = content_width - sum(widths[:-1])
    return [
        Column(key=key, header=HEADERS[key], width=width, align=ALIGNS[key])
        for key, width in zip(keys, widths)
    ]


def _cell_height(cell: Cell, barcode_height: float = BARCODE_HEIGHT) -> float:
    height = sum(_mm(line.size) * LINE_FACTOR for line in cell.lines)
    if cell.barcode:
        height += BARCODE_GAP + barcode_height
    return height


def _row_height(cells: list[Cell], fmt: Formato, barcode_height: float = BARCODE_HEIGHT) -> float:
    nominal = _mm(fmt.font_size) * DENSITY_FACTORS.get(fmt.density, 1.5)
    content = max((_cell_height(cell, barcode_height) for cell in cells), default=0.0)
    content += DENSITY_PADDING.get(fmt.density, 1.2)
    return round(max(nominal, content), 3)


def _cells_for(row, columns: list[Column], fmt: Formato,
               barcode: bool = False) -> tuple[list[Cell], int]:
    values = {"plu": row.plu, "codigo": row.barcode, "rubro": row.rubro,
              "descripcion": row.desc, "disponible": _number(row.disponible, fmt),
              "precio": _number(row.precio, fmt), "conteo": ""}
    cells = []
    skipped = 0
    for column in columns:
        width = max(1.0, column.width - 2 * CELL_PADDING)
        if column.key in ("plu", "codigo", "disponible", "precio"):
            # Un número o código partido en dos líneas se lee mal y confunde.
            lines = [_fit_line(values[column.key], width, fmt.font_size, fmt.font_family)]
        else:
            lines = wrap_text(values[column.key], width, fmt.font_size, fmt.font_family)
        code = ""
        if barcode and column.key == "codigo":
            try:
                code = gtin14_to_ean13(values["codigo"])
            except ValueError:
                skipped += 1
        cells.append(Cell(lines=lines, align=column.align, barcode=code))
    return cells, skipped


def _alt_row(alt: str, columns: list[Column], fmt: Formato, zebra: bool,
             barcode: bool = False, barcode_height: float = BARCODE_HEIGHT) -> tuple[Row, int]:
    size = float(max(6, fmt.font_size - 2))
    cells = [Cell([TextLine("", size)], column.align) for column in columns]
    code_index = next(index for index, column in enumerate(columns) if column.key == "codigo")
    width = max(1.0, columns[code_index].width - 2 * CELL_PADDING)
    code = ""
    skipped = 0
    if barcode:
        try:
            code = gtin14_to_ean13(alt)
        except ValueError:
            skipped += 1
    # Igual que la fila principal: el código alternativo no se parte en dos.
    cells[code_index] = Cell([_fit_line(alt, width, size, fmt.font_family)], "center", code)
    nominal = _mm(fmt.font_size) * DENSITY_FACTORS.get(fmt.density, 1.5)
    height = max(_mm(size) * 1.2, nominal * 0.8)
    if code:
        height = max(height, _cell_height(cells[code_index], barcode_height) + DENSITY_PADDING.get(fmt.density, 1.2))
    return Row(cells=cells, height=round(height, 3), zebra=zebra), skipped


def build_document(report: StockReport, area: int, fmt: Formato,
                   barcode: bool = False) -> Document | None:
    """Documento paginado del área, o ``None`` si no hay ítems con stock."""
    rows = rows_for(report, area, fmt.min_stock, sort_mode=fmt.sort_mode)
    if not rows:
        return None

    page_width, page_height = LANDSCAPE if fmt.orientation == "horizontal" else PORTRAIT
    margin = round(fmt.margin_cm * 10.0, 3)
    columns = _columns(fmt, page_width - 2 * margin, barcode)
    barcode_height = BARCODE_HEIGHT_TACTICAL if barcode and fmt.pdf_profile == "tactico" else BARCODE_HEIGHT

    body_height = page_height - 2 * margin - TITLE_H - META_H - HEADER_H - FOOTER_H
    pages: list[Page] = []
    page = Page()
    used = 0.0
    skipped = 0

    for position, row in enumerate(rows):
        cells, code_skipped = _cells_for(row, columns, fmt, barcode)
        skipped += code_skipped
        item = Row(
            cells=cells,
            height=_row_height(cells, fmt, barcode_height),
            zebra=bool(fmt.zebra and position % 2 == 1),
        )
        extras = []
        seen_codes = {(row.barcode or "").strip()}
        for alt in row.alt_barcodes:
            clean_alt = (alt or "").strip()
            if not clean_alt or clean_alt in seen_codes:
                continue
            seen_codes.add(clean_alt)
            extra, alt_skipped = _alt_row(clean_alt, columns, fmt, item.zebra, barcode, barcode_height)
            extras.append(extra)
            skipped += alt_skipped
        group = [item, *extras]
        group_height = sum(part.height for part in group)

        if page.rows and used + group_height > body_height:
            pages.append(page)
            page = Page()
            used = 0.0

        if group_height > body_height and extras:
            for part in group:
                if page.rows and used + part.height > body_height:
                    pages.append(page)
                    page = Page()
                    used = 0.0
                page.rows.append(part)
                used += part.height
        else:
            page.rows.extend(group)
            used += group_height

    if page.rows:
        pages.append(page)

    units = sum(row.disponible for row in rows)
    dependencia = report.dependencia or "SIN DEPENDENCIA"
    meta = " · ".join(
        part
        for part in (
            dependencia,
            report.fecha,
            report.hora,
            f"{_miles(len(rows))} ítems",
            f"{_miles(units)} unidades",
        )
        if part
    )
    title = header_label(area)

    return Document(
        area=area,
        fmt=fmt,
        columns=columns,
        pages=pages,
        title=title,
        meta=meta,
        footer_left=f"{_miles(len(rows))} ítems · {_miles(units)} unidades",
        page_width=page_width,
        page_height=page_height,
        margin=margin,
        body_size=float(fmt.font_size),
        title_size=float(fmt.title_size),
        meta_size=8.5,
        barcode_enabled=barcode,
        barcode_skipped=skipped,
        barcode_height=barcode_height,
    )
