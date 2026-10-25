import time
from pathlib import Path

import stocky.ui as ui
from stocky.layout import build_document
from stocky.pdfgen import write_pdf
from stocky.presets import Formato


def _pump(root, condition, timeout: float = 3.0) -> bool:
    fin = time.monotonic() + timeout
    while time.monotonic() < fin:
        root.update()
        if condition():
            return True
        time.sleep(0.01)
    return False


def _fake_writer(real: Path, llamadas: list[int]):
    def fake_write(document, path):
        llamadas.append(document.area)
        Path(path).write_bytes(real.read_bytes())
        return Path(path)

    return fake_write


def test_no_regenera_al_volver_a_una_pestana(report_mini, tmp_path, monkeypatch, app_root):
    real = write_pdf(build_document(report_mini, 9, Formato()), tmp_path / "real.pdf")
    llamadas: list[int] = []
    monkeypatch.setattr(ui, "write_pdf", _fake_writer(real, llamadas))
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        app._refresh_preview()
        assert _pump(app.root, lambda: 9 in app._previews)
        app._refresh_preview()
        app.root.update()
        assert llamadas == [9]
    finally:
        app._on_close()


def test_cambio_de_formato_regenera(report_mini, tmp_path, monkeypatch, app_root):
    real = write_pdf(build_document(report_mini, 9, Formato()), tmp_path / "real.pdf")
    llamadas: list[int] = []
    monkeypatch.setattr(ui, "write_pdf", _fake_writer(real, llamadas))
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        app._refresh_preview()
        assert _pump(app.root, lambda: 9 in app._previews)
        app.v_title.set(12)
        app._refresh_preview()
        assert _pump(app.root, lambda: llamadas == [9, 9])
    finally:
        app._on_close()


def test_lote_escribe_solo_pdf_y_progreso(report_mini, tmp_path, monkeypatch, app_root):
    real = write_pdf(build_document(report_mini, 9, Formato()), tmp_path / "real.pdf")
    xlsx: list[tuple] = []
    monkeypatch.setattr(ui, "write_pdf", _fake_writer(real, []))
    monkeypatch.setattr(ui, "write_area_xlsx", lambda *args, **kwargs: xlsx.append(args) or None)
    monkeypatch.setattr(ui.os, "startfile", lambda _path: None)
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        app._generate_all()
        assert _pump(app.root, lambda: not app._busy)
        assert xlsx == [] and "1 de 1" in app.status_render.cget("text")
    finally:
        app._on_close()


def test_lote_salta_area_sin_stock(report_mini, tmp_path, monkeypatch, app_root):
    real = write_pdf(build_document(report_mini, 9, Formato()), tmp_path / "real.pdf")
    pdf_llamadas: list[int] = []
    monkeypatch.setattr(ui, "write_pdf", _fake_writer(real, pdf_llamadas))
    monkeypatch.setattr(ui.os, "startfile", lambda _path: None)
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        app.selection = [8, 9]
        app._generate_all()
        assert _pump(app.root, lambda: not app._busy)
        assert pdf_llamadas == [9]
    finally:
        app._on_close()


def test_imprimir_abre_dialogo_y_usa_area_activa(report_mini, tmp_path, monkeypatch, app_root):
    from stocky.printing import PrintSettings

    pedidos: list[int] = []
    impresas: list[tuple] = []
    ajustes = PrintSettings(hdc=1, first_page=1, last_page=1, copies=1)

    def pedir(pages, owner=0):
        pedidos.append(pages)
        return ajustes

    monkeypatch.setattr(ui, "ask_print_settings", pedir)
    monkeypatch.setattr(
        ui, "print_pdf", lambda pdf, dpi=300, settings=None: impresas.append((pdf, settings)) or 1
    )
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        app._previews[9] = ui.PreviewState(
            pdf=tmp_path / "a.pdf", pages=1, fmt_hash=app._fmt_hash(), canvas=None
        )
        app._print()
        assert pedidos == [1]
        assert _pump(app.root, lambda: len(impresas) == 1)
        assert _pump(app.root, lambda: not app._printing)
        assert impresas[0][1] is ajustes
    finally:
        app._on_close()


def test_imprimir_cancelado_no_envia_nada(report_mini, tmp_path, monkeypatch, app_root):
    llamadas: list[int] = []
    monkeypatch.setattr(ui, "ask_print_settings", lambda pages, owner=0: None)
    monkeypatch.setattr(ui, "print_pdf", lambda *args, **kwargs: llamadas.append(1))
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        app._previews[9] = ui.PreviewState(
            pdf=tmp_path / "a.pdf", pages=1, fmt_hash=app._fmt_hash(), canvas=None
        )
        app._print()
        app.root.update()
        assert llamadas == [] and "cancelada" in app.status_render.cget("text").lower()
    finally:
        app._on_close()


def test_guardar_excel_escribe_area_activa(report_mini, tmp_path, monkeypatch, app_root):
    llamadas: list[int] = []
    monkeypatch.setattr(
        ui,
        "write_area_xlsx",
        lambda report, area, fmt, out: llamadas.append(area) or (out / "x.xlsx"),
    )
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        app._save_excel()
        assert llamadas == [9]
    finally:
        app._on_close()


def test_cerrar_limpia_temporales(report_mini, tmp_path, app_root):
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    tmp = app.temp_dir
    app._on_close()
    assert not tmp.exists()


def test_cerrar_libera_el_pdf_para_borrar_el_temporal(report_mini, tmp_path, app_root):
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        app._refresh_preview()
        assert _pump(
            app.root,
            lambda: 9 in app._previews and bool(app._canvases[9].loaded_pages),
        )
        tmp = app.temp_dir
    finally:
        app._on_close()
    assert not tmp.exists()


def test_arranque_limpia_temporales_viejos(report_mini, tmp_path, monkeypatch, app_root):
    llamadas: list[int] = []
    monkeypatch.setattr(ui, "cleanup_stale", lambda: llamadas.append(1))
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        assert llamadas == [1]
    finally:
        app._on_close()


def _reporte_con_area_extra(report_mini, area: int = 28):
    from stocky.models import StockReport, StockRow

    extra = StockRow(area, "X", "00009999", "00200000009999", "EXTRA", 1, 1, 1, 1, 100, 0)
    return StockReport(
        dependencia=report_mini.dependencia,
        fecha=report_mini.fecha,
        hora=report_mini.hora,
        rows=[*report_mini.rows, extra],
    )


def test_cada_pestana_apunta_a_su_area(report_mini, tmp_path, app_root):
    app = ui.App(_reporte_con_area_extra(report_mini), tmp_path / "r.xlsx", root=app_root)
    try:
        app.area_vars[28].set(True)
        app._on_area_toggle()
        # Sacar y volver a poner un área la recrea: antes quedaba al final y
        # el índice de la pestaña ya no coincidía con la selección.
        app.area_vars[9].set(False)
        app._on_area_toggle()
        app.area_vars[9].set(True)
        app._on_area_toggle()
        assert sorted(app._tabs) == [9, 28]
        for area, frame in app._tabs.items():
            app.notebook.select(frame)
            app.root.update()
            assert app.current_area == area
            assert app.notebook.tab(frame, "text").startswith(f"{area:02d}")
    finally:
        app._on_close()


def test_regenerar_no_escribe_sobre_el_pdf_abierto(report_mini, tmp_path, app_root):
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        app._refresh_preview()
        assert _pump(app.root, lambda: 9 in app._previews)
        first = app._previews[9].pdf
        app.v_size.set(11)
        app._refresh_preview()
        assert _pump(app.root, lambda: 9 in app._previews and app._previews[9].pdf != first)
        assert not first.exists()
        assert len(list(app.temp_dir.glob("area-09-*.pdf"))) == 1
    finally:
        app._on_close()


def test_durante_el_lote_no_se_puede_imprimir(report_mini, tmp_path, monkeypatch, app_root):
    pedidos: list[int] = []
    monkeypatch.setattr(ui, "ask_print_settings", lambda *args, **kwargs: pedidos.append(1))
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        app._batch_active = True
        app._set_actions_enabled(False, include_generate=False)
        app._print()
        assert pedidos == []
        assert "termin" in app.status_render.cget("text").lower()
        assert "disabled" in app.print_button.state()
        assert "disabled" not in app.generate_button.state()
    finally:
        app._batch_active = False
        app._on_close()


def test_cerrar_con_trabajo_en_vuelo_no_falla(report_mini, tmp_path, app_root):
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    app._refresh_preview()
    app._on_close()
    assert not app._runner._thread.is_alive()
