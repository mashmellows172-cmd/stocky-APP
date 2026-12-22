"""Backend de exportación normalizada y sincronización sin privilegios de administrador."""

from __future__ import annotations

import base64
import csv
import hashlib
import http.client
import io
import json
import os
import re
import ssl
import stat
import tempfile
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

from .areas import area_name
from .models import StockReport, StockRow
from .presets import SYNC_CLOUD_PROVIDERS, SYNC_WEBHOOK_METHODS, Config

CSV_COLUMNS = (
    "area",
    "area_nombre",
    "rubro",
    "plu",
    "codigo_barras",
    "codigos_alternativos",
    "descripcion",
    "un_emp",
    "un_despa",
    "existencia",
    "disponible",
    "precio",
    "costo",
)

SCHEMA_VERSION = 1

_STATE_LOCK = threading.Lock()
_MAX_HTTP_RESPONSE_BYTES = 5 * 1024 * 1024
_RESERVED_WINDOWS_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)
_TEMP_SUFFIXES = (".tmp", ".temp", ".part", ".crdownload", ".download", ".swp", ".bak", ".lock")
_GITHUB_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")
_GITHUB_REPO_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
_GITHUB_BRANCH_RE = re.compile(r"^[A-Za-z0-9._/-]{1,128}$")
_GITHUB_DIR_SEG_RE = re.compile(r"^[A-Za-z0-9._ -]{1,128}$")
_HEADER_NAME_RE = re.compile(r"^[A-Za-z0-9-]+$")
_BOT_PATH_RE = re.compile(r"(?<=/)bot[^/\s?#]+")
_BOT_TOKEN_RE = re.compile(r"\bbot[0-9]+:[A-Za-z0-9_-]+\b")

__all__ = [
    "CSV_COLUMNS",
    "SCHEMA_VERSION",
    "SYNC_CLOUD_PROVIDERS",
    "SYNC_WEBHOOK_METHODS",
    "SyncConfigError",
    "SyncSecurityError",
    "SyncDeliveryError",
    "SyncBundle",
    "ChannelResult",
    "SyncSummary",
    "build_normalized_csv",
    "build_normalized_json",
    "build_sync_bundle",
    "atomic_write_bytes",
    "export_normalized_files",
    "validate_https_url",
    "sync_to_folder",
    "sync_to_telegram",
    "test_telegram_connection",
    "detect_telegram_chat_id",
    "sync_to_github",
    "sync_to_webhook",
    "test_cloud_connection",
    "run_sync",
    "FolderWatcher",
]


class SyncConfigError(ValueError):
    """Error de configuración faltante o inválida para sincronización."""


class SyncSecurityError(ValueError):
    """Violación de reglas de seguridad de URL, ruta o sanitización."""


class SyncDeliveryError(RuntimeError):
    """Error al entregar archivos o payload a un canal de sincronización."""


@dataclass(frozen=True, slots=True)
class SyncBundle:
    """Paquete normalizado listo para exportar o transmitir."""

    csv_bytes: bytes
    json_bytes: bytes
    sha256: str
    item_count: int
    generated_at: str
    source_file: str = ""
    raw_csv_bytes: bytes | None = None
    raw_csv_name: str = ""
    dependencia: str = ""
    fecha: str = ""
    hora: str = ""


@dataclass(frozen=True, slots=True)
class ChannelResult:
    """Resultado de sincronización para un canal individual."""

    channel: str
    ok: bool
    skipped: bool = False
    target: str = ""
    message: str = ""
    sha256: str = ""
    files: tuple[str, ...] = ()

    @property
    def status(self) -> str:
        if self.skipped:
            return "skipped"
        return "ok" if self.ok else "error"


@dataclass(frozen=True, slots=True)
class SyncSummary:
    """Resumen agregado de una ejecución de ``run_sync``."""

    sha256: str
    item_count: int
    results: tuple[ChannelResult, ...]
    bundle: SyncBundle | None = None

    @property
    def ok(self) -> bool:
        return all(item.ok for item in self.results)

    @property
    def sent_count(self) -> int:
        return sum(1 for item in self.results if item.ok and not item.skipped)

    @property
    def skipped_count(self) -> int:
        return sum(1 for item in self.results if item.skipped)

    @property
    def error_count(self) -> int:
        return sum(1 for item in self.results if not item.ok)

    @property
    def errors(self) -> tuple[ChannelResult, ...]:
        return tuple(item for item in self.results if not item.ok)


# ------------------------------------------------------------------ sanitización y seguridad


def _redact_secrets(text: str, *secrets: str) -> str:
    cleaned = str(text)
    for secret in secrets:
        token = (secret or "").strip()
        if not token:
            continue
        cleaned = cleaned.replace(f"bot{token}", "bot<REDACTED>")
        cleaned = cleaned.replace(token, "<REDACTED>")
    cleaned = _BOT_PATH_RE.sub("bot<REDACTED>", cleaned)
    cleaned = _BOT_TOKEN_RE.sub("bot<REDACTED>", cleaned)
    return cleaned


def _has_control_or_whitespace(text: str) -> bool:
    return any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in text)


def validate_https_url(url: str) -> str:
    """Exige HTTPS salvo localhost/127.0.0.1/[::1] y rechaza credenciales embebidas."""
    if not isinstance(url, str):
        raise SyncSecurityError("La URL debe ser una cadena de texto.")
    cleaned = url.strip()
    if not cleaned or _has_control_or_whitespace(cleaned):
        raise SyncSecurityError("La URL está vacía o contiene caracteres no válidos.")
    parsed = urlsplit(cleaned)
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise SyncSecurityError("La URL no puede contener credenciales embebidas (user:pass@).")
    try:
        _ = parsed.port
    except ValueError as exc:
        raise SyncSecurityError("La URL contiene un puerto inválido.") from exc
    host = (parsed.hostname or "").lower()
    if not host:
        raise SyncSecurityError("La URL debe incluir un host válido.")
    scheme = parsed.scheme.lower()
    if scheme == "https":
        return cleaned
    if scheme == "http" and host in ("localhost", "127.0.0.1", "::1"):
        return cleaned
    raise SyncSecurityError("Solo se permiten URLs HTTPS (o HTTP únicamente hacia localhost/127.0.0.1/[::1]).")


def _origin_of(url: str) -> tuple[str, str, int]:
    parsed = urlsplit(url)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    port = parsed.port
    if port is None:
        port = 443 if scheme == "https" else 80
    return scheme, host, port


class _SafeRedirectHandler(HTTPRedirectHandler):
    """Valida redirecciones HTTP y remueve encabezados de autorización entre orígenes."""

    def __init__(self, sensitive_headers: tuple[str, ...] = ("Authorization",)) -> None:
        self._sensitive = {h.lower() for h in sensitive_headers if h}
        self._sensitive.update({"authorization", "proxy-authorization", "cookie"})

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        resolved = urljoin(req.full_url, newurl)
        validate_https_url(resolved)
        cross_origin = _origin_of(req.full_url) != _origin_of(resolved)
        new_req = super().redirect_request(req, fp, code, msg, headers, resolved)
        if new_req is not None and cross_origin:
            for target_req in (req, new_req):
                for hdr_dict in (target_req.headers, target_req.unredirected_hdrs):
                    for key in list(hdr_dict.keys()):
                        if key.lower() in self._sensitive:
                            del hdr_dict[key]
        return new_req


def _sanitize_raw_csv_filename(filename: str) -> str:
    raw = str(filename or "").replace("\\", "/").split("/")[-1]
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        raise SyncSecurityError("El nombre del archivo CSV contiene caracteres de control.")
    cleaned = re.sub(r"[^A-Za-z0-9._ -]+", "_", raw).strip(" .")
    if not cleaned or cleaned in (".", ".."):
        raise SyncSecurityError("Nombre de archivo CSV inválido.")
    stem = cleaned.split(".")[0].upper()
    if stem in _RESERVED_WINDOWS_NAMES:
        cleaned = f"raw_{cleaned}"
    if not cleaned.lower().endswith(".csv"):
        cleaned = f"{cleaned}.csv"
    if cleaned.lower() in ("stock_actual.csv", "stock_actual.json"):
        cleaned = f"raw_{cleaned}"
    return cleaned


def _sanitize_github_owner(owner: str) -> str:
    val = (owner or "").strip()
    if not val:
        raise SyncConfigError("Falta el propietario (owner) de GitHub.")
    if not _GITHUB_OWNER_RE.fullmatch(val):
        raise SyncSecurityError("El propietario de GitHub contiene caracteres o formato inválido.")
    return val


def _sanitize_github_repo(repo: str) -> str:
    val = (repo or "").strip()
    if not val:
        raise SyncConfigError("Falta el repositorio de GitHub.")
    if val in (".", "..") or ".." in val or not _GITHUB_REPO_RE.fullmatch(val):
        raise SyncSecurityError("El repositorio de GitHub contiene caracteres o formato inválido.")
    return val


def _sanitize_github_branch(branch: str) -> str:
    val = (branch or "").strip() or "main"
    if (
        ".." in val
        or "//" in val
        or "@{" in val
        or val.startswith(("/", "."))
        or val.endswith(("/", ".", ".lock"))
        or not _GITHUB_BRANCH_RE.fullmatch(val)
    ):
        raise SyncSecurityError("La rama de GitHub contiene caracteres o formato inválido.")
    return val


def _sanitize_github_dir(remote_dir: str) -> str:
    raw = (remote_dir or "").strip().replace("\\", "/").strip("/")
    if not raw:
        return ""
    segments: list[str] = []
    for seg in raw.split("/"):
        if not seg or seg in (".", "..") or not _GITHUB_DIR_SEG_RE.fullmatch(seg):
            raise SyncSecurityError("La carpeta remota de GitHub contiene segmentos inválidos.")
        if seg.strip() != seg:
            raise SyncSecurityError("La carpeta remota de GitHub contiene espacios al inicio o final de un segmento.")
        segments.append(seg)
    return "/".join(segments)


def _sanitize_token(token: str, label: str) -> str:
    val = (token or "").strip()
    if not val:
        raise SyncConfigError(f"Falta el token de {label}.")
    if any(ch in ("\r", "\n", "\x00") for ch in val):
        raise SyncSecurityError(f"El token de {label} contiene caracteres no permitidos.")
    return val


def _sanitize_header_name(header: str) -> str:
    val = (header or "").strip() or "Authorization"
    if not _HEADER_NAME_RE.fullmatch(val):
        raise SyncSecurityError("El nombre del encabezado HTTP de autenticación es inválido.")
    return val


# ------------------------------------------------------------------ normalización y exportación


def _filtered_rows(report: StockReport, include_zero_stock: bool) -> list[StockRow]:
    if include_zero_stock:
        return list(report.rows)
    return [row for row in report.rows if row.disponible > 0]


def _row_to_csv_values(row: StockRow) -> list[object]:
    return [
        row.area,
        area_name(row.area) or "",
        row.rubro,
        row.plu,
        row.barcode,
        ";".join(code for code in row.alt_barcodes if code),
        row.desc,
        row.un_emp,
        row.un_despa,
        row.existencia,
        row.disponible,
        row.precio,
        row.costo,
    ]


def _row_to_json_dict(row: StockRow) -> dict[str, object]:
    return {
        "area": row.area,
        "area_nombre": area_name(row.area) or "",
        "rubro": row.rubro,
        "plu": row.plu,
        "codigo_barras": row.barcode,
        "codigos_alternativos": [code for code in row.alt_barcodes if code],
        "descripcion": row.desc,
        "un_emp": row.un_emp,
        "un_despa": row.un_despa,
        "existencia": row.existencia,
        "disponible": row.disponible,
        "precio": row.precio,
        "costo": row.costo,
    }


def _safe_source_label(source: Path | str | None) -> str:
    if source is None:
        return ""
    text = str(source).strip()
    if not text:
        return ""
    name = text.replace("\\", "/").split("/")[-1]
    return re.sub(r"[\x00-\x1f\x7f]+", "", name)


def build_normalized_csv(report: StockReport, *, include_zero_stock: bool = True) -> bytes:
    """Genera ``stock_actual.csv`` en UTF-8-SIG, RFC-4180 y CRLF con 13 columnas."""
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, dialect="excel", lineterminator="\r\n")
    writer.writerow(CSV_COLUMNS)
    for row in _filtered_rows(report, include_zero_stock):
        writer.writerow(_row_to_csv_values(row))
    return buf.getvalue().encode("utf-8-sig")


def build_normalized_json(
    report: StockReport,
    *,
    include_zero_stock: bool = True,
    generated_at: str | None = None,
    source_file: str | None = None,
) -> bytes:
    """Genera ``stock_actual.json`` en UTF-8 con esquema versionado y metadatos."""
    rows = _filtered_rows(report, include_zero_stock)
    timestamp = generated_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    resolved_source = _safe_source_label(source_file if source_file is not None else report.source)
    payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": timestamp,
        "source_file": resolved_source,
        "dependencia": report.dependencia,
        "fecha": report.fecha,
        "hora": report.hora,
        "item_count": len(rows),
        "unknown_lines": report.unknown_lines,
        "conflicts": report.conflicts,
        "items": [_row_to_json_dict(row) for row in rows],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def build_sync_bundle(
    report: StockReport,
    *,
    include_zero_stock: bool = True,
    include_raw_csv: bool = True,
    raw_csv_path: Path | str | None = None,
    generated_at: str | None = None,
) -> SyncBundle:
    """Construye el paquete canónico con CSV, JSON, SHA-256 y copia opcional del CSV original."""
    timestamp = generated_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    candidate_source = Path(raw_csv_path) if raw_csv_path is not None else report.source
    source_label = _safe_source_label(candidate_source)

    csv_bytes = build_normalized_csv(report, include_zero_stock=include_zero_stock)
    json_bytes = build_normalized_json(
        report,
        include_zero_stock=include_zero_stock,
        generated_at=timestamp,
        source_file=source_label,
    )
    sha256 = hashlib.sha256(csv_bytes).hexdigest()
    item_count = len(_filtered_rows(report, include_zero_stock))

    raw_csv_bytes: bytes | None = None
    raw_csv_name = ""
    if include_raw_csv and candidate_source is not None:
        src_path = Path(candidate_source)
        if src_path.suffix.lower() == ".csv" and src_path.is_file() and not src_path.is_symlink():
            raw_csv_name = _sanitize_raw_csv_filename(src_path.name)
            raw_csv_bytes = src_path.read_bytes()

    return SyncBundle(
        csv_bytes=csv_bytes,
        json_bytes=json_bytes,
        sha256=sha256,
        item_count=item_count,
        generated_at=timestamp,
        source_file=source_label,
        raw_csv_bytes=raw_csv_bytes,
        raw_csv_name=raw_csv_name,
        dependencia=report.dependencia,
        fecha=report.fecha,
        hora=report.hora,
    )


def atomic_write_bytes(path: Path | str, data: bytes) -> Path:
    """Escribe ``data`` de forma atómica usando temporal en el mismo directorio, fsync y os.replace."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.name}.",
        suffix=".tmp",
        dir=str(target.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        handle = os.fdopen(fd, "wb")
    except BaseException:
        os.close(fd)
        tmp_path.unlink(missing_ok=True)
        raise
    try:
        with handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    return target


def export_normalized_files(
    source: SyncBundle | StockReport,
    dest_dir: Path | str,
    *,
    include_zero_stock: bool = True,
    include_raw_csv: bool = True,
) -> list[Path]:
    """Exporta ``stock_actual.csv``, ``stock_actual.json`` y copia opcional del CSV original."""
    bundle = (
        source
        if isinstance(source, SyncBundle)
        else build_sync_bundle(
            source,
            include_zero_stock=include_zero_stock,
            include_raw_csv=include_raw_csv,
        )
    )
    folder = Path(dest_dir)
    if folder.is_symlink():
        raise SyncSecurityError("La carpeta destino no puede ser un enlace simbólico.")
    if folder.exists() and not folder.is_dir():
        raise SyncConfigError("La ruta destino no es una carpeta válida.")
    folder.mkdir(parents=True, exist_ok=True)
    resolved_folder = folder.resolve()

    written = [
        atomic_write_bytes(resolved_folder / "stock_actual.csv", bundle.csv_bytes),
        atomic_write_bytes(resolved_folder / "stock_actual.json", bundle.json_bytes),
    ]
    if include_raw_csv and bundle.raw_csv_bytes is not None and bundle.raw_csv_name:
        safe_raw = _sanitize_raw_csv_filename(bundle.raw_csv_name)
        raw_target = (resolved_folder / safe_raw).resolve()
        if not raw_target.is_relative_to(resolved_folder):
            raise SyncSecurityError("La ruta del CSV original escapa de la carpeta destino.")
        written.append(atomic_write_bytes(raw_target, bundle.raw_csv_bytes))
    return written


# ------------------------------------------------------------------ estado y deduplicación


def _default_config_dir() -> Path:
    return Path(os.environ.get("APPDATA", Path.home())) / "Stocky"


def _state_file(config_dir: Path | None) -> Path:
    base = Path(config_dir) if config_dir is not None else _default_config_dir()
    return base / "sync" / "state.json"


def _dedupe_key(channel: str, target_key: str) -> str:
    return hashlib.sha256(f"{channel}:{target_key}".encode("utf-8")).hexdigest()


def _load_state_unlocked(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError, UnicodeDecodeError):
        return {"version": 1, "entries": {}}
    if not isinstance(data, dict) or not isinstance(data.get("entries"), dict):
        return {"version": 1, "entries": {}}
    return data


def _is_already_synced(config_dir: Path | None, channel: str, target_key: str, sha256: str) -> bool:
    key = _dedupe_key(channel, target_key)
    path = _state_file(config_dir)
    with _STATE_LOCK:
        state = _load_state_unlocked(path)
        entry = state["entries"].get(key)
        return isinstance(entry, dict) and entry.get("sha256") == sha256


def _record_synced(config_dir: Path | None, channel: str, target_key: str, sha256: str) -> None:
    key = _dedupe_key(channel, target_key)
    path = _state_file(config_dir)
    with _STATE_LOCK:
        state = _load_state_unlocked(path)
        state["entries"][key] = {
            "channel": channel,
            "sha256": sha256,
            "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        atomic_write_bytes(path, json.dumps(state, ensure_ascii=False, indent=2).encode("utf-8"))


# ------------------------------------------------------------------ utilidades HTTP


def _http_request(
    url: str,
    *,
    method: str = "GET",
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 20.0,
    sensitive_headers: tuple[str, ...] = ("Authorization",),
    secrets: tuple[str, ...] = (),
    max_attempts: int = 3,
    backoff_sec: float = 0.05,
) -> tuple[int, bytes]:
    validated = validate_https_url(url)
    req_headers = {"User-Agent": "Stocky-Sync/1.0", **(headers or {})}
    attempts = max(1, int(max_attempts))
    for attempt in range(attempts):
        req = Request(validated, data=data, headers=req_headers, method=method)
        opener = build_opener(
            HTTPSHandler(context=ssl.create_default_context()),
            _SafeRedirectHandler(sensitive_headers=sensitive_headers),
        )
        try:
            with opener.open(req, timeout=timeout) as resp:
                status = getattr(resp, "status", resp.getcode())
                body = resp.read(_MAX_HTTP_RESPONSE_BYTES + 1)
                if len(body) > _MAX_HTTP_RESPONSE_BYTES:
                    raise SyncDeliveryError("La respuesta remota excede el límite de tamaño esperado.")
                return int(status), body
        except SyncSecurityError:
            raise
        except HTTPError as exc:
            retryable = exc.code == 429 or 500 <= exc.code < 600
            if retryable and attempt + 1 < attempts:
                delay = backoff_sec * (2**attempt)
                try:
                    retry_after = float(exc.headers.get("Retry-After", "")) if exc.headers else 0.0
                    if retry_after > 0:
                        delay = min(2.0, retry_after)
                except (TypeError, ValueError):
                    pass
                if delay > 0:
                    time.sleep(delay)
                continue
            err_body = ""
            try:
                err_body = exc.read(1024).decode("utf-8", errors="replace").strip()
            except Exception:
                pass
            detail = f"HTTP {exc.code}" + (f": {err_body}" if err_body else "")
            raise SyncDeliveryError(_redact_secrets(detail, *secrets)) from None
        except (URLError, OSError, TimeoutError, http.client.HTTPException) as exc:
            if attempt + 1 < attempts:
                if backoff_sec > 0:
                    time.sleep(backoff_sec * (2**attempt))
                continue
            raise SyncDeliveryError(_redact_secrets(f"Error de red: {exc}", *secrets)) from None
    raise SyncDeliveryError("Error de red al completar la solicitud.")


def _build_multipart_form(
    fields: dict[str, str],
    file_field: str,
    filename: str,
    content_type: str,
    data: bytes,
) -> tuple[bytes, str]:
    boundary = f"----StockySync{uuid.uuid4().hex}"
    safe_name = filename.replace('"', "_").replace("\r", "").replace("\n", "")
    parts: list[bytes] = []
    for name, value in fields.items():
        parts.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
                f"{value}\r\n"
            ).encode("utf-8")
        )
    parts.append(
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{file_field}"; filename="{safe_name}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode("utf-8")
    )
    parts.append(data)
    parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


# ------------------------------------------------------------------ canales


def sync_to_folder(
    bundle: SyncBundle,
    folder: Path | str,
    *,
    config_dir: Path | None = None,
    include_raw_csv: bool = True,
    force: bool = False,
) -> ChannelResult:
    """Sincroniza el paquete hacia una carpeta local usando escritura atómica."""
    if not folder or not str(folder).strip():
        raise SyncConfigError("Falta la carpeta destino de sincronización.")
    dest_dir = Path(str(folder).strip())
    if dest_dir.is_symlink():
        raise SyncSecurityError("La carpeta destino no puede ser un enlace simbólico.")
    if dest_dir.exists() and not dest_dir.is_dir():
        raise SyncConfigError("La ruta destino no es una carpeta válida.")

    target_key = str(dest_dir.resolve())
    if not force and _is_already_synced(config_dir, "folder", target_key, bundle.sha256):
        return ChannelResult(
            channel="folder",
            ok=True,
            skipped=True,
            target=str(dest_dir),
            message="Sin cambios (ya sincronizado en carpeta).",
            sha256=bundle.sha256,
        )

    try:
        written = export_normalized_files(bundle, dest_dir, include_raw_csv=include_raw_csv)
    except OSError as exc:
        raise SyncDeliveryError(f"No se pudo escribir en la carpeta destino: {exc}") from exc

    _record_synced(config_dir, "folder", target_key, bundle.sha256)
    return ChannelResult(
        channel="folder",
        ok=True,
        skipped=False,
        target=str(dest_dir),
        message=f"Sincronizado en carpeta ({len(written)} archivos).",
        sha256=bundle.sha256,
        files=tuple(str(p) for p in written),
    )


def _validate_telegram_token(token: str) -> str:
    val = _sanitize_token(token, "Telegram")
    if _has_control_or_whitespace(val) or any(ch in val for ch in ("/", "?", "#", "&")):
        raise SyncSecurityError("El token del bot de Telegram contiene caracteres inválidos.")
    return val


def _validate_telegram_chat_id(chat_id: str) -> str:
    val = (chat_id or "").strip()
    if not val:
        raise SyncConfigError("Falta el chat_id de Telegram.")
    if _has_control_or_whitespace(val):
        raise SyncSecurityError("El chat_id de Telegram contiene caracteres inválidos.")
    return val


def _parse_telegram_json(raw: bytes, token: str) -> dict:
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SyncDeliveryError(_redact_secrets(f"Respuesta inválida de Telegram: {exc}", token)) from None
    if not isinstance(payload, dict) or not payload.get("ok"):
        desc = payload.get("description") if isinstance(payload, dict) else "Respuesta inesperada"
        raise SyncDeliveryError(_redact_secrets(f"Telegram rechazó la solicitud: {desc}", token))
    return payload


def test_telegram_connection(
    token: str,
    chat_id: str = "",
    *,
    timeout: float = 10.0,
    api_base: str = "https://api.telegram.org",
) -> tuple[bool, str]:
    """Verifica el token de Telegram con getMe y opcionalmente getChat."""
    raw_token = (token or "").strip()
    try:
        clean_token = _validate_telegram_token(raw_token)
        base = validate_https_url(api_base).rstrip("/")
        _, body = _http_request(
            f"{base}/bot{clean_token}/getMe",
            method="GET",
            timeout=timeout,
            secrets=(clean_token,),
        )
        me_data = _parse_telegram_json(body, clean_token)
        bot_info = me_data.get("result") or {}
        username = bot_info.get("username") or bot_info.get("first_name") or "bot"
        msg = f"Bot conectado: @{username}"

        clean_chat = (chat_id or "").strip()
        if clean_chat:
            _validate_telegram_chat_id(clean_chat)
            _, chat_body = _http_request(
                f"{base}/bot{clean_token}/getChat?chat_id={quote(clean_chat, safe='')}",
                method="GET",
                timeout=timeout,
                secrets=(clean_token,),
            )
            chat_data = _parse_telegram_json(chat_body, clean_token)
            chat_info = chat_data.get("result") or {}
            chat_label = chat_info.get("title") or chat_info.get("username") or clean_chat
            msg += f" · Chat OK ({chat_label})"
        return True, msg
    except Exception as exc:
        return False, _redact_secrets(str(exc), raw_token)


def detect_telegram_chat_id(
    token: str,
    *,
    timeout: float = 10.0,
    api_base: str = "https://api.telegram.org",
) -> tuple[bool, str, str]:
    """Obtiene el ``chat_id`` más reciente desde ``getUpdates`` de Telegram."""
    raw_token = (token or "").strip()
    try:
        clean_token = _validate_telegram_token(raw_token)
        base = validate_https_url(api_base).rstrip("/")
        _, body = _http_request(
            f"{base}/bot{clean_token}/getUpdates?limit=20",
            method="GET",
            timeout=timeout,
            secrets=(clean_token,),
        )
        data = _parse_telegram_json(body, clean_token)
        updates = data.get("result") or []
        for item in reversed(updates):
            if not isinstance(item, dict):
                continue
            for key in ("message", "edited_message", "channel_post", "my_chat_member"):
                msg_obj = item.get(key)
                if not isinstance(msg_obj, dict):
                    continue
                chat = msg_obj.get("chat")
                if isinstance(chat, dict) and chat.get("id") is not None:
                    chat_id = str(chat["id"])
                    label = (
                        chat.get("title")
                        or chat.get("username")
                        or chat.get("first_name")
                        or chat_id
                    )
                    return True, chat_id, f"Chat detectado: {label} (ID {chat_id})"
        return (
            False,
            "",
            "No hay mensajes recientes. Abrí tu bot en Telegram, mandale 'hola' y tocá Detectar otra vez.",
        )
    except Exception as exc:
        return False, "", _redact_secrets(str(exc), raw_token)


def sync_to_telegram(
    bundle: SyncBundle,
    token: str,
    chat_id: str,
    *,
    send_json: bool = False,
    config_dir: Path | None = None,
    force: bool = False,
    timeout: float = 20.0,
    api_base: str = "https://api.telegram.org",
) -> ChannelResult:
    """Envía ``stock_actual.csv`` (y opcionalmente ``stock_actual.json``) vía Telegram Bot API."""
    clean_token = _validate_telegram_token(token)
    clean_chat = _validate_telegram_chat_id(chat_id)
    base = validate_https_url(api_base).rstrip("/")

    target_key = f"{clean_chat}:json={int(bool(send_json))}"
    if not force and _is_already_synced(config_dir, "telegram", target_key, bundle.sha256):
        return ChannelResult(
            channel="telegram",
            ok=True,
            skipped=True,
            target=clean_chat,
            message="Sin cambios (ya enviado a Telegram).",
            sha256=bundle.sha256,
        )

    docs: list[tuple[str, str, bytes]] = [
        ("stock_actual.csv", "text/csv; charset=utf-8", bundle.csv_bytes),
    ]
    if send_json:
        docs.append(("stock_actual.json", "application/json", bundle.json_bytes))

    caption = f"Stocky · {bundle.item_count} ítems · SHA-256 {bundle.sha256[:12]}"
    sent_files: list[str] = []
    endpoint = f"{base}/bot{clean_token}/sendDocument"

    for index, (filename, content_type, data) in enumerate(docs):
        fields = {"chat_id": clean_chat}
        if index == 0:
            fields["caption"] = caption
        body, ctype = _build_multipart_form(fields, "document", filename, content_type, data)
        _, resp_bytes = _http_request(
            endpoint,
            method="POST",
            data=body,
            headers={"Content-Type": ctype},
            timeout=timeout,
            secrets=(clean_token,),
        )
        _parse_telegram_json(resp_bytes, clean_token)
        sent_files.append(filename)

    _record_synced(config_dir, "telegram", target_key, bundle.sha256)
    return ChannelResult(
        channel="telegram",
        ok=True,
        skipped=False,
        target=clean_chat,
        message=f"Enviado a Telegram ({', '.join(sent_files)}).",
        sha256=bundle.sha256,
        files=tuple(sent_files),
    )


def sync_to_github(
    bundle: SyncBundle,
    owner: str,
    repo: str,
    token: str,
    *,
    branch: str = "main",
    remote_dir: str = "",
    include_raw_csv: bool = True,
    config_dir: Path | None = None,
    force: bool = False,
    timeout: float = 20.0,
    api_base: str = "https://api.github.com",
) -> ChannelResult:
    """Publica los archivos normalizados en GitHub usando Contents API (GET + PUT base64)."""
    clean_owner = _sanitize_github_owner(owner)
    clean_repo = _sanitize_github_repo(repo)
    clean_branch = _sanitize_github_branch(branch)
    clean_dir = _sanitize_github_dir(remote_dir)
    clean_token = _sanitize_token(token, "GitHub")
    base = validate_https_url(api_base).rstrip("/")

    target_key = f"{clean_owner}/{clean_repo}@{clean_branch}:{clean_dir}"
    if not force and _is_already_synced(config_dir, "github", target_key, bundle.sha256):
        return ChannelResult(
            channel="github",
            ok=True,
            skipped=True,
            target=f"{clean_owner}/{clean_repo}",
            message="Sin cambios (ya publicado en GitHub).",
            sha256=bundle.sha256,
        )

    files_to_push: list[tuple[str, bytes]] = [
        ("stock_actual.csv", bundle.csv_bytes),
        ("stock_actual.json", bundle.json_bytes),
    ]
    if include_raw_csv and bundle.raw_csv_bytes is not None and bundle.raw_csv_name:
        files_to_push.append((_sanitize_raw_csv_filename(bundle.raw_csv_name), bundle.raw_csv_bytes))

    gh_headers = {
        "Authorization": f"Bearer {clean_token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    json_headers = {**gh_headers, "Content-Type": "application/json; charset=utf-8"}
    encoded_branch = quote(clean_branch, safe="/")
    repo_api = f"{base}/repos/{clean_owner}/{clean_repo}"

    def _gh_json(url: str, method: str = "GET", body: dict | None = None) -> dict:
        _, raw = _http_request(
            url,
            method=method,
            data=json.dumps(body).encode("utf-8") if body is not None else None,
            headers=json_headers if body is not None else gh_headers,
            timeout=timeout,
            secrets=(clean_token,),
        )
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SyncDeliveryError(f"Respuesta inválida de GitHub: {exc}") from None
        if not isinstance(parsed, dict):
            raise SyncDeliveryError("Respuesta inesperada de la API de GitHub.")
        return parsed

    ref_data = _gh_json(f"{repo_api}/git/ref/heads/{encoded_branch}")
    head_sha = str((ref_data.get("object") or {}).get("sha") or "")
    if not head_sha:
        raise SyncDeliveryError(f"No se pudo resolver la rama '{clean_branch}' en GitHub.")

    commit_data = _gh_json(f"{repo_api}/git/commits/{quote(head_sha, safe='')}")
    base_tree_sha = str((commit_data.get("tree") or {}).get("sha") or "")
    if not base_tree_sha:
        raise SyncDeliveryError("No se encontró el árbol base del commit en GitHub.")

    tree_entries: list[dict[str, str]] = []
    uploaded: list[str] = []
    for filename, content_bytes in files_to_push:
        remote_path = f"{clean_dir}/{filename}" if clean_dir else filename
        blob_data = _gh_json(
            f"{repo_api}/git/blobs",
            method="POST",
            body={
                "content": base64.b64encode(content_bytes).decode("ascii"),
                "encoding": "base64",
            },
        )
        blob_sha = str(blob_data.get("sha") or "")
        if not blob_sha:
            raise SyncDeliveryError(f"GitHub no devolvió SHA para {remote_path}.")
        tree_entries.append(
            {
                "path": remote_path,
                "mode": "100644",
                "type": "blob",
                "sha": blob_sha,
            }
        )
        uploaded.append(remote_path)

    tree_data = _gh_json(
        f"{repo_api}/git/trees",
        method="POST",
        body={"base_tree": base_tree_sha, "tree": tree_entries},
    )
    new_tree_sha = str(tree_data.get("sha") or "")
    if not new_tree_sha:
        raise SyncDeliveryError("GitHub no devolvió SHA del nuevo árbol.")

    new_commit = _gh_json(
        f"{repo_api}/git/commits",
        method="POST",
        body={
            "message": f"Stocky sync ({bundle.sha256[:12]})",
            "tree": new_tree_sha,
            "parents": [head_sha],
        },
    )
    new_commit_sha = str(new_commit.get("sha") or "")
    if not new_commit_sha:
        raise SyncDeliveryError("GitHub no devolvió SHA del commit de sincronización.")

    _gh_json(
        f"{repo_api}/git/refs/heads/{encoded_branch}",
        method="PATCH",
        body={"sha": new_commit_sha},
    )

    _record_synced(config_dir, "github", target_key, bundle.sha256)
    return ChannelResult(
        channel="github",
        ok=True,
        skipped=False,
        target=f"{clean_owner}/{clean_repo}",
        message=f"Publicado en GitHub ({len(uploaded)} archivos).",
        sha256=bundle.sha256,
        files=tuple(uploaded),
    )


def sync_to_webhook(
    bundle: SyncBundle,
    url: str,
    *,
    method: str = "POST",
    auth_header: str = "Authorization",
    token: str = "",
    config_dir: Path | None = None,
    force: bool = False,
    timeout: float = 20.0,
) -> ChannelResult:
    """Envía JSON, CSV y SHA-256 mediante POST/PUT a un webhook HTTPS."""
    validated_url = validate_https_url(url)
    clean_method = (method or "POST").strip().upper()
    if clean_method not in SYNC_WEBHOOK_METHODS:
        raise SyncConfigError(f"Método HTTP no permitido para webhook: {method!r}.")
    clean_header = _sanitize_header_name(auth_header)
    clean_token = (token or "").strip()
    if any(ch in ("\r", "\n", "\x00") for ch in clean_token):
        raise SyncSecurityError("El token del webhook contiene caracteres no permitidos.")

    target_key = f"{clean_method}:{validated_url}"
    if not force and _is_already_synced(config_dir, "webhook", target_key, bundle.sha256):
        return ChannelResult(
            channel="webhook",
            ok=True,
            skipped=True,
            target=validated_url,
            message="Sin cambios (ya enviado al webhook).",
            sha256=bundle.sha256,
        )

    metadata_json = json.loads(bundle.json_bytes.decode("utf-8"))
    payload = {
        "schema_version": SCHEMA_VERSION,
        "sha256": bundle.sha256,
        "generated_at": bundle.generated_at,
        "source_file": bundle.source_file,
        "item_count": bundle.item_count,
        "json": metadata_json,
        "csv": bundle.csv_bytes.decode("utf-8-sig"),
        "csv_base64": base64.b64encode(bundle.csv_bytes).decode("ascii"),
    }
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "X-Stocky-SHA256": bundle.sha256,
    }
    if clean_token:
        headers[clean_header] = clean_token

    status, _ = _http_request(
        validated_url,
        method=clean_method,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        timeout=timeout,
        sensitive_headers=("Authorization", clean_header),
        secrets=(clean_token,) if clean_token else (),
    )

    _record_synced(config_dir, "webhook", target_key, bundle.sha256)
    return ChannelResult(
        channel="webhook",
        ok=True,
        skipped=False,
        target=validated_url,
        message=f"Webhook sincronizado (HTTP {status}).",
        sha256=bundle.sha256,
        files=("stock_actual.csv", "stock_actual.json"),
    )


def test_cloud_connection(
    cfg_or_provider: Config | str | None = None,
    *,
    provider: str | None = None,
    github_owner: str = "",
    github_repo: str = "",
    github_branch: str = "",
    github_dir: str = "",
    github_token: str = "",
    webhook_url: str = "",
    webhook_method: str = "",
    webhook_auth_header: str = "",
    webhook_token: str = "",
    owner: str = "",
    repo: str = "",
    branch: str = "",
    remote_dir: str = "",
    token: str = "",
    url: str = "",
    method: str = "",
    auth_header: str = "",
    timeout: float = 10.0,
    github_api_base: str = "https://api.github.com",
) -> tuple[bool, str]:
    """Prueba la conexión en la nube (GitHub o Webhook) y devuelve ``(ok, mensaje)``."""
    if isinstance(cfg_or_provider, Config):
        cfg = cfg_or_provider
        resolved_provider = (provider or cfg.sync_cloud_provider or "webhook").strip().lower()
        gh_owner = github_owner or owner or cfg.sync_github_owner
        gh_repo = github_repo or repo or cfg.sync_github_repo
        gh_branch = github_branch or branch or cfg.sync_github_branch or "main"
        gh_dir = github_dir or remote_dir or cfg.sync_github_dir
        gh_token = github_token or token or cfg.sync_github_token
        wh_url = webhook_url or url or cfg.sync_webhook_url
        wh_method = webhook_method or method or cfg.sync_webhook_method or "POST"
        wh_header = webhook_auth_header or auth_header or cfg.sync_webhook_auth_header or "Authorization"
        wh_token = webhook_token or token or cfg.sync_webhook_token
    else:
        resolved_provider = (
            (provider if provider is not None else (cfg_or_provider or "webhook")).strip().lower()
        )
        gh_owner = github_owner or owner
        gh_repo = github_repo or repo
        gh_branch = github_branch or branch or "main"
        gh_dir = github_dir or remote_dir
        gh_token = github_token or token
        wh_url = webhook_url or url
        wh_method = webhook_method or method or "POST"
        wh_header = webhook_auth_header or auth_header or "Authorization"
        wh_token = webhook_token or token

    if resolved_provider not in SYNC_CLOUD_PROVIDERS:
        return False, f"Proveedor en la nube no soportado: {resolved_provider!r}."

    if resolved_provider == "github":
        secret = (gh_token or "").strip()
        try:
            c_owner = _sanitize_github_owner(gh_owner)
            c_repo = _sanitize_github_repo(gh_repo)
            c_branch = _sanitize_github_branch(gh_branch)
            _sanitize_github_dir(gh_dir)
            c_token = _sanitize_token(gh_token, "GitHub")
            base = validate_https_url(github_api_base).rstrip("/")
            gh_headers = {
                "Authorization": f"Bearer {c_token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            }
            _http_request(
                f"{base}/repos/{c_owner}/{c_repo}/branches/{quote(c_branch, safe='')}",
                method="GET",
                headers=gh_headers,
                timeout=timeout,
                secrets=(c_token,),
            )
            return True, f"Conexión OK con GitHub ({c_owner}/{c_repo}@{c_branch})."
        except Exception as exc:
            return False, _redact_secrets(str(exc), secret)

    secret = (wh_token or "").strip()
    try:
        validated_url = validate_https_url(wh_url)
        c_method = (wh_method or "POST").strip().upper()
        if c_method not in SYNC_WEBHOOK_METHODS:
            raise SyncConfigError(f"Método HTTP no permitido para webhook: {wh_method!r}.")
        c_header = _sanitize_header_name(wh_header)
        if any(ch in ("\r", "\n", "\x00") for ch in secret):
            raise SyncSecurityError("El token del webhook contiene caracteres no permitidos.")
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "X-Stocky-Test": "1",
        }
        if secret:
            headers[c_header] = secret
        ping_body = json.dumps(
            {"event": "stocky_ping", "test": True, "schema_version": SCHEMA_VERSION}
        ).encode("utf-8")
        status, _ = _http_request(
            validated_url,
            method=c_method,
            data=ping_body,
            headers=headers,
            timeout=timeout,
            sensitive_headers=("Authorization", c_header),
            secrets=(secret,) if secret else (),
        )
        return True, f"Webhook conectado (HTTP {status})."
    except Exception as exc:
        return False, _redact_secrets(str(exc), secret)


def run_sync(
    report_or_bundle: StockReport | SyncBundle,
    cfg: Config,
    *,
    config_dir: Path | None = None,
    raw_csv_path: Path | str | None = None,
    force: bool = False,
    on_step: Callable[[str, int, int], None] | None = None,
) -> SyncSummary:
    """Ejecuta todos los canales de sincronización habilitados en ``cfg``."""
    def _emit_step(text: str, done: int, total_steps: int) -> None:
        if on_step is not None:
            try:
                on_step(text, done, total_steps)
            except Exception:
                pass

    enabled_channels = (
        int(bool(cfg.sync_folder_enabled))
        + int(bool(cfg.sync_telegram_enabled))
        + int(bool(cfg.sync_cloud_enabled))
    )
    step_total = max(1, enabled_channels)
    step_idx = 0

    if not isinstance(report_or_bundle, SyncBundle):
        _emit_step("Generando base de datos normalizada (CSV / JSON)…", 0, step_total)

    bundle = (
        report_or_bundle
        if isinstance(report_or_bundle, SyncBundle)
        else build_sync_bundle(
            report_or_bundle,
            include_zero_stock=cfg.sync_include_zero_stock,
            include_raw_csv=cfg.sync_include_raw_csv,
            raw_csv_path=raw_csv_path,
        )
    )
    results: list[ChannelResult] = []

    if cfg.sync_folder_enabled:
        step_idx += 1
        _emit_step(f"Sincronizando carpeta local/nube ({step_idx}/{step_total})…", step_idx, step_total)
        try:
            results.append(
                sync_to_folder(
                    bundle,
                    cfg.sync_folder_path,
                    config_dir=config_dir,
                    include_raw_csv=cfg.sync_include_raw_csv,
                    force=force,
                )
            )
        except Exception as exc:
            results.append(
                ChannelResult(
                    channel="folder",
                    ok=False,
                    target=cfg.sync_folder_path,
                    message=str(exc),
                    sha256=bundle.sha256,
                )
            )

    if cfg.sync_telegram_enabled:
        step_idx += 1
        _emit_step(f"Enviando reporte a Telegram ({step_idx}/{step_total})…", step_idx, step_total)
        try:
            results.append(
                sync_to_telegram(
                    bundle,
                    cfg.sync_telegram_token,
                    cfg.sync_telegram_chat_id,
                    send_json=cfg.sync_telegram_send_json,
                    config_dir=config_dir,
                    force=force,
                )
            )
        except Exception as exc:
            results.append(
                ChannelResult(
                    channel="telegram",
                    ok=False,
                    target=cfg.sync_telegram_chat_id,
                    message=_redact_secrets(str(exc), cfg.sync_telegram_token),
                    sha256=bundle.sha256,
                )
            )

    if cfg.sync_cloud_enabled:
        step_idx += 1
        cloud_label = "GitHub" if cfg.sync_cloud_provider == "github" else "Webhook HTTPS"
        _emit_step(f"Subiendo a {cloud_label} ({step_idx}/{step_total})…", step_idx, step_total)
        if cfg.sync_cloud_provider == "github":
            try:
                results.append(
                    sync_to_github(
                        bundle,
                        cfg.sync_github_owner,
                        cfg.sync_github_repo,
                        cfg.sync_github_token,
                        branch=cfg.sync_github_branch,
                        remote_dir=cfg.sync_github_dir,
                        include_raw_csv=cfg.sync_include_raw_csv,
                        config_dir=config_dir,
                        force=force,
                    )
                )
            except Exception as exc:
                results.append(
                    ChannelResult(
                        channel="github",
                        ok=False,
                        target=f"{cfg.sync_github_owner}/{cfg.sync_github_repo}",
                        message=_redact_secrets(str(exc), cfg.sync_github_token),
                        sha256=bundle.sha256,
                    )
                )
        else:
            try:
                results.append(
                    sync_to_webhook(
                        bundle,
                        cfg.sync_webhook_url,
                        method=cfg.sync_webhook_method,
                        auth_header=cfg.sync_webhook_auth_header,
                        token=cfg.sync_webhook_token,
                        config_dir=config_dir,
                        force=force,
                    )
                )
            except Exception as exc:
                results.append(
                    ChannelResult(
                        channel="webhook",
                        ok=False,
                        target=cfg.sync_webhook_url,
                        message=_redact_secrets(str(exc), cfg.sync_webhook_token),
                        sha256=bundle.sha256,
                    )
                )

    return SyncSummary(
        sha256=bundle.sha256,
        item_count=bundle.item_count,
        results=tuple(results),
        bundle=bundle,
    )


# ------------------------------------------------------------------ observador de carpeta


class FolderWatcher:
    """Observador pasivo con ``os.scandir``, debounce y ``Event.wait`` sin privilegios admin."""

    def __init__(
        self,
        folder: Path | str,
        on_file: Callable[[Path], object],
        *,
        extensions: tuple[str, ...] = (".csv", ".txt", ".xlsx"),
        interval_sec: float = 5.0,
        debounce_sec: float = 1.2,
        ignore_names: tuple[str, ...] = ("stock_actual.csv", "stock_actual.json"),
    ) -> None:
        if not folder or not str(folder).strip():
            raise SyncConfigError("Falta la carpeta a observar.")
        self.folder = Path(str(folder).strip())
        self.on_file = on_file
        self.extensions = tuple(
            ext.lower() if ext.startswith(".") else f".{ext.lower()}" for ext in extensions
        )
        self.interval_sec = max(0.02, float(interval_sec))
        self.debounce_sec = max(0.0, float(debounce_sec))
        self.ignore_names = frozenset(name.lower() for name in ignore_names)

        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._pending: dict[Path, tuple[tuple[int, int], float]] = {}
        self._seen: dict[Path, tuple[int, int]] = {}

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._loop,
                name="stocky-folder-watcher",
                daemon=True,
            )
            self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_event.set()
        with self._lock:
            thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)
        with self._lock:
            if self._thread is thread and (thread is None or not thread.is_alive()):
                self._thread = None

    def __enter__(self) -> "FolderWatcher":
        self.start()
        return self

    def __exit__(self, *args) -> None:
        self.stop()

    def _is_ignored_entry(self, entry: os.DirEntry[str], st: os.stat_result) -> bool:
        name = entry.name
        lower = name.lower()
        if lower in self.ignore_names:
            return True
        if name.startswith((".", "~", "~$")):
            return True
        if lower.endswith(_TEMP_SUFFIXES):
            return True
        attrs = getattr(st, "st_file_attributes", 0)
        hidden_mask = getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 0) | getattr(stat, "FILE_ATTRIBUTE_SYSTEM", 0)
        if hidden_mask and (attrs & hidden_mask):
            return True
        return Path(name).suffix.lower() not in self.extensions

    @staticmethod
    def _is_readable(path: Path, expected_sig: tuple[int, int]) -> bool:
        try:
            with path.open("rb") as handle:
                handle.read(1)
            st = path.stat(follow_symlinks=False)
            return (st.st_size, st.st_mtime_ns) == expected_sig
        except OSError:
            return False

    def poll_once(self) -> list[Path]:
        """Realiza un escaneo único y devuelve las rutas emitidas en esta iteración."""
        emitted: list[Path] = []
        if self.folder.is_symlink() or not self.folder.is_dir():
            return emitted

        now = time.monotonic()
        active_paths: set[Path] = set()
        candidates: list[tuple[Path, tuple[int, int]]] = []

        try:
            with os.scandir(self.folder) as entries:
                for entry in entries:
                    if self._stop_event.is_set():
                        return emitted
                    try:
                        if entry.is_symlink() or not entry.is_file(follow_symlinks=False):
                            continue
                        st = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if self._is_ignored_entry(entry, st):
                        continue
                    path = Path(entry.path)
                    active_paths.add(path)
                    candidates.append((path, (st.st_size, st.st_mtime_ns)))
        except OSError:
            return emitted

        candidates.sort(key=lambda item: (item[1][1], item[0].name.lower()))

        for stale in list(self._pending):
            if stale not in active_paths:
                self._pending.pop(stale, None)
        for stale in list(self._seen):
            if stale not in active_paths:
                self._seen.pop(stale, None)

        to_emit: list[tuple[Path, tuple[int, int]]] = []
        for path, sig in candidates:
            if self._seen.get(path) == sig:
                self._pending.pop(path, None)
                continue
            prev = self._pending.get(path)
            if prev is None or prev[0] != sig:
                self._pending[path] = (sig, now)
                if self.debounce_sec <= 0.0:
                    to_emit.append((path, sig))
                continue
            if now - prev[1] >= self.debounce_sec:
                to_emit.append((path, sig))

        for path, sig in to_emit:
            if self._stop_event.is_set():
                break
            if not self._is_readable(path, sig):
                self._pending[path] = (sig, now)
                continue
            self._pending.pop(path, None)
            self._seen[path] = sig
            emitted.append(path)
            try:
                self.on_file(path)
            except Exception:
                pass

        return emitted

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            self.poll_once()
            if self._stop_event.is_set():
                break
            wait_sec = self.interval_sec
            if self._pending:
                wait_sec = min(wait_sec, max(0.02, self.debounce_sec))
            self._stop_event.wait(wait_sec)
