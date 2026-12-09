"""Escritura del documento de layout a PDF con fpdf2 (optimizado para B/N)."""

from __future__ import annotations

from pathlib import Path

from fpdf import FPDF

from .ean13 import ean13_bits
from .fonts import font_files
from .layout import BARCODE_GAP, BARCODE_HEIGHT, CELL_PADDING, LINE_FACTOR, Document

FONT_NAME = "Stocky"
BLACK = (17, 17, 17)
WHITE = (255, 255, 255)
TITLE_FILL = (255, 255, 255)
TEXT_COLOR = (12, 12, 14)
META_COLOR = (45, 45, 48)
BORDER_COLOR = (115, 115, 120)
ZEBRA_FILL = (242, 242, 244)
HEADER_FILLS = {"gris": (232, 232, 236), "verde": (214, 224, 218)}
BORDER_WIDTHS = {"fino": 0.2, "medio": 0.35, "grueso": 0.5, "punteado": 0.25}

TACTICAL_HEADER_FILL = (222, 224, 228)
TACTICAL_GRID_COLOR = (155, 155, 160)
EDITORIAL_ROW_RULE = (175, 175, 180)
CHECKBOX_COLOR = (30, 30, 34)

COLOR_ACCENT = (0, 122, 255)
COLOR_ACCENT_SOFT = (235, 245, 255)
COLOR_EDITORIAL_ACCENT = (154, 52, 18)
COLOR_TACTICAL_DARK = (15, 23, 42)
COLOR_TACTICAL_AMBER = (245, 158, 11)
COLOR_TACTICAL_RED = (220, 38, 38)
COLOR_TACTICAL_WARN = (217, 119, 6)
COLOR_TACTICAL_OK = (22, 163, 74)
COLOR_HEADER_FILLS = {"gris": (242, 242, 247), "verde": (235, 248, 238)}


def _mm(points: float) -> float:
    return points * 25.4 / 72.0


def _parse_stock_int(raw_text: str) -> int:
    try:
        return int(raw_text.replace(".", "").replace(",", "").strip())
    except ValueError:
        return 999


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

    def _profile(self) -> str:
        profile = getattr(self.doc.fmt, "pdf_profile", "nordico")
        return profile if profile in ("nordico", "editorial", "tactico") else "nordico"

    def _is_color(self) -> bool:
        return getattr(self.doc.fmt, "color_mode", "bn") == "color"

    def _set_font(self, style: str, size: float) -> None:
        key = (style, size)
        if key != self._font_key:
            self.pdf.set_font(FONT_NAME, style, size)
            self._font_key = key

    def _set_text_color(self, color: tuple[int, int, int]) -> None:
        if color != self._text_color:
            self.pdf.set_text_color(*color)
            self._text_color = color

    def _fit_extra_badge(self, extra: str, max_width: float) -> tuple[float, float]:
        size = max(8.5, self.doc.title_size * 0.68)
        while size > 7.0:
            self._set_font("B", size)
            ew = self.pdf.get_string_width(extra) + 6.0
            if ew <= max_width:
                return ew, size
            size = round(size - 0.5, 2)
        self._set_font("B", 7.0)
        return min(max_width, self.pdf.get_string_width(extra) + 5.0), 7.0

    def _draw_corner_ticks(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        tick: float = 2.0,
        color: tuple[int, int, int] = BLACK,
        line_w: float = 0.45,
    ) -> None:
        pdf = self.pdf
        pdf.set_draw_color(*color)
        pdf.set_line_width(line_w)
        # Superior izquierda / derecha
        pdf.line(x, y, x + tick, y)
        pdf.line(x, y, x, y + tick)
        pdf.line(x + w - tick, y, x + w, y)
        pdf.line(x + w, y, x + w, y + tick)
        # Inferior izquierda / derecha
        pdf.line(x, y + h, x + tick, y + h)
        pdf.line(x, y + h - tick, x, y + h)
        pdf.line(x + w - tick, y + h, x + w, y + h)
        pdf.line(x + w, y + h - tick, x + w, y + h)

    # ------------------------------------------------------------------ bloques
    def _title(self) -> None:
        doc, pdf = self.doc, self.pdf
        profile = self._profile()
        is_color = self._is_color()
        x, y = doc.margin, doc.margin
        w = doc.page_width - 2 * x
        extra = doc.fmt.extra_header.strip()

        if profile == "editorial":
            # Bento Editorial: grilla asimétrica (Hero izquierdo 69% + KPI Tile derecho 29%).
            gap = 2.2
            kpi_w = min(56.0, max(38.0, w * 0.28))
            hero_w = w - kpi_w - gap
            accent = COLOR_EDITORIAL_ACCENT if is_color else BLACK
            kpi_fill = (250, 244, 238) if is_color else (238, 238, 242)

            # Tile principal izquierdo: wireframe arquitectónico + acento superior + retículas
            pdf.set_fill_color(*WHITE)
            pdf.set_draw_color(*BORDER_COLOR)
            pdf.set_line_width(0.3)
            pdf.rect(x, y, hero_w, doc.title_h, style="FD")
            pdf.set_fill_color(*accent)
            pdf.rect(x, y, hero_w, 0.85, style="F")
            self._draw_corner_ticks(x, y, hero_w, doc.title_h, tick=2.0, color=accent, line_w=0.45)

            self._set_font("B", max(6.5, min(7.5, doc.title_size * 0.52)))
            self._set_text_color(accent if is_color else META_COLOR)
            pdf.text(x + 3.0, y + 3.3, "LISTADO DE EXISTENCIAS · BENTO EDITORIAL")

            self._set_font("B", max(9.5, doc.title_size * 0.92))
            self._set_text_color(TEXT_COLOR)
            pdf.set_xy(x + 2.6, y + 4.1)
            pdf.cell(hero_w - 5.2, doc.title_h - 4.4, doc.title, align="L")

            # Tile KPI derecho: conteo + etiqueta extra
            kx = x + hero_w + gap
            pdf.set_fill_color(*kpi_fill)
            pdf.set_draw_color(*BORDER_COLOR)
            pdf.set_line_width(0.3)
            pdf.rect(kx, y, kpi_w, doc.title_h, style="FD")
            pdf.set_fill_color(*BLACK)
            pdf.rect(kx, y, kpi_w, 0.85, style="F")

            if extra:
                ew, _ = self._fit_extra_badge(extra, kpi_w - 4.0)
                ex = kx + kpi_w - ew - 2.0
                ey = y + 1.8
                eh = 4.2
                pdf.set_fill_color(*accent)
                pdf.rect(ex, ey, ew, eh, style="F")
                self._set_text_color(WHITE)
                pdf.set_xy(ex, ey)
                pdf.cell(ew, eh, extra, align="C")

            self._set_font("B", 7.5)
            self._set_text_color(TEXT_COLOR)
            pdf.set_xy(kx + 2.0, y + 6.4)
            pdf.cell(kpi_w - 4.0, 4.6, doc.footer_left, align="L")
            return

        if profile == "tactico":
            # HUD Industrial: banner oscuro con corchetes de esquina, LED estado y tag invertido.
            banner_bg = COLOR_TACTICAL_DARK if is_color else BLACK
            bracket_col = COLOR_TACTICAL_AMBER if is_color else WHITE
            pdf.set_fill_color(*banner_bg)
            pdf.rect(x, y, w, doc.title_h, style="F")
            self._draw_corner_ticks(x + 1.0, y + 1.0, w - 2.0, doc.title_h - 2.0, tick=2.4, color=bracket_col, line_w=0.45)

            # Indicador HUD activo junto al título
            pdf.set_fill_color(*(COLOR_TACTICAL_AMBER if is_color else WHITE))
            pdf.rect(x + 3.4, y + (doc.title_h - 2.8) / 2.0, 2.2, 2.8, style="F")

            title_x = x + 7.2
            title_w = w - 10.0
            if extra:
                ew, _ = self._fit_extra_badge(extra, w * 0.36)
                eh = doc.title_h - 4.2
                ex = x + w - ew - 3.0
                ey = y + 2.1
                pdf.set_fill_color(*(COLOR_TACTICAL_AMBER if is_color else WHITE))
                pdf.rect(ex, ey, ew, eh, style="F")
                self._set_text_color(COLOR_TACTICAL_DARK if is_color else BLACK)
                pdf.set_xy(ex, ey)
                pdf.cell(ew, eh, extra, align="C")
                title_w = max(10.0, ex - title_x - 2.0)

            self._set_font("B", doc.title_size)
            self._set_text_color(WHITE)
            pdf.set_xy(title_x, y)
            pdf.cell(title_w, doc.title_h, doc.title, align="L")
            return

        # Nórdico: tarjeta blanca redondeada con barra izquierda de 2.8 mm.
        accent = COLOR_ACCENT if is_color else BLACK
        pdf.set_fill_color(*TITLE_FILL)
        pdf.set_draw_color(*BORDER_COLOR)
        pdf.set_line_width(0.35)
        pdf.rect(x, y, w, doc.title_h, style="FD", round_corners=True, corner_radius=2.5)

        pdf.set_fill_color(*accent)
        pdf.rect(
            x + 1.2,
            y + 1.8,
            2.8,
            doc.title_h - 3.6,
            style="F",
            round_corners=True,
            corner_radius=1.0,
        )

        title_x = x + 5.8
        title_w = w - 8.0
        if extra:
            ew, _ = self._fit_extra_badge(extra, w * 0.4)
            eh = doc.title_h - 4.0
            ex = x + w - ew - 2.5
            ey = y + 2.0
            if is_color:
                pdf.set_fill_color(*COLOR_ACCENT_SOFT)
                pdf.set_draw_color(*COLOR_ACCENT)
                pdf.set_line_width(0.25)
                pdf.rect(ex, ey, ew, eh, style="FD", round_corners=True, corner_radius=2.0)
                self._set_text_color(COLOR_ACCENT)
            else:
                pdf.set_fill_color(*BLACK)
                pdf.rect(ex, ey, ew, eh, style="F", round_corners=True, corner_radius=2.0)
                self._set_text_color(WHITE)
            pdf.set_xy(ex, ey)
            pdf.cell(ew, eh, extra, align="C")
            title_w = max(10.0, ex - title_x - 2.0)

        self._set_font("B", doc.title_size)
        self._set_text_color(TEXT_COLOR)
        pdf.set_xy(title_x, y)
        pdf.cell(title_w, doc.title_h, doc.title, align="L")

    def _meta(self) -> None:
        doc, pdf = self.doc, self.pdf
        profile = self._profile()
        is_color = self._is_color()
        y = doc.margin + doc.title_h + 1.0
        w = doc.page_width - 2 * doc.margin
        if profile == "tactico":
            strip_bg = (226, 232, 240) if is_color else (234, 235, 238)
            pdf.set_fill_color(*strip_bg)
            pdf.set_draw_color(*(COLOR_TACTICAL_DARK if is_color else BLACK))
            pdf.set_line_width(0.25)
            pdf.rect(doc.margin, y, w, doc.meta_h - 0.6, style="FD")
            pdf.set_fill_color(*(COLOR_TACTICAL_AMBER if is_color else BLACK))
            pdf.rect(doc.margin, y, 2.0, doc.meta_h - 0.6, style="F")
            self._set_font("B", max(7.0, doc.meta_size - 0.5))
            self._set_text_color(TEXT_COLOR)
            pdf.set_xy(doc.margin + 3.4, y)
            pdf.cell(w - 5.0, doc.meta_h - 0.6, f"TELEMETRÍA // {doc.meta}", align="L")
            return

        if profile == "editorial":
            pdf.set_draw_color(*BORDER_COLOR)
            pdf.set_line_width(0.25)
            pdf.line(doc.margin, y + doc.meta_h - 0.4, doc.margin + w, y + doc.meta_h - 0.4)
            self._set_font("", doc.meta_size)
            self._set_text_color(META_COLOR)
            pdf.set_xy(doc.margin + 1.0, y)
            pdf.cell(w - 2.0, doc.meta_h - 0.6, doc.meta, align="L")
            return

        self._set_font("", doc.meta_size)
        self._set_text_color(META_COLOR)
        pdf.set_xy(doc.margin + 2.0, y)
        pdf.cell(w - 4.0, doc.meta_h, doc.meta, align="L")

    def _table_header(self) -> float:
        doc, pdf = self.doc, self.pdf
        profile = self._profile()
        is_color = self._is_color()
        y = doc.margin + doc.title_h + doc.meta_h + 1.0
        w = doc.page_width - 2 * doc.margin

        if profile == "editorial":
            # Bento Editorial: fondo tonal muy tenue + línea base negra sólida 0.7mm + marcas de columna.
            pdf.set_fill_color(*((248, 245, 242) if is_color else (246, 246, 248)))
            pdf.rect(doc.margin, y, w, doc.header_h, style="F")
            pdf.set_draw_color(*BLACK)
            pdf.set_line_width(0.7)
            pdf.line(doc.margin, y + doc.header_h, doc.margin + w, y + doc.header_h)
            header_text_color = TEXT_COLOR
        elif profile == "tactico":
            pdf.set_fill_color(*((203, 213, 225) if is_color else TACTICAL_HEADER_FILL))
            pdf.set_draw_color(*(COLOR_TACTICAL_DARK if is_color else CHECKBOX_COLOR))
            pdf.set_line_width(0.45)
            pdf.rect(doc.margin, y, w, doc.header_h, style="FD")
            header_text_color = TEXT_COLOR
        else:
            fill_map = COLOR_HEADER_FILLS if is_color else HEADER_FILLS
            fill = fill_map.get(doc.fmt.header_fill)
            if fill is not None:
                pdf.set_fill_color(*fill)
            pdf.set_draw_color(*BORDER_COLOR)
            pdf.set_line_width(0.3)
            pdf.rect(
                doc.margin,
                y,
                w,
                doc.header_h,
                style="FD" if fill else "D",
                round_corners=True,
                corner_radius=1.8,
            )
            header_text_color = (24, 24, 28)

        self._set_font("B", max(7.0, doc.body_size * 0.9))
        self._set_text_color(header_text_color)
        x = doc.margin
        margin = pdf.c_margin
        for index, column in enumerate(doc.columns):
            if profile == "tactico" and index > 0:
                pdf.set_draw_color(*TACTICAL_GRID_COLOR)
                pdf.set_line_width(0.25)
                pdf.line(x, y, x, y + doc.header_h)
            elif profile == "editorial" and index > 0:
                pdf.set_draw_color(*BORDER_COLOR)
                pdf.set_line_width(0.25)
                pdf.line(x, y + doc.header_h - 2.0, x, y + doc.header_h)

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
        if not raw_text.strip():
            return
        val = _parse_stock_int(raw_text)
        pdf = self.pdf
        profile = self._profile()

        if profile == "editorial":
            # Tipografía limpia suiza sin píldoras redondeadas; marcador geométrico si <= 5.
            is_color = self._is_color()
            size = min(cell.lines[0].size, 9.5)
            marker_w = 2.6 if val <= 5 else 0.0
            max_w = max(2.0, width - 2 * pdf.c_margin - marker_w - 0.8)
            while size > 6.0:
                self._set_font("B", size)
                if pdf.get_string_width(raw_text) <= max_w:
                    break
                size = round(size - 0.5, 2)
            self._set_font("B", max(size, 6.0))
            tw = pdf.get_string_width(raw_text)
            tx = x + width - pdf.c_margin - tw - 0.6
            cy = y + height / 2.0
            if val == 0:
                num_color = (60, 60, 64)
            elif is_color and val <= 1:
                num_color = COLOR_EDITORIAL_ACCENT
            else:
                num_color = TEXT_COLOR
            self._set_text_color(num_color)
            pdf.text(tx, cy + 0.3 * pdf.font_size, raw_text)

            if val <= 5:
                mx = tx - 2.4
                if val == 1:
                    pdf.set_fill_color(*(COLOR_EDITORIAL_ACCENT if is_color else BLACK))
                    pdf.polygon(
                        [(mx, cy + 0.75), (mx + 0.8, cy - 0.75), (mx + 1.6, cy + 0.75)],
                        style="F",
                    )
                elif val == 0:
                    pdf.set_draw_color(95, 95, 100)
                    pdf.set_line_width(0.25)
                    pdf.polygon(
                        [(mx, cy + 0.75), (mx + 0.8, cy - 0.75), (mx + 1.6, cy + 0.75)],
                        style="D",
                    )
                else:
                    pdf.set_fill_color(*(COLOR_TACTICAL_WARN if is_color else META_COLOR))
                    pdf.rect(
                        mx + 0.2,
                        cy - 0.6,
                        1.2,
                        1.2,
                        style="F",
                        round_corners=True,
                        corner_radius=0.6,
                    )
            return

        # Nórdico y Táctico: doble codificación forma + contraste (en B/N o color).
        is_color = self._is_color()
        target_size = min(cell.lines[0].size, 9.0 if profile == "tactico" else 8.5)
        size = target_size
        max_badge_w = max(4.0, width - 1.6)
        while size > 6.0:
            self._set_font("B", size)
            if pdf.get_string_width(raw_text) + 2.0 <= max_badge_w:
                break
            size = round(size - 0.5, 2)
        self._set_font("B", max(size, 6.0))
        tw = pdf.get_string_width(raw_text)

        badge_w = min(max_badge_w, max(min(width - 2.0, 15.0), tw + 2.4))
        badge_h = min(height - 1.2, 4.4)
        bx = x + width - badge_w - 1.0
        by = y + (height - badge_h) / 2.0
        rounded = profile == "nordico"
        radius = 1.8 if rounded else 0.0

        if is_color:
            if val == 0:
                pdf.set_fill_color(242, 242, 247)
                pdf.set_draw_color(142, 142, 147)
                pdf.set_line_width(0.25)
                pdf.rect(bx, by, badge_w, badge_h, style="FD", round_corners=rounded, corner_radius=radius)
                self._set_text_color((99, 99, 102))
            elif val == 1:
                pdf.set_fill_color(255, 235, 235)
                pdf.set_draw_color(215, 0, 21)
                pdf.set_line_width(0.35)
                pdf.rect(bx, by, badge_w, badge_h, style="FD", round_corners=rounded, corner_radius=radius)
                self._set_text_color((215, 0, 21))
            elif val <= 5:
                pdf.set_fill_color(255, 244, 229)
                pdf.set_draw_color(201, 59, 0)
                pdf.set_line_width(0.3)
                pdf.rect(bx, by, badge_w, badge_h, style="FD", round_corners=rounded, corner_radius=radius)
                self._set_text_color((201, 59, 0))
            else:
                pdf.set_fill_color(235, 248, 238)
                pdf.rect(bx, by, badge_w, badge_h, style="F", round_corners=rounded, corner_radius=radius)
                self._set_text_color((36, 138, 61))
        elif val == 0:
            pdf.set_draw_color(95, 95, 100)
            pdf.set_line_width(0.25)
            pdf.set_dash_pattern(dash=0.8, gap=0.6)
            pdf.rect(bx, by, badge_w, badge_h, style="D", round_corners=rounded, corner_radius=radius)
            pdf.set_dash_pattern()
            self._set_text_color((60, 60, 64))
        elif val == 1:
            pdf.set_fill_color(*BLACK)
            pdf.rect(bx, by, badge_w, badge_h, style="F", round_corners=rounded, corner_radius=radius)
            self._set_text_color(WHITE)
        elif val <= 5:
            pdf.set_fill_color(226, 226, 230)
            pdf.set_draw_color(28, 28, 32)
            pdf.set_line_width(0.4)
            pdf.rect(bx, by, badge_w, badge_h, style="FD", round_corners=rounded, corner_radius=radius)
            self._set_text_color(TEXT_COLOR)
        else:
            self._set_text_color(BLACK)

        pdf.text(bx + (badge_w - tw) / 2.0, by + badge_h / 2.0 + 0.3 * pdf.font_size, raw_text)

    def _checkbox(self, x: float, y: float, width: float, height: float) -> None:
        pdf = self.pdf
        size = min(3.4, max(2.0, width - 1.6), max(2.0, height - 0.8))
        cx = x + (width - size) / 2.0
        cy = y + (height - size) / 2.0
        pdf.set_fill_color(*WHITE)
        pdf.set_draw_color(*CHECKBOX_COLOR)
        pdf.set_line_width(0.35)
        pdf.rect(cx, cy, size, size, style="FD")

    def _is_data_row(self, row) -> bool:
        return any(
            column.key in ("plu", "descripcion", "disponible", "precio")
            and cell.lines
            and any(line.text.strip() for line in cell.lines)
            for column, cell in zip(self.doc.columns, row.cells)
        )

    def _row_stock(self, row) -> int | None:
        for column, cell in zip(self.doc.columns, row.cells):
            if column.key == "disponible" and cell.lines:
                text = cell.lines[0].text.strip()
                if text:
                    return _parse_stock_int(text)
        return None

    def _barcode(
        self,
        cell,
        x: float,
        y: float,
        width: float,
        height: float = BARCODE_HEIGHT,
    ) -> None:
        """Dibuja el EAN-13 centrado, con 0,5 mm de aire sobre las barras."""
        available = width - 2 * CELL_PADDING
        module = min(0.33, available / 115.0)
        block = 115 * module
        left = x + (width - block) / 2
        pdf = self.pdf
        pdf.set_fill_color(0, 0, 0)
        for bx, by, bw, bh in _barcode_rects(cell.barcode, left, y, module, height):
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
        profile = self._profile()
        width = doc.page_width - 2 * doc.margin
        if row.zebra:
            pdf.set_fill_color(*ZEBRA_FILL)
            pdf.rect(doc.margin, y, width, row.height, style="F")

        is_data_row = self._is_data_row(row)
        barcode_h = getattr(doc, "barcode_height", BARCODE_HEIGHT)
        x = doc.margin
        for column, cell in zip(doc.columns, row.cells):
            if column.key == "disponible" and cell.lines:
                self._stock_badge(x, y, column.width, row.height, cell)
            elif column.key == "conteo":
                if is_data_row:
                    self._checkbox(x, y, column.width, row.height)
            elif cell.barcode:
                text_block = sum(_mm(line.size) * LINE_FACTOR for line in cell.lines)
                total_block = barcode_h + BARCODE_GAP + text_block
                top_pad = max(0.3, (row.height - total_block) / 2.0)
                bar_y = y + top_pad
                text_y = bar_y + barcode_h + BARCODE_GAP
                if profile == "tactico":
                    self._draw_corner_ticks(
                        x + 0.9,
                        y + 0.5,
                        column.width - 1.8,
                        row.height - 1.0,
                        tick=1.4,
                        color=COLOR_TACTICAL_DARK if self._is_color() else CHECKBOX_COLOR,
                        line_w=0.3,
                    )
                self._barcode(cell, x, bar_y, column.width, barcode_h)
                self._cell_text(x, text_y, column.width, max(0.0, row.height - (text_y - y)), cell)
            else:
                self._cell_text(x, y, column.width, row.height, cell)

            if doc.fmt.cell_border != "ninguno":
                self._borders(x, y, column.width, row.height, doc.fmt.cell_border)
            elif profile == "tactico":
                pdf.set_draw_color(*TACTICAL_GRID_COLOR)
                pdf.set_line_width(0.25)
                pdf.rect(x, y, column.width, row.height, style="D")
            x += column.width

        if profile == "editorial" and doc.fmt.cell_border == "ninguno":
            pdf.set_draw_color(*EDITORIAL_ROW_RULE)
            pdf.set_line_width(0.2)
            pdf.line(doc.margin, y + row.height, doc.margin + width, y + row.height)

        if profile == "tactico" and is_data_row:
            stock = self._row_stock(row)
            if stock is not None:
                if self._is_color():
                    if stock <= 1:
                        stripe_w, stripe_color = 1.8, COLOR_TACTICAL_RED
                    elif stock <= 5:
                        stripe_w, stripe_color = 1.4, COLOR_TACTICAL_WARN
                    else:
                        stripe_w, stripe_color = 1.0, COLOR_TACTICAL_OK
                    pdf.set_fill_color(*stripe_color)
                    pdf.rect(doc.margin, y, stripe_w, row.height, style="F")
                elif stock <= 5:
                    if stock <= 1:
                        stripe_w, stripe_color = 1.8, BLACK
                    else:
                        stripe_w, stripe_color = 1.2, (110, 110, 115)
                    pdf.set_fill_color(*stripe_color)
                    pdf.rect(doc.margin, y, stripe_w, row.height, style="F")

        return y + row.height

    def _table_border(self, top: float, bottom: float) -> None:
        doc = self.doc
        profile = self._profile()
        style = doc.fmt.table_border
        pdf = self.pdf
        w = doc.page_width - 2 * doc.margin
        h = bottom - top
        if style == "ninguno":
            if profile == "nordico" and doc.fmt.cell_border == "ninguno":
                # Línea fina bajo la cabecera para separar los títulos de la tabla.
                pdf.set_draw_color(*BORDER_COLOR)
                pdf.set_line_width(0.25)
                pdf.line(doc.margin, top, doc.page_width - doc.margin, top)
            return
        pdf.set_draw_color(*BORDER_COLOR)
        pdf.set_line_width(BORDER_WIDTHS.get(style, 0.2))
        if style == "punteado":
            pdf.set_dash_pattern(dash=0.8, gap=0.6)
        rounded = profile == "nordico"
        pdf.rect(doc.margin, top, w, h, style="D", round_corners=rounded, corner_radius=2.0 if rounded else 0.0)
        if style == "punteado":
            pdf.set_dash_pattern()
        if profile == "editorial":
            pdf.set_draw_color(*BLACK)
            pdf.set_line_width(0.65)
            pdf.line(doc.margin, top, doc.margin + w, top)

    def _footer(self, page_number: int) -> None:
        doc, pdf = self.doc, self.pdf
        profile = self._profile()
        is_color = self._is_color()
        y = doc.page_height - doc.margin - doc.footer_h
        w = doc.page_width - 2 * doc.margin
        if profile == "editorial":
            pdf.set_draw_color(*(COLOR_EDITORIAL_ACCENT if is_color else BLACK))
            pdf.set_line_width(0.35)
            pdf.line(doc.margin, y - 0.5, doc.margin + w, y - 0.5)
            self._set_font("", doc.meta_size)
            self._set_text_color(META_COLOR)
            pdf.set_xy(doc.margin + 1, y)
            pdf.cell(w - 2, doc.footer_h, f"{doc.footer_left} · ■ Crítico · ▲ Bajo · ○ Agotado", align="L")
            self._set_font("B", doc.meta_size)
            self._set_text_color(TEXT_COLOR)
            pdf.set_xy(doc.margin + 1, y)
            pdf.cell(w - 2, doc.footer_h, f"Página {page_number} de {{nb}}", align="R")
            return

        if profile == "tactico":
            pdf.set_draw_color(*(COLOR_TACTICAL_DARK if is_color else BLACK))
            pdf.set_line_width(0.35)
            pdf.line(doc.margin, y - 0.4, doc.margin + w, y - 0.4)
            self._set_font("B", max(7.0, doc.meta_size - 0.4))
            self._set_text_color(TEXT_COLOR)
            pdf.set_xy(doc.margin + 1, y)
            mode_tag = "COLOR" if is_color else "B/N"
            pdf.cell(w - 30, doc.footer_h, f"HUD // {mode_tag} // {doc.footer_left}", align="L")
            pill_bg = COLOR_TACTICAL_DARK if is_color else BLACK
            pdf.set_fill_color(*pill_bg)
            pdf.rect(doc.margin + w - 27, y + 0.6, 27, doc.footer_h - 1.2, style="F")
            self._set_text_color(WHITE)
            pdf.set_xy(doc.margin + w - 27, y + 0.4)
            pdf.cell(27, doc.footer_h - 0.8, f"Página {page_number} de {{nb}}", align="C")
            return

        self._set_font("", doc.meta_size)
        self._set_text_color(META_COLOR)
        pdf.set_xy(doc.margin + 1, y)
        pdf.cell(w - 2, doc.footer_h, doc.footer_left, align="L")
        pdf.set_xy(doc.margin + 1, y)
        pdf.cell(w - 2, doc.footer_h, f"Página {page_number} de {{nb}}", align="R")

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

        import os
        from tempfile import NamedTemporaryFile

        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path: Path | None = None
        try:
            with NamedTemporaryFile(
                dir=path.parent,
                prefix=f".{path.stem}-",
                suffix=".pdf.tmp",
                delete=False,
            ) as handle:
                tmp_path = Path(handle.name)
            pdf.output(str(tmp_path))
            os.replace(tmp_path, path)
        except BaseException:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)
            raise
        return path


def write_pdf(document: Document, path: Path) -> Path:
    """Escribe el documento y devuelve la ruta del PDF generado."""
    return _Writer(document).write(Path(path))
