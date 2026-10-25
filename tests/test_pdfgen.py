import pypdfium2 as pdfium

from stocky.layout import build_document
from stocky.models import StockRow
from stocky.pdfgen import write_pdf
from stocky.presets import Formato


def _doc(report_mini, fmt=None):
    return build_document(report_mini, 9, fmt or Formato())


def _texto(pdf_path):
    doc = pdfium.PdfDocument(str(pdf_path))
    try:
        return "\n".join(page.get_textpage().get_text_range() for page in doc)
    finally:
        doc.close()


def test_pdf_carta_y_texto_completo(report_mini, tmp_path):
    out = write_pdf(_doc(report_mini), tmp_path / "a.pdf")
    doc = pdfium.PdfDocument(str(out))
    try:
        ancho, alto = doc[0].get_size()
        assert round(ancho) == 612 and round(alto) == 792
    finally:
        doc.close()
    texto = _texto(out)
    for esperado in (
        "00001234",
        "00200026726766",
        "07501068898989",
        "ALFA",
        "Página 1 de 1",
        "10 MAIPU",
    ):
        assert esperado in texto


def test_horizontal_y_encabezado_extra(report_mini, tmp_path):
    fmt = Formato(orientation="horizontal", extra_header="TURNO NOCHE")
    out = write_pdf(_doc(report_mini, fmt), tmp_path / "b.pdf")
    doc = pdfium.PdfDocument(str(out))
    try:
        ancho, alto = doc[0].get_size()
    finally:
        doc.close()
    assert ancho > alto
    assert _texto(out).count("TURNO NOCHE") == 1


def test_encabezados_no_se_superponen_a_16(report_mini, tmp_path):
    out = write_pdf(_doc(report_mini, Formato(font_size=16)), tmp_path / "h.pdf")
    texto = " ".join(_texto(out).split())
    assert "DISPONIBLE" in texto and "PRECIO" in texto
    assert "DISPONIBLEPRECIO" not in texto


def test_300_filas_paginan_y_repten_cabecera(report_mini, tmp_path):
    report_mini.rows = [
        StockRow(9, "X", f"{i:08d}", f"0020{i:010d}", f"ITEM {i}", 1, 1, 1, 1, 100, 0)
        for i in range(300)
    ]
    out = write_pdf(_doc(report_mini), tmp_path / "c.pdf")
    doc = pdfium.PdfDocument(str(out))
    try:
        total = len(doc)
        assert total > 1
        for page in doc:
            assert "PLU" in page.get_textpage().get_text_range()
    finally:
        doc.close()
    texto = _texto(out)
    assert all(f"{i:08d}" in texto for i in range(0, 300, 17))
    assert f"Página 1 de {total}" in texto
