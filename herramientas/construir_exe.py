"""Construye Stocky.exe como un único archivo portable para Windows 64 bits."""

from __future__ import annotations

import os
import subprocess
import sys
import sysconfig
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

PROJECT = Path(__file__).resolve().parents[1]
ENTRY = PROJECT / "stocky" / "app.py"
ICON = PROJECT / "assets" / "stocky.ico"
DIST = PROJECT / "dist"
BUILD = PROJECT / "build"
EXE = DIST / "Stocky.exe"

LEEME = """Stocky - versión portable

1. Copiá Stocky.exe a una carpeta de usuario en Windows 10/11 x64.
2. Abrilo con doble clic y elegí un reporte .xlsx, .csv o .txt. También podés
   arrastrar el reporte sobre Stocky.exe.
3. Podés usarlo con una cuenta estándar (sin permisos de administrador), sin
   instalar Python, pip, Excel ni bibliotecas adicionales.

Funciones principales:
- Vista previa paginada, códigos de barras EAN-13, PDF por área y exportación
  a Excel (.xlsx).
- Envío del CSV original por Outlook clásico o SMTP (Gmail / servidor propio).
- Sincronizar (Ctrl+Shift+S) y Nube / Sync: exporta stock_actual.csv y
  stock_actual.json normalizados hacia carpeta sincronizada (OneDrive/Drive),
  Telegram Bot, GitHub o Webhook HTTPS, con vigilancia automática de carpeta
  opcional.
- Actualizaciones verificadas desde GitHub al iniciar o desde «Actualizaciones».

La configuración y los presets se guardan en %APPDATA%\\Stocky\\config.json.
Stocky usa la carpeta temporal del usuario para abrir y previsualizar reportes.
El ejecutable carece de firma digital. En equipos administrados, la política
de Windows puede limitar la ejecución de aplicaciones portables.
"""


def construir_exe() -> Path:
    if sysconfig.get_platform() != "win-amd64":
        raise SystemExit(
            "La PC de compilación necesita Python x64 para Windows (win-amd64). "
            "La PC de destino sólo necesita Stocky.exe."
        )
    if find_spec("PyInstaller") is None:
        raise SystemExit(
            "Falta PyInstaller en el Python de compilación. Instalá la versión "
            "de requirements-dev.txt en el entorno de desarrollo. "
            "La PC de destino sólo necesita Stocky.exe."
        )
    if not ENTRY.exists():
        raise FileNotFoundError(f"No existe el punto de entrada: {ENTRY}")
    if not ICON.exists():
        raise FileNotFoundError(f"No existe el icono: {ICON}")
    # win32ui.pyd importa MFC; el hook de pywin32 no recoge la copia del sistema.
    mfc = Path(os.environ["SystemRoot"]) / "System32" / "mfc140u.dll"
    if not mfc.is_file():
        raise SystemExit(
            "Falta mfc140u.dll del runtime Visual C++ x64 en la PC de compilación. "
            "Stocky incluye esta biblioteca para la PC de destino."
        )

    comando = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        "Stocky",
        "--icon",
        str(ICON),
        "--add-data",
        f"{ICON}:assets",
        "--add-data",
        f"{PROJECT / 'assets' / 'stocky.png'}:assets",
        "--paths",
        str(PROJECT),
        "--add-binary",
        f"{mfc}:.",
        "--distpath",
        str(DIST),
        "--specpath",
        str(BUILD),
        "--hidden-import",
        "pywintypes",
        "--hidden-import",
        "win32timezone",
        "--collect-all",
        "pypdfium2",
    ]
    print("Construyendo Stocky.exe...")
    # OneDrive puede marcar como de sólo lectura las carpetas intermedias antiguas.
    with TemporaryDirectory(prefix="stocky-build-") as work:
        subprocess.run([*comando, "--workpath", work, str(ENTRY)], cwd=PROJECT, check=True)

    if not EXE.exists():
        raise FileNotFoundError(f"PyInstaller no generó el ejecutable: {EXE}")

    (DIST / "LEEME Stocky.txt").write_text(LEEME, encoding="utf-8")
    print(f"Ejecutable: {EXE} ({EXE.stat().st_size:,} bytes)")
    return EXE


def main() -> int:
    construir_exe()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
