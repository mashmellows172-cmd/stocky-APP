import threading
import time

from stocky.jobs import JobRunner


def _pump(root, condition, timeout: float = 3.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        root.update()
        if condition():
            return True
        time.sleep(0.01)
    return False


def test_ejecuta_y_entrega_en_hilo_tk(root):
    runner = JobRunner(root)
    visto = []
    try:
        runner.submit(
            lambda: 42,
            lambda value: visto.append((value, threading.current_thread() is threading.main_thread())),
        )
        assert _pump(root, lambda: visto)
        assert visto == [(42, True)]
    finally:
        runner.shutdown()


def test_trabajo_viejo_no_entrega_si_hay_uno_nuevo(root):
    runner = JobRunner(root)
    visto = []
    inicio = threading.Event()
    try:
        runner.submit(lambda: (inicio.wait(2), "viejo")[1], lambda value: visto.append(value))
        runner.submit(lambda: "nuevo", lambda value: visto.append(value))
        assert _pump(root, lambda: visto, timeout=4.0)
        assert visto == ["nuevo"]
    finally:
        inicio.set()
        runner.shutdown()


def test_shutdown_no_deja_hilos(root):
    runner = JobRunner(root)
    try:
        assert runner.is_alive
        runner.submit(lambda: 1, lambda value: None)
        _pump(root, lambda: False, timeout=0.2)
        runner.shutdown()
        assert not runner.is_alive
    finally:
        runner.shutdown()


def test_error_se_entrega_como_excepcion(root):
    runner = JobRunner(root)
    visto = []
    try:
        runner.submit(lambda: (_ for _ in ()).throw(RuntimeError("raro")), lambda value: visto.append(value))
        assert _pump(root, lambda: visto)
        assert isinstance(visto[0], RuntimeError)
        assert "raro" in str(visto[0])
    finally:
        runner.shutdown()
