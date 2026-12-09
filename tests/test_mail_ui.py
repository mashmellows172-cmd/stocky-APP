import stocky.mail_ui as mail_ui
from stocky.presets import Config, DEFAULT_MAIL_RECIPIENT


def test_short_recipient_label_y_smtp_from_config():
    assert mail_ui.short_recipient_label("") == DEFAULT_MAIL_RECIPIENT
    assert mail_ui.short_recipient_label("a@b.com") == "a@b.com"
    short = mail_ui.short_recipient_label("nombre.muy.largo.usuario@empresa.com")
    assert short.endswith("@empresa.com") and "…" in short

    cfg = Config(smtp_host="smtp.ejemplo.com", smtp_port=465, smtp_user="u@ejemplo.com", smtp_password="pw", smtp_use_ssl=True)
    smtp = mail_ui.smtp_from_config(cfg)
    assert (smtp.host, smtp.port, smtp.user, smtp.password, smtp.use_ssl) == (
        "smtp.ejemplo.com",
        465,
        "u@ejemplo.com",
        "pw",
        True,
    )


def test_mail_config_dialog_valida_y_guarda(app_root, monkeypatch):
    monkeypatch.setattr(mail_ui, "available_outlook_accounts", lambda: ["caja@empresa.com"])
    cfg = Config()
    saved = []
    dlg = mail_ui.MailConfigDialog(app_root, cfg, lambda: saved.append(True))

    # Destinatario inválido no guarda
    dlg._recipient_var.set("sin-arroba")
    dlg._save()
    assert not dlg.saved and not saved
    assert "válida" in dlg._feedback_var.get().lower()

    # SMTP parcial en modo automático tampoco guarda
    dlg._recipient_var.set("mashmellows172@gmail.com")
    dlg._mode_var.set("Automático (Outlook o SMTP)")
    dlg._smtp_user_var.set("emisor@gmail.com")
    dlg._smtp_pass_var.set("")
    dlg._save()
    assert not dlg.saved and not saved
    assert "respaldo smtp" in dlg._feedback_var.get().lower()

    # Configuración SMTP completa guarda y cierra
    dlg._mode_var.set("SMTP directo (Gmail / servidor)")
    dlg._sync_fields()
    dlg._smtp_pass_var.set("app-pass")
    dlg._smtp_port_var.set("465")
    dlg._smtp_ssl_var.set(True)
    dlg._save()
    assert dlg.saved is True
    assert saved == [True]
    assert cfg.mail_mode == "smtp"
    assert cfg.smtp_port == 465 and cfg.smtp_use_ssl is True
