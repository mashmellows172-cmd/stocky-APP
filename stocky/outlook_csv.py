"""Entrega un CSV por correo usando Outlook clásico o SMTP directo."""

from __future__ import annotations

import hashlib
import re
import smtplib
import ssl
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from email.message import EmailMessage
from pathlib import Path
from tempfile import TemporaryDirectory


@dataclass(frozen=True, slots=True)
class SmtpSettings:
    """Parámetros de conexión SMTP para envío directo (p. ej. Gmail)."""

    host: str = "smtp.gmail.com"
    port: int = 587
    user: str = ""
    password: str = ""
    use_ssl: bool = False

    def is_configured(self) -> bool:
        return bool(self.host.strip() and valid_address(self.user.strip()) and self.password)


class DuplicateDeliveryError(RuntimeError):
    """El mismo CSV ya se entregó hoy al destinatario."""


class UncertainDeliveryError(RuntimeError):
    """El intento de envío quedó en estado incierto y no debe reintentarse automáticamente."""


def valid_address(address: str) -> bool:
    return re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", address) is not None


def source_signature(path: Path) -> tuple[int, int]:
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns


def available_outlook_accounts() -> list[str]:
    """Devuelve las cuentas SMTP configuradas en Outlook clásico, si está disponible."""
    try:
        import pythoncom
        from win32com.client import Dispatch
    except Exception:
        return []
    pythoncom.CoInitialize()
    try:
        try:
            outlook = Dispatch("Outlook.Application")
        except Exception:
            return []
        accounts: list[str] = []
        for item in outlook.Session.Accounts:
            smtp = str(getattr(item, "SmtpAddress", "") or "").strip()
            if smtp and smtp not in accounts:
                accounts.append(smtp)
        return accounts
    except Exception:
        return []
    finally:
        pythoncom.CoUninitialize()


def _notify(on_step: Callable[[str], None] | None, text: str) -> None:
    if on_step is not None:
        try:
            on_step(text)
        except Exception:
            pass


def _send_outlook(
    path: Path,
    data: bytes,
    sender: str,
    recipient: str,
    claim: Path,
    force: bool = False,
    on_step: Callable[[str], None] | None = None,
) -> str:
    _notify(on_step, "Conectando con Outlook clásico…")
    try:
        import pythoncom
        from win32com.client import Dispatch
    except Exception as exc:
        raise RuntimeError("Outlook clásico no está disponible para enviar el CSV.") from exc

    try:
        pythoncom.CoInitialize()
    except Exception as exc:
        raise RuntimeError("No se pudo inicializar COM para Outlook clásico.") from exc
    try:
        try:
            outlook = Dispatch("Outlook.Application")
            accounts = list(outlook.Session.Accounts)
        except Exception as exc:
            raise RuntimeError("Outlook clásico no está disponible para enviar el CSV.") from exc
        if sender:
            account = next(
                (item for item in accounts if str(getattr(item, "SmtpAddress", "")).lower() == sender.lower()),
                None,
            )
            if account is None:
                raise RuntimeError("La cuenta emisora indicada no está configurada en Outlook clásico.")
        elif len(accounts) == 1:
            account = accounts[0]
            sender = str(getattr(account, "SmtpAddress", "")).strip()
        else:
            raise RuntimeError("Indicá la cuenta emisora de Outlook en «Configurar correo».")

        _notify(on_step, f"Preparando adjunto {path.name} en Outlook…")
        with TemporaryDirectory(prefix="stocky-correo-") as folder:
            attachment = Path(folder) / path.name
            attachment.write_bytes(data)
            try:
                mail = outlook.CreateItem(0)
                mail.SendUsingAccount = account
                if sender and str(getattr(mail.SendUsingAccount, "SmtpAddress", "")).lower() != sender.lower():
                    raise RuntimeError("Outlook no pudo seleccionar la cuenta emisora indicada.")
                mail.To = recipient
                mail.Subject = f"Stocky · {path.name}"
                mail.Body = "Adjunto el CSV original del reporte procesado en Stocky."
                mail.Attachments.Add(str(attachment))
            except RuntimeError:
                raise
            except Exception as exc:
                raise RuntimeError(f"Outlook no pudo preparar el correo: {exc}") from exc
            if not _reserve_claim(claim, force):
                return _previous_delivery(claim)
            _notify(on_step, f"Enviando correo a {recipient}…")
            try:
                mail.Send()
                claim.write_text("queued", encoding="ascii")
            except Exception as exc:
                raise UncertainDeliveryError(
                    "Resultado incierto. Revisa Enviados y Bandeja de salida antes de reenviar."
                ) from exc
        return f"CSV entregado a Outlook ({recipient})"
    finally:
        pythoncom.CoUninitialize()


def _send_smtp(
    path: Path,
    data: bytes,
    sender: str,
    recipient: str,
    smtp: SmtpSettings,
    claim: Path,
    force: bool = False,
    on_step: Callable[[str], None] | None = None,
) -> str:
    if not smtp.is_configured():
        raise ValueError("Completa servidor, usuario y contraseña de aplicación en «Configurar correo».")
    smtp_user = smtp.user.strip()
    effective_sender = (
        sender if (valid_address(sender) and sender.lower() == smtp_user.lower()) else smtp_user
    )
    message = EmailMessage()
    message["From"] = effective_sender
    message["To"] = recipient
    message["Subject"] = f"Stocky · {path.name}"
    message.set_content("Adjunto el CSV original del reporte procesado en Stocky.")
    message.add_attachment(data, maintype="text", subtype="csv", filename=path.name)

    context = ssl.create_default_context()
    if not _reserve_claim(claim, force):
        return _previous_delivery(claim)
    _notify(on_step, f"Conectando con {smtp.host.strip()}:{smtp.port}…")
    try:
        if smtp.use_ssl or smtp.port == 465:
            with smtplib.SMTP_SSL(smtp.host.strip(), smtp.port, timeout=15, context=context) as client:
                _notify(on_step, "Autenticando cuenta SMTP…")
                client.login(smtp_user, smtp.password)
                _notify(on_step, f"Enviando {path.name} a {recipient}…")
                client.send_message(message)
        else:
            with smtplib.SMTP(smtp.host.strip(), smtp.port, timeout=15) as client:
                client.ehlo()
                client.starttls(context=context)
                client.ehlo()
                _notify(on_step, "Autenticando cuenta SMTP…")
                client.login(smtp_user, smtp.password)
                _notify(on_step, f"Enviando {path.name} a {recipient}…")
                client.send_message(message)
        claim.write_text("queued", encoding="ascii")
    except smtplib.SMTPAuthenticationError as exc:
        _clear_unconfirmed_claim(claim)
        raise RuntimeError(
            "El servidor rechazó el usuario o contraseña. Si usás Gmail, usá una contraseña de aplicación."
        ) from exc
    except OSError as exc:
        _clear_unconfirmed_claim(claim)
        raise RuntimeError(f"No se pudo conectar con {smtp.host}:{smtp.port} ({exc}).") from exc
    except Exception as exc:
        raise RuntimeError("Resultado incierto al enviar por SMTP. Verificá tu bandeja de enviados.") from exc
    return f"CSV enviado por correo a {recipient}"


def _reserve_claim(claim: Path, force: bool) -> bool:
    """Reserva el envío; devuelve False si ya existía y no es forzado."""
    if not force:
        try:
            claim.touch(exist_ok=False)
            return True
        except FileExistsError:
            return False
    claim.touch(exist_ok=True)
    return True


def _clear_unconfirmed_claim(claim: Path) -> None:
    try:
        if claim.exists() and claim.read_text(encoding="ascii") != "queued":
            claim.unlink(missing_ok=True)
    except OSError:
        pass


def _prune_old_claims(correo_dir: Path, keep_days: int = 7) -> None:
    cutoff = date.today() - timedelta(days=keep_days)
    try:
        for child in correo_dir.iterdir():
            if not child.is_dir():
                continue
            try:
                folder_date = date.fromisoformat(child.name)
            except ValueError:
                continue
            if folder_date < cutoff:
                for file in child.iterdir():
                    file.unlink(missing_ok=True)
                child.rmdir()
    except OSError:
        pass


def send_csv(
    path: Path,
    signature: tuple[int, int],
    sender: str,
    recipient: str,
    config_dir: Path,
    *,
    mode: str = "auto",
    smtp: SmtpSettings | None = None,
    force: bool = False,
    on_step: Callable[[str], None] | None = None,
) -> str:
    """Entrega un CSV por Outlook clásico o SMTP y previene duplicados diarios."""
    _notify(on_step, "Validando archivo CSV y destinatario…")
    path = Path(path)
    sender = (sender or "").strip()
    recipient = (recipient or "").strip()
    if path.suffix.lower() != ".csv" or not valid_address(recipient):
        raise ValueError("Selecciona un CSV y completa una dirección de destino válida.")
    if mode == "outlook" and not valid_address(sender):
        raise ValueError("Selecciona un CSV y completa las direcciones de correo.")
    if mode == "auto" and sender and not valid_address(sender):
        raise ValueError("La cuenta emisora no tiene un formato de correo válido.")

    if source_signature(path) != signature:
        raise ValueError("El CSV cambió durante la preparación.")
    data = path.read_bytes()
    if source_signature(path) != signature:
        raise ValueError("El CSV cambió mientras se leía.")

    correo_dir = Path(config_dir) / "correo"
    _prune_old_claims(correo_dir)
    day = correo_dir / date.today().isoformat()
    key = hashlib.sha256(hashlib.sha256(data).digest() + recipient.lower().encode("ascii")).hexdigest()
    day.mkdir(parents=True, exist_ok=True)
    claim = day / key
    if claim.exists() and not force:
        return _previous_delivery(claim)

    if mode == "smtp":
        return _send_smtp(path, data, sender, recipient, smtp or SmtpSettings(), claim, force=force, on_step=on_step)
    if mode == "outlook":
        return _send_outlook(path, data, sender, recipient, claim, force=force, on_step=on_step)

    # Modo automático: intenta Outlook clásico si hay cuenta emisora (o sin SMTP configurado);
    # si Outlook no está disponible y SMTP sí está configurado, usa SMTP como respaldo.
    if not sender and smtp and smtp.is_configured():
        return _send_smtp(path, data, sender, recipient, smtp, claim, force=force, on_step=on_step)
    try:
        return _send_outlook(path, data, sender, recipient, claim, force=force, on_step=on_step)
    except UncertainDeliveryError:
        raise
    except RuntimeError:
        if smtp and smtp.is_configured():
            return _send_smtp(path, data, sender, recipient, smtp, claim, force=force, on_step=on_step)
        raise


def _claim_path(path: Path, recipient: str, config_dir: Path) -> Path | None:
    path = Path(path)
    recipient = (recipient or "").strip()
    if not path.is_file() or not valid_address(recipient):
        return None
    data = path.read_bytes()
    day = Path(config_dir) / "correo" / date.today().isoformat()
    key = hashlib.sha256(hashlib.sha256(data).digest() + recipient.lower().encode("ascii")).hexdigest()
    return day / key


def already_sent_today(path: Path, recipient: str, config_dir: Path) -> bool:
    """Indica si el mismo CSV ya figura como enviado hoy al destinatario."""
    claim = _claim_path(path, recipient, config_dir)
    if claim is None:
        return False
    try:
        return claim.exists() and claim.read_text(encoding="ascii") == "queued"
    except OSError:
        return False


def has_uncertain_claim(path: Path, recipient: str, config_dir: Path) -> bool:
    """Indica si quedó un intento sin confirmar hoy para ese CSV y destinatario."""
    claim = _claim_path(path, recipient, config_dir)
    if claim is None:
        return False
    try:
        return claim.exists() and claim.read_text(encoding="ascii") != "queued"
    except OSError:
        return False


def _previous_delivery(claim: Path) -> str:
    if claim.read_text(encoding="ascii") != "queued":
        raise RuntimeError("Hay un envío incierto. Revisa Enviados y Bandeja de salida.")
    return "Este CSV ya se envió hoy para este destinatario"
