import os
import time
from pathlib import Path

from stocky.tempfiles import cleanup_stale


def _carpeta(base: Path, nombre: str, horas: float) -> Path:
    path = base / nombre
    path.mkdir()
    (path / "area-09.pdf").write_bytes(b"%PDF")
    cuando = time.time() - horas * 3600
    os.utime(path, (cuando, cuando))
    return path


def test_borra_solo_carpetas_viejas(tmp_path):
    base = tmp_path / "temp"
    base.mkdir(exist_ok=True)
    vieja = _carpeta(base, "stocky_vieja", 48)
    nueva = _carpeta(base, "stocky_nueva", 1)
    ajena = _carpeta(base, "otra_cosa", 48)
    suelto = base / "stocky_suelto.txt"
    suelto.write_text("x")
    os.utime(suelto, (time.time() - 48 * 3600,) * 2)

    assert cleanup_stale(base) == [vieja]
    assert not vieja.exists()
    assert nueva.exists() and ajena.exists() and suelto.exists()


def test_sin_temporales_no_hace_nada(tmp_path):
    base = tmp_path / "temp"
    base.mkdir(exist_ok=True)
    assert cleanup_stale(base) == []


def test_directorio_inexistente_no_falla(tmp_path):
    assert cleanup_stale(tmp_path / "no-existe") == []


def test_usa_el_temporal_del_sistema_por_defecto(tmp_path, monkeypatch):
    import tempfile

    base = tmp_path / "sistema"
    base.mkdir(exist_ok=True)
    vieja = _carpeta(base, "stocky_vieja", 48)
    monkeypatch.setattr(tempfile, "tempdir", str(base))

    assert cleanup_stale() == [vieja]
    assert not vieja.exists()
