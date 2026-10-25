"""Limpieza de temporales que dejaron sesiones anteriores."""

from __future__ import annotations

import shutil
import tempfile
import time
from pathlib import Path

PREFIX = "stocky_"
MAX_AGE_HOURS = 24


def cleanup_stale(base: Path | None = None, max_age_hours: float = MAX_AGE_HOURS) -> list[Path]:
    """Borra las carpetas ``stocky_*`` que quedaron de sesiones viejas.

    Solo toca carpetas con más de ``max_age_hours`` para no interferir con otra
    instancia abierta ni con un lote en curso. Nunca lanza: la limpieza es un
    extra del arranque y no debe impedir abrir el reporte.
    """
    root = Path(base) if base is not None else Path(tempfile.gettempdir())
    cutoff = time.time() - max_age_hours * 3600
    removed: list[Path] = []
    try:
        entries = list(root.glob(f"{PREFIX}*"))
    except OSError:  # pragma: no cover - directorio sin permisos
        return removed

    for entry in entries:
        try:
            if entry.is_symlink() or not entry.is_dir():
                continue
            if entry.stat().st_mtime >= cutoff:
                continue
            shutil.rmtree(entry, ignore_errors=True)
        except OSError:  # pragma: no cover - archivo en uso o sin permisos
            continue
        if not entry.exists():
            removed.append(entry)
    return removed
