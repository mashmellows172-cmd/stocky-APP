from stocky.print_batch import (
    AreaPreview,
    barcode_for,
    build_preview,
    copies_for,
    render_thumbnail,
    total_sheets,
)
from stocky.presets import Config, Formato


def test_copias_por_defecto():
    cfg = Config()
    assert copies_for(cfg, 9) == 5
    assert copies_for(cfg, 8) == 2
    assert copies_for(cfg, 46) == 2
    assert copies_for(cfg, 99) == 3
    assert copies_for(cfg, 4) == 1
    cfg.copies_by_area[4] = 7
    assert copies_for(cfg, 4) == 7


def test_codigo_por_defecto_activado_y_configurable():
    cfg = Config()
    assert barcode_for(cfg, 9) is True
    cfg.barcode_by_area[9] = False
    assert barcode_for(cfg, 9) is False


def test_total_solo_incluye_filas_listas():
    filas = [
        AreaPreview(9, pages=3, copies=5, include=True),
        AreaPreview(4, pages=23, copies=1, include=False),
        AreaPreview(8, pages=2, copies=2, include=True, preparing=True),
    ]
    assert total_sheets(filas) == 15


def test_build_preview_genera_pdf_y_miniatura(report_mini, tmp_path):
    fila = build_preview(report_mini, 9, Formato(), True, tmp_path, 1)
    assert fila.pages >= 1 and fila.pdf.exists() and fila.skipped == 1
    assert fila.thumbnail.startswith(b"\x89PNG")


def test_build_preview_sin_barras(report_mini, tmp_path):
    fila = build_preview(report_mini, 9, Formato(), False, tmp_path, 2)
    assert fila.pdf.name == "lote-09-2.pdf"
    assert render_thumbnail(fila.pdf, width=180)
