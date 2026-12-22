from stocky.presets import DEFAULT_MAIL_RECIPIENT, Formato
from stocky.print_batch import BatchWindow
import stocky.ui as ui


def test_csv_muestra_banner_automatico_opcional_y_xlsx_lo_oculta(report_mini, tmp_path, app_root):
    csv_path = tmp_path / "stock.csv"
    csv_path.write_text("|09|RUBRO|1|002|DESC|1|1|1|1|100|0|\n", encoding="utf-8")
    app = ui.App(report_mini, csv_path, root=app_root)
    try:
        app.root.update_idletasks()
        assert app._csv_banner.winfo_manager() == "grid"
        assert app.csv_mail_to.get() == DEFAULT_MAIL_RECIPIENT
        assert "disabled" not in app.top_mail_button.state()

        app._dismiss_csv_banner()
        assert app._csv_banner.winfo_manager() == ""
        assert "disabled" not in app.top_mail_button.state()

        # Al cargar un xlsx no debe mostrarse el banner de CSV
        xlsx_path = tmp_path / "stock.xlsx"
        xlsx_path.write_bytes(b"")
        app._apply_new_report(report_mini, xlsx_path)
        assert app._csv_banner.winfo_manager() == ""
        assert "disabled" in app.top_mail_button.state()
    finally:
        app._on_close()


def test_barra_superior_menu_mas_y_banner_csv_compacto(report_mini, tmp_path, app_root):
    csv_path = tmp_path / "stock.csv"
    csv_path.write_text("|09|RUBRO|1|002|DESC|1|1|1|1|100|0|\n", encoding="utf-8")
    app = ui.App(report_mini, csv_path, root=app_root)
    try:
        app.root.update_idletasks()
        assert app._more_button.cget("text") == "Más"
        assert app._csv_banner_note_label.winfo_manager() == ""

        app._set_actions_enabled(False)
        assert "disabled" in app._folder_button.state()
        assert "disabled" in app.sync_config_button.state()
        app._set_actions_enabled(True)
        assert "disabled" not in app._folder_button.state()

        app._update_button.configure(text="Actualizar · v9.9.9")
        assert app._more_button.cget("text") == "Más • Act."

        app.csv_mail_to.set("invalido")
        app._send_csv_now()
        assert app._csv_banner_note_label.winfo_manager() == "grid"
    finally:
        app._on_close()


def test_presets_renombrar_y_eliminar(report_mini, tmp_path, monkeypatch, app_root):
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        app.cfg.presets["Original"] = Formato(font_size=12)
        app._refresh_presets_inspector()
        monkeypatch.setattr(ui.simpledialog, "askstring", lambda *args, **kwargs: "Renombrado")
        app._rename_preset("Original")
        assert "Original" not in app.cfg.presets
        assert app.cfg.presets["Renombrado"].font_size == 12
        assert "renombrado" in app.status_render.cget("text").lower()

        monkeypatch.setattr(ui.messagebox, "askyesno", lambda *args, **kwargs: True)
        app._delete_preset("Renombrado")
        assert "Renombrado" not in app.cfg.presets
    finally:
        app._on_close()


def test_feedback_progreso_y_tonos(report_mini, tmp_path, app_root):
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        app._set_status("Procesando…", tone="progress", progress=(2, 5))
        assert app._feedback._progress_visible is True
        assert str(app._feedback.progress.cget("mode")) == "determinate"

        app._set_status("Operación exitosa", tone="success")
        assert app._feedback._progress_visible is False
        assert app._feedback._badge.cget("text") == "✓"

        app._set_status("Fallo detectado", tone="error")
        assert app._feedback._badge.cget("text") == "✕"
    finally:
        app._on_close()


def test_cerrar_con_impresion_en_lote_mantiene_timeout_largo(report_mini, tmp_path, monkeypatch, app_root):
    timeouts = []
    monkeypatch.setattr(ui.messagebox, "askokcancel", lambda *args, **kwargs: True)
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    app._runner.shutdown()

    class FakeRunner:
        is_alive = False
        busy = False

        def submit(self, fn, done):
            pass

        def cancel_pending(self):
            pass

        def shutdown(self, timeout: float = 0.0):
            timeouts.append(timeout)

    class FakeBatch:
        mailing = False

        def close(self, silent: bool = False):
            app._batch_closed()
            return True

    app._runner = FakeRunner()
    app._batch_window = FakeBatch()
    app._printing = True
    app._on_close()
    assert timeouts == [30.0]


def test_batch_window_envio_csv_no_se_bloquea_por_area_sin_stock(
    report_mini, tmp_path, monkeypatch, app_root
):
    class SyncRunner:
        def submit(self, fn, done):
            done(fn())

        def cancel_pending(self):
            pass

    csv_path = tmp_path / "stock.csv"
    csv_path.write_text("|09|RUBRO|1|002|DESC|1|1|1|1|100|0|\n", encoding="utf-8")
    monkeypatch.setattr("stocky.print_batch.printing_api.list_printers", lambda: ["Impresora"])
    monkeypatch.setattr("stocky.print_batch.printing_api.default_printer", lambda: "Impresora")
    monkeypatch.setattr("stocky.print_batch.printing_api.print_pdf", lambda *args, **kwargs: 1)

    sent = []
    monkeypatch.setattr(
        "stocky.print_batch.send_csv",
        lambda path, sig, sender, recipient, folder, **kwargs: sent.append(recipient) or "CSV enviado",
    )

    app = ui.App(report_mini, csv_path, root=app_root)
    try:
        app.selection = [8, 9]
        ventana = BatchWindow(app, runner=SyncRunner())
        # El área 8 tiene 0 stock -> include=False y error="Sin ítems con stock"
        row8 = next(r for r in ventana.rows if r.area == 8)
        assert row8.include is False and row8.error
        ventana._mail_enabled.set(True)
        ventana._mail_to.set("mashmellows172@gmail.com")
        ventana._print()
        assert sent == ["mashmellows172@gmail.com"]
        ventana.close(silent=True)
    finally:
        app._on_close()


def test_send_csv_now_rechaza_destino_vacio_y_conserva_tono_warning(report_mini, tmp_path, monkeypatch, app_root):
    csv_path = tmp_path / "stock.csv"
    csv_path.write_text("|09|RUBRO|1|002|DESC|1|1|1|1|100|0|\n", encoding="utf-8")
    app = ui.App(report_mini, csv_path, root=app_root)
    try:
        app.csv_mail_to.set("")
        app._send_csv_now()
        assert app._feedback._badge.cget("text") == "✕"

        app.csv_mail_to.set("mashmellows172@gmail.com")
        monkeypatch.setattr(ui, "already_sent_today", lambda *args: False)
        monkeypatch.setattr(ui, "has_uncertain_claim", lambda *args: False)
        monkeypatch.setattr(
            ui,
            "send_csv",
            lambda *args, **kwargs: "Este CSV ya se envió hoy para este destinatario",
        )
        monkeypatch.setattr(app, "_update_in_background", lambda work, done: done(work()))
        app._send_csv_now()
        assert app._feedback._badge.cget("text") == "⚠"
    finally:
        app._on_close()


def test_held_tone_conserva_tono_success_tras_refresco_de_vista(report_mini, tmp_path, app_root):
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        app._set_status("Impresión completada", tone="success")
        app._preview_pending = True
        app._schedule_after_job()
        assert app._held_tone == "success"
        app._preview_seq = app._status_seq
        app._show_preview_status(9, ui.PreviewState(pdf=tmp_path / "a.pdf", pages=1, fmt_hash="h", canvas=None))
        assert app._feedback._badge.cget("text") == "✓"
        assert app.status_render.cget("text") == "Impresión completada"
    finally:
        app._on_close()


def test_batch_window_desmarcar_no_deja_preparing_ni_bloquea(report_mini, tmp_path, app_root):
    class SyncRunner:
        def submit(self, fn, done):
            done(fn())

        def cancel_pending(self):
            pass

    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        ventana = BatchWindow(app, runner=SyncRunner())
        row = ventana.rows[0]
        row.preparing = True
        row.include = True
        ventana._widgets[row.area]["include"].set(False)
        ventana._on_include(row, ventana._widgets[row.area]["include"])
        assert row.include is False and row.preparing is False
        ventana._set_all_barcodes(False)
        assert all(not r.barcode for r in ventana.rows)
        ventana.close(silent=True)
    finally:
        app._on_close()
