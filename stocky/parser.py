"""Parser del reporte "LISTADO DE EXISTENCIAS" del SAI.

Acepta tres entradas y las detecta solo: el histórico con campos separados por
``|`` en texto (``.csv``, CP1252 o UTF-8), el mismo formato dentro de Excel y
el reporte en columnas. En todos los casos produce el mismo ``StockReport``.
"""

from __future__ import annotations

import re
from itertools import chain, islice
from pathlib import Path
from typing import Iterable, Sequence

import openpyxl

from .models import StockReport, StockRow

_NUMBER = re.compile(r"-?\d+")
FIELDS = 12  # separadores "|" por línea; 13 campos al partir
_TEXT_SUFFIXES = (".csv", ".txt", ".tsv")
_HEADER_MARKERS = (
    "NIVEL DE AGREGACION",
    "DESCRIPCION PRODUCTO",
    "UN. EMP",
    "E X I S T E N C I A S",
)


class ParseError(Exception):
    """El archivo no parece un listado de existencias utilizable."""


def _last_int(text: str) -> int:
    if not text:
        return 0
    if text.isascii() and (
        text.isdigit() or (len(text) > 1 and text[0] == "-" and text[1:].isdigit())
    ):
        return int(text)
    found = _NUMBER.findall(text)
    return int(found[-1]) if found else 0


def _is_digits(text: str) -> bool:
    return bool(text) and text.isdigit()


def _split(line: str) -> list[str] | None:
    if "|" not in line:
        return None
    parts = line.split("|")
    if len(parts) != FIELDS + 1:
        return None
    return [part.strip() for part in parts]


def _is_item(fields: list[str]) -> bool:
    return _is_digits(fields[1]) and _is_digits(fields[3])


def _is_continuation(fields: list[str]) -> bool:
    return not fields[1] and not fields[3] and _is_digits(fields[4])


def _item(fields: list[str]) -> StockRow:
    return StockRow(
        area=int(fields[1]),
        rubro=fields[2],
        plu=fields[3],
        barcode=fields[4],
        desc=fields[5],
        un_emp=_last_int(fields[6]),
        un_despa=_last_int(fields[7]),
        existencia=_last_int(fields[8]),
        disponible=_last_int(fields[9]),
        precio=_last_int(fields[10]),
        costo=_last_int(fields[11]),
    )


def _is_header_line(line: str) -> bool:
    if not line.strip().strip("|- "):
        return True
    if "--------" in line:
        return True
    return (
        "NIVEL DE AGREGACION" in line
        or "DESCRIPCION PRODUCTO" in line
        or "UN. EMP" in line
        or "E X I S T E N C I A S" in line
    )


_FECHA = re.compile(r"^\s*FECHA\s*:\s*(\d{2}/\d{2}/\d{4})")
_HORA = re.compile(r"^\s*HORA\s*:\s*(\d{1,2}:\d{2}:\d{2})")
_DEPENDENCIA = re.compile(r"^\s*DEPENDENCIA\s*:\s*(.+?)\s*$")


def _read_metadata(line: str, report: StockReport) -> None:
    if not report.fecha and (match := _FECHA.match(line)):
        report.fecha = match.group(1)
    elif not report.hora and (match := _HORA.match(line)):
        report.hora = match.group(1)
    elif not report.dependencia and (match := _DEPENDENCIA.match(line)):
        report.dependencia = match.group(1)


def _dedupe(rows: list[StockRow]) -> tuple[list[StockRow], int]:
    """Fusiona PLU repetidos; devuelve las filas únicas y los conflictos."""
    kept: dict[tuple[int, str], StockRow] = {}
    unique: list[StockRow] = []
    conflicts = 0
    for row in rows:
        key = (row.area, row.plu)
        previous = kept.get(key)
        if previous is None:
            kept[key] = row
            unique.append(row)
            continue
        same_data = (previous.desc, previous.disponible, previous.precio, previous.costo) == (
            row.desc,
            row.disponible,
            row.precio,
            row.costo,
        )
        if not same_data:
            conflicts += 1
            continue
        known = {previous.barcode, *previous.alt_barcodes}
        for code in (row.barcode, *row.alt_barcodes):
            if code and code not in known:
                previous.alt_barcodes.append(code)
                known.add(code)
    return unique, conflicts


def _looks_like_table(rows: Iterable[Sequence[object]]) -> bool:
    """Detecta el reporte en columnas por su fila de encabezado."""
    for row in rows:
        cells = {str(value).strip() for value in row if value is not None}
        if "PLU" in cells and any(cell.startswith("DESCRIPCION PRODUCTO") for cell in cells):
            return True
    return False


def _is_table_row(area: str, plu: str, barcode: str, desc: str) -> bool:
    return area.isdigit() and 5 <= len(plu) <= 8 and plu.isdigit() and bool(barcode) and bool(desc)


def _map_table_columns(row: Sequence[object]) -> dict[str, int] | None:
    """Mapea índices de columnas desde la fila de encabezado si están presentes."""
    mapping: dict[str, int] = {}
    for idx, value in enumerate(row):
        if value is None:
            continue
        cell = str(value).strip().upper()
        if not cell:
            continue
        if cell in ("AREA", "ÁREA"):
            mapping.setdefault("area", idx)
        elif cell == "RUBRO":
            mapping.setdefault("rubro", idx)
        elif cell == "PLU":
            mapping.setdefault("plu", idx)
        elif cell in ("CODIGO", "CÓDIGO", "COD. BARRA", "BARCODE"):
            mapping.setdefault("barcode", idx)
        elif cell.startswith("DESCRIPCION PRODUCTO") or cell in ("DESCRIPCION", "DESCRIPCIÓN"):
            mapping.setdefault("desc", idx)
        elif cell in ("DISPONIBLE", "STOCK"):
            mapping.setdefault("disponible", idx)
        elif cell == "PRECIO":
            mapping.setdefault("precio", idx)
    if "plu" in mapping and "desc" in mapping:
        return mapping
    return None


def parse_table_rows(rows: Iterable[Sequence[object]]) -> StockReport:
    """Lee una hoja en columnas usando encabezados dinámicos o posiciones estándar."""
    report = StockReport()
    append_row = report.rows.append
    meta_done = False
    col_map: dict[str, int] | None = None

    def _cell(raw_row: Sequence[object], key: str, default_idx: int) -> str:
        idx = col_map.get(key, default_idx) if col_map is not None else default_idx
        if idx < 0 or idx >= len(raw_row) or raw_row[idx] is None:
            return ""
        return str(raw_row[idx]).strip()

    for raw in rows:
        detected = _map_table_columns(raw)
        if detected is not None:
            col_map = detected
            continue
        if not meta_done:
            values = ["" if value is None else str(value).strip() for value in raw]
            _read_metadata("".join(values), report)
            meta_done = bool(report.fecha and report.hora and report.dependencia)
        area = _cell(raw, "area", 1)
        rubro = _cell(raw, "rubro", 2)
        plu = _cell(raw, "plu", 3)
        barcode = _cell(raw, "barcode", 4)
        desc = _cell(raw, "desc", 5)
        if not _is_table_row(area, plu, barcode, desc):
            continue
        disponible = _cell(raw, "disponible", 6)
        precio = _cell(raw, "precio", 7)
        append_row(
            StockRow(
                area=int(area),
                rubro=rubro,
                plu=plu,
                barcode=barcode,
                desc=desc,
                un_emp=0,
                un_despa=0,
                existencia=0,
                disponible=_last_int(disponible),
                precio=_last_int(precio),
                costo=0,
            )
        )
    report.rows, report.conflicts = _dedupe(report.rows)
    if not report.rows:
        raise ParseError("El reporte no trae ítems")
    return report


def parse_rows(lines: Iterable[str]) -> StockReport:
    report = StockReport()
    rows = report.rows
    meta_done = False
    for line in lines:
        if "|" not in line:
            if not meta_done:
                _read_metadata(line, report)
                meta_done = bool(report.fecha and report.hora and report.dependencia)
            continue
        if _is_header_line(line):
            continue
        parts = line.split("|")
        if len(parts) != FIELDS + 1:
            # Línea con pipes que no tiene la forma esperada: no se pierde en
            # silencio, se cuenta como desconocida.
            report.unknown_lines += 1
            continue
        fields = [part.strip() for part in parts]
        if _is_item(fields):
            rows.append(_item(fields))
        elif _is_continuation(fields):
            if rows:
                row = rows[-1]
                code = fields[4]
                if code and code != row.barcode and code not in row.alt_barcodes:
                    row.alt_barcodes.append(code)
            else:
                report.unknown_lines += 1
        else:
            report.unknown_lines += 1
    report.rows, report.conflicts = _dedupe(rows)
    if not report.rows:
        raise ParseError("El reporte no trae ítems")
    return report


def _decode_text(raw: bytes) -> str:
    """El SAI exporta en CP1252, pero también aceptamos UTF-8 con BOM."""
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")  # pragma: no cover - latin-1 nunca falla


def read_report(path: Path) -> StockReport:
    path = Path(path)
    if path.suffix.lower() in _TEXT_SUFFIXES:
        text = _decode_text(path.read_bytes())
        if "|" not in text:
            raise ParseError("Formato no soportado: no parece un Listado de existencias")
        report = parse_rows(text.splitlines())
        report.source = path
        return report

    workbook = openpyxl.load_workbook(path, data_only=True, read_only=True)
    try:
        sheet = workbook.active
        rows = sheet.iter_rows(values_only=True)
        probe = list(islice(rows, 60))

        if _looks_like_table(probe):
            report = parse_table_rows(chain(probe, rows))
        else:
            saw_pipe = False

            def lines():
                nonlocal saw_pipe
                for row in chain(probe, rows):
                    cells = [str(cell) for cell in row if cell is not None]
                    if not cells:
                        continue
                    line = "".join(cells)
                    saw_pipe = saw_pipe or "|" in line
                    yield line

            try:
                report = parse_rows(lines())
            except ParseError:
                if not saw_pipe:
                    raise ParseError(
                        "Formato no soportado: no parece un Listado de existencias"
                    ) from None
                raise
    finally:
        workbook.close()

    report.source = path
    return report
