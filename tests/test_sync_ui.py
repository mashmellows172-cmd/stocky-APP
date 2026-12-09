from __future__ import annotations

import stocky.sync_ui as sync_ui
import stocky.ui as ui
from stocky.presets import Config
from stocky.sync_csv import ChannelResult, SyncSummary


def test_sync_config_dialog_valida_y_guarda_campos(app_root, tmp_path):
    cfg = Config()
    saved = []
    dlg = sync_ui.SyncConfigDialog(app_root, cfg, lambda: saved.append(True))

    # Cambio dinámico entre Webhook HTTPS y GitHub
    dlg._cloud_provider_var.set("GitHub")
    dlg._sync_cloud_fields()
    assert dlg._github_frame.winfo_manager() == "grid"
    assert dlg._webhook_frame.winfo_manager() == ""

    dlg._cloud_provider_var.set("Webhook HTTPS")
    dlg._sync_cloud_fields()
    assert dlg._webhook_frame.winfo_manager() == "grid"
    assert dlg._github_frame.winfo_manager() == ""

    # Rechaza webhook HTTP inseguro cuando cloud está habilitado
    dlg._cloud_enabled_var.set(True)
    dlg._webhook_url_var.set("http://inseguro.ejemplo.com/hook")
    dlg._save()
    assert not dlg.saved and not saved
    assert dlg._feedback._badge.cget("text") == "✕"

    # Rechaza Telegram sin chat_id
    dlg._cloud_enabled_var.set(False)
    dlg._tg_enabled_var.set(True)
    dlg._tg_token_var.set("12345:TOKEN_OK")
    dlg._tg_chat_id_var.set("")
    dlg._save()
    assert not dlg.saved and not saved

    # Rechaza intervalo de revisión no numérico
    dlg._tg_enabled_var.set(False)
    dlg._watch_interval_var.set("abc")
    dlg._save()
    assert not dlg.saved and not saved
    assert dlg._feedback._badge.cget("text") == "✕"
    dlg._watch_interval_var.set("5")

    # Rechaza GitHub sin token o con owner inválido cuando cloud está habilitado
    dlg._cloud_enabled_var.set(True)
    dlg._cloud_provider_var.set("GitHub")
    dlg._sync_cloud_fields()
    dlg._gh_owner_var.set("../mal")
    dlg._save()
    assert not dlg.saved and not saved
    dlg._cloud_enabled_var.set(False)

    # Guarda correctamente con carpeta + Telegram + Webhook HTTPS + vigilancia
    sync_dir = tmp_path / "nube"
    watch_dir = tmp_path / "entrada"
    sync_dir.mkdir()
    watch_dir.mkdir()

    dlg._auto_on_load_var.set(True)
    dlg._watch_enabled_var.set(True)
    dlg._watch_folder_var.set(str(watch_dir))
    dlg._watch_interval_var.set("12")
    dlg._include_zero_var.set(False)
    dlg._include_raw_var.set(False)

    dlg._folder_enabled_var.set(True)
    dlg._folder_path_var.set(str(sync_dir))

    dlg._tg_enabled_var.set(True)
    dlg._tg_token_var.set("12345:TOKEN_OK")
    dlg._tg_chat_id_var.set("-100999")
    dlg._tg_send_json_var.set(True)

    dlg._cloud_enabled_var.set(True)
    dlg._cloud_provider_var.set("Webhook HTTPS")
    dlg._webhook_url_var.set("https://api.ejemplo.com/stock")
    dlg._webhook_method_var.set("PUT")
    dlg._webhook_header_var.set("X-API-Key")
    dlg._webhook_token_var.set("secreto")

    dlg._save_and_sync()
    assert dlg.saved is True
    assert dlg.sync_requested is True
    assert saved == [True]
    assert cfg.sync_auto_on_load is True
    assert cfg.sync_watch_enabled is True
    assert cfg.sync_watch_folder == str(watch_dir)
    assert cfg.sync_watch_interval_sec == 12
    assert cfg.sync_include_zero_stock is False
    assert cfg.sync_include_raw_csv is False
    assert cfg.sync_folder_enabled is True
    assert cfg.sync_folder_path == str(sync_dir)
    assert cfg.sync_telegram_enabled is True
    assert cfg.sync_telegram_token == "12345:TOKEN_OK"
    assert cfg.sync_telegram_chat_id == "-100999"
    assert cfg.sync_telegram_send_json is True
    assert cfg.sync_cloud_enabled is True
    assert cfg.sync_cloud_provider == "webhook"
    assert cfg.sync_webhook_url == "https://api.ejemplo.com/stock"
    assert cfg.sync_webhook_method == "PUT"
    assert cfg.sync_webhook_auth_header == "X-API-Key"
    assert cfg.sync_webhook_token == "secreto"


def test_sync_config_dialog_pruebas_en_segundo_plano(app_root, monkeypatch):
    cfg = Config()
    dlg = sync_ui.SyncConfigDialog(app_root, cfg, lambda: None)
    try:
        monkeypatch.setattr(dlg, "_run_in_background", lambda work, done: done(work()))
        monkeypatch.setattr(
            sync_ui,
            "test_telegram_connection",
            lambda token, chat_id: (True, "Bot conectado: @stocky_bot"),
        )
        dlg._tg_token_var.set("123:ABC")
        dlg._tg_chat_id_var.set("999")
        dlg._test_telegram()
        assert dlg._feedback._badge.cget("text") == "✓"
        assert "stocky_bot" in dlg._feedback.label.cget("text")

        monkeypatch.setattr(
            sync_ui,
            "test_cloud_connection",
            lambda **kwargs: (False, "Error simulado"),
        )
        dlg._test_cloud()
        assert dlg._feedback._badge.cget("text") == "✕"
        assert "error simulado" in dlg._feedback.label.cget("text").lower()
    finally:
        dlg._cancel()


def test_app_botones_sync_activos_en_csv_y_xlsx_y_ejecuta_run_sync(report_mini, tmp_path, monkeypatch, app_root):
    csv_path = tmp_path / "stock.csv"
    csv_path.write_text("|09|RUBRO|1|002|DESC|1|1|1|1|100|0|\n", encoding="utf-8")
    xlsx_path = tmp_path / "stock.xlsx"
    xlsx_path.write_bytes(b"")

    app = ui.App(report_mini, csv_path, root=app_root)
    try:
        assert "disabled" not in app.sync_button.state()
        assert "disabled" not in app.sync_config_button.state()

        app._apply_new_report(report_mini, xlsx_path)
        assert "disabled" not in app.sync_button.state()
        assert "disabled" not in app.sync_config_button.state()

        # Configura carpeta destino y ejecuta _sync_now en .xlsx
        dest = tmp_path / "sync_dest"
        app.cfg.sync_folder_enabled = True
        app.cfg.sync_folder_path = str(dest)
        monkeypatch.setattr(app, "_update_in_background", lambda work, done: done(work()))

        app._sync_now(force=True)
        assert (dest / "stock_actual.csv").is_file()
        assert (dest / "stock_actual.json").is_file()
        assert app._feedback._badge.cget("text") == "✓"
    finally:
        app._on_close()


def test_app_sync_respeta_busy_actions_y_watcher(report_mini, tmp_path, monkeypatch, app_root):
    watch_dir = tmp_path / "watch"
    watch_dir.mkdir()
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        app._syncing = True
        assert app._busy is True
        app._set_actions_enabled(True)
        assert "disabled" in app.sync_button.state()
        assert "disabled" in app.sync_config_button.state()

        shown = []
        monkeypatch.setattr(ui.messagebox, "showinfo", lambda *a, **kw: shown.append(a))
        app._on_close()
        assert len(shown) == 1 and not app._closing

        app._syncing = False
        app._set_actions_enabled(True)
        assert "disabled" not in app.sync_button.state()

        # Watcher lifecycle
        app.cfg.sync_watch_enabled = True
        app.cfg.sync_watch_folder = str(watch_dir)
        app.cfg.sync_watch_interval_sec = 2
        app._refresh_watcher()
        watcher = app._watcher
        assert watcher is not None and watcher.is_running

        # Llamar _refresh_watcher sin cambios conserva la misma instancia
        app._refresh_watcher()
        assert app._watcher is watcher

        # _on_watched_file carga nuevo reporte en background
        new_csv = watch_dir / "nuevo.csv"
        new_csv.write_text("|09|RUBRO|1|002|DESC|1|1|1|1|100|0|\n", encoding="utf-8")
        monkeypatch.setattr(app, "_update_in_background", lambda work, done: done(report_mini))
        app._on_watched_file(new_csv)
        assert app.source == new_csv
    finally:
        app._syncing = False
        app._on_close()
    assert app._watcher is None
    assert not watcher.is_running


def test_sync_config_dialog_save_y_cancel_conservan_estado(app_root, tmp_path):
    cfg = Config(sync_folder_enabled=False, sync_folder_path="")
    saved = []
    dlg_cancel = sync_ui.SyncConfigDialog(app_root, cfg, lambda: saved.append(True))
    dlg_cancel._folder_enabled_var.set(True)
    dlg_cancel._folder_path_var.set(str(tmp_path / "no_guardar"))
    dlg_cancel._cancel()
    assert dlg_cancel.saved is False
    assert dlg_cancel.sync_requested is False
    assert saved == []
    assert cfg.sync_folder_enabled is False
    assert cfg.sync_folder_path == ""

    target = tmp_path / "guardar"
    target.mkdir()
    dlg_save = sync_ui.SyncConfigDialog(app_root, cfg, lambda: saved.append(True))
    dlg_save._folder_enabled_var.set(True)
    dlg_save._folder_path_var.set(str(target))
    dlg_save._save()
    assert dlg_save.saved is True
    assert dlg_save.sync_requested is False
    assert saved == [True]
    assert cfg.sync_folder_enabled is True
    assert cfg.sync_folder_path == str(target)


def test_app_sync_now_sin_canales_abre_config_o_advierte(report_mini, tmp_path, monkeypatch, app_root):
    app = ui.App(report_mini, tmp_path / "stock.xlsx", root=app_root)
    try:
        sync_calls = []
        monkeypatch.setattr(ui, "run_sync", lambda *a, **kw: sync_calls.append((a, kw)))

        # 1. Modo automático sin canales configurados: no abre diálogo ni sincroniza
        config_calls = []
        monkeypatch.setattr(app, "_configure_sync", lambda **kw: config_calls.append(kw) or False)
        app._sync_now(force=False, auto=True)
        assert config_calls == []
        assert sync_calls == []

        # 2. Manual sin canales y usuario cancela el diálogo: no advierte ni sincroniza
        app._sync_now(force=True, auto=False)
        assert config_calls == [{"trigger_if_requested": False}]
        assert sync_calls == []

        # 3. Manual sin canales y usuario guarda sin activar ningún canal: advierte y no sincroniza
        monkeypatch.setattr(app, "_configure_sync", lambda **kw: True)
        app._sync_now(force=True, auto=False)
        assert app._feedback._badge.cget("text") == "⚠"
        assert "canal" in app.status_render.cget("text").lower()
        assert sync_calls == []

        # 4. Manual sin canales y en el diálogo activa carpeta: ejecuta run_sync
        out_dir = tmp_path / "out_cfg"
        out_dir.mkdir()

        def enable_and_save(**_kw):
            app.cfg.sync_folder_enabled = True
            app.cfg.sync_folder_path = str(out_dir)
            return True

        monkeypatch.setattr(app, "_configure_sync", enable_and_save)
        monkeypatch.setattr(app, "_update_in_background", lambda work, done: done(work()))
        monkeypatch.setattr(
            ui,
            "run_sync",
            lambda report, cfg_arg, **kwargs: sync_calls.append(cfg_arg.sync_folder_path)
            or SyncSummary(
                sha256="deadbeef",
                item_count=3,
                results=(ChannelResult(channel="folder", ok=True, target=str(out_dir)),),
            ),
        )
        app._sync_now(force=True, auto=False)
        assert sync_calls == [str(out_dir)]
        assert app._feedback._badge.cget("text") == "✓"
    finally:
        app._on_close()


def test_app_inicio_sin_pytest_env_activa_watcher_y_auto_sync(report_mini, tmp_path, monkeypatch, app_root):
    watch_dir = tmp_path / "watch_auto"
    watch_dir.mkdir()
    sync_dir = tmp_path / "sync_auto"
    sync_dir.mkdir()

    cfg = Config(
        auto_check_updates=False,
        sync_auto_on_load=True,
        sync_folder_enabled=True,
        sync_folder_path=str(sync_dir),
        sync_watch_enabled=True,
        sync_watch_folder=str(watch_dir),
        sync_watch_interval_sec=3,
    )
    from stocky.presets import save_config

    cfg_path = ui.App._config_path()
    save_config(cfg, cfg_path)

    sync_calls = []
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setattr(
        ui,
        "run_sync",
        lambda report, cfg_arg, **kwargs: sync_calls.append(kwargs.get("force"))
        or SyncSummary(
            sha256="abc12345",
            item_count=3,
            results=(ChannelResult(channel="folder", ok=True, target=str(sync_dir)),),
        ),
    )
    monkeypatch.setattr(ui.App, "_update_in_background", lambda self, work, done: done(work()))

    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        assert app._watcher is not None and app._watcher.is_running
        assert sync_calls == [False]

        app._apply_new_report(report_mini, tmp_path / "r2.xlsx")
        assert sync_calls == [False, False]
    finally:
        app._on_close()
    assert app._watcher is None


def test_sync_config_dialog_detecta_chat_id_y_habilita_telegram(app_root, monkeypatch):
    cfg = Config()
    dlg = sync_ui.SyncConfigDialog(app_root, cfg, lambda: None)
    try:
        monkeypatch.setattr(dlg, "_run_in_background", lambda work, done: done(work()))
        monkeypatch.setattr(
            sync_ui,
            "detect_telegram_chat_id",
            lambda token: (True, "555000111", "Chat detectado: Bryan (ID 555000111)"),
        )
        dlg._tg_token_var.set("12345:TOKEN_REAL")
        dlg._tg_enabled_var.set(False)
        dlg._detect_telegram_chat()
        assert dlg._tg_chat_id_var.get() == "555000111"
        assert dlg._tg_enabled_var.get() is True
        assert dlg._feedback._badge.cget("text") == "✓"
    finally:
        dlg._cancel()


def test_app_envio_rapido_telegram_desde_menu(report_mini, tmp_path, monkeypatch, app_root):
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        app.cfg.sync_telegram_token = "12345:TOKEN"
        app.cfg.sync_telegram_chat_id = "987654"
        sent = []
        monkeypatch.setattr(app, "_update_in_background", lambda work, done: done(work()))
        monkeypatch.setattr(
            ui,
            "sync_to_telegram",
            lambda bundle, token, chat_id, **kwargs: sent.append((token, chat_id, kwargs.get("force")))
            or ChannelResult(channel="telegram", ok=True, target=chat_id, message="Enviado a Telegram (stock_actual.csv)."),
        )
        app._send_telegram_now()
        assert sent == [("12345:TOKEN", "987654", True)]
        assert app._feedback._badge.cget("text") == "✓"
    finally:
        app._on_close()
