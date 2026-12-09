import tkinter as tk

from stocky.feedback import StatusFeedback
from stocky.theme import COLORS


def test_status_feedback_tonos_progreso_e_historial(app_root):
    fb = StatusFeedback(app_root, initial_text="Listo", surface=COLORS["bg"], show_history_button=True)
    fb.widget().pack()

    assert fb.label.cget("bg") == COLORS["bg"]
    assert fb.history() == []

    fb.set("Procesando lote…", tone="progress", progress=(2, 5))
    assert fb._progress_visible is True
    assert str(fb.progress.cget("mode")) == "determinate"
    assert fb._percent_var.get() == "40% (2/5)"

    fb.set("Cargando archivo…", tone="progress", busy=True)
    assert fb._indeterminate is True
    assert fb._percent_var.get() == "Procesando…"

    fb.set("Aviso de fuentes", tone="warning")
    assert fb._badge.cget("text") == "⚠"
    assert fb._progress_visible is False

    fb.set("Completado", tone="success")
    assert fb._badge.cget("text") == "✓"

    fb.set("Fallo en envío", tone="error")
    assert fb._badge.cget("text") == "✕"

    # Eventos repetidos consecutivos se deduplican en el historial
    fb.set("Fallo en envío", tone="error")
    events = fb.history()
    assert [e.tone for e in events] == ["progress", "progress", "warning", "success", "error"]
    assert events[-1].text == "Fallo en envío"


def test_status_feedback_limites_progreso_y_destruccion_segura(app_root):
    frame = tk.Frame(app_root)
    fb = StatusFeedback(frame, initial_text="Inicio")
    fb.set("Progreso acotado", tone="progress", progress=(10, 0))
    assert fb._percent_var.get() == "100% (1/1)"

    fb.set("Desconocido", tone="desconocido")  # type: ignore[arg-type]
    assert fb._badge.cget("text") == "•"

    frame.destroy()
    # Llamar después de destruir el widget no debe lanzar TclError
    fb.set("Post cierre", tone="success")
