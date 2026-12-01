"""Entrega un CSV a la cuenta indicada de Outlook clásico."""

from __future__ import annotations

import hashlib
import re
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory


def valid_address(address: str) -> bool:
    return re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", address) is not None


def source_signature(path: Path) -> tuple[int, int]:
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns


def send_csv(path: Path, signature: tuple[int, int], sender: str, recipient: str, config_dir: Path) -> str:
    """Entrega a Outlook y conserva una reserva local si el resultado es incierto."""
    if path.suffix.lower() != ".csv" or not (valid_address(sender) and valid_address(recipient)):
        raise ValueError("Selecciona un CSV y completa las direcciones de correo.")
    if source_signature(path) != signature:
        raise ValueError("El CSV cambió durante la impresión.")
    data = path.read_bytes()
    if source_signature(path) != signature:
        raise ValueError("El CSV cambió mientras se leía.")

    day = config_dir / "correo" / date.today().isoformat()
    key = hashlib.sha256(hashlib.sha256(data).digest() + recipient.lower().encode("ascii")).hexdigest()
    day.mkdir(parents=True, exist_ok=True)
    claim = day / key
    if claim.exists():
        return _previous_delivery(claim)

    import pythoncom
    from win32com.client import Dispatch

    pythoncom.CoInitialize()
    try:
        try:
            outlook = Dispatch("Outlook.Application")
        except Exception as exc:
            raise RuntimeError("Outlook clásico no está disponible para enviar el CSV.") from exc
        account = next(
            (item for item in outlook.Session.Accounts if str(item.SmtpAddress).lower() == sender.lower()),
            None,
        )
        if account is None:
            raise RuntimeError("La cuenta emisora indicada no está configurada en Outlook clásico.")
        with TemporaryDirectory(prefix="stocky-correo-") as folder:
            attachment = Path(folder) / path.name
            attachment.write_bytes(data)
            mail = outlook.CreateItem(0)
            mail.SendUsingAccount = account
            if str(getattr(mail.SendUsingAccount, "SmtpAddress", "")).lower() != sender.lower():
                raise RuntimeError("Outlook no pudo seleccionar la cuenta emisora indicada.")
            mail.To = recipient
            mail.Subject = f"Stocky · {path.name}"
            mail.Body = "Adjunto el CSV original del reporte procesado en Stocky."
            mail.Attachments.Add(str(attachment))
            try:
                claim.touch(exist_ok=False)
            except FileExistsError:
                return _previous_delivery(claim)
            try:
                mail.Send()
                claim.write_text("queued", encoding="ascii")
            except Exception as exc:
                raise RuntimeError("Resultado incierto. Revisa Enviados y Bandeja de salida antes de reenviar.") from exc
        return "CSV entregado a Outlook"
    finally:
        pythoncom.CoUninitialize()


def _previous_delivery(claim: Path) -> str:
    if claim.read_text(encoding="ascii") != "queued":
        raise RuntimeError("Hay un envío incierto. Revisa Enviados y Bandeja de salida.")
    return "Este CSV ya se entregó hoy a Outlook para este destinatario"
