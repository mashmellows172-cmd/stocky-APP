import smtplib
import sys
import types

import pytest

from stocky.outlook_csv import (
    SmtpSettings,
    already_sent_today,
    has_uncertain_claim,
    send_csv,
    source_signature,
    valid_address,
)


def test_valid_address():
    assert valid_address("mashmellows172@gmail.com")
    assert not valid_address("sin-arroba")
    assert not valid_address("usuario@dominio")


def test_send_csv_rechaza_archivo_no_csv_y_destino_invalido(tmp_path):
    xlsx = tmp_path / "stock.xlsx"
    xlsx.write_bytes(b"xlsx")
    sig = source_signature(xlsx)
    with pytest.raises(ValueError):
        send_csv(xlsx, sig, "emisor@gmail.com", "mashmellows172@gmail.com", tmp_path)

    csv = tmp_path / "stock.csv"
    csv.write_text("a|b\n", encoding="utf-8")
    with pytest.raises(ValueError):
        send_csv(csv, source_signature(csv), "emisor@gmail.com", "invalido", tmp_path)


def test_send_csv_detecta_modificacion_durante_preparacion(tmp_path):
    csv = tmp_path / "stock.csv"
    csv.write_text("a|b\n", encoding="utf-8")
    sig = source_signature(csv)
    csv.write_text("a|b|modificado\n", encoding="utf-8")
    with pytest.raises(ValueError, match="cambió"):
        send_csv(
            csv,
            sig,
            "emisor@gmail.com",
            "mashmellows172@gmail.com",
            tmp_path,
            mode="smtp",
            smtp=SmtpSettings(user="emisor@gmail.com", password="secret"),
        )


def test_send_csv_smtp_envia_previene_duplicado_y_permite_force(tmp_path, monkeypatch):
    csv = tmp_path / "stock.csv"
    csv.write_text("|09|RUBRO|1|002|DESC|1|1|1|1|100|0|\n", encoding="utf-8")
    sig = source_signature(csv)
    sent_messages = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=15):
            self.host = host
            self.port = port

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def ehlo(self):
            pass

        def starttls(self, context=None):
            pass

        def login(self, user, password):
            assert user == "emisor@gmail.com"
            assert password == "app-pass"

        def send_message(self, msg):
            sent_messages.append(msg)

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    smtp = SmtpSettings(host="smtp.gmail.com", port=587, user="emisor@gmail.com", password="app-pass")

    msg = send_csv(
        csv, sig, "", "mashmellows172@gmail.com", tmp_path, mode="smtp", smtp=smtp
    )
    assert "mashmellows172@gmail.com" in msg
    assert len(sent_messages) == 1
    assert sent_messages[0]["To"] == "mashmellows172@gmail.com"
    assert already_sent_today(csv, "mashmellows172@gmail.com", tmp_path)

    # Segundo envío el mismo día sin force: no duplica
    dup = send_csv(csv, sig, "", "mashmellows172@gmail.com", tmp_path, mode="smtp", smtp=smtp)
    assert "ya se envió hoy" in dup.lower()
    assert len(sent_messages) == 1

    # Con force=True sí vuelve a enviar
    again = send_csv(
        csv, sig, "", "mashmellows172@gmail.com", tmp_path, mode="smtp", smtp=smtp, force=True
    )
    assert "mashmellows172@gmail.com" in again
    assert len(sent_messages) == 2


def test_send_csv_outlook_simulado(tmp_path, monkeypatch):
    csv = tmp_path / "stock.csv"
    csv.write_text("|09|RUBRO|1|002|DESC|1|1|1|1|100|0|\n", encoding="utf-8")
    sig = source_signature(csv)
    enviados = []

    class FakeAccount:
        SmtpAddress = "caja@empresa.com"

    class FakeAttachments:
        def __init__(self, items):
            self.items = items

        def Add(self, path):
            self.items.append(path)

    class FakeMail:
        def __init__(self):
            self.SendUsingAccount = None
            self.To = ""
            self.Subject = ""
            self.Body = ""
            self.attachments = []
            self.Attachments = FakeAttachments(self.attachments)

        def Send(self):
            enviados.append((self.To, self.Subject, list(self.attachments)))

    class FakeSession:
        Accounts = [FakeAccount()]

    class FakeOutlook:
        Session = FakeSession()

        def CreateItem(self, kind):
            assert kind == 0
            return FakeMail()

    monkeypatch.setitem(sys.modules, "pythoncom", types.SimpleNamespace(CoInitialize=lambda: None, CoUninitialize=lambda: None))
    monkeypatch.setitem(sys.modules, "win32com", types.ModuleType("win32com"))
    monkeypatch.setitem(sys.modules, "win32com.client", types.SimpleNamespace(Dispatch=lambda _name: FakeOutlook()))

    res = send_csv(csv, sig, "caja@empresa.com", "mashmellows172@gmail.com", tmp_path, mode="outlook")
    assert "Outlook" in res
    assert len(enviados) == 1 and enviados[0][0] == "mashmellows172@gmail.com"


def test_send_csv_auto_cae_a_smtp_cuando_outlook_falla_y_usa_from_smtp(tmp_path, monkeypatch):
    csv = tmp_path / "stock.csv"
    csv.write_text("|09|RUBRO|1|002|DESC|1|1|1|1|100|0|\n", encoding="utf-8")
    sig = source_signature(csv)
    sent_messages = []
    steps = []

    monkeypatch.setitem(
        sys.modules,
        "win32com.client",
        types.SimpleNamespace(Dispatch=lambda _name: (_ for _ in ()).throw(OSError("sin outlook"))),
    )
    monkeypatch.setitem(
        sys.modules,
        "pythoncom",
        types.SimpleNamespace(CoInitialize=lambda: None, CoUninitialize=lambda: None),
    )

    class FakeSMTPSSL:
        def __init__(self, host, port, timeout=15, context=None):
            assert port == 465

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def login(self, user, password):
            assert user == "emisor@gmail.com"

        def send_message(self, msg):
            sent_messages.append(msg)

    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTPSSL)
    smtp = SmtpSettings(host="smtp.gmail.com", port=465, user="emisor@gmail.com", password="app", use_ssl=True)
    res = send_csv(
        csv,
        sig,
        "outlook-viejo@empresa.com",
        "mashmellows172@gmail.com",
        tmp_path,
        mode="auto",
        smtp=smtp,
        on_step=steps.append,
    )
    assert "enviado" in res.lower()
    assert sent_messages[0]["From"] == "emisor@gmail.com"
    assert len(steps) >= 3


def test_uncertain_claim_detectable_y_recuperable_con_force(tmp_path, monkeypatch):
    csv = tmp_path / "stock.csv"
    csv.write_text("|09|RUBRO|1|002|DESC|1|1|1|1|100|0|\n", encoding="utf-8")
    sig = source_signature(csv)

    class BrokenSMTP:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def ehlo(self):
            pass

        def starttls(self, context=None):
            pass

        def login(self, user, password):
            pass

        def send_message(self, msg):
            raise RuntimeError("corte de red")

    monkeypatch.setattr(smtplib, "SMTP", BrokenSMTP)
    smtp = SmtpSettings(user="emisor@gmail.com", password="app")
    with pytest.raises(RuntimeError, match="incierto"):
        send_csv(csv, sig, "", "mashmellows172@gmail.com", tmp_path, mode="smtp", smtp=smtp)

    assert not already_sent_today(csv, "mashmellows172@gmail.com", tmp_path)
    assert has_uncertain_claim(csv, "mashmellows172@gmail.com", tmp_path)
    with pytest.raises(RuntimeError, match="envío incierto"):
        send_csv(csv, sig, "", "mashmellows172@gmail.com", tmp_path, mode="smtp", smtp=smtp)
