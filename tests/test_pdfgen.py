import pypdfium2 as pdfium
import pytest

from stocky.layout import build_document
from stocky.models import StockRow
from stocky.pdfgen import _barcode_rects, write_pdf
from stocky.presets import Formato


def _doc(report_mini, fmt=None):
    return build_document(report_mini, 9, fmt or Formato())


def _texto(pdf_path):
    doc = pdfium.PdfDocument(str(pdf_path))
    try:
        return "\n".join(page.get_textpage().get_text_range() for page in doc)
    finally:
        doc.close()


def _tinta(pdf_path) -> int:
    """Píxeles oscuros de la primera página, para detectar las barras."""
    doc = pdfium.PdfDocument(str(pdf_path))
    try:
        image = doc[0].render(scale=2).to_pil().convert("L")
    finally:
        doc.close()
    return sum(image.histogram()[:100])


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

def test_los_rectangulos_quedan_dentro_del_ancho():
    rects = _barcode_rects("0200019070135", x=0, y=0, module=0.264, height=6)
    assert len(rects) >= 30
    assert rects[0][0] == pytest.approx(10 * 0.264)
    assert all(0 <= r[0] and r[0] + r[2] <= 115 * 0.264 for r in rects)
    assert all(r[1] == 0 and r[3] == pytest.approx(6) for r in rects)


def test_pdf_con_barras_conserva_el_texto(report_mini, tmp_path):
    doc = build_document(report_mini, 9, Formato(), barcode=True)
    out = write_pdf(doc, tmp_path / "barras.pdf")
    texto = _texto(out)
    assert "00200026726766" in texto
    assert "07501068898989" in texto


def test_pdf_con_barras_tiene_mas_tinta(report_mini, tmp_path):
    sin = write_pdf(_doc(report_mini), tmp_path / "sin.pdf")
    con = write_pdf(
        build_document(report_mini, 9, Formato(), barcode=True),
        tmp_path / "con.pdf",
    )
    assert _tinta(con) > _tinta(sin) * 1.1


def test_tres_perfiles_producen_pdfs_validos_y_huella_de_tinta_distinta(report_mini, tmp_path):
    report_mini.rows.append(
        StockRow(9, "7881 MEDIANA", "00005555", "00200000005555", "OMEGA", 12, 12, 12, 12, 4500, 0)
    )
    inks: dict[str, int] = {}
    for profile in ("nordico", "editorial", "tactico"):
        fmt = Formato(
            pdf_profile=profile,
            extra_header="TURNO A",
            min_stock=0,
            zebra=True,
            header_fill="gris",
        )
        out = write_pdf(_doc(report_mini, fmt), tmp_path / f"{profile}.pdf")
        doc = pdfium.PdfDocument(str(out))
        try:
            assert len(doc) == 1
            ancho, alto = doc[0].get_size()
            assert round(ancho) == 612 and round(alto) == 792
            rgb = doc[0].render(scale=1).to_pil().convert("RGB")
            assert all(max(p) - min(p) <= 2 for p in rgb.getdata())
        finally:
            doc.close()

        texto = _texto(out)
        for esperado in ("00001234", "07501068898989", "ALFA", "OMEGA", "TURNO A", "10 MAIPU", "Página 1 de 1"):
            assert esperado in texto
        inks[profile] = _tinta(out)

    assert len(set(inks.values())) == 3
    assert inks["tactico"] > inks["nordico"]
    assert inks["tactico"] > inks["editorial"]


def test_checklist_agrega_columna_conteo_y_casillas(report_mini, tmp_path):
    sin_check = write_pdf(_doc(report_mini, Formato(show_checklist=False)), tmp_path / "sin_check.pdf")
    con_check = write_pdf(_doc(report_mini, Formato(show_checklist=True)), tmp_path / "con_check.pdf")
    assert "CONTEO" not in _texto(sin_check)
    assert "CONTEO" in _texto(con_check)
    assert _tinta(con_check) > _tinta(sin_check)

    for profile in ("editorial", "tactico"):
        out = write_pdf(
            _doc(report_mini, Formato(pdf_profile=profile, show_checklist=True)),
            tmp_path / f"check_{profile}.pdf",
        )
        assert "CONTEO" in _texto(out)


def test_sort_mode_stock_asc_ordena_filas_en_pdf(report_mini, tmp_path):
    report_mini.rows.append(
        StockRow(9, "7881 MEDIANA", "00005555", "00200000005555", "OMEGA", 12, 12, 12, 12, 4500, 0)
    )
    fmt = Formato(sort_mode="stock_asc", min_stock=0)
    out = write_pdf(_doc(report_mini, fmt), tmp_path / "stock_asc.pdf")
    texto = _texto(out)
    assert texto.index("ZETA") < texto.index("ALFA") < texto.index("GAMMA") < texto.index("OMEGA")


def test_tactico_con_barras_usa_altura_mayor_y_conserva_texto(report_mini, tmp_path):
    doc_nordico = build_document(report_mini, 9, Formato(pdf_profile="nordico"), barcode=True)
    doc_tactico = build_document(report_mini, 9, Formato(pdf_profile="tactico"), barcode=True)
    assert doc_tactico.barcode_height > doc_nordico.barcode_height

    out_n = write_pdf(doc_nordico, tmp_path / "bar_n.pdf")
    out_t = write_pdf(doc_tactico, tmp_path / "bar_t.pdf")
    texto_t = _texto(out_t)
    assert "00200026726766" in texto_t
    assert "07501068898989" in texto_t
    assert _tinta(out_t) > _tinta(out_n)


def test_modo_color_genera_pixeles_cromaticos_y_bn_monocromo(report_mini, tmp_path):
    for profile in ("nordico", "editorial", "tactico"):
        out_col = write_pdf(
            _doc(report_mini, Formato(pdf_profile=profile, color_mode="color", extra_header="TURNO A")),
            tmp_path / f"{profile}_col.pdf",
        )
        doc = pdfium.PdfDocument(str(out_col))
        try:
            rgb = doc[0].render(scale=1).to_pil().convert("RGB")
            assert any(max(p) - min(p) > 20 for p in rgb.getdata())
        finally:
            doc.close()


def test_codigo_de_barras_se_dibuja_encima_del_numero(report_mini, tmp_path, monkeypatch):
    from stocky.pdfgen import _Writer

    positions: list[tuple[str, float]] = []
    orig_barcode = _Writer._barcode
    orig_text = _Writer._cell_text

    def spy_barcode(self, cell, x, y, width, height=6.0):
        positions.append(("barcode", y))
        return orig_barcode(self, cell, x, y, width, height)

    def spy_text(self, x, y, width, height, cell):
        if cell.barcode:
            positions.append(("text", y))
        return orig_text(self, x, y, width, height, cell)

    monkeypatch.setattr(_Writer, "_barcode", spy_barcode)
    monkeypatch.setattr(_Writer, "_cell_text", spy_text)

    doc = build_document(report_mini, 9, Formato(), barcode=True)
    write_pdf(doc, tmp_path / "orden.pdf")
    bar_ys = [y for kind, y in positions if kind == "barcode"]
    txt_ys = [y for kind, y in positions if kind == "text"]
    assert bar_ys and len(bar_ys) == len(txt_ys)
    assert all(by < ty for by, ty in zip(bar_ys, txt_ys))
