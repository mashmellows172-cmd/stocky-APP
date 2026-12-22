"""Diálogos ergonómicos para configurar el envío de correo en Stocky."""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import ttk

from .outlook_csv import SmtpSettings, available_outlook_accounts, valid_address
from .presets import Config, DEFAULT_MAIL_RECIPIENT
from .theme import COLORS

MAIL_MODE_LABELS = {
    "Automático (Outlook o SMTP)": "auto",
    "Outlook clásico": "outlook",
    "SMTP directo (Gmail / servidor)": "smtp",
}


def smtp_from_config(cfg: Config) -> SmtpSettings:
    return SmtpSettings(
        host=cfg.smtp_host,
        port=cfg.smtp_port,
        user=cfg.smtp_user,
        password=cfg.smtp_password,
        use_ssl=cfg.smtp_use_ssl,
    )


def short_recipient_label(address: str) -> str:
    clean = (address or "").strip() or DEFAULT_MAIL_RECIPIENT
    if len(clean) <= 26 or clean == DEFAULT_MAIL_RECIPIENT:
        return clean
    local, _, domain = clean.partition("@")
    if domain:
        return f"{local[:12]}…@{domain}"
    return f"{clean[:19]}…"


class MailConfigDialog:
    """Ventana modal para configurar destinatario habitual, Outlook clásico y SMTP."""

    def __init__(self, parent: tk.Misc, cfg: Config, on_save) -> None:
        self.cfg = cfg
        self.on_save = on_save
        self.saved = False

        self.window = tk.Toplevel(parent)
        self.window.title("Configurar envío de correo")
        self.window.resizable(False, False)
        self.window.transient(parent)
        self.window.configure(bg=COLORS["panel"])
        self.window.protocol("WM_DELETE_WINDOW", self._cancel)
        self.window.bind("<Escape>", lambda _event: self._cancel())

        self._mode_var = tk.StringVar(master=self.window, value=self._mode_label(cfg.mail_mode))
        self._recipient_var = tk.StringVar(
            master=self.window, value=cfg.mail_recipient or cfg.mail_bryan or DEFAULT_MAIL_RECIPIENT
        )
        self._sender_var = tk.StringVar(master=self.window, value=cfg.mail_sender)
        self._auto_prompt_var = tk.BooleanVar(master=self.window, value=cfg.mail_auto_prompt_csv)
        self._smtp_host_var = tk.StringVar(master=self.window, value=cfg.smtp_host or "smtp.gmail.com")
        self._smtp_port_var = tk.StringVar(master=self.window, value=str(cfg.smtp_port or 587))
        self._smtp_user_var = tk.StringVar(master=self.window, value=cfg.smtp_user)
        self._smtp_pass_var = tk.StringVar(master=self.window, value=cfg.smtp_password)
        self._smtp_ssl_var = tk.BooleanVar(master=self.window, value=cfg.smtp_use_ssl)
        self._show_pass_var = tk.BooleanVar(master=self.window, value=False)
        self._feedback_var = tk.StringVar(master=self.window, value="")

        self._build()
        self.window.after_idle(self._grab)

    @staticmethod
    def _mode_label(mode: str) -> str:
        for label, value in MAIL_MODE_LABELS.items():
            if value == mode:
                return label
        return next(iter(MAIL_MODE_LABELS))

    def _grab(self) -> None:
        try:
            self.window.grab_set()
        except tk.TclError:
            pass

    def _build(self) -> None:
        root = ttk.Frame(self.window, style="Inspector.TFrame", padding=16)
        root.grid(row=0, column=0, sticky="nsew")
        root.columnconfigure(1, weight=1)

        ttk.Label(root, text="Envío de stock por correo", style="Section.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8)
        )

        row = 1
        ttk.Label(root, text="Destinatario habitual (Para)", style="Sidebar.TLabel").grid(
            row=row, column=0, sticky="w", padx=(0, 10), pady=4
        )
        ttk.Entry(root, textvariable=self._recipient_var, width=34).grid(row=row, column=1, sticky="ew", pady=4)
        row += 1

        ttk.Label(root, text="Método de envío", style="Sidebar.TLabel").grid(
            row=row, column=0, sticky="w", padx=(0, 10), pady=4
        )
        mode_combo = ttk.Combobox(
            root, textvariable=self._mode_var, values=list(MAIL_MODE_LABELS), state="readonly", width=32
        )
        mode_combo.grid(row=row, column=1, sticky="ew", pady=4)
        mode_combo.bind("<<ComboboxSelected>>", lambda _e: self._sync_fields())
        row += 1

        ttk.Checkbutton(
            root,
            text="Ofrecer envío automático al abrir un archivo CSV",
            variable=self._auto_prompt_var,
            style="Row.TCheckbutton",
        ).grid(row=row, column=0, columnspan=2, sticky="ew", pady=(4, 8))
        row += 1

        # --- Bloque Outlook clásico
        self._outlook_box = ttk.LabelFrame(root, text="Outlook clásico", padding=10)
        self._outlook_box.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        self._outlook_box.columnconfigure(1, weight=1)
        ttk.Label(self._outlook_box, text="Cuenta emisora").grid(row=0, column=0, sticky="w", padx=(0, 8))
        self._sender_widget = ttk.Combobox(self._outlook_box, textvariable=self._sender_var, values=[], width=30)
        self._sender_widget.grid(row=0, column=1, sticky="ew")
        self._outlook_note = ttk.Label(
            self._outlook_box,
            text="Buscando cuentas en Outlook…",
            style="InspectorMeta.TLabel",
        )
        self._outlook_note.grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self.window.after_idle(self._load_outlook_accounts_async)
        row += 1

        # --- Bloque SMTP / Gmail
        self._smtp_box = ttk.LabelFrame(root, text="SMTP directo (Gmail u otro servidor)", padding=10)
        self._smtp_box.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        self._smtp_box.columnconfigure(1, weight=1)

        ttk.Label(self._smtp_box, text="Servidor SMTP").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=2)
        ttk.Entry(self._smtp_box, textvariable=self._smtp_host_var, width=26).grid(row=0, column=1, sticky="ew", pady=2)
        ttk.Label(self._smtp_box, text="Puerto").grid(row=0, column=2, sticky="w", padx=(8, 4), pady=2)
        ttk.Entry(self._smtp_box, textvariable=self._smtp_port_var, width=6).grid(row=0, column=3, sticky="w", pady=2)

        ttk.Label(self._smtp_box, text="Usuario / Correo").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=2)
        ttk.Entry(self._smtp_box, textvariable=self._smtp_user_var).grid(
            row=1, column=1, columnspan=3, sticky="ew", pady=2
        )

        ttk.Label(self._smtp_box, text="Contraseña app").grid(row=2, column=0, sticky="w", padx=(0, 8), pady=2)
        self._pass_entry = ttk.Entry(self._smtp_box, textvariable=self._smtp_pass_var, show="•")
        self._pass_entry.grid(row=2, column=1, columnspan=2, sticky="ew", pady=2)
        ttk.Checkbutton(
            self._smtp_box,
            text="Ver",
            variable=self._show_pass_var,
            command=self._toggle_pass,
        ).grid(row=2, column=3, sticky="w", padx=(6, 0), pady=2)

        ttk.Checkbutton(
            self._smtp_box,
            text="Usar SSL directo (puerto 465)",
            variable=self._smtp_ssl_var,
        ).grid(row=3, column=0, columnspan=4, sticky="w", pady=(4, 0))
        ttk.Label(
            self._smtp_box,
            text="Se guarda solo en %APPDATA%\\Stocky\\config.json (nunca en el código).",
            style="InspectorMeta.TLabel",
        ).grid(row=4, column=0, columnspan=4, sticky="w", pady=(2, 0))
        row += 1

        self._feedback = ttk.Label(root, textvariable=self._feedback_var, style="InspectorMeta.TLabel")
        self._feedback.grid(row=row, column=0, columnspan=2, sticky="w", pady=(0, 6))
        row += 1

        actions = ttk.Frame(root, style="Inspector.TFrame")
        actions.grid(row=row, column=0, columnspan=2, sticky="e")
        ttk.Button(actions, text="Cancelar", style="Ghost.TButton", command=self._cancel).grid(
            row=0, column=0, padx=(0, 8)
        )
        ttk.Button(actions, text="Guardar", style="Accent.TButton", command=self._save).grid(row=0, column=1)
        self._sync_fields()

    def _load_outlook_accounts_async(self) -> None:
        def worker() -> None:
            accounts = available_outlook_accounts()

            def apply() -> None:
                try:
                    if not self.window.winfo_exists():
                        return
                    self._sender_widget.configure(values=accounts)
                    note = (
                        f"Detectadas en Outlook: {len(accounts)}"
                        if accounts
                        else "Si hay una sola cuenta en Outlook, puede quedar vacío."
                    )
                    self._outlook_note.configure(text=note)
                except tk.TclError:
                    pass

            try:
                if self.window.winfo_exists():
                    self.window.after(0, apply)
            except tk.TclError:
                pass

        threading.Thread(target=worker, name="stocky-outlook-probe", daemon=True).start()

    def _toggle_pass(self) -> None:
        self._pass_entry.configure(show="" if self._show_pass_var.get() else "•")

    def _sync_fields(self) -> None:
        mode = MAIL_MODE_LABELS.get(self._mode_var.get(), "auto")
        if mode == "outlook":
            self._outlook_box.grid()
            self._smtp_box.grid_remove()
        elif mode == "smtp":
            self._outlook_box.grid_remove()
            self._smtp_box.grid()
        else:
            self._outlook_box.grid()
            self._smtp_box.grid()

    def _save(self) -> None:
        recipient = self._recipient_var.get().strip()
        if not valid_address(recipient):
            self._feedback.configure(foreground=COLORS["danger_ink"])
            self._feedback_var.set("Ingresá una dirección válida en «Destinatario habitual».")
            return
        sender = self._sender_var.get().strip()
        if sender and not valid_address(sender):
            self._feedback.configure(foreground=COLORS["danger_ink"])
            self._feedback_var.set("La cuenta emisora de Outlook no es un correo válido.")
            return
        mode = MAIL_MODE_LABELS.get(self._mode_var.get(), "auto")
        smtp_user = self._smtp_user_var.get().strip()
        smtp_pass = self._smtp_pass_var.get()
        smtp_host = self._smtp_host_var.get().strip() or "smtp.gmail.com"
        try:
            smtp_port = max(1, min(65535, int(self._smtp_port_var.get().strip() or "587")))
        except ValueError:
            self._feedback.configure(foreground=COLORS["danger_ink"])
            self._feedback_var.set("El puerto SMTP debe ser un número entre 1 y 65535.")
            return

        if mode == "smtp" and (not valid_address(smtp_user) or not smtp_pass):
            self._feedback.configure(foreground=COLORS["danger_ink"])
            self._feedback_var.set("En modo SMTP completá usuario y contraseña de aplicación.")
            return
        if mode == "auto" and (bool(smtp_user) ^ bool(smtp_pass) or (smtp_user and not valid_address(smtp_user))):
            self._feedback.configure(foreground=COLORS["danger_ink"])
            self._feedback_var.set("Para usar respaldo SMTP en modo automático completá usuario válido y contraseña.")
            return

        self.cfg.mail_recipient = recipient
        self.cfg.mail_bryan = recipient
        self.cfg.mail_sender = sender
        self.cfg.mail_mode = mode
        self.cfg.mail_auto_prompt_csv = bool(self._auto_prompt_var.get())
        self.cfg.smtp_host = smtp_host
        self.cfg.smtp_port = smtp_port
        self.cfg.smtp_user = smtp_user
        self.cfg.smtp_password = smtp_pass
        self.cfg.smtp_use_ssl = bool(self._smtp_ssl_var.get())
        self.on_save()
        self.saved = True
        self.window.destroy()

    def _cancel(self) -> None:
        self.saved = False
        self.window.destroy()

    def show(self) -> bool:
        self.window.wait_window()
        return self.saved
