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
