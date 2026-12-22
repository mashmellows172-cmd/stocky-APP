"""Ventana para consultar en línea y aplicar actualizaciones de Stocky."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import updater
from .feedback import StatusFeedback, Tone
from .presets import Config
from .theme import COLORS


class UpdateDialog:
    """Muestra el estado respecto a GitHub y permite actualizar automáticamente."""

    def __init__(self, app) -> None:
        self.app = app
        self.cfg: Config = app.cfg
        self.window = tk.Toplevel(app.root)
        self.window.title("Actualizaciones de Stocky")
        self.window.resizable(False, False)
        self.window.transient(app.root)
        self.window.configure(bg=COLORS["panel"])
        self.window.protocol("WM_DELETE_WINDOW", self._close)
        self.window.bind("<Escape>", lambda _event: self._close())

        self._auto_check_var = tk.BooleanVar(master=self.window, value=self.cfg.auto_check_updates)
        self._auto_update_var = tk.BooleanVar(master=self.window, value=self.cfg.auto_update)
        self._local_var = tk.StringVar(master=self.window, value="")
        self._remote_var = tk.StringVar(master=self.window, value="")
        self._commit_var = tk.StringVar(master=self.window, value="")

        self._build()
        self.refresh_from_app()
        self.window.after_idle(self._grab)

    def _grab(self) -> None:
        try:
            self.window.grab_set()
        except tk.TclError:
            pass

    def _build(self) -> None:
        root = ttk.Frame(self.window, style="Inspector.TFrame", padding=16)
        root.grid(row=0, column=0, sticky="nsew")
        root.columnconfigure(0, weight=1)

        ttk.Label(root, text="Actualizaciones en línea (GitHub)", style="Section.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 4)
        )
        ttk.Label(root, text=f"Repositorio: {updater.REPOSITORY}", style="InspectorMeta.TLabel").grid(
            row=1, column=0, sticky="w", pady=(0, 10)
        )

        info = ttk.LabelFrame(root, text="Estado de versión", padding=10)
        info.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        info.columnconfigure(0, weight=1)
        ttk.Label(info, textvariable=self._local_var, style="Sidebar.TLabel").grid(row=0, column=0, sticky="w", pady=2)
        ttk.Label(info, textvariable=self._remote_var, style="Sidebar.TLabel").grid(row=1, column=0, sticky="w", pady=2)
        ttk.Label(info, textvariable=self._commit_var, style="InspectorMeta.TLabel", wraplength=420).grid(
            row=2, column=0, sticky="w", pady=(2, 0)
        )

        opts = ttk.LabelFrame(root, text="Automatización", padding=10)
        opts.grid(row=3, column=0, sticky="ew", pady=(0, 10))
        opts.columnconfigure(0, weight=1)
        ttk.Checkbutton(
            opts,
            text="Buscar actualizaciones en línea al iniciar Stocky",
            variable=self._auto_check_var,
            command=self._save_prefs,
            style="Row.TCheckbutton",
        ).grid(row=0, column=0, sticky="ew")
        ttk.Checkbutton(
            opts,
            text="Descargar / preparar actualizaciones automáticamente",
            variable=self._auto_update_var,
            command=self._save_prefs,
            style="Row.TCheckbutton",
        ).grid(row=1, column=0, sticky="ew")

        self._feedback = StatusFeedback(root, initial_text="Listo", surface=COLORS["panel"])
        self._feedback.widget().grid(row=4, column=0, sticky="ew", pady=(0, 10))

        actions = ttk.Frame(root, style="Inspector.TFrame")
        actions.grid(row=5, column=0, sticky="e")
        self._check_btn = ttk.Button(
            actions, text="Buscar ahora", style="Ghost.TButton", command=lambda: self.app._check_update(manual=True)
        )
        self._check_btn.grid(row=0, column=0, padx=(0, 6))
        self._apply_btn = ttk.Button(
            actions,
            text="Actualizar y reiniciar",
            style="Accent.TButton",
            command=lambda: self.app._apply_update_now(relaunch=True),
        )
        self._apply_btn.grid(row=0, column=1, padx=(0, 6))
        ttk.Button(actions, text="Cerrar", style="Ghost.TButton", command=self._close).grid(row=0, column=2)

    def _save_prefs(self) -> None:
        self.cfg.auto_check_updates = bool(self._auto_check_var.get())
        self.cfg.auto_update = bool(self._auto_update_var.get())
        self.app._save_config()

    def set_feedback(
        self,
        text: str,
        *,
        tone: Tone = "idle",
        progress: tuple[int, int] | None = None,
        busy: bool = False,
    ) -> None:
        self._feedback.set(text, tone=tone, progress=progress, busy=busy)

    def refresh_from_app(self) -> None:
        status: updater.RepoStatus | None = getattr(self.app, "_repo_status", None)
        mode_text = "Portable (.exe)" if getattr(self.app, "_is_frozen", False) else "Código fuente"
        local_commit = status.local_commit if status else self.cfg.installed_commit
        local_suffix = f" · commit {local_commit}" if local_commit else ""
        self._local_var.set(f"Instalada: v{updater.VERSION} ({mode_text}{local_suffix})")

        if status is None:
            self._remote_var.set("En línea: sin consultar aún")
            self._commit_var.set("")
        else:
            tag = status.latest_release_tag or "sin publicación"
            self._remote_var.set(f"En línea (GitHub): release {tag}")
            if status.remote_commit:
                msg = status.remote_commit_message or "sin mensaje"
                date_part = f" ({status.remote_commit_date})" if status.remote_commit_date else ""
                self._commit_var.set(f"Último commit en main: {status.remote_commit}{date_part} — {msg}")
            else:
                self._commit_var.set("No se pudo leer el historial de commits de main.")

        checking = getattr(self.app, "_update_checking", False)
        downloading = getattr(self.app, "_update_downloading", False)
        staged = getattr(self.app, "_update_stage", None) is not None
        update_error = getattr(self.app, "_update_error", "")
        update_progress = getattr(self.app, "_update_progress", None)
        available = bool(status and status.update_available) or staged

        try:
            self._check_btn.state(["disabled"] if (checking or downloading) else ["!disabled"])
            self._apply_btn.state(["!disabled"] if (available and not checking and not downloading) else ["disabled"])
        except tk.TclError:
            pass

        if checking:
            self.set_feedback("Consultando repositorio en GitHub…", tone="progress", busy=True)
        elif downloading:
            self.set_feedback(
                "Descargando e instalando actualización…",
                tone="progress",
                progress=update_progress,
                busy=update_progress is None,
            )
        elif update_error:
            self.set_feedback(update_error, tone="error")
        elif staged:
            self.set_feedback("Actualización lista. Podés reiniciar ahora o se aplicará al cerrar.", tone="success")
        elif status is None:
            self.set_feedback("Hacé clic en «Buscar ahora» para comprobar el repositorio.", tone="idle")
        elif status.update_available:
            self.set_feedback("Hay una actualización disponible en GitHub.", tone="warning")
        else:
            self.set_feedback("Stocky está actualizado con la última versión.", tone="success")

    def _close(self) -> None:
        self.app._update_dialog = None
        try:
            self.window.grab_release()
        except tk.TclError:
            pass
        self.window.destroy()
