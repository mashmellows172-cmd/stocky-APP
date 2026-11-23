from stocky.ui import App


def test_la_ventana_muestra_el_reporte_y_formato(report_mini, tmp_path, monkeypatch, app_root):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    app = App(report_mini, tmp_path / "stock17-06.xlsx", root=app_root)
    try:
        assert app.selection == [9]
        assert app.current_area == 9

        assert app.v_cell_border.get() == "Ninguno"
        assert app.v_table_border.get() == "Ninguno"
        app.v_cell_border.set("Grueso")
        app.v_table_border.set("Punteado")
        app._sync_format()
        assert app.fmt.cell_border == "grueso"
        assert app.fmt.table_border == "punteado"
        app.v_cell_border.set("Ninguno")
        app.v_table_border.set("Ninguno")
        app._sync_format()

        app._print()
        assert "todavía no hay pdf" in app.status_render.cget("text").lower()
        app._open_pdf()
        assert "todavía no hay pdf" in app.status_render.cget("text").lower()
    finally:
        app._on_close()

def test_la_ventana_lista_las_areas_marcadas(report_mini, tmp_path, monkeypatch, app_root):
    from stocky.print_batch import BatchWindow
    from stocky.ui import App

    class SyncRunner:
        def submit(self, fn, done):
            done(fn())

    app = App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        ventana = BatchWindow(app, runner=SyncRunner())
        assert [fila.area for fila in ventana.rows] == [9]
        assert ventana.rows[0].copies == 5
        assert ventana.rows[0].barcode is False
        assert ventana.rows[0].pdf is not None
        ventana.close(silent=True)
    finally:
        app._on_close()


def test_el_boton_existe_y_se_deshabilita_sin_areas(report_mini, tmp_path, monkeypatch, app_root):
    from stocky.ui import App

    app = App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        assert app.batch_print_button.cget("text") == "Imprimir seleccionadas"
        app.selection = []
        app._update_batch_button()
        assert "disabled" in app.batch_print_button.state()
    finally:
        app._on_close()
