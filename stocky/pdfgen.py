"""Escritura del documento de layout a PDF con fpdf2."""

from __future__ import annotations

from pathlib import Path

from fpdf import FPDF

from .fonts import font_files
from .layout import LINE_FACTOR, Document

FONT_NAME = "Stocky"
TITLE_FILL = (236, 253, 245)
ACCENT = (5, 150, 105)
META_COLOR = (100, 116, 139)
TEXT_COLOR = (15, 23, 42)
HEADER_FILLS = {"gris": (217, 217, 217), "verde": (198, 239, 206)}
ZEBRA_FILL = (242, 242, 242)
BORDER_COLOR = (128, 128, 128)
BORDER_WIDTHS = {"fino": 0.2, "medio": 0.4, "grueso": 0.6, "punteado": 0.3}


def _mm(points: float) -> float:
    return points * 25.4 / 72.0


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
        pdf.set_fill_color(*TITLE_FILL)
        pdf.rect(x, y, doc.page_width - 2 * x, doc.title_h, style="F")
        pdf.set_draw_color(*ACCENT)
        pdf.set_line_width(0.9)
        pdf.line(x, y + doc.title_h, doc.page_width - x, y + doc.title_h)

        self._set_font("B", doc.title_size)
        self._set_text_color(TEXT_COLOR)
        pdf.set_xy(x + 2.5, y)
        pdf.cell(doc.page_width - 2 * x - 5, doc.title_h, doc.title, align="L")

        extra = doc.fmt.extra_header.strip()
        if extra:
            size = max(9.0, doc.title_size * 0.72)
            self._set_font("B", size)
            self._set_text_color(ACCENT)
            pdf.set_xy(x + 2.5, y)
            pdf.cell(doc.page_width - 2 * x - 5, doc.title_h, extra, align="R")

    def _meta(self) -> None:
        doc, pdf = self.doc, self.pdf
        self._set_font("", doc.meta_size)
        self._set_text_color(META_COLOR)
        pdf.set_xy(doc.margin + 1, doc.margin + doc.title_h)
        pdf.cell(doc.page_width - 2 * doc.margin - 2, doc.meta_h, doc.meta, align="L")

    def _table_header(self) -> float:
        doc, pdf = self.doc, self.pdf
        y = doc.margin + doc.title_h + doc.meta_h
        fill = HEADER_FILLS.get(doc.fmt.header_fill)
        if fill:
            pdf.set_fill_color(*fill)
            pdf.rect(doc.margin, y, doc.page_width - 2 * doc.margin, doc.header_h, style="F")

        self._set_font("B", doc.body_size)
        self._set_text_color(TEXT_COLOR)
        x = doc.margin
        margin = pdf.c_margin
        for column in doc.columns:
            size = float(doc.body_size)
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
        # El layout ya cort? el texto y fij? la alineaci?n; ``text`` evita el
        # costo de ``cell`` (estado gr?fico y ajuste de l?nea) por cada celda.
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
            self._cell_text(x, y, column.width, row.height, cell)
            if doc.fmt.cell_border != "ninguno":
                self._borders(x, y, column.width, row.height, doc.fmt.cell_border)
            x += column.width
        return y + row.height

    def _table_border(self, top: float, bottom: float) -> None:
        doc = self.doc
        style = doc.fmt.table_border
        if style == "ninguno":
            if doc.fmt.cell_border == "ninguno":
                # Línea fina bajo la cabecera para separar los títulos de la tabla.
                pdf = self.pdf
                pdf.set_draw_color(*BORDER_COLOR)
                pdf.set_line_width(0.2)
                pdf.line(doc.margin, top, doc.page_width - doc.margin, top)
            return
        self._borders(doc.margin, top, doc.page_width - 2 * doc.margin, bottom - top, style)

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
