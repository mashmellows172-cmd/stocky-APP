import stocky.ui as ui
from stocky import updater
from stocky.update_ui import UpdateDialog


def test_update_dialog_refleja_estado_y_se_integra_con_app(report_mini, tmp_path, monkeypatch, app_root):
    status = updater.RepoStatus(
        current_version="2026.12.08",
        release=None,
        latest_release_tag="v2026.12.01",
        remote_commit="121fb1f",
        remote_commit_message="Release Stocky",
        remote_commit_date="2026-12-01",
        local_commit="121fb1f",
        mode="source",
    )
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        app._repo_status = status
        dlg = UpdateDialog(app)
        app._update_dialog = dlg
        dlg.refresh_from_app()
        assert "121fb1f" in dlg._commit_var.get()
        assert "actualizado" in dlg._feedback.label.cget("text").lower()

        app._update_downloading = True
        app._update_progress = (50, 100)
        dlg.refresh_from_app()
        assert dlg._feedback._progress_visible is True
        assert dlg._feedback._percent_var.get() == "50% (50/100)"

        app._update_downloading = False
        app._update_error = "Sin conexión"
        dlg.refresh_from_app()
        assert dlg._feedback._badge.cget("text") == "✕"
        assert "sin conexión" in dlg._feedback.label.cget("text").lower()
        dlg._close()
        assert app._update_dialog is None
    finally:
        app._on_close()


def test_app_check_update_manual_usa_check_repo_status(report_mini, tmp_path, monkeypatch, app_root):
    status = updater.RepoStatus(
        current_version=updater.VERSION,
        release=None,
        latest_release_tag=f"v{updater.VERSION}",
        remote_commit="abcdef1",
        remote_commit_message="Sync",
        remote_commit_date="2026-12-08",
        local_commit="1234567",
        mode="source",
    )
    monkeypatch.setattr(updater, "check_repo_status", lambda **_kwargs: status)

    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        def sync_bg(work, done):
            try:
                done(work())
            except Exception as exc:
                done(exc)

        monkeypatch.setattr(app, "_update_in_background", sync_bg)
        app._check_update(manual=True)
        assert app._repo_status is status
        assert "actualización disponible" in app.status_render.cget("text").lower()
    finally:
        app._on_close()
