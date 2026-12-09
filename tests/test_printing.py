import pypdfium2 as pdfium
import pytest
import win32con

import stocky.printing as printing
from stocky.printing import (
    PrintError,
    PrintSettings,
    _fit_rect,
    ask_print_settings,
    print_pdf,
)


def _page_count(path) -> int:
    document = pdfium.PdfDocument(str(path))
    try:
        return len(document)
    finally:
        document.close()


class FakeDc:
    def __init__(self, calls: list[str]) -> None:
        self.calls = calls
        self.deleted = 0

    def SetMapMode(self, mode):
        self.calls.append("mapmode")

    def GetDeviceCaps(self, cap):
        return {win32con.HORZRES: 2480, win32con.VERTRES: 3508}.get(cap, 0)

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
        self.deleted += 1


def test_imprime_todas_las_paginas(pdf_300, monkeypatch):
    llamadas: list[str] = []
    fake = FakeDc(llamadas)
    monkeypatch.setattr(printing, "_printer_dc", lambda name, landscape=False: fake)
    monkeypatch.setattr(printing, "_send_page", lambda dc, img, rect=None: llamadas.append("page"))
    total = _page_count(pdf_300)
    assert print_pdf(pdf_300) == total
    assert llamadas.count("page") == total and llamadas[-1] == "enddoc"


def test_sin_impresora_lanza_error_controlado(pdf_mini, monkeypatch):
    def boom(_name, landscape=False):
        raise OSError("no hay impresora")

    monkeypatch.setattr(printing, "_printer_dc", boom)
    with pytest.raises(PrintError, match="impresora"):
        print_pdf(pdf_mini)


def test_pdf_inexistente_no_abre_dc(tmp_path, monkeypatch):
    def boom(_name, landscape=False):
        raise AssertionError("no debe abrir la impresora")

    monkeypatch.setattr(printing, "_printer_dc", boom)
    with pytest.raises(PrintError, match="no existe"):
        print_pdf(tmp_path / "nada.pdf")

def _dialogo(monkeypatch, **campos):
    resultado = printing._DialogResult(**campos)
    monkeypatch.setattr(printing, "_print_dlg", lambda owner, pages: resultado)


def test_dialogo_cancelado_no_devuelve_configuracion(monkeypatch):
    monkeypatch.setattr(printing, "_print_dlg", lambda owner, pages: None)
    assert ask_print_settings(4) is None


def test_dialogo_todas_las_paginas(monkeypatch):
    _dialogo(monkeypatch, hdc=77, first_page=1, last_page=4, copies=1, use_range=False)
    ajustes = ask_print_settings(4)
    assert (ajustes.hdc, ajustes.first_page, ajustes.last_page) == (77, 1, 4)


def test_dialogo_usa_rango_elegido(monkeypatch):
    _dialogo(monkeypatch, hdc=77, first_page=2, last_page=3, copies=2, use_range=True)
    ajustes = ask_print_settings(4)
    assert (ajustes.first_page, ajustes.last_page, ajustes.copies) == (2, 3, 2)


def test_dialogo_recorta_rango_invalido(monkeypatch):
    _dialogo(monkeypatch, hdc=77, first_page=0, last_page=99, copies=0, use_range=True)
    ajustes = ask_print_settings(4)
    assert (ajustes.first_page, ajustes.last_page, ajustes.copies) == (1, 4, 1)


def test_dialogo_sin_dc_lanza_error_controlado(monkeypatch):
    _dialogo(monkeypatch, hdc=0, first_page=1, last_page=1, copies=1, use_range=False)
    with pytest.raises(PrintError, match="impresora"):
        ask_print_settings(4)


def test_error_del_dialogo_se_explica_en_espanol():
    assert "predeterminada" in printing._dialog_error(0x1008)
    assert "controlador" in printing._dialog_error(0x1004)
    assert "0x" not in printing._dialog_error(0x1234)


def test_impresion_usa_rango_y_libera_dc(pdf_300, monkeypatch):
    llamadas: list[str] = []
    fake = FakeDc(llamadas)
    monkeypatch.setattr(printing, "_dc_from_hdc", lambda hdc: fake)
    monkeypatch.setattr(printing, "_send_page", lambda dc, img, rect=None: llamadas.append("page"))
    ajustes = PrintSettings(hdc=99, first_page=2, last_page=3, copies=1)
    assert print_pdf(pdf_300, settings=ajustes) == 2
    assert llamadas.count("page") == 2 and llamadas[-1] == "enddoc"
    assert fake.deleted == 1 and ajustes.hdc == 0


def test_error_al_imprimir_libera_dc(pdf_mini, monkeypatch):
    fake = FakeDc([])
    monkeypatch.setattr(printing, "_dc_from_hdc", lambda hdc: fake)

    def boom(dc, img, rect=None):
        raise OSError("atasco")

    monkeypatch.setattr(printing, "_send_page", boom)
    ajustes = PrintSettings(hdc=99, first_page=1, last_page=1, copies=1)
    with pytest.raises(PrintError, match="atasco"):
        print_pdf(pdf_mini, settings=ajustes)
    assert fake.deleted == 1 and ajustes.hdc == 0


def test_ajuste_centrado_al_papel():
    assert _fit_rect(2000, 1000, 1000, 1000) == (500, 0, 1500, 1000)


def test_ajuste_sin_cambio_si_coincide():
    assert _fit_rect(2480, 3508, 2480, 3508) == (0, 0, 2480, 3508)


def test_ajuste_con_papel_invalido_no_escala():
    assert _fit_rect(0, 0, 100, 200) == (0, 0, 100, 200)


def test_ajuste_usa_el_ancho_como_limite():
    assert _fit_rect(1000, 2000, 4000, 1000) == (0, 875, 1000, 1125)

def test_copias_compaginadas_repiten_cada_pagina(pdf_mini, monkeypatch):
    llamadas: list[str] = []
    fake = FakeDc(llamadas)
    monkeypatch.setattr(printing, "_printer_dc", lambda name, landscape=False: fake)
    monkeypatch.setattr(printing, "_send_page", lambda dc, img, rect=None: llamadas.append("page"))
    total = _page_count(pdf_mini)
    assert print_pdf(pdf_mini, copies=2) == total * 2
    assert llamadas.count("page") == total * 2
    assert llamadas.count("startdoc") == 1


def test_copias_reutiliza_renderizado_con_tres_copias(pdf_300, monkeypatch):
    llamadas: list[str] = []
    rendered_indices: list[int] = []
    sent_count = 0
    fake = FakeDc(llamadas)
    orig_render = printing._render_page

    def spy_render(document, index: int, scale: float):
        rendered_indices.append(index)
        return orig_render(document, index, scale)

    def spy_send(dc, img, rect=None):
        nonlocal sent_count
        sent_count += 1
        llamadas.append("page")

    monkeypatch.setattr(printing, "_printer_dc", lambda name, landscape=False: fake)
    monkeypatch.setattr(printing, "_render_page", spy_render)
    monkeypatch.setattr(printing, "_send_page", spy_send)

    total = _page_count(pdf_300)
    assert total <= printing._MAX_CACHED_PAGES
    assert print_pdf(pdf_300, copies=3) == total * 3
    assert rendered_indices == list(range(total))
    assert sent_count == total * 3
    assert llamadas.count("startdoc") == 1
    assert llamadas[-1] == "enddoc"


def test_orientacion_horizontal_se_pasa_al_dc(report_mini, tmp_path, monkeypatch):
    from stocky.layout import build_document
    from stocky.pdfgen import write_pdf
    from stocky.presets import Formato

    doc = build_document(report_mini, 9, Formato(orientation="horizontal"))
    pdf = write_pdf(doc, tmp_path / "h.pdf")
    visto: dict[str, bool] = {}
    fake = FakeDc([])

    def fake_dc(name, landscape=False):
        visto["landscape"] = landscape
        return fake

    monkeypatch.setattr(printing, "_printer_dc", fake_dc)
    monkeypatch.setattr(printing, "_send_page", lambda dc, img, rect=None: None)
    print_pdf(pdf)
    assert visto["landscape"] is True


def test_impresoras_virtuales_se_detectan():
    assert printing._is_virtual("Microsoft Print to PDF")
    assert printing._is_virtual("OneNote (Desktop)")
    assert not printing._is_virtual("EPSON169B3A (L4260 Series)")


def test_lista_de_impresoras_pone_las_fisicas_primero(monkeypatch):
    monkeypatch.setattr(
        printing.win32print,
        "EnumPrinters",
        lambda level: [
            (2, "OneNote (Desktop)", "OneNote (Desktop)", ""),
            (2, "EPSON169B3A (L4260 Series)", "EPSON169B3A (L4260 Series)", ""),
        ],
    )
    assert printing.list_printers() == ["EPSON169B3A (L4260 Series)", "OneNote (Desktop)"]


def test_lista_de_impresoras_no_rompe_sin_spooler(monkeypatch):
    def boom(level):
        raise OSError("spooler apagado")

    monkeypatch.setattr(printing.win32print, "EnumPrinters", boom)
    assert printing.list_printers() == []
