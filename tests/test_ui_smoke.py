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
        app.v_profile.set("HUD Industrial")
        app.v_sort.set("Stock crítico primero")
        app.v_checklist.set(True)
        app._sync_format()
        assert app.fmt.cell_border == "grueso"
        assert app.fmt.table_border == "punteado"
        assert app.fmt.pdf_profile == "tactico"
        assert app.fmt.sort_mode == "stock_asc"
        assert app.fmt.show_checklist is True
        app._update_ui_summary()
        assert app._inspector_meta.cget("text") == "HUD Industrial (Blanco y negro) · Normal · Vertical"
        app.v_cell_border.set("Ninguno")
        app.v_table_border.set("Ninguno")
        app.v_profile.set("Nórdico")
        app.v_sort.set("Descripción (A–Z)")
        app.v_checklist.set(False)
        app._sync_format()
        app._load_vars_from_format()
        assert app._inspector_meta.cget("text") == "Nórdico (Blanco y negro) · Normal · Vertical"

        app._print()
        assert "todavía no hay pdf" in app.status_render.cget("text").lower()
        app._open_pdf()
        assert "actualizando el área 09" in app.status_render.cget("text").lower()
    finally:
        app._on_close()

def test_la_ventana_lista_las_areas_marcadas(report_mini, tmp_path, monkeypatch, app_root):
    from stocky.print_batch import BatchWindow
    from stocky.ui import App

    class SyncRunner:
        def submit(self, fn, done):
            done(fn())

        def cancel_pending(self):
            pass

    app = App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        ventana = BatchWindow(app, runner=SyncRunner())
        assert [fila.area for fila in ventana.rows] == [9]
        assert ventana.rows[0].copies == 5
        assert ventana.rows[0].barcode is True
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
