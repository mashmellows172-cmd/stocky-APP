"""Entrada de Stocky: arrastrar el reporte sobre el ícono o pasarlo como argumento."""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ in (None, ""):  # ejecutado como script por el acceso directo
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

USO = (
    "Abrí Stocky y elegí el reporte (.xlsx o .csv), o arrastrá el archivo sobre el ícono. "
    "También podés pasarlo como argumento: python stocky/app.py <reporte.xlsx|.csv>"
)


def _show_error(message: str) -> None:
    try:
        from tkinter import Tk, messagebox

        root = Tk()
        root.withdraw()
        messagebox.showerror("Stocky", message)
        root.destroy()
    except Exception:  # pragma: no cover - sin entorno gráfico
        pass


def _error(message: str) -> None:
    if sys.stderr is not None:
        print(message, file=sys.stderr)
    else:  # pythonw: no hay consola donde leerlo
        _show_error(message)


def _ask_report() -> Path | None:
    """Pide el reporte al abrir la app sin arrastrar un archivo."""
    try:
        import json
        import os
        from tkinter import Tk, filedialog

        init_dir = None
        cfg_file = Path(os.environ.get("APPDATA", "")) / "Stocky" / "config.json"
        if cfg_file.exists():
            try:
                data = json.loads(cfg_file.read_text(encoding="utf-8"))
                folder = data.get("last_folder")
                if folder and Path(folder).exists():
                    init_dir = folder
            except Exception:
                pass

        root = Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        try:
            name = filedialog.askopenfilename(
                parent=root,
                title="Stocky - elegí el reporte de stock",
                initialdir=init_dir,
                filetypes=[
                    ("Reportes de stock", "*.xlsx *.csv"),
                    ("Todos los archivos", "*.*"),
                ],
            )
        finally:
            root.destroy()
    except Exception:  # sin entorno gráfico: se comporta como antes
        return None
    return Path(name) if name else None


def main(argv: list[str]) -> int:
    if not argv:
        path = _ask_report()
        if path is None:
            return 2
    else:
        path = Path(argv[0])
    if not path.exists():
        _error(f"El archivo no existe: {path}")
        return 2

    # Imports diferidos: mostrar el uso no debe cargar openpyxl ni Tk.
    from stocky.parser import ParseError, read_report

    try:
        report = read_report(path)
    except ParseError as error:
        _error(f"{path}: {error}")
        return 1
    except Exception as error:  # .xlsx corrupto, .xls antiguo, archivo ilegible
        _error(f"No se pudo leer el reporte {path}: {error}")
        return 1

    from stocky import ui

    ui.run(report, path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
