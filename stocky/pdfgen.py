"""Escritura del documento de layout a PDF con fpdf2."""

from __future__ import annotations

from pathlib import Path

from fpdf import FPDF

from .ean13 import ean13_bits
from .fonts import font_files
from .layout import BARCODE_GAP, BARCODE_HEIGHT, CELL_PADDING, LINE_FACTOR, Document

FONT_NAME = "Stocky"
TITLE_FILL = (255, 255, 255)
ACCENT = (0, 122, 255)
META_COLOR = (142, 142, 147)
TEXT_COLOR = (28, 28, 30)
HEADER_FILLS = {"gris": (242, 242, 247), "verde": (235, 248, 238)}
ZEBRA_FILL = (248, 249, 250)
BORDER_COLOR = (229, 229, 234)
BORDER_WIDTHS = {"fino": 0.2, "medio": 0.35, "grueso": 0.5, "punteado": 0.25}


def _mm(points: float) -> float:
    return points * 25.4 / 72.0


def _barcode_rects(
    code: str,
    x: float,
    y: float,
    module: float,
    height: float,
    quiet: int = 10,
) -> list[tuple[float, float, float, float]]:
    """Rectángulos negros del EAN-13; ``x`` es el borde de la zona quieta."""
    bits = ean13_bits(code)
    start = x + quiet * module
    rects: list[tuple[float, float, float, float]] = []
    index = 0
    while index < len(bits):
        if bits[index] == "0":
            index += 1
            continue
        run = 1
        while index + run < len(bits) and bits[index + run] == "1":
            run += 1
        rects.append((start + index * module, y, run * module, height))
        index += run
    return rects


class _Writer:
    def __init__(self, document: Document) -> None:
        self.doc = document
        self.pdf = FPDF(unit="mm", format=(document.page_width, document.page_height))
        self.pdf.set_auto_page_break(False)
        self.pdf.set_margins(0, 0, 0)
        self.pdf.c_margin = 0.4
        regular, bold = font_files(document.fmt.font_family)
        self.pdf.add_font(FONT_NAME, "", str(regular))
        self.pdf.add_font(FONT_NAME, "B", str(bold))
        self._font_key: tuple[str, float] | None = None
        self._text_color: tuple[int, int, int] | None = None

    def _set_font(self, style: str, size: float) -> None:
        key = (style, size)
        if key != self._font_key:
            self.pdf.set_font(FONT_NAME, style, size)
            self._font_key = key

    def _set_text_color(self, color: tuple[int, int, int]) -> None:
        if color != self._text_color:
            self.pdf.set_text_color(*color)
            self._text_color = color

    # ------------------------------------------------------------------ bloques
    def _title(self) -> None:
        doc, pdf = self.doc, self.pdf
        x, y = doc.margin, doc.margin
        w = doc.page_width - 2 * x

        # Tarjeta de cabecera estilo iOS con fondo blanco limpio y bordes suaves
        pdf.set_fill_color(*TITLE_FILL)
        pdf.set_draw_color(*BORDER_COLOR)
        pdf.set_line_width(0.3)
        pdf.rect(x, y, w, doc.title_h, style="FD", round_corners=True, corner_radius=2.5)

        # Acento vertical sutil estilo Apple
        pdf.set_fill_color(*ACCENT)
        pdf.rect(x + 1.2, y + 2.0, 1.8, doc.title_h - 4.0, style="F", round_corners=True, corner_radius=0.9)

        self._set_font("B", doc.title_size)
        self._set_text_color(TEXT_COLOR)
        pdf.set_xy(x + 5.0, y)
        pdf.cell(w - 10.0, doc.title_h, doc.title, align="L")

        extra = doc.fmt.extra_header.strip()
        if extra:
            size = max(8.5, doc.title_size * 0.7)
            self._set_font("B", size)
            self._set_text_color(ACCENT)
            ew = pdf.get_string_width(extra) + 6.0
            eh = doc.title_h - 4.0
            ex = x + w - ew - 2.5
            ey = y + 2.0
            pdf.set_fill_color(235, 245, 255)
            pdf.set_draw_color(*ACCENT)
            pdf.set_line_width(0.2)
            pdf.rect(ex, ey, ew, eh, style="FD", round_corners=True, corner_radius=2.0)
            pdf.set_xy(ex, ey)
            pdf.cell(ew, eh, extra, align="C")

    def _meta(self) -> None:
        doc, pdf = self.doc, self.pdf
        self._set_font("", doc.meta_size)
        self._set_text_color(META_COLOR)
        pdf.set_xy(doc.margin + 2.0, doc.margin + doc.title_h + 1.0)
        pdf.cell(doc.page_width - 2 * doc.margin - 4.0, doc.meta_h, doc.meta, align="L")

    def _table_header(self) -> float:
        doc, pdf = self.doc, self.pdf
        y = doc.margin + doc.title_h + doc.meta_h + 1.0
        w = doc.page_width - 2 * doc.margin
        fill = HEADER_FILLS.get(doc.fmt.header_fill)
        if fill is not None:
            pdf.set_fill_color(*fill)
        pdf.set_draw_color(*BORDER_COLOR)
        pdf.set_line_width(0.25)
        pdf.rect(doc.margin, y, w, doc.header_h, style="FD" if fill else "D",
                 round_corners=True, corner_radius=1.8)

        self._set_font("B", max(7.0, doc.body_size * 0.9))
        self._set_text_color((110, 110, 115))
        x = doc.margin
        margin = pdf.c_margin
        for column in doc.columns:
            size = float(doc.body_size * 0.9)
            while size > 6.0:
                self._set_font("B", size)
                if pdf.get_string_width(column.header) + 2 * margin <= column.width:
                    break
                size = round(size - 0.25, 2)
            self._set_font("B", max(size, 6.0))
            text_width = pdf.get_string_width(column.header)
            pdf.text(
                x + (column.width - text_width) / 2,
                y + doc.header_h / 2 + 0.3 * pdf.font_size,
                column.header,
            )
            x += column.width
        return y + doc.header_h

    def _cell_text(self, x: float, y: float, width: float, height: float, cell) -> None:
        # El layout ya cortó el texto y fijó la alineación; ``text`` evita el
        # costo de ``cell`` (estado gráfico y ajuste de línea) por cada celda.
        pdf = self.pdf
        margin = pdf.c_margin
        align = cell.align[0].upper()
        block = sum(_mm(line.size) * LINE_FACTOR for line in cell.lines)
        line_y = y + max(0.0, (height - block) / 2)
        for line in cell.lines:
            line_h = _mm(line.size) * LINE_FACTOR
            self._set_font("", line.size)
            self._set_text_color(TEXT_COLOR)
            text_width = pdf.get_string_width(line.text)
            if align == "R":
                dx = width - margin - text_width
            elif align == "C":
                dx = (width - text_width) / 2
            else:
                dx = margin
            baseline = line_y + line_h / 2 + 0.3 * pdf.font_size
            pdf.text(x + dx, baseline, line.text)
            line_y += line_h

    def _stock_badge(self, x: float, y: float, width: float, height: float, cell) -> None:
        if not cell.lines:
            return
        raw_text = cell.lines[0].text
        try:
            val = int(raw_text.replace(".", "").replace(",", "").strip())
        except ValueError:
            val = 999

        if val == 0:
            fill = (242, 242, 247)
            color = (142, 142, 147)
        elif val == 1:
            fill = (255, 235, 235)
            color = (215, 0, 21)
        elif val <= 5:
            fill = (255, 244, 229)
            color = (201, 59, 0)
        else:
            fill = (235, 248, 238)
            color = (36, 138, 61)

        pdf = self.pdf
        badge_w = min(width - 2.0, 16.0)
        badge_h = min(height - 1.2, 4.4)
        bx = x + width - badge_w - 1.5
        by = y + (height - badge_h) / 2.0

        pdf.set_fill_color(*fill)
        pdf.rect(bx, by, badge_w, badge_h, style="F", round_corners=True, corner_radius=1.8)

        self._set_font("B", min(cell.lines[0].size, 8.5))
        self._set_text_color(color)
        tw = pdf.get_string_width(raw_text)
        pdf.text(bx + (badge_w - tw) / 2.0, by + badge_h / 2.0 + 0.3 * pdf.font_size, raw_text)

    def _barcode(self, cell, x: float, y: float, width: float) -> None:
        """Dibuja el EAN-13 centrado, con 0,5 mm de aire sobre las barras."""
        available = width - 2 * CELL_PADDING
        module = min(0.33, available / 115.0)
        block = 115 * module
        left = x + (width - block) / 2
        pdf = self.pdf
        pdf.set_fill_color(0, 0, 0)
        for bx, by, bw, bh in _barcode_rects(cell.barcode, left, y, module, BARCODE_HEIGHT):
            pdf.rect(bx, by, bw, bh, style="F")

    def _borders(self, x: float, y: float, width: float, height: float, style: str) -> None:
        if style == "ninguno":
            return
        pdf = self.pdf
        pdf.set_draw_color(*BORDER_COLOR)
        pdf.set_line_width(BORDER_WIDTHS.get(style, 0.2))
        if style == "punteado":
            pdf.set_dash_pattern(dash=0.8, gap=0.6)
        pdf.rect(x, y, width, height, style="D")
        if style == "punteado":
            pdf.set_dash_pattern()

    def _row(self, row, y: float) -> float:
        doc, pdf = self.doc, self.pdf
        width = doc.page_width - 2 * doc.margin
        if row.zebra:
            pdf.set_fill_color(*ZEBRA_FILL)
            pdf.rect(doc.margin, y, width, row.height, style="F")

        x = doc.margin
        for column, cell in zip(doc.columns, row.cells):
            if column.key == "disponible" and cell.lines:
                self._stock_badge(x, y, column.width, row.height, cell)
            elif cell.barcode:
                text_height = row.height - BARCODE_GAP - BARCODE_HEIGHT
                self._cell_text(x, y, column.width, text_height, cell)
                self._barcode(cell, x, y + text_height + BARCODE_GAP, column.width)
            else:
                self._cell_text(x, y, column.width, row.height, cell)
            if doc.fmt.cell_border != "ninguno":
                self._borders(x, y, column.width, row.height, doc.fmt.cell_border)
            x += column.width
        return y + row.height

    def _table_border(self, top: float, bottom: float) -> None:
        doc = self.doc
        style = doc.fmt.table_border
        pdf = self.pdf
        w = doc.page_width - 2 * doc.margin
        h = bottom - top
        if style == "ninguno":
            if doc.fmt.cell_border == "ninguno":
                # Línea fina bajo la cabecera para separar los títulos de la tabla.
                pdf.set_draw_color(*BORDER_COLOR)
                pdf.set_line_width(0.2)
                pdf.line(doc.margin, top, doc.page_width - doc.margin, top)
            return
        pdf.set_draw_color(*BORDER_COLOR)
        pdf.set_line_width(BORDER_WIDTHS.get(style, 0.2))
        if style == "punteado":
            pdf.set_dash_pattern(dash=0.8, gap=0.6)
        pdf.rect(doc.margin, top, w, h, style="D", round_corners=True, corner_radius=2.0)
        if style == "punteado":
            pdf.set_dash_pattern()

    def _footer(self, page_number: int) -> None:
        doc, pdf = self.doc, self.pdf
        y = doc.page_height - doc.margin - doc.footer_h
        self._set_font("", doc.meta_size)
        self._set_text_color(META_COLOR)
        pdf.set_xy(doc.margin + 1, y)
        pdf.cell(doc.page_width - 2 * doc.margin - 2, doc.footer_h, doc.footer_left, align="L")
        pdf.set_xy(doc.margin + 1, y)
        pdf.cell(
            doc.page_width - 2 * doc.margin - 2,
            doc.footer_h,
            f"Página {page_number} de {{nb}}",
            align="R",
        )

    # ------------------------------------------------------------------ páginas
    def write(self, path: Path) -> Path:
        doc = self.doc
        pdf = self.pdf
        pdf.alias_nb_pages()
        for number, page in enumerate(doc.pages, start=1):
            pdf.add_page()
            self._title()
            self._meta()
            top = self._table_header()
            y = top
            for row in page.rows:
                y = self._row(row, y)
            self._table_border(top, y)
            self._footer(number)

        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        pdf.output(str(path))
        return path


def write_pdf(document: Document, path: Path) -> Path:
    """Escribe el documento y devuelve la ruta del PDF generado."""
    return _Writer(document).write(Path(path))
