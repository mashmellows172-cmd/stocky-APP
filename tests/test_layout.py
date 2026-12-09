import pytest

from stocky.layout import BARCODE_COLUMN_MIN, build_document, wrap_text
from stocky.models import StockRow
from stocky.presets import Formato


def test_documento_mini_tiene_alt_y_orden(report_mini):
    doc = build_document(report_mini, 9, Formato())
    filas = [c.lines[0].text for page in doc.pages for r in page.rows for c in r.cells]
    assert "00001234" in filas  # PLU
    assert "07501068898989" in filas  # código alternativo
    assert doc.columns[0].key == "plu" and doc.columns[-1].key == "precio"


def test_descripcion_larga_se_envuelve_sin_perder_texto():
    texto = "PRODUCTO CON DESCRIPCION MUY LARGA " * 8
    lineas = wrap_text(texto.strip(), width_mm=60, size=10, family="Segoe UI")
    assert len(lineas) > 1
    assert "".join(line.text.replace(" ", "") for line in lineas) == texto.strip().replace(" ", "")


def test_pagina_se_llena_y_no_pierde_filas(report_mini):
    report_mini.rows = [
        StockRow(9, "X", f"{i:08d}", f"0020{i:010d}", f"ITEM {i}", 1, 1, 1, 1, 100, 0)
        for i in range(300)
    ]
    doc = build_document(report_mini, 9, Formato())
    assert len(doc.pages) > 1
    assert sum(len(p.rows) for p in doc.pages) == 300


def test_orientacion_horizontal_y_margenes(report_mini):
    doc = build_document(report_mini, 9, Formato(orientation="horizontal", margin_cm=0.8))
    assert doc.page_width > doc.page_height
    assert doc.margin == pytest.approx(8.0)


def test_area_sin_stock_devuelve_none(report_mini):
    assert build_document(report_mini, 8, Formato()) is None


def test_descripcion_vacia_y_acentos_no_rompen(report_mini):
    report_mini.rows[0].desc = ""
    report_mini.rows[1].desc = "CAFÉ ÁMBAR · NIÑO"
    doc = build_document(report_mini, 9, Formato())
    assert doc is not None and doc.pages[0].rows
    assert any(
        c.lines[0].text == "CAFÉ ÁMBAR · NIÑO" for r in doc.pages[0].rows for c in r.cells
    )


def test_rubro_opcional_agrega_columna(report_mini):
    doc = build_document(report_mini, 9, Formato(show_rubro=True))
    assert [c.key for c in doc.columns][2] == "rubro"


def test_precio_y_codigo_no_se_parten_a_16(report_mini):
    report_mini.rows = [
        StockRow(9, "X", "00001234", "00200026726766", "ITEM", 1, 1, 1, 1, 1699990, 0)
    ]
    doc = build_document(report_mini, 9, Formato(font_size=16))
    celdas = doc.pages[0].rows[0].cells
    precio, codigo = celdas[-1], celdas[1]
    assert [line.text for line in precio.lines] == ["1.699.990"]
    assert [line.text for line in codigo.lines] == ["00200026726766"]


def test_el_encabezado_extra_no_se_duplica_en_el_titulo(report_mini):
    doc = build_document(report_mini, 9, Formato(extra_header="TURNO NOCHE"))
    assert "TURNO NOCHE" not in doc.title


def test_codigo_alternativo_no_se_parte_a_16(report_mini):
    report_mini.rows = [
        StockRow(
            9, "X", "00001234", "00200026726766", "ITEM", 1, 1, 1, 1, 100, 0,
            ["07501068898989"],
        )
    ]
    doc = build_document(report_mini, 9, Formato(font_size=16))
    alt = [
        cell
        for row in doc.pages[0].rows
        for cell in row.cells
        if cell.lines[0].text == "07501068898989"
    ]
    assert len(alt) == 1
    assert len(alt[0].lines) == 1
    assert alt[0].lines[0].text == "07501068898989"
    # El tamaño alternativo base a 16 pt es 14; para entrar en la columna se achica.
    assert alt[0].lines[0].size < 14

def test_codigo_de_barras_en_celda_principal_y_alternativa(report_mini):
    doc = build_document(report_mini, 9, Formato(), barcode=True)
    codigos = [
        cell.barcode
        for page in doc.pages
        for row in page.rows
        for cell in row.cells
        if cell.barcode
    ]
    assert "0200026726766" in codigos   # 00200026726766
    assert "7501068898989" in codigos   # alternativa 07501068898989
    assert doc.barcode_enabled and doc.barcode_skipped == 1  # BETA no es EAN-13


def test_fila_con_barras_no_cuenta_dos_veces_el_margen(report_mini):
    doc = build_document(report_mini, 9, Formato(), barcode=True)
    fila = doc.pages[0].rows[0]
    assert fila.height == pytest.approx(11.857, abs=0.01)


def test_codigo_invalido_imprime_texto_y_cuenta(report_mini):
    report_mini.rows[1].barcode = "00200000000000"
    doc = build_document(report_mini, 9, Formato(), barcode=True)
    assert doc.barcode_skipped >= 2
    texto = [c.lines[0].text for r in doc.pages[0].rows for c in r.cells]
    assert "00200000000000" in texto


def test_sin_barcode_el_documento_no_cambia(report_mini):
    normal = build_document(report_mini, 9, Formato())
    con_flag = build_document(report_mini, 9, Formato(), barcode=False)
    assert [r.height for p in normal.pages for r in p.rows] == [
        r.height for p in con_flag.pages for r in p.rows
    ]
    assert all(not c.barcode for p in normal.pages for r in p.rows for c in r.cells)


def test_piso_de_ancho_con_rubro_y_margen_grande(report_mini):
    doc = build_document(
        report_mini, 9,
        Formato(show_rubro=True, margin_cm=2.0),
        barcode=True,
    )
    codigo = next(c for c in doc.columns if c.key == "codigo")
    assert codigo.width >= BARCODE_COLUMN_MIN


def test_piso_de_ancho_en_horizontal(report_mini):
    doc = build_document(
        report_mini, 9,
        Formato(show_rubro=True, margin_cm=2.0, orientation="horizontal"),
        barcode=True,
    )
    codigo = next(c for c in doc.columns if c.key == "codigo")
    assert codigo.width >= BARCODE_COLUMN_MIN


def test_no_repite_codigo_en_caso_de_doble_codigo_identico(report_mini):
    # Ítem con código principal y el mismo código repetido en alt_barcodes
    report_mini.rows = [
        StockRow(
            9, "X", "00001234", "00200026726766", "ITEM REPETIDO", 1, 1, 1, 1, 100, 0,
            ["00200026726766", "00200026726766"],
        )
    ]
    doc = build_document(report_mini, 9, Formato())
    # Debe tener únicamente 1 fila, no 3 filas repetidas
    assert len(doc.pages[0].rows) == 1


def test_sort_mode_ordena_las_filas():
    from stocky.models import StockReport

    report = StockReport(
        dependencia="10 MAIPU",
        fecha="17/06/2026",
        hora="10:06:36",
        rows=[
            StockRow(9, "ALFA", "00000001", "00200000000001", "ALFA", 5, 5, 5, 5, 100, 0),
            StockRow(9, "ZETA", "00000002", "00200000000002", "BETA", 10, 10, 10, 10, 500, 0),
            StockRow(9, "MEDIA", "00000003", "00200000000003", "GAMMA", 2, 2, 2, 2, 300, 0),
        ],
    )
    esperado = {
        "desc": ["ALFA", "BETA", "GAMMA"],
        "stock_asc": ["GAMMA", "ALFA", "BETA"],
        "stock_desc": ["BETA", "ALFA", "GAMMA"],
        "rubro": ["ALFA", "GAMMA", "BETA"],
        "precio_desc": ["BETA", "GAMMA", "ALFA"],
    }
    for mode, orden_esperado in esperado.items():
        doc = build_document(report, 9, Formato(sort_mode=mode))
        assert doc is not None
        desc_col = next(i for i, col in enumerate(doc.columns) if col.key == "descripcion")
        obtenido = [row.cells[desc_col].lines[0].text for row in doc.pages[0].rows]
        assert obtenido == orden_esperado


def test_show_checklist_agrega_columna_conteo(report_mini):
    sin_conteo = build_document(report_mini, 9, Formato(show_checklist=False))
    assert "conteo" not in [c.key for c in sin_conteo.columns]

    con_conteo = build_document(report_mini, 9, Formato(show_checklist=True))
    assert con_conteo.columns[-1].key == "conteo"
    assert con_conteo.columns[-1].header == "CONTEO"
    assert con_conteo.columns[-1].align == "center"
    assert all(
        row.cells[-1].lines[0].text == ""
        for page in con_conteo.pages
        for row in page.rows
    )


def test_grupo_sobredimensionado_se_divide_entre_paginas(report_mini):
    from stocky.ean13 import ean13_check_digit

    alts = [
        f"0{base}{ean13_check_digit(base)}"
        for base in (f"75010688{i:04d}" for i in range(30))
    ]
    report_mini.rows = [
        StockRow(9, "X", "00001234", "00200026726766", "ITEM CON MUCHOS ALTS", 1, 1, 1, 1, 100, 0, alts)
    ]
    doc = build_document(report_mini, 9, Formato(), barcode=True)
    assert doc is not None
    assert len(doc.pages) > 1
    assert sum(len(page.rows) for page in doc.pages) == 1 + len(alts)
    body_height = doc.page_height - 2 * doc.margin - doc.title_h - doc.meta_h - doc.header_h - doc.footer_h
    assert all(sum(row.height for row in page.rows) <= body_height + 1e-6 for page in doc.pages)
    assert doc.pages[0].rows[0].cells[0].lines[0].text == "00001234"
    assert doc.pages[1].rows[0].cells[0].lines[0].text == ""
