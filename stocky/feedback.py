"""Indicadores visuales de estado, progreso, animación e historial de acciones."""

from __future__ import annotations

import tkinter as tk
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from tkinter import ttk
from typing import Literal

from .theme import COLORS

Tone = Literal["idle", "progress", "success", "warning", "error"]

_TONE_VISUALS: dict[Tone, tuple[str, str, str]] = {
    "idle": ("•", COLORS["muted"], COLORS["panel"]),
    "progress": ("◐", COLORS["info"], COLORS["info_bg"]),
    "success": ("✓", COLORS["success"], COLORS["success_bg"]),
    "warning": ("⚠", COLORS["warning"], COLORS["warning_bg"]),
    "error": ("✕", COLORS["danger_ink"], COLORS["danger_bg"]),
}

_SPINNER_FRAMES = ("◐", "◓", "◑", "◒")


@dataclass(frozen=True, slots=True)
class ActionEvent:
    """Registro de un evento de estado mostrado al usuario."""

    timestamp: str
    tone: Tone
    text: str


class StatusFeedback:
    """Agrupa insignia semántica, texto de estado, barra de avance e historial."""

    def __init__(
        self,
        parent: tk.Misc,
        initial_text: str = "Listo",
        *,
        surface: str | None = None,
        show_history_button: bool = False,
    ) -> None:
        self._surface = surface or COLORS["panel"]
        self._frame = tk.Frame(parent, bg=self._surface)
        self._frame.columnconfigure(1, weight=1)

        self._badge = tk.Label(
            self._frame,
            text="•",
            bg=self._surface,
            fg=COLORS["muted"],
            font=("Segoe UI Bold", 10),
            padx=6,
            pady=2,
        )
        self._badge.grid(row=0, column=0, sticky="w", padx=(0, 6))

        self.label = tk.Label(
            self._frame,
            text=initial_text,
            bg=self._surface,
            fg=COLORS["muted"],
            font=("Segoe UI", 9),
            anchor="w",
            justify="left",
            wraplength=460,
        )
        self.label.grid(row=0, column=1, sticky="ew")

        self._percent_var = tk.StringVar(master=self._frame, value="")
        self._percent_label = tk.Label(
            self._frame,
            textvariable=self._percent_var,
            bg=self._surface,
            fg=COLORS["info"],
            font=("Segoe UI Semibold", 9),
            padx=4,
        )

        self._history_btn: ttk.Button | None = None
        if show_history_button:
            self._history_btn = ttk.Button(
                self._frame,
                text="Actividad",
                style="Ghost.TButton",
                command=self.show_history,
            )
            self._history_btn.grid(row=0, column=2, sticky="e", padx=(6, 0))

        self.progress = ttk.Progressbar(
            self._frame,
            style="Stocky.Horizontal.TProgressbar",
            orient="horizontal",
            mode="determinate",
            length=150,
            maximum=100,
            value=0,
        )
        self._progress_visible = False
        self._indeterminate = False
        self._spinner_after: str | None = None
        self._spinner_index = 0
        self._history: deque[ActionEvent] = deque(maxlen=40)
        self._last_recorded: tuple[Tone, str] | None = None
        self._current_tone: Tone = "idle"
        self._frame.bind("<Destroy>", self._on_destroy, add="+")

    def widget(self) -> tk.Frame:
        return self._frame

    def history(self) -> list[ActionEvent]:
        """Devuelve los eventos recientes, del más antiguo al más reciente."""
        return list(self._history)

    def set(
        self,
        text: str,
        *,
        tone: Tone = "idle",
        progress: tuple[int, int] | None = None,
        busy: bool = False,
    ) -> None:
        resolved: Tone = tone if tone in _TONE_VISUALS else "idle"
        icon, fg, pill_bg = _TONE_VISUALS[resolved]
        self._current_tone = resolved

        clean_text = (text or "").strip()
        if clean_text and (resolved, clean_text) != self._last_recorded:
            self._last_recorded = (resolved, clean_text)
            self._history.append(
                ActionEvent(
                    timestamp=datetime.now().strftime("%H:%M:%S"),
                    tone=resolved,
                    text=clean_text,
                )
            )
            self._refresh_history_button()

        try:
            self._badge.configure(text=icon, fg=fg, bg=self._surface if resolved == "idle" else pill_bg)
            self.label.configure(text=text, foreground=fg if resolved != "idle" else COLORS["muted"])
            if progress is not None:
                done, total = progress
                total = max(1, int(total))
                done = max(0, min(total, int(done)))
                pct = round((done / total) * 100)
                if self._indeterminate:
                    self.progress.stop()
                    self._indeterminate = False
                self.progress.configure(mode="determinate", maximum=total, value=done)
                self._percent_var.set(f"{pct}% ({done}/{total})")
                self._show_progress(show_percent=True)
            elif busy:
                if not self._indeterminate:
                    self.progress.configure(mode="indeterminate", maximum=100, value=0)
                    self.progress.start(14)
                    self._indeterminate = True
                self._percent_var.set("Procesando…")
                self._show_progress(show_percent=True)
            else:
                self._percent_var.set("")
                self._hide_progress()

            if resolved == "progress" or busy:
                self._start_spinner(fg, pill_bg)
            else:
                self._stop_spinner()
        except tk.TclError:
            pass

    def _refresh_history_button(self) -> None:
        if self._history_btn is None:
            return
        try:
            count = len(self._history)
            self._history_btn.configure(text=f"Actividad ({count})" if count else "Actividad")
        except tk.TclError:
            pass

    def show_history(self) -> None:
        """Abre una ventana compacta con el historial reciente de acciones y feedback."""
        try:
            win = tk.Toplevel(self._frame)
            win.title("Actividad reciente de Stocky")
            win.geometry("540x320")
            win.minsize(420, 220)
            win.transient(self._frame.winfo_toplevel())
            win.configure(bg=COLORS["panel"])
            win.bind("<Escape>", lambda _event: win.destroy())
        except tk.TclError:
            return

        container = ttk.Frame(win, style="Inspector.TFrame", padding=14)
        container.pack(fill="both", expand=True)
        container.columnconfigure(0, weight=1)
        container.rowconfigure(1, weight=1)

        header = ttk.Frame(container, style="Inspector.TFrame")
        header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text="Registro de acciones y estado", style="Section.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        only_errors_var = tk.BooleanVar(master=win, value=False)

        box = tk.Text(
            container,
            wrap="word",
            relief="flat",
            bg=COLORS["secondary_surface"],
            fg=COLORS["ink"],
            font=("Segoe UI", 9),
            padx=10,
            pady=8,
            borderwidth=1,
            highlightthickness=1,
            highlightbackground=COLORS["line"],
        )
        box.grid(row=1, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(container, orient="vertical", command=box.yview)
        scroll.grid(row=1, column=1, sticky="ns")
        box.configure(yscrollcommand=scroll.set)

        for tone_name, (_, fg, _) in _TONE_VISUALS.items():
            box.tag_configure(tone_name, foreground=fg)
        box.tag_configure("ts", foreground=COLORS["subdued_text"])

        def _render() -> None:
            box.configure(state="normal")
            box.delete("1.0", "end")
            events = list(reversed(self._history))
            if only_errors_var.get():
                events = [item for item in events if item.tone in ("error", "warning")]
            if not events:
                empty_msg = (
                    "No hay errores ni avisos registrados.\n"
                    if only_errors_var.get()
                    else "Todavía no hay eventos registrados en esta sesión.\n"
                )
                box.insert("end", empty_msg, "idle")
            else:
                for item in events:
                    icon = _TONE_VISUALS.get(item.tone, _TONE_VISUALS["idle"])[0]
                    box.insert("end", f"[{item.timestamp}] ", "ts")
                    box.insert("end", f"{icon} ", item.tone)
                    box.insert("end", f"{item.text}\n", item.tone)
            box.configure(state="disabled")

        def _copy() -> None:
            content = box.get("1.0", "end").strip()
            try:
                win.clipboard_clear()
                win.clipboard_append(content)
            except tk.TclError:
                pass

        ttk.Checkbutton(
            header,
            text="Solo errores / avisos",
            variable=only_errors_var,
            command=_render,
        ).grid(row=0, column=1, sticky="e")

        _render()

        footer = ttk.Frame(container, style="Inspector.TFrame")
        footer.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        footer.columnconfigure(0, weight=1)
        ttk.Button(footer, text="Copiar reporte", style="Ghost.TButton", command=_copy).grid(
            row=0, column=0, sticky="w"
        )
        ttk.Button(footer, text="Cerrar", style="Ghost.TButton", command=win.destroy).grid(
            row=0, column=1, sticky="e"
        )

    def _start_spinner(self, fg: str, pill_bg: str) -> None:
        if self._spinner_after is not None:
            return
        self._tick_spinner(fg, pill_bg)

    def _tick_spinner(self, fg: str, pill_bg: str) -> None:
        self._spinner_after = None
        if self._current_tone != "progress" and not self._indeterminate:
            return
        frame_char = _SPINNER_FRAMES[self._spinner_index % len(_SPINNER_FRAMES)]
        self._spinner_index += 1
        try:
            self._badge.configure(text=frame_char, fg=fg, bg=pill_bg)
            self._spinner_after = self._frame.after(140, lambda: self._tick_spinner(fg, pill_bg))
        except tk.TclError:
            self._spinner_after = None

    def _stop_spinner(self) -> None:
        if self._spinner_after is not None:
            try:
                self._frame.after_cancel(self._spinner_after)
            except tk.TclError:
                pass
            self._spinner_after = None

    def _show_progress(self, *, show_percent: bool = False) -> None:
        if not self._progress_visible:
            self.progress.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 0))
            self._progress_visible = True
        if show_percent:
            self._percent_label.grid(row=1, column=2, sticky="e", padx=(6, 0), pady=(4, 0))
        else:
            self._percent_label.grid_remove()

    def _hide_progress(self) -> None:
        if self._indeterminate:
            self.progress.stop()
            self._indeterminate = False
        if self._progress_visible:
            self.progress.grid_remove()
            self._progress_visible = False
        self._percent_label.grid_remove()

    def _on_destroy(self, _event=None) -> None:
        self._stop_spinner()
        if self._indeterminate:
            try:
                self.progress.stop()
            except tk.TclError:
                pass
            self._indeterminate = False
