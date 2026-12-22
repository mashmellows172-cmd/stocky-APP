"""Formato de impresión y presets persistentes."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

DEFAULT_CONFIG_PATH = Path(os.environ.get("APPDATA", Path.home())) / "Stocky" / "config.json"

MARGINS = (0.8, 1.0, 1.5, 2.0)
DENSITIES = ("compacta", "normal", "amplia")
ORIENTATIONS = ("vertical", "horizontal")
HEADER_FILLS = ("ninguna", "gris", "verde")
BORDER_STYLES = ("ninguno", "fino", "medio", "grueso", "punteado")
PDF_PROFILES = ("nordico", "editorial", "tactico")
COLOR_MODES = ("bn", "color")
SORT_MODES = ("desc", "stock_asc", "stock_desc", "rubro", "precio_desc")
MAIL_MODES = ("auto", "outlook", "smtp")
SYNC_CLOUD_PROVIDERS = ("webhook", "github")
SYNC_WEBHOOK_METHODS = ("POST", "PUT")
DEFAULT_MAIL_RECIPIENT = "mashmellows172@gmail.com"


@dataclass(slots=True)
class Formato:
    font_family: str = "Segoe UI"
    font_size: int = 10
    title_size: int = 14
    density: str = "normal"
    zebra: bool = False
    header_fill: str = "gris"
    margin_cm: float = 1.5
    orientation: str = "vertical"
    wide_desc: bool = False
    show_rubro: bool = False
    thousands: bool = True
    extra_header: str = ""
    min_stock: int = 1
    cell_border: str = "ninguno"
    table_border: str = "ninguno"
    pdf_profile: str = "nordico"
    color_mode: str = "bn"
    sort_mode: str = "desc"
    show_checklist: bool = False

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Formato":
        if not isinstance(data, dict):
            return cls()
        base = cls()
        out = {}
        for item in fields(cls):
            raw = data.get(item.name, getattr(base, item.name))
            out[item.name] = _sanitize(item.name, raw, getattr(base, item.name))
        return cls(**out)


def _sanitize(name: str, value, default):
    if name in ("font_size", "title_size"):
        return _clamp_int(value, 8, 16 if name == "font_size" else 24, default)
    if name == "min_stock":
        return _clamp_int(value, 0, 999, default)
    if name == "margin_cm":
        try:
            value = float(value)
        except (TypeError, ValueError):
            return default
        if value in MARGINS:
            return value
        value = max(MARGINS[0], min(MARGINS[-1], value))
        return min(MARGINS, key=lambda margin: abs(margin - value))
    if name in ("zebra", "wide_desc", "show_rubro", "thousands", "show_checklist"):
        return value if isinstance(value, bool) else default
    if name == "density":
        return value if value in DENSITIES else default
    if name == "orientation":
        return value if value in ORIENTATIONS else default
    if name == "header_fill":
        return value if value in HEADER_FILLS else default
    if name in ("cell_border", "table_border"):
        return value if value in BORDER_STYLES else default
    if name == "pdf_profile":
        return value if value in PDF_PROFILES else default
    if name == "color_mode":
        return value if value in COLOR_MODES else default
    if name == "sort_mode":
        return value if value in SORT_MODES else default
    if name == "font_family":
        return value.strip() if isinstance(value, str) and value.strip() else default
    if name == "extra_header":
        return value if isinstance(value, str) else default
    return value


def _clamp_int(value, low: int, high: int, default: int) -> int:
    if isinstance(value, bool):
        return default
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def _bool_val(value, default: bool) -> bool:
    return value if isinstance(value, bool) else default


def _str_val(value, default: str = "", *, strip: bool = True, allow_empty: bool = True) -> str:
    if not isinstance(value, str):
        return default
    text = value.strip() if strip else value
    if not allow_empty and not text:
        return default
    return text


@dataclass(slots=True)
class Config:
    last_format: Formato = field(default_factory=Formato)
    presets: dict[str, Formato] = field(default_factory=dict)
    last_areas: list[int] = field(default_factory=list)
    last_folder: str = ""
    copies_by_area: dict[int, int] = field(default_factory=dict)
    barcode_by_area: dict[int, bool] = field(default_factory=dict)
    last_printer: str = ""
    mail_sender: str = ""
    mail_bryan: str = ""
    mail_recipient: str = DEFAULT_MAIL_RECIPIENT
    mail_mode: str = "auto"
    mail_auto_prompt_csv: bool = True
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_use_ssl: bool = False
    auto_check_updates: bool = True
    auto_update: bool = True
    installed_commit: str = ""
    sync_auto_on_load: bool = False
    sync_include_zero_stock: bool = True
    sync_include_raw_csv: bool = True
    sync_folder_enabled: bool = False
    sync_folder_path: str = ""
    sync_telegram_enabled: bool = False
    sync_telegram_token: str = ""
    sync_telegram_chat_id: str = ""
    sync_telegram_send_json: bool = False
    sync_cloud_enabled: bool = False
    sync_cloud_provider: str = "webhook"
    sync_github_owner: str = ""
    sync_github_repo: str = ""
    sync_github_branch: str = "main"
    sync_github_dir: str = ""
    sync_github_token: str = ""
    sync_webhook_url: str = ""
    sync_webhook_method: str = "POST"
    sync_webhook_auth_header: str = "Authorization"
    sync_webhook_token: str = ""
    sync_watch_enabled: bool = False
    sync_watch_folder: str = ""
    sync_watch_interval_sec: int = 5
    sync_watch_debounce_ms: int = 1200
    batch_mail_after_print: bool = False

    def to_dict(self) -> dict:
        return {
            "last_format": self.last_format.to_dict(),
            "presets": {name: fmt.to_dict() for name, fmt in self.presets.items()},
            "last_areas": list(self.last_areas),
            "last_folder": self.last_folder,
            "copies_by_area": {str(area): copies for area, copies in self.copies_by_area.items()},
            "barcode_by_area": {str(area): value for area, value in self.barcode_by_area.items()},
            "last_printer": self.last_printer,
            "mail_sender": self.mail_sender,
            "mail_bryan": self.mail_bryan,
            "mail_recipient": self.mail_recipient,
            "mail_mode": self.mail_mode,
            "mail_auto_prompt_csv": self.mail_auto_prompt_csv,
            "smtp_host": self.smtp_host,
            "smtp_port": self.smtp_port,
            "smtp_user": self.smtp_user,
            "smtp_password": self.smtp_password,
            "smtp_use_ssl": self.smtp_use_ssl,
            "auto_check_updates": self.auto_check_updates,
            "auto_update": self.auto_update,
            "installed_commit": self.installed_commit,
            "sync_auto_on_load": self.sync_auto_on_load,
            "sync_include_zero_stock": self.sync_include_zero_stock,
            "sync_include_raw_csv": self.sync_include_raw_csv,
            "sync_folder_enabled": self.sync_folder_enabled,
            "sync_folder_path": self.sync_folder_path,
            "sync_telegram_enabled": self.sync_telegram_enabled,
            "sync_telegram_token": self.sync_telegram_token,
            "sync_telegram_chat_id": self.sync_telegram_chat_id,
            "sync_telegram_send_json": self.sync_telegram_send_json,
            "sync_cloud_enabled": self.sync_cloud_enabled,
            "sync_cloud_provider": self.sync_cloud_provider,
            "sync_github_owner": self.sync_github_owner,
            "sync_github_repo": self.sync_github_repo,
            "sync_github_branch": self.sync_github_branch,
            "sync_github_dir": self.sync_github_dir,
            "sync_github_token": self.sync_github_token,
            "sync_webhook_url": self.sync_webhook_url,
            "sync_webhook_method": self.sync_webhook_method,
            "sync_webhook_auth_header": self.sync_webhook_auth_header,
            "sync_webhook_token": self.sync_webhook_token,
            "sync_watch_enabled": self.sync_watch_enabled,
            "sync_watch_folder": self.sync_watch_folder,
            "sync_watch_interval_sec": self.sync_watch_interval_sec,
            "sync_watch_debounce_ms": self.sync_watch_debounce_ms,
            "batch_mail_after_print": self.batch_mail_after_print,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Config":
        if not isinstance(data, dict):
            return cls()
        presets_raw = data.get("presets")
        presets = {}
        if isinstance(presets_raw, dict):
            for name, fmt in presets_raw.items():
                if isinstance(name, str) and isinstance(fmt, dict):
                    presets[name] = Formato.from_dict(fmt)
        areas = data.get("last_areas")
        last_areas = [a for a in areas if isinstance(a, int)] if isinstance(areas, list) else []
        folder = data.get("last_folder")
        printer = data.get("last_printer")
        sender, bryan = data.get("mail_sender"), data.get("mail_bryan")
        recipient_raw = data.get("mail_recipient")
        if isinstance(recipient_raw, str) and recipient_raw.strip():
            recipient = recipient_raw.strip()
        elif isinstance(bryan, str) and bryan.strip():
            recipient = bryan.strip()
        else:
            recipient = DEFAULT_MAIL_RECIPIENT
        mode = data.get("mail_mode")
        auto_prompt = data.get("mail_auto_prompt_csv")
        smtp_host = data.get("smtp_host")
        smtp_user = data.get("smtp_user")
        smtp_password = data.get("smtp_password")
        smtp_use_ssl = data.get("smtp_use_ssl")
        auto_check_updates = data.get("auto_check_updates")
        auto_update = data.get("auto_update")
        installed_commit = data.get("installed_commit")
        raw_provider = data.get("sync_cloud_provider")
        cloud_provider = (
            raw_provider.strip().lower()
            if isinstance(raw_provider, str) and raw_provider.strip().lower() in SYNC_CLOUD_PROVIDERS
            else "webhook"
        )
        raw_method = data.get("sync_webhook_method")
        webhook_method = (
            raw_method.strip().upper()
            if isinstance(raw_method, str) and raw_method.strip().upper() in SYNC_WEBHOOK_METHODS
            else "POST"
        )
        return cls(
            last_format=Formato.from_dict(data.get("last_format") or {}),
            presets=presets,
            last_areas=last_areas,
            last_folder=folder if isinstance(folder, str) else "",
            copies_by_area=_area_ints(data.get("copies_by_area"), 1, 99),
            barcode_by_area=_area_bools(data.get("barcode_by_area")),
            last_printer=printer if isinstance(printer, str) else "",
            mail_sender=sender if isinstance(sender, str) else "",
            mail_bryan=bryan if isinstance(bryan, str) else "",
            mail_recipient=recipient,
            mail_mode=mode if mode in MAIL_MODES else "auto",
            mail_auto_prompt_csv=auto_prompt if isinstance(auto_prompt, bool) else True,
            smtp_host=smtp_host.strip() if isinstance(smtp_host, str) and smtp_host.strip() else "smtp.gmail.com",
            smtp_port=_clamp_int(data.get("smtp_port"), 1, 65535, 587),
            smtp_user=smtp_user.strip() if isinstance(smtp_user, str) else "",
            smtp_password=smtp_password if isinstance(smtp_password, str) else "",
            smtp_use_ssl=smtp_use_ssl if isinstance(smtp_use_ssl, bool) else False,
            auto_check_updates=auto_check_updates if isinstance(auto_check_updates, bool) else True,
            auto_update=auto_update if isinstance(auto_update, bool) else True,
            installed_commit=installed_commit.strip() if isinstance(installed_commit, str) else "",
            sync_auto_on_load=_bool_val(data.get("sync_auto_on_load"), False),
            sync_include_zero_stock=_bool_val(data.get("sync_include_zero_stock"), True),
            sync_include_raw_csv=_bool_val(data.get("sync_include_raw_csv"), True),
            sync_folder_enabled=_bool_val(data.get("sync_folder_enabled"), False),
            sync_folder_path=_str_val(data.get("sync_folder_path"), "", strip=False),
            sync_telegram_enabled=_bool_val(data.get("sync_telegram_enabled"), False),
            sync_telegram_token=_str_val(data.get("sync_telegram_token"), ""),
            sync_telegram_chat_id=_str_val(data.get("sync_telegram_chat_id"), ""),
            sync_telegram_send_json=_bool_val(data.get("sync_telegram_send_json"), False),
            sync_cloud_enabled=_bool_val(data.get("sync_cloud_enabled"), False),
            sync_cloud_provider=cloud_provider,
            sync_github_owner=_str_val(data.get("sync_github_owner"), ""),
            sync_github_repo=_str_val(data.get("sync_github_repo"), ""),
            sync_github_branch=_str_val(data.get("sync_github_branch"), "main", allow_empty=False),
            sync_github_dir=_str_val(data.get("sync_github_dir"), ""),
            sync_github_token=_str_val(data.get("sync_github_token"), ""),
            sync_webhook_url=_str_val(data.get("sync_webhook_url"), ""),
            sync_webhook_method=webhook_method,
            sync_webhook_auth_header=_str_val(data.get("sync_webhook_auth_header"), "Authorization", allow_empty=False),
            sync_webhook_token=_str_val(data.get("sync_webhook_token"), ""),
            sync_watch_enabled=_bool_val(data.get("sync_watch_enabled"), False),
            sync_watch_folder=_str_val(data.get("sync_watch_folder"), "", strip=False),
            sync_watch_interval_sec=_clamp_int(data.get("sync_watch_interval_sec"), 2, 300, 5),
            sync_watch_debounce_ms=_clamp_int(data.get("sync_watch_debounce_ms"), 300, 10000, 1200),
            batch_mail_after_print=_bool_val(data.get("batch_mail_after_print"), False),
        )


def _area_key(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value)
    return None


def _area_ints(raw, low: int, high: int) -> dict[int, int]:
    if not isinstance(raw, dict):
        return {}
    out: dict[int, int] = {}
    for key, value in raw.items():
        area = _area_key(key)
        if area is not None:
            out[area] = _clamp_int(value, low, high, low)
    return out


def _area_bools(raw) -> dict[int, bool]:
    if not isinstance(raw, dict):
        return {}
    out: dict[int, bool] = {}
    for key, value in raw.items():
        area = _area_key(key)
        if area is not None and isinstance(value, bool):
            out[area] = value
    return out


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> Config:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, TypeError, OSError):
        return Config()
    try:
        return Config.from_dict(data)
    except (TypeError, ValueError):
        return Config()


def save_config(cfg: Config, path: Path = DEFAULT_CONFIG_PATH) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(cfg.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
