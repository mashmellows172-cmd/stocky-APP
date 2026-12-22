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
            pdf=tmp_path / "a.pdf", pages=1, fmt_hash=app._fmt_hash(9), canvas=None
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
            pdf=tmp_path / "a.pdf", pages=1, fmt_hash=app._fmt_hash(9), canvas=None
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
        monkeypatch.setattr(app, "_update_in_background", lambda work, done: done(work()))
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
    assert not app._runner.is_alive


def test_lote_real_escribe_pdfs_y_conserva_el_mensaje(report_mini, tmp_path, monkeypatch, app_root):
    monkeypatch.setattr(ui.os, "startfile", lambda _path: None)
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        assert _pump(app.root, lambda: 9 in app._previews)
        app._generate_all()
        assert _pump(app.root, lambda: not app._batch_active, timeout=10)
        pdfs = list(app._batch_folder.glob("*.pdf"))
        assert len(pdfs) == 1 and pdfs[0].stat().st_size > 0
        # Sin cambios pendientes, el refresco no debe pisar el «Listo».
        _pump(app.root, lambda: False, timeout=0.5)
        assert app.status_render.cget("text").startswith("Listo")
    finally:
        app._on_close()


def test_lote_con_preview_en_vuelo_regenera_la_vista(report_mini, tmp_path, monkeypatch, app_root):
    import threading

    soltar = threading.Event()
    llamadas: list[int] = []
    real = ui.write_pdf

    def lento(document, path):
        llamadas.append(document.area)
        if len(llamadas) == 1:
            soltar.wait(5)
        return real(document, path)

    monkeypatch.setattr(ui, "write_pdf", lento)
    monkeypatch.setattr(ui.os, "startfile", lambda _path: None)
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        assert _pump(app.root, lambda: len(llamadas) == 1)  # preview inicial en vuelo
        app._generate_all()
        soltar.set()
        assert _pump(app.root, lambda: not app._batch_active, timeout=10)
        # El lote suplantó el preview: al terminar hay que regenerarlo.
        assert _pump(
            app.root,
            lambda: 9 in app._previews and app._previews[9].fmt_hash == app._fmt_hash(9),
            timeout=10,
        )
        _pump(app.root, lambda: False, timeout=0.5)
        assert app.status_render.cget("text").startswith("Listo")
    finally:
        soltar.set()
        app._on_close()


def test_cambio_de_formato_durante_el_lote_se_aplica_al_terminar(
    report_mini, tmp_path, monkeypatch, app_root
):
    monkeypatch.setattr(ui.os, "startfile", lambda _path: None)
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        assert _pump(app.root, lambda: 9 in app._previews)
        app._generate_all()
        app.v_size.set(11)  # trace -> _schedule bloqueado, queda pendiente
        assert _pump(app.root, lambda: not app._batch_active, timeout=10)
        assert _pump(app.root, lambda: app.fmt.font_size == 11, timeout=10)
        assert _pump(
            app.root,
            lambda: 9 in app._previews and app._previews[9].fmt_hash == app._fmt_hash(9),
            timeout=10,
        )
        _pump(app.root, lambda: False, timeout=0.5)
        assert app.status_render.cget("text").startswith("Listo")
    finally:
        app._on_close()


def test_cancelar_el_lote_no_abre_la_carpeta(report_mini, tmp_path, monkeypatch, app_root):
    abiertas: list[str] = []
    monkeypatch.setattr(ui.os, "startfile", lambda path: abiertas.append(path))
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        app._batch_active = True
        app._batch_canceled = True
        app._batch_made = 1
        app._batch_areas = [9]
        app._batch_folder = tmp_path
        app._batch_finish()
        assert abiertas == []
        assert "cancelada" in app.status_render.cget("text").lower()
    finally:
        app._on_close()


def test_limpiar_generaciones_viejas_de_la_vista_previa(report_mini, tmp_path, app_root):
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        app._refresh_preview()
        assert _pump(app.root, lambda: 9 in app._previews)
        first = app._previews[9].pdf
        huerfano = app.temp_dir / "area-09-999.pdf"
        huerfano.write_bytes(b"%PDF")
        app.v_size.set(11)
        app._refresh_preview()
        assert _pump(app.root, lambda: 9 in app._previews and app._previews[9].pdf != first)
        assert not huerfano.exists()
        assert len(list(app.temp_dir.glob("area-09-*.pdf"))) == 1
    finally:
        app._on_close()


def test_no_borra_el_pdf_de_un_trabajo_en_vuelo(report_mini, tmp_path, app_root):
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        app._job_seq = {9: 42}
        en_vuelo = app.temp_dir / "area-09-42.pdf"
        en_vuelo.write_bytes(b"%PDF")
        viejo = app.temp_dir / "area-09-41.pdf"
        viejo.write_bytes(b"%PDF")
        app._drop_old_pdfs(9)
        assert en_vuelo.exists()
        assert not viejo.exists()
    finally:
        app._on_close()


def test_durante_la_impresion_no_se_tocan_las_areas(report_mini, tmp_path, app_root):
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        app._refresh_preview()
        assert _pump(app.root, lambda: 9 in app._previews)
        pdf = app._previews[9].pdf
        app._printing = True
        app._set_actions_enabled(False)
        assert all("disabled" in widget.state() for widget in app._area_widgets)
        app.area_vars[9].set(False)
        app._on_area_toggle()
        assert app.selection == [9]
        assert app.area_vars[9].get() is True
        assert pdf.exists()
    finally:
        app._printing = False
        app._on_close()


def test_mensaje_nuevo_gana_al_estado_guardado(report_mini, tmp_path, app_root):
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        app._refresh_preview()
        assert _pump(app.root, lambda: 9 in app._previews)
        app._held_status = ("Listo: lote", False)
        app._preview_seq = app._status_seq
        app._set_status("Excel guardado")
        app._show_preview_status(9, app._previews[9])
        assert app.status_render.cget("text") == "Excel guardado"
        assert app._held_status is None
    finally:
        app._on_close()


def test_cerrar_imprimiendo_pide_confirmacion(report_mini, tmp_path, monkeypatch, app_root):
    preguntas: list[str] = []
    monkeypatch.setattr(
        ui.messagebox, "askokcancel", lambda title, text, parent=None: preguntas.append(text) or False
    )
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    tmp = app.temp_dir
    try:
        app._printing = True
        app._on_close()
        assert preguntas and "imprimiendo" in preguntas[0]
        assert tmp.exists()
    finally:
        app._printing = False
        app._on_close()


def test_cerrar_no_borra_el_temporal_si_el_hilo_sigue_vivo(
    report_mini, tmp_path, monkeypatch, app_root
):
    import shutil

    monkeypatch.setattr(ui.messagebox, "askokcancel", lambda *args, **kwargs: True)
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    tmp = app.temp_dir
    app._runner.shutdown()

    class Vivo:
        is_alive = True

        def shutdown(self, timeout: float = 0.0) -> None:
            pass

    app._runner = Vivo()
    app._printing = True
    app._on_close()
    assert tmp.exists()
    shutil.rmtree(tmp, ignore_errors=True)
