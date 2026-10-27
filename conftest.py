import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from stocky.models import StockReport, StockRow  # noqa: E402


@pytest.fixture(autouse=True)
def config_aislada(tmp_path, monkeypatch):
    """Evita que los tests lean o escriban la configuración real del usuario."""
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))


@pytest.fixture(autouse=True)
def temp_aislado(tmp_path_factory, monkeypatch):
    """Los temporales de la app no deben tocar el %TEMP% real."""
    import tempfile

    base = tmp_path_factory.mktemp("sistema-temp")
    monkeypatch.setattr(tempfile, "tempdir", str(base))


@pytest.fixture(scope="session")
def root():
    import tkinter as tk

    window = tk.Tk()
    window.withdraw()
    try:
        yield window
    finally:
        window.destroy()


@pytest.fixture
def app_root(root):
    import tkinter as tk

    window = tk.Toplevel(root)
    window.withdraw()
    try:
        yield window
    finally:
        try:
            window.destroy()
        except tk.TclError:
            pass


def _pdf_fixture(report: StockReport, path: Path) -> Path:
    from stocky.layout import build_document
    from stocky.pdfgen import write_pdf
    from stocky.presets import Formato

    document = build_document(report, 9, Formato())
    assert document is not None
    return write_pdf(document, path)


def _rows(quantity: int) -> list[StockRow]:
    return [
        StockRow(9, "X", f"{i:08d}", f"0020{i:010d}", f"ITEM {i}", 1, 1, 1, 1, 100, 0)
        for i in range(quantity)
    ]



def _row(area: int, desc: str, disponible: int, plu: str, barcode: str, precio: int = 1000, alt=None) -> StockRow:
    return StockRow(
        area=area,
        rubro="7881 MEDIANA",
        plu=plu,
        barcode=barcode,
        desc=desc,
        un_emp=disponible,
        un_despa=disponible,
        existencia=disponible,
        disponible=disponible,
        precio=precio,
        costo=0,
        alt_barcodes=list(alt or []),
    )


@pytest.fixture
def report_mini() -> StockReport:
    rows = [
        _row(9, "GAMMA", 2, "00003456", "00200000003456", 1500),
        _row(9, "ALFA", 1, "00001234", "00200026726766", 59990, ["07501068898989"]),
        _row(9, "BETA", 1, "00002345", "00200026726799", 37990),
        _row(9, "ZETA", 0, "00007890", "00200000007890"),
        _row(8, "DELTA", 0, "00009999", "00200000009999"),
    ]
    return StockReport(dependencia="10 MAIPU", fecha="17/06/2026", hora="10:06:36", rows=rows)


@pytest.fixture
def xlsx_mini(report_mini, tmp_path) -> Path:
    from stocky.export import build_workbook, rows_for
    from stocky.presets import Formato

    workbook = build_workbook(rows_for(report_mini, 9), 9, report_mini, Formato())
    path = tmp_path / "mini.xlsx"
    workbook.save(path)
    return path


@pytest.fixture
def pdf_mini(report_mini, tmp_path) -> Path:
    return _pdf_fixture(report_mini, tmp_path / "mini.pdf")


@pytest.fixture
def pdf_300(tmp_path) -> Path:
    report = StockReport(
        dependencia="10 MAIPU",
        fecha="17/06/2026",
        hora="10:06:36",
        rows=_rows(300),
    )
    return _pdf_fixture(report, tmp_path / "p300.pdf")


@pytest.fixture
def pdf_1200(tmp_path) -> Path:
    report = StockReport(
        dependencia="10 MAIPU",
        fecha="17/06/2026",
        hora="10:06:36",
        rows=_rows(1200),
    )
    return _pdf_fixture(report, tmp_path / "p1200.pdf")
