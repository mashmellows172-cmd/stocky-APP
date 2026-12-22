"""Diálogo modal de Stocky para configurar sincronización automática y en la nube."""

from __future__ import annotations

import queue
import re
import threading
import tkinter as tk
import webbrowser
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, ttk

from .feedback import StatusFeedback
from .presets import SYNC_CLOUD_PROVIDERS, SYNC_WEBHOOK_METHODS, Config
from .sync_csv import (
    SyncSecurityError,
    detect_telegram_chat_id,
    test_cloud_connection,
    test_telegram_connection,
    validate_https_url,
)
from .theme import COLORS

CLOUD_PROVIDER_LABELS: dict[str, str] = {
    "Webhook HTTPS": "webhook",
    "GitHub": "github",
}

_GITHUB_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")
_GITHUB_REPO_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
_GITHUB_BRANCH_RE = re.compile(r"^[A-Za-z0-9._/-]{1,128}$")
_GITHUB_DIR_SEG_RE = re.compile(r"^[A-Za-z0-9._ -]{1,128}$")
_HEADER_NAME_RE = re.compile(r"^[A-Za-z0-9-]+$")


def _has_control_or_whitespace(text: str) -> bool:
    return any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in text)


class SyncConfigDialog:
    """Ventana modal para configurar automatización, carpeta local/red, Telegram y nube API."""

    def __init__(self, parent: tk.Misc, cfg: Config, on_save: Callable[[], object]) -> None:
        self.cfg = cfg
        self.on_save = on_save
        self.saved = False
        self.sync_requested = False
        self._closed = False
        self._testing_telegram = False
        self._detecting_telegram = False
        self._testing_cloud = False

        self.window = tk.Toplevel(parent)
        self.window.title("Sincronización y Nube")
        self.window.transient(parent)
        self.window.configure(bg=COLORS["panel"])
        self.window.protocol("WM_DELETE_WINDOW", self._cancel)
        self.window.bind("<Escape>", lambda _event: self._cancel())
        self.window.minsize(580, 480)

        try:
            sw = self.window.winfo_screenwidth()
            sh = self.window.winfo_screenheight()
            width = min(680, max(580, sw - 80))
            height = min(700, max(480, sh - 100))
            self.window.geometry(f"{width}x{height}")
        except tk.TclError:
            pass

        self._auto_on_load_var = tk.BooleanVar(master=self.window, value=cfg.sync_auto_on_load)
        self._watch_enabled_var = tk.BooleanVar(master=self.window, value=cfg.sync_watch_enabled)
        self._watch_folder_var = tk.StringVar(master=self.window, value=cfg.sync_watch_folder)
        self._watch_interval_var = tk.StringVar(
            master=self.window, value=str(cfg.sync_watch_interval_sec or 5)
        )
        self._include_zero_var = tk.BooleanVar(master=self.window, value=cfg.sync_include_zero_stock)
        self._include_raw_var = tk.BooleanVar(master=self.window, value=cfg.sync_include_raw_csv)

        self._folder_enabled_var = tk.BooleanVar(master=self.window, value=cfg.sync_folder_enabled)
        self._folder_path_var = tk.StringVar(master=self.window, value=cfg.sync_folder_path)

        self._tg_enabled_var = tk.BooleanVar(master=self.window, value=cfg.sync_telegram_enabled)
        self._tg_token_var = tk.StringVar(master=self.window, value=cfg.sync_telegram_token)
        self._tg_show_token_var = tk.BooleanVar(master=self.window, value=False)
        self._tg_chat_id_var = tk.StringVar(master=self.window, value=cfg.sync_telegram_chat_id)
        self._tg_send_json_var = tk.BooleanVar(master=self.window, value=cfg.sync_telegram_send_json)

        self._cloud_enabled_var = tk.BooleanVar(master=self.window, value=cfg.sync_cloud_enabled)
        self._cloud_provider_var = tk.StringVar(
            master=self.window, value=self._provider_label(cfg.sync_cloud_provider)
        )

        self._webhook_url_var = tk.StringVar(master=self.window, value=cfg.sync_webhook_url)
        method = cfg.sync_webhook_method if cfg.sync_webhook_method in SYNC_WEBHOOK_METHODS else "POST"
        self._webhook_method_var = tk.StringVar(master=self.window, value=method)
        self._webhook_header_var = tk.StringVar(
            master=self.window, value=cfg.sync_webhook_auth_header or "Authorization"
        )
        self._webhook_token_var = tk.StringVar(master=self.window, value=cfg.sync_webhook_token)
        self._webhook_show_token_var = tk.BooleanVar(master=self.window, value=False)

        self._gh_owner_var = tk.StringVar(master=self.window, value=cfg.sync_github_owner)
        self._gh_repo_var = tk.StringVar(master=self.window, value=cfg.sync_github_repo)
        self._gh_branch_var = tk.StringVar(master=self.window, value=cfg.sync_github_branch or "main")
        self._gh_dir_var = tk.StringVar(master=self.window, value=cfg.sync_github_dir)
        self._gh_token_var = tk.StringVar(master=self.window, value=cfg.sync_github_token)
        self._gh_show_token_var = tk.BooleanVar(master=self.window, value=False)

        self._build()
        self.window.after_idle(self._grab)

    @staticmethod
    def _provider_label(provider: str) -> str:
        clean = (provider or "").strip().lower()
        for label, value in CLOUD_PROVIDER_LABELS.items():
            if value == clean:
                return label
        return next(iter(CLOUD_PROVIDER_LABELS))

    def _grab(self) -> None:
        try:
            self.window.grab_set()
        except tk.TclError:
            pass

    def _build(self) -> None:
        self.window.columnconfigure(0, weight=1)
        self.window.rowconfigure(1, weight=1)

        header = ttk.Frame(self.window, style="Inspector.TFrame", padding=(16, 14, 16, 8))
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text="Sincronización automática y en la nube", style="Section.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(
            header,
            text=(
                "Las credenciales se guardan localmente en %APPDATA%\\Stocky\\config.json. "
                "Todo corre sin permisos de administrador."
            ),
            style="InspectorMeta.TLabel",
            wraplength=610,
        ).grid(row=1, column=0, sticky="w", pady=(3, 0))

        scroll_host = ttk.Frame(self.window, style="Inspector.TFrame")
        scroll_host.grid(row=1, column=0, sticky="nsew", padx=16)
        scroll_host.columnconfigure(0, weight=1)
        scroll_host.rowconfigure(0, weight=1)

        canvas = tk.Canvas(scroll_host, bg=COLORS["panel"], highlightthickness=0)
        canvas.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(scroll_host, orient="vertical", command=canvas.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        canvas.configure(yscrollcommand=scrollbar.set)

        body = ttk.Frame(canvas, style="Inspector.TFrame", padding=(0, 4, 8, 8))
        body.columnconfigure(0, weight=1)
        win_id = canvas.create_window((0, 0), window=body, anchor="nw")
        body.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win_id, width=e.width))
        self.window.bind(
            "<MouseWheel>",
            lambda e: canvas.yview_scroll(-int(e.delta / 120), "units") if e.delta else None,
        )

        # 1. Automatización
        auto_box = ttk.LabelFrame(
            body, text="Automatización (sin privilegios de administrador)", padding=10
        )
        auto_box.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        auto_box.columnconfigure(1, weight=1)

        ttk.Checkbutton(
            auto_box,
            text="Sincronizar automáticamente al abrir o cargar un reporte",
            variable=self._auto_on_load_var,
            style="Row.TCheckbutton",
        ).grid(row=0, column=0, columnspan=3, sticky="ew")

        ttk.Checkbutton(
            auto_box,
            text="Vigilar carpeta automáticamente por nuevos reportes (.csv / .xlsx)",
            variable=self._watch_enabled_var,
            style="Row.TCheckbutton",
        ).grid(row=1, column=0, columnspan=3, sticky="ew")

        ttk.Label(auto_box, text="Carpeta vigilada").grid(
            row=2, column=0, sticky="w", padx=(0, 8), pady=(6, 2)
        )
        ttk.Entry(auto_box, textvariable=self._watch_folder_var).grid(
            row=2, column=1, sticky="ew", pady=(6, 2)
        )
        ttk.Button(
            auto_box,
            text="Elegir…",
            style="Ghost.TButton",
            command=self._browse_watch_folder,
        ).grid(row=2, column=2, sticky="e", padx=(6, 0), pady=(6, 2))

        ttk.Label(auto_box, text="Intervalo revisión (seg)").grid(
            row=3, column=0, sticky="w", padx=(0, 8), pady=4
        )
        interval_spin = ttk.Spinbox(
            auto_box,
            from_=2,
            to=300,
            textvariable=self._watch_interval_var,
            width=8,
        )
        interval_spin.grid(row=3, column=1, sticky="w", pady=4)

        ttk.Checkbutton(
            auto_box,
            text="Incluir artículos con stock 0 en stock_actual.csv / .json",
            variable=self._include_zero_var,
            style="Row.TCheckbutton",
        ).grid(row=4, column=0, columnspan=3, sticky="ew", pady=(2, 0))

        ttk.Checkbutton(
            auto_box,
            text="Incluir copia del CSV original junto a los archivos normalizados",
            variable=self._include_raw_var,
            style="Row.TCheckbutton",
        ).grid(row=5, column=0, columnspan=3, sticky="ew")

        # 2. Carpeta Nube / Red
        folder_box = ttk.LabelFrame(
            body, text="Carpeta Nube / Red (OneDrive, Google Drive, Dropbox)", padding=10
        )
        folder_box.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        folder_box.columnconfigure(1, weight=1)

        ttk.Checkbutton(
            folder_box,
            text="Exportar stock normalizado a una carpeta local o sincronizada",
            variable=self._folder_enabled_var,
            style="Row.TCheckbutton",
        ).grid(row=0, column=0, columnspan=3, sticky="ew")

        ttk.Label(folder_box, text="Carpeta destino").grid(
            row=1, column=0, sticky="w", padx=(0, 8), pady=(6, 2)
        )
        ttk.Entry(folder_box, textvariable=self._folder_path_var).grid(
            row=1, column=1, sticky="ew", pady=(6, 2)
        )
        ttk.Button(
            folder_box,
            text="Elegir…",
            style="Ghost.TButton",
            command=self._browse_sync_folder,
        ).grid(row=1, column=2, sticky="e", padx=(6, 0), pady=(6, 2))

        ttk.Label(
            folder_box,
            text="Escribe stock_actual.csv y stock_actual.json de forma atómica sin sobrescrituras parciales.",
            style="InspectorMeta.TLabel",
            wraplength=560,
        ).grid(row=2, column=0, columnspan=3, sticky="w", pady=(2, 0))

        # 3. Telegram Bot
        tg_box = ttk.LabelFrame(body, text="Telegram Bot (acceso móvil en 2 pasos)", padding=10)
        tg_box.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        tg_box.columnconfigure(1, weight=1)

        ttk.Checkbutton(
            tg_box,
            text="Enviar archivo actualizado por Telegram Bot",
            variable=self._tg_enabled_var,
            style="Row.TCheckbutton",
        ).grid(row=0, column=0, columnspan=2, sticky="ew")
        ttk.Button(
            tg_box,
            text="Abrir @BotFather",
            style="Quick.TButton",
            command=lambda: webbrowser.open("https://t.me/BotFather"),
        ).grid(row=0, column=2, sticky="e", padx=(6, 0))

        ttk.Label(
            tg_box,
            text="1) Pegá el token de @BotFather · 2) Mandale 'hola' a tu bot y tocá «Detectar ID».",
            style="InspectorMeta.TLabel",
            wraplength=560,
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(2, 4))

        ttk.Label(tg_box, text="Token del Bot").grid(
            row=2, column=0, sticky="w", padx=(0, 8), pady=(4, 2)
        )
        self._tg_token_entry = ttk.Entry(tg_box, textvariable=self._tg_token_var, show="•")
        self._tg_token_entry.grid(row=2, column=1, sticky="ew", pady=(4, 2))
        ttk.Checkbutton(
            tg_box,
            text="Ver",
            variable=self._tg_show_token_var,
            command=self._toggle_tg_token,
        ).grid(row=2, column=2, sticky="w", padx=(6, 0), pady=(4, 2))

        ttk.Label(tg_box, text="Chat ID").grid(
            row=3, column=0, sticky="w", padx=(0, 8), pady=4
        )
        ttk.Entry(tg_box, textvariable=self._tg_chat_id_var).grid(
            row=3, column=1, sticky="ew", pady=4
        )
        tg_btns = ttk.Frame(tg_box)
        tg_btns.grid(row=3, column=2, sticky="e", padx=(6, 0), pady=4)
        self._detect_tg_btn = ttk.Button(
            tg_btns,
            text="Detectar ID",
            style="Quick.TButton",
            command=self._detect_telegram_chat,
        )
        self._detect_tg_btn.grid(row=0, column=0, padx=(0, 4))
        self._test_tg_btn = ttk.Button(
            tg_btns,
            text="Probar",
            style="Ghost.TButton",
            command=self._test_telegram,
        )
        self._test_tg_btn.grid(row=0, column=1)

        ttk.Checkbutton(
            tg_box,
            text="Adjuntar también stock_actual.json",
            variable=self._tg_send_json_var,
            style="Row.TCheckbutton",
        ).grid(row=4, column=0, columnspan=3, sticky="ew")

        # 4. Nube API / GitHub / Webhook
        cloud_box = ttk.LabelFrame(body, text="Nube API / GitHub / Webhook", padding=10)
        cloud_box.grid(row=3, column=0, sticky="ew", pady=(0, 4))
        cloud_box.columnconfigure(1, weight=1)

        ttk.Checkbutton(
            cloud_box,
            text="Habilitar sincronización vía API en la nube",
            variable=self._cloud_enabled_var,
            style="Row.TCheckbutton",
        ).grid(row=0, column=0, columnspan=3, sticky="ew")

        ttk.Label(cloud_box, text="Proveedor").grid(
            row=1, column=0, sticky="w", padx=(0, 8), pady=(6, 4)
        )
        provider_combo = ttk.Combobox(
            cloud_box,
            textvariable=self._cloud_provider_var,
            values=list(CLOUD_PROVIDER_LABELS),
            state="readonly",
            width=24,
        )
        provider_combo.grid(row=1, column=1, sticky="ew", pady=(6, 4))
        provider_combo.bind("<<ComboboxSelected>>", lambda _e: self._sync_cloud_fields())

        self._test_cloud_btn = ttk.Button(
            cloud_box,
            text="Probar nube",
            style="Ghost.TButton",
            command=self._test_cloud,
        )
        self._test_cloud_btn.grid(row=1, column=2, sticky="e", padx=(6, 0), pady=(6, 4))

        # Subpanel Webhook HTTPS
        self._webhook_frame = ttk.Frame(cloud_box, style="Inspector.TFrame")
        self._webhook_frame.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(4, 0))
        self._webhook_frame.columnconfigure(1, weight=1)
        self._webhook_frame.columnconfigure(3, weight=1)

        ttk.Label(self._webhook_frame, text="URL HTTPS", style="Sidebar.TLabel").grid(
            row=0, column=0, sticky="w", padx=(0, 8), pady=3
        )
        ttk.Entry(self._webhook_frame, textvariable=self._webhook_url_var).grid(
            row=0, column=1, columnspan=3, sticky="ew", pady=3
        )

        ttk.Label(self._webhook_frame, text="Método", style="Sidebar.TLabel").grid(
            row=1, column=0, sticky="w", padx=(0, 8), pady=3
        )
        ttk.Combobox(
            self._webhook_frame,
            textvariable=self._webhook_method_var,
            values=list(SYNC_WEBHOOK_METHODS),
            state="readonly",
            width=8,
        ).grid(row=1, column=1, sticky="w", pady=3)
        ttk.Label(self._webhook_frame, text="Header auth", style="Sidebar.TLabel").grid(
            row=1, column=2, sticky="w", padx=(10, 8), pady=3
        )
        ttk.Entry(self._webhook_frame, textvariable=self._webhook_header_var, width=18).grid(
            row=1, column=3, sticky="ew", pady=3
        )

        ttk.Label(self._webhook_frame, text="Token / Secreto", style="Sidebar.TLabel").grid(
            row=2, column=0, sticky="w", padx=(0, 8), pady=3
        )
        self._webhook_token_entry = ttk.Entry(
            self._webhook_frame, textvariable=self._webhook_token_var, show="•"
        )
        self._webhook_token_entry.grid(row=2, column=1, columnspan=2, sticky="ew", pady=3)
        ttk.Checkbutton(
            self._webhook_frame,
            text="Ver",
            variable=self._webhook_show_token_var,
            command=self._toggle_webhook_token,
        ).grid(row=2, column=3, sticky="w", padx=(6, 0), pady=3)

        # Subpanel GitHub
        self._github_frame = ttk.Frame(cloud_box, style="Inspector.TFrame")
        self._github_frame.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(4, 0))
        self._github_frame.columnconfigure(1, weight=1)
        self._github_frame.columnconfigure(3, weight=1)

        ttk.Label(self._github_frame, text="Propietario (owner)", style="Sidebar.TLabel").grid(
            row=0, column=0, sticky="w", padx=(0, 8), pady=3
        )
        ttk.Entry(self._github_frame, textvariable=self._gh_owner_var).grid(
            row=0, column=1, sticky="ew", pady=3
        )
        ttk.Label(self._github_frame, text="Repositorio", style="Sidebar.TLabel").grid(
            row=0, column=2, sticky="w", padx=(10, 8), pady=3
        )
        ttk.Entry(self._github_frame, textvariable=self._gh_repo_var).grid(
            row=0, column=3, sticky="ew", pady=3
        )

        ttk.Label(self._github_frame, text="Rama (branch)", style="Sidebar.TLabel").grid(
            row=1, column=0, sticky="w", padx=(0, 8), pady=3
        )
        ttk.Entry(self._github_frame, textvariable=self._gh_branch_var).grid(
            row=1, column=1, sticky="ew", pady=3
        )
        ttk.Label(self._github_frame, text="Carpeta remota", style="Sidebar.TLabel").grid(
            row=1, column=2, sticky="w", padx=(10, 8), pady=3
        )
        ttk.Entry(self._github_frame, textvariable=self._gh_dir_var).grid(
            row=1, column=3, sticky="ew", pady=3
        )

        ttk.Label(self._github_frame, text="Token GitHub", style="Sidebar.TLabel").grid(
            row=2, column=0, sticky="w", padx=(0, 8), pady=3
        )
        self._gh_token_entry = ttk.Entry(
            self._github_frame, textvariable=self._gh_token_var, show="•"
        )
        self._gh_token_entry.grid(row=2, column=1, columnspan=2, sticky="ew", pady=3)
        ttk.Checkbutton(
            self._github_frame,
            text="Ver",
            variable=self._gh_show_token_var,
            command=self._toggle_gh_token,
        ).grid(row=2, column=3, sticky="w", padx=(6, 0), pady=3)

        # Pie fijo: feedback + botones
        footer = ttk.Frame(self.window, style="Inspector.TFrame", padding=(16, 8, 16, 14))
        footer.grid(row=2, column=0, sticky="ew")
        footer.columnconfigure(0, weight=1)

        self._feedback = StatusFeedback(footer, initial_text="Listo", surface=COLORS["panel"])
        self._feedback.widget().grid(row=0, column=0, sticky="ew", pady=(0, 8))

        actions = ttk.Frame(footer, style="Inspector.TFrame")
        actions.grid(row=1, column=0, sticky="e")
        ttk.Button(actions, text="Cancelar", style="Ghost.TButton", command=self._cancel).grid(
            row=0, column=0, padx=(0, 8)
        )
        ttk.Button(actions, text="Guardar", style="Ghost.TButton", command=self._save).grid(
            row=0, column=1, padx=(0, 8)
        )
        ttk.Button(
            actions,
            text="Guardar y sincronizar",
            style="Accent.TButton",
            command=self._save_and_sync,
        ).grid(row=0, column=2)

        self._sync_cloud_fields()

    def _toggle_tg_token(self) -> None:
        self._tg_token_entry.configure(show="" if self._tg_show_token_var.get() else "•")

    def _toggle_webhook_token(self) -> None:
        self._webhook_token_entry.configure(show="" if self._webhook_show_token_var.get() else "•")

    def _toggle_gh_token(self) -> None:
        self._gh_token_entry.configure(show="" if self._gh_show_token_var.get() else "•")

    def _sync_cloud_fields(self) -> None:
        provider = CLOUD_PROVIDER_LABELS.get(self._cloud_provider_var.get(), "webhook")
        if provider == "github":
            self._webhook_frame.grid_remove()
            self._github_frame.grid()
        else:
            self._github_frame.grid_remove()
            self._webhook_frame.grid()

    def _browse_watch_folder(self) -> None:
        initial = self._watch_folder_var.get().strip()
        selected = filedialog.askdirectory(
            parent=self.window,
            title="Elegir carpeta a vigilar automáticamente",
            initialdir=initial if initial and Path(initial).is_dir() else None,
        )
        if selected:
            self._watch_folder_var.set(selected)

    def _browse_sync_folder(self) -> None:
        initial = self._folder_path_var.get().strip()
        selected = filedialog.askdirectory(
            parent=self.window,
            title="Elegir carpeta destino de sincronización",
            initialdir=initial if initial and Path(initial).is_dir() else None,
        )
        if selected:
            self._folder_path_var.set(selected)

    def _run_in_background(self, work, done) -> None:
        results: queue.SimpleQueue = queue.SimpleQueue()

        def worker() -> None:
            try:
                results.put(work())
            except Exception as exc:
                results.put(exc)

        def poll() -> None:
            if self._closed:
                return
            try:
                exists = bool(self.window.winfo_exists())
            except tk.TclError:
                return
            if not exists:
                return
            try:
                result = results.get_nowait()
            except queue.Empty:
                try:
                    self.window.after(50, poll)
                except tk.TclError:
                    pass
                return
            done(result)

        threading.Thread(target=worker, name="stocky-sync-test", daemon=True).start()
        try:
            self.window.after(50, poll)
        except tk.TclError:
            pass

    def _test_telegram(self) -> None:
        if self._testing_telegram or self._closed:
            return
        token = self._tg_token_var.get().strip()
        chat_id = self._tg_chat_id_var.get().strip()
        self._testing_telegram = True
        try:
            self._test_tg_btn.state(["disabled"])
        except tk.TclError:
            pass
        self._feedback.set("Probando conexión con Telegram…", tone="progress", busy=True)

        def work():
            return test_telegram_connection(token, chat_id)

        def done(result) -> None:
            self._testing_telegram = False
            try:
                self._test_tg_btn.state(["!disabled"])
            except tk.TclError:
                pass
            if isinstance(result, Exception):
                self._feedback.set(f"No se pudo probar Telegram: {result}", tone="error")
                return
            ok, msg = result
            self._feedback.set(msg, tone="success" if ok else "error")

        self._run_in_background(work, done)

    def _detect_telegram_chat(self) -> None:
        if self._detecting_telegram or self._closed:
            return
        token = self._tg_token_var.get().strip()
        if not token:
            self._feedback.set("Pegá primero el Token del Bot de @BotFather.", tone="error")
            return
        self._detecting_telegram = True
        try:
            self._detect_tg_btn.state(["disabled"])
        except tk.TclError:
            pass
        self._feedback.set("Buscando tu Chat ID en Telegram…", tone="progress", busy=True)

        def work():
            return detect_telegram_chat_id(token)

        def done(result) -> None:
            self._detecting_telegram = False
            try:
                self._detect_tg_btn.state(["!disabled"])
            except tk.TclError:
                pass
            if isinstance(result, Exception):
                self._feedback.set(f"No se pudo detectar el Chat ID: {result}", tone="error")
                return
            ok, chat_id, msg = result
            if ok and chat_id:
                self._tg_chat_id_var.set(chat_id)
                self._tg_enabled_var.set(True)
                self._feedback.set(msg, tone="success")
            else:
                self._feedback.set(msg, tone="warning")

        self._run_in_background(work, done)

    def _test_cloud(self) -> None:
        if self._testing_cloud or self._closed:
            return
        provider = CLOUD_PROVIDER_LABELS.get(self._cloud_provider_var.get(), "webhook")
        gh_owner = self._gh_owner_var.get().strip()
        gh_repo = self._gh_repo_var.get().strip()
        gh_branch = self._gh_branch_var.get().strip() or "main"
        gh_dir = self._gh_dir_var.get().strip()
        gh_token = self._gh_token_var.get().strip()
        wh_url = self._webhook_url_var.get().strip()
        wh_method = self._webhook_method_var.get().strip().upper() or "POST"
        wh_header = self._webhook_header_var.get().strip() or "Authorization"
        wh_token = self._webhook_token_var.get().strip()

        self._testing_cloud = True
        try:
            self._test_cloud_btn.state(["disabled"])
        except tk.TclError:
            pass
        self._feedback.set("Probando conexión en la nube…", tone="progress", busy=True)

        def work():
            return test_cloud_connection(
                provider=provider,
                github_owner=gh_owner,
                github_repo=gh_repo,
                github_branch=gh_branch,
                github_dir=gh_dir,
                github_token=gh_token,
                webhook_url=wh_url,
                webhook_method=wh_method,
                webhook_auth_header=wh_header,
                webhook_token=wh_token,
            )

        def done(result) -> None:
            self._testing_cloud = False
            try:
                self._test_cloud_btn.state(["!disabled"])
            except tk.TclError:
                pass
            if isinstance(result, Exception):
                self._feedback.set(f"No se pudo probar la nube: {result}", tone="error")
                return
            ok, msg = result
            self._feedback.set(msg, tone="success" if ok else "error")

        self._run_in_background(work, done)

    def _validate_and_apply(self) -> bool:
        try:
            interval = int(self._watch_interval_var.get().strip() or "5")
        except ValueError:
            self._feedback.set(
                "El intervalo de revisión debe ser un número entero (2 a 300 segundos).",
                tone="error",
            )
            return False
        interval = max(2, min(300, interval))

        watch_enabled = bool(self._watch_enabled_var.get())
        watch_folder = self._watch_folder_var.get().strip()
        if watch_enabled:
            if not watch_folder:
                self._feedback.set("Indicá la carpeta a vigilar automáticamente.", tone="error")
                return False
            watch_path = Path(watch_folder)
            if watch_path.is_symlink():
                self._feedback.set("La carpeta a vigilar no puede ser un enlace simbólico.", tone="error")
                return False
            if watch_path.exists() and not watch_path.is_dir():
                self._feedback.set("La ruta a vigilar no es una carpeta válida.", tone="error")
                return False

        folder_enabled = bool(self._folder_enabled_var.get())
        folder_path = self._folder_path_var.get().strip()
        if folder_enabled:
            if not folder_path:
                self._feedback.set("Indicá la carpeta destino de sincronización.", tone="error")
                return False
            dest_path = Path(folder_path)
            if dest_path.is_symlink():
                self._feedback.set("La carpeta destino no puede ser un enlace simbólico.", tone="error")
                return False
            if dest_path.exists() and not dest_path.is_dir():
                self._feedback.set("La ruta destino no es una carpeta válida.", tone="error")
                return False

        tg_enabled = bool(self._tg_enabled_var.get())
        tg_token = self._tg_token_var.get().strip()
        tg_chat_id = self._tg_chat_id_var.get().strip()
        if tg_enabled:
            if not tg_token:
                self._feedback.set("Ingresá el token del bot de Telegram.", tone="error")
                return False
            if _has_control_or_whitespace(tg_token) or any(ch in tg_token for ch in ("/", "?", "#", "&")):
                self._feedback.set("El token del bot de Telegram contiene caracteres inválidos.", tone="error")
                return False
            if not tg_chat_id:
                self._feedback.set("Ingresá el Chat ID de Telegram.", tone="error")
                return False
            if _has_control_or_whitespace(tg_chat_id):
                self._feedback.set("El Chat ID de Telegram contiene caracteres inválidos.", tone="error")
                return False

        cloud_enabled = bool(self._cloud_enabled_var.get())
        provider = CLOUD_PROVIDER_LABELS.get(self._cloud_provider_var.get(), "webhook")
        if provider not in SYNC_CLOUD_PROVIDERS:
            provider = "webhook"

        wh_url = self._webhook_url_var.get().strip()
        wh_method = self._webhook_method_var.get().strip().upper() or "POST"
        if wh_method not in SYNC_WEBHOOK_METHODS:
            wh_method = "POST"
        wh_header = self._webhook_header_var.get().strip() or "Authorization"
        wh_token = self._webhook_token_var.get().strip()

        gh_owner = self._gh_owner_var.get().strip()
        gh_repo = self._gh_repo_var.get().strip()
        gh_branch = self._gh_branch_var.get().strip() or "main"
        gh_dir = self._gh_dir_var.get().strip().replace("\\", "/").strip("/")
        gh_token = self._gh_token_var.get().strip()

        if cloud_enabled:
            if provider == "webhook":
                try:
                    wh_url = validate_https_url(wh_url)
                except SyncSecurityError as exc:
                    self._feedback.set(str(exc), tone="error")
                    return False
                if not _HEADER_NAME_RE.fullmatch(wh_header):
                    self._feedback.set(
                        "El nombre del encabezado HTTP de autenticación es inválido.",
                        tone="error",
                    )
                    return False
                if any(ch in ("\r", "\n", "\x00") for ch in wh_token):
                    self._feedback.set("El token del webhook contiene caracteres no permitidos.", tone="error")
                    return False
            else:
                if not gh_owner:
                    self._feedback.set("Ingresá el propietario (owner) de GitHub.", tone="error")
                    return False
                if not _GITHUB_OWNER_RE.fullmatch(gh_owner):
                    self._feedback.set(
                        "El propietario de GitHub contiene caracteres o formato inválido.",
                        tone="error",
                    )
                    return False
                if not gh_repo:
                    self._feedback.set("Ingresá el repositorio de GitHub.", tone="error")
                    return False
                if gh_repo in (".", "..") or ".." in gh_repo or not _GITHUB_REPO_RE.fullmatch(gh_repo):
                    self._feedback.set(
                        "El repositorio de GitHub contiene caracteres o formato inválido.",
                        tone="error",
                    )
                    return False
                if (
                    ".." in gh_branch
                    or "//" in gh_branch
                    or "@{" in gh_branch
                    or gh_branch.startswith(("/", "."))
                    or gh_branch.endswith(("/", ".", ".lock"))
                    or not _GITHUB_BRANCH_RE.fullmatch(gh_branch)
                ):
                    self._feedback.set(
                        "La rama de GitHub contiene caracteres o formato inválido.",
                        tone="error",
                    )
                    return False
                if gh_dir:
                    for seg in gh_dir.split("/"):
                        if not seg or seg in (".", "..") or not _GITHUB_DIR_SEG_RE.fullmatch(seg):
                            self._feedback.set(
                                "La carpeta remota de GitHub contiene segmentos inválidos.",
                                tone="error",
                            )
                            return False
                        if seg.strip() != seg:
                            self._feedback.set(
                                "La carpeta remota de GitHub contiene espacios al inicio o final de un segmento.",
                                tone="error",
                            )
                            return False
                if not gh_token:
                    self._feedback.set("Ingresá el token de GitHub.", tone="error")
                    return False
                if any(ch in ("\r", "\n", "\x00") for ch in gh_token):
                    self._feedback.set("El token de GitHub contiene caracteres no permitidos.", tone="error")
                    return False

        self.cfg.sync_auto_on_load = bool(self._auto_on_load_var.get())
        self.cfg.sync_watch_enabled = watch_enabled
        self.cfg.sync_watch_folder = watch_folder
        self.cfg.sync_watch_interval_sec = interval
        self.cfg.sync_include_zero_stock = bool(self._include_zero_var.get())
        self.cfg.sync_include_raw_csv = bool(self._include_raw_var.get())

        self.cfg.sync_folder_enabled = folder_enabled
        self.cfg.sync_folder_path = folder_path

        self.cfg.sync_telegram_enabled = tg_enabled
        self.cfg.sync_telegram_token = tg_token
        self.cfg.sync_telegram_chat_id = tg_chat_id
        self.cfg.sync_telegram_send_json = bool(self._tg_send_json_var.get())

        self.cfg.sync_cloud_enabled = cloud_enabled
        self.cfg.sync_cloud_provider = provider
        self.cfg.sync_webhook_url = wh_url
        self.cfg.sync_webhook_method = wh_method
        self.cfg.sync_webhook_auth_header = wh_header
        self.cfg.sync_webhook_token = wh_token
        self.cfg.sync_github_owner = gh_owner
        self.cfg.sync_github_repo = gh_repo
        self.cfg.sync_github_branch = gh_branch
        self.cfg.sync_github_dir = gh_dir
        self.cfg.sync_github_token = gh_token

        self.on_save()
        return True

    def _close_window(self) -> None:
        self._closed = True
        try:
            self.window.grab_release()
        except tk.TclError:
            pass
        try:
            self.window.destroy()
        except tk.TclError:
            pass

    def _save(self) -> None:
        if not self._validate_and_apply():
            return
        self.saved = True
        self.sync_requested = False
        self._close_window()

    def _save_and_sync(self) -> None:
        if not self._validate_and_apply():
            return
        self.saved = True
        self.sync_requested = True
        self._close_window()

    def _cancel(self) -> None:
        self.saved = False
        self.sync_requested = False
        self._close_window()

    def show(self) -> bool:
        self.window.wait_window()
        return self.saved
