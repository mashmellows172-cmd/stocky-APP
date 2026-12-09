"""Un solo hilo de trabajo, cancelable y con entrega en el hilo de Tk."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
import traceback
from collections.abc import Callable


class JobRunner:
    """Ejecuta un trabajo por vez; el siguiente reemplaza al pendiente.

    Los callbacks se llaman siempre desde el hilo de Tk. Si el trabajo falla, el
    callback recibe la excepción como valor para que la UI muestre el mensaje.
    """

    DRAIN_MS = 25

    def __init__(self, root: tk.Misc) -> None:
        self.root = root
        self._condition = threading.Condition()
        self._pending: tuple[int, Callable[[], object], Callable[[object], None]] | None = None
        self._next_id = 0
        self._last_submitted = 0
        self._running = False
        self._closed = False
        self._results: queue.Queue[tuple[int, Callable[[object], None], object]] = queue.Queue()
        self._drain_id: str | None = None
        self._thread = threading.Thread(target=self._worker, name="stocky-jobs", daemon=True)
        self._thread.start()
        self._drain_id = self.root.after(self.DRAIN_MS, self._drain)

    # ------------------------------------------------------------------ público
    def submit(self, fn: Callable[[], object], on_done: Callable[[object], None]) -> int:
        with self._condition:
            if self._closed:
                raise RuntimeError("El runner de trabajos está cerrado")
            self._next_id += 1
            job_id = self._next_id
            self._last_submitted = job_id
            self._pending = (job_id, fn, on_done)
            self._condition.notify()
            return job_id

    def cancel_pending(self) -> None:
        with self._condition:
            self._pending = None

    @property
    def busy(self) -> bool:
        with self._condition:
            if self._running or self._pending is not None:
                return True
        return not self._results.empty()

    @property
    def is_alive(self) -> bool:
        """True mientras el hilo de trabajo siga vivo (para no borrar archivos en uso)."""
        return self._thread.is_alive()

    def shutdown(self, timeout: float = 3.0) -> None:
        with self._condition:
            if self._closed:
                return
            self._closed = True
            self._pending = None
            self._condition.notify_all()
        if self._drain_id is not None:
            try:
                self.root.after_cancel(self._drain_id)
            except Exception:
                pass
            self._drain_id = None
        self._thread.join(timeout)

    # ------------------------------------------------------------------ interno
    def _worker(self) -> None:
        while True:
            with self._condition:
                while self._pending is None and not self._closed:
                    self._condition.wait()
                if self._closed and self._pending is None:
                    return
                job = self._pending
                self._pending = None
                self._running = True
            job_id, fn, on_done = job
            try:
                value: object = fn()
            except Exception as exc:
                value = exc
            self._results.put((job_id, on_done, value))
            with self._condition:
                self._running = False

    def _drain(self) -> None:
        try:
            while True:
                job_id, on_done, value = self._results.get_nowait()
                with self._condition:
                    latest = self._last_submitted
                    closed = self._closed
                if job_id != latest or closed:
                    continue
                try:
                    on_done(value)
                except Exception:
                    traceback.print_exc()
        except queue.Empty:
            pass
        finally:
            with self._condition:
                closed = self._closed
            if not closed:
                self._drain_id = self.root.after(self.DRAIN_MS, self._drain)
            else:
                self._drain_id = None
