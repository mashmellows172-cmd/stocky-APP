import pypdfium2 as pdfium
import pytest

import stocky.printing as printing
from stocky.printing import PrintError, print_pdf


def _page_count(path) -> int:
    document = pdfium.PdfDocument(str(path))
    try:
        return len(document)
    finally:
        document.close()


class FakeDc:
    def __init__(self, calls: list[str]) -> None:
        self.calls = calls

    def SetMapMode(self, mode):
        self.calls.append("mapmode")

    def StartDoc(self, name):
        self.calls.append("startdoc")

    def StartPage(self):
        self.calls.append("startpage")

    def EndPage(self):
        self.calls.append("endpage")

    def EndDoc(self):
        self.calls.append("enddoc")

    def AbortDoc(self):
        self.calls.append("abortdoc")

    def DeleteDC(self):
        pass


def test_imprime_todas_las_paginas(pdf_300, monkeypatch):
    llamadas: list[str] = []
    fake = FakeDc(llamadas)
    monkeypatch.setattr(printing, "_printer_dc", lambda name: fake)
    monkeypatch.setattr(printing, "_send_page", lambda dc, img: llamadas.append("page"))
    total = _page_count(pdf_300)
    assert print_pdf(pdf_300) == total
    assert llamadas.count("page") == total and llamadas[-1] == "enddoc"


def test_sin_impresora_lanza_error_controlado(pdf_mini, monkeypatch):
    def boom(_):
        raise OSError("no hay impresora")

    monkeypatch.setattr(printing, "_printer_dc", boom)
    with pytest.raises(PrintError, match="impresora"):
        print_pdf(pdf_mini)


def test_pdf_inexistente_no_abre_dc(tmp_path, monkeypatch):
    def boom(_):
        raise AssertionError("no debe abrir la impresora")

    monkeypatch.setattr(printing, "_printer_dc", boom)
    with pytest.raises(PrintError, match="no existe"):
        print_pdf(tmp_path / "nada.pdf")
