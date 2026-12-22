"""Entrada de Stocky: arrastrar el reporte sobre el ícono o pasarlo como argumento."""

from __future__ import annotations

import sys
import threading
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
                    ("Reportes de stock", "*.xlsx *.csv *.txt *.tsv"),
                    ("Todos los archivos", "*.*"),
                ],
            )
        finally:
            root.destroy()
    except Exception:  # sin entorno gráfico: se comporta como antes
        return None
    return Path(name) if name else None


def _read_with_progress(path: Path, read_fn):
    """Lee el reporte en segundo plano; si demora, muestra una barra de carga."""
    result: dict[str, object] = {}
    done = threading.Event()

    def worker() -> None:
        try:
            result["report"] = read_fn(path)
        except BaseException as exc:
            result["error"] = exc
        finally:
            done.set()

    thread = threading.Thread(target=worker, name="stocky-load", daemon=True)
    thread.start()
    if not done.wait(0.12):
        _pump_splash(path, done)
    if "error" in result:
        raise result["error"]  # type: ignore[misc]
    return result["report"]


def _pump_splash(path: Path, done: threading.Event) -> None:
    try:
        from tkinter import Tk, ttk

        splash = Tk()
        splash.title("Stocky — Abriendo")
        splash.resizable(False, False)
        splash.configure(bg="#FFFFFF")
        splash.attributes("-topmost", True)
        style = ttk.Style(splash)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("Splash.TFrame", background="#FFFFFF")
        style.configure("SplashTitle.TLabel", background="#FFFFFF", foreground="#1C1C1E", font=("Segoe UI Bold", 12))
        style.configure("SplashMeta.TLabel", background="#FFFFFF", foreground="#636366", font=("Segoe UI", 9))
        style.configure(
            "Splash.Horizontal.TProgressbar",
            troughcolor="#E5E5EA",
            background="#007AFF",
            bordercolor="#E5E5EA",
            lightcolor="#007AFF",
            darkcolor="#007AFF",
            thickness=6,
        )
        frame = ttk.Frame(splash, style="Splash.TFrame", padding=(24, 18))
        frame.grid(row=0, column=0, sticky="nsew")
        ttk.Label(frame, text="⟳ Abriendo y cargando reporte…", style="SplashTitle.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(
            frame,
            text=f"Leyendo {path.name} y preparando las áreas…",
            style="SplashMeta.TLabel",
        ).grid(row=1, column=0, sticky="w", pady=(3, 12))
        bar = ttk.Progressbar(frame, style="Splash.Horizontal.TProgressbar", mode="indeterminate", length=300)
        bar.grid(row=2, column=0, sticky="ew")
        bar.start(12)
        splash.update_idletasks()
        w, h = splash.winfo_reqwidth(), splash.winfo_reqheight()
        x = max(0, (splash.winfo_screenwidth() - w) // 2)
        y = max(0, (splash.winfo_screenheight() - h) // 2)
        splash.geometry(f"{w}x{h}+{x}+{y}")
        try:
            while not done.is_set():
                splash.update()
                done.wait(0.03)
        finally:
            try:
                bar.stop()
                splash.destroy()
            except Exception:
                pass
    except Exception:
        done.wait()


def _parse_areas(spec: str | None, available: list[int], default_areas: list[int]) -> list[int]:
    if not spec:
        selected = [a for a in default_areas if a in available]
        return selected or available
    wanted: list[int] = []
    for chunk in spec.split(","):
        token = chunk.strip()
        if not token:
            continue
        area = int(token)
        if area in available and area not in wanted:
            wanted.append(area)
    return wanted


def _run_headless(args) -> int:
    import os

    from stocky.areas import file_stem
    from stocky.export import output_dir, write_area_xlsx
    from stocky.layout import build_document
    from stocky.parser import ParseError, read_report
    from stocky.pdfgen import write_pdf
    from stocky.presets import DEFAULT_CONFIG_PATH, Formato, load_config
    from stocky.print_batch import barcode_for
    from stocky.sync_csv import FolderWatcher, run_sync

    appdata = os.environ.get("APPDATA")
    cfg_path = Path(appdata) / "Stocky" / "config.json" if appdata else DEFAULT_CONFIG_PATH
    cfg = load_config(cfg_path)

    def _process_one(report_path: Path) -> int:
        if not report_path.exists():
            _error(f"El archivo no existe: {report_path}")
            return 2
        try:
            report = read_report(report_path)
        except ParseError as error:
            _error(f"{report_path}: {error}")
            return 1
        except Exception as error:
            _error(f"No se pudo leer el reporte {report_path}: {error}")
            return 1

        available = sorted(report.areas())
        try:
            areas = _parse_areas(args.areas, available, cfg.last_areas)
        except ValueError:
            _error(f"Lista de áreas inválida: {args.areas}")
            return 2

        fmt = Formato.from_dict(cfg.last_format.to_dict())
        if args.preset:
            preset_fmt = cfg.presets.get(args.preset)
            if preset_fmt is None:
                _error(f"No existe el estilo guardado: {args.preset}")
                return 2
            fmt = Formato.from_dict(preset_fmt.to_dict())

        dest_dir = output_dir(report, report_path)
        if args.export_pdf:
            for area in areas:
                doc = build_document(report, area, fmt, barcode_for(cfg, area))
                if doc is not None:
                    dest_dir.mkdir(parents=True, exist_ok=True)
                    write_pdf(doc, dest_dir / f"{file_stem(area)}.pdf")

        if args.export_xlsx:
            for area in areas:
                write_area_xlsx(report, area, fmt, dest_dir)

        if args.sync:
            summary = run_sync(report, cfg, force=True)
            for res in summary.results:
                status = "OK" if res.ok else "ERROR"
                print(f"[{status}] {res.channel}: {res.message}")
            if summary.failed_count > 0:
                return 1

        return 0

    if args.watch:
        watch_dir = Path(args.watch)
        if not watch_dir.is_dir():
            _error(f"La carpeta a vigilar no existe: {watch_dir}")
            return 2
        watcher = FolderWatcher(
            watch_dir,
            lambda p: _process_one(p),
            interval_sec=cfg.sync_watch_interval_sec,
            debounce_sec=(cfg.sync_watch_debounce_ms / 1000.0),
        )
        watcher.start()
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
        finally:
            watcher.stop(timeout=2.0)
        return 0

    if not args.report:
        _error("Indicá la ruta del reporte (.xlsx o .csv) o usá --watch <carpeta>.")
        return 2
    return _process_one(Path(args.report))


def main(argv: list[str]) -> int:
    if not argv:
        path = _ask_report()
        if path is None:
            return 2
        args_report = str(path)
        headless_mode = False
        parsed = None
    else:
        import argparse

        parser = argparse.ArgumentParser(prog="stocky", add_help=True)
        parser.add_argument("report", nargs="?", help="Ruta al reporte .xlsx o .csv")
        parser.add_argument("--headless", action="store_true", help="Ejecuta sin ventana gráfica")
        parser.add_argument("--sync", action="store_true", help="Sincroniza CSV/JSON por los canales activos")
        parser.add_argument("--export-pdf", action="store_true", help="Genera PDFs de las áreas seleccionadas")
        parser.add_argument("--export-xlsx", action="store_true", help="Genera Excels de las áreas seleccionadas")
        parser.add_argument("--areas", help="Áreas separadas por coma (ej: 09,10)")
        parser.add_argument("--preset", help="Nombre del estilo guardado a aplicar")
        parser.add_argument("--watch", help="Carpeta a vigilar en modo desatendido")
        parsed = parser.parse_args(argv)
        headless_mode = bool(
            parsed.headless or parsed.sync or parsed.export_pdf or parsed.export_xlsx or parsed.watch
        )
        args_report = parsed.report

    if headless_mode and parsed is not None:
        return _run_headless(parsed)

    if not args_report:
        path = _ask_report()
        if path is None:
            return 2
    else:
        path = Path(args_report)
    if not path.exists():
        _error(f"El archivo no existe: {path}")
        return 2

    # Imports diferidos: mostrar el uso no debe cargar openpyxl ni Tk.
    from stocky.parser import ParseError, read_report

    try:
        report = _read_with_progress(path, read_report)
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
