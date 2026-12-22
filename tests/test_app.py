import subprocess
import sys
from pathlib import Path

from stocky.app import main
from stocky.parser import ParseError

ROOT = Path(__file__).parents[1]


def _import_consulta(code: str) -> str:
    salida = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT
    )
    assert salida.returncode == 0, salida.stderr
    return salida.stdout.strip()


def test_app_no_importa_openpyxl_al_mostrar_uso():
    assert _import_consulta("import stocky.app, sys; print('openpyxl' in sys.modules)") == "False"


def test_app_no_importa_la_ui_al_mostrar_uso():
    assert _import_consulta("import stocky.app, sys; print('stocky.ui' in sys.modules)") == "False"


def test_sin_argumentos_pide_el_reporte(monkeypatch):
    llamadas = []
    monkeypatch.setattr("stocky.app._ask_report", lambda: llamadas.append(True))
    assert main([]) == 2
    assert llamadas == [True]


def test_sin_argumentos_abre_el_archivo_elegido(monkeypatch, tmp_path):
    elegido = tmp_path / "elegido.xlsx"
    elegido.write_text("x", encoding="utf-8")
    abiertos = []
    import stocky.parser as parser
    import stocky.ui as ui

    monkeypatch.setattr("stocky.app._ask_report", lambda: elegido)
    monkeypatch.setattr(parser, "read_report", lambda p: "reporte")
    monkeypatch.setattr(ui, "run", lambda report, path: abiertos.append(path))
    assert main([]) == 0
    assert abiertos == [elegido]


def test_archivo_inexistente_devuelve_error(capsys, tmp_path):
    assert main([str(tmp_path / "no.xlsx")]) == 2
    assert "no existe" in capsys.readouterr().err.lower()


def test_reporte_vacio_muestra_el_mensaje(monkeypatch, capsys, tmp_path):
    import stocky.parser as parser

    monkeypatch.setattr(
        parser,
        "read_report",
        lambda p: (_ for _ in ()).throw(ParseError("El reporte no trae ítems")),
    )
    assert main([str(tmp_path)]) == 1
    assert "no trae ítems" in capsys.readouterr().err


def test_archivo_que_no_es_excel_avisa(capsys, tmp_path):
    bad = tmp_path / "malo.xlsx"
    bad.write_text("no soy un excel", encoding="utf-8")
    assert main([str(bad)]) == 1
    assert "no se pudo leer" in capsys.readouterr().err.lower()


def test_headless_export_y_sync_sin_abrir_ui(monkeypatch, tmp_path):
    import sys

    csv_path = tmp_path / "stock.csv"
    csv_path.write_text("|09|RUBRO|1|002|DESC|1|1|1|1|100|0|\n", encoding="utf-8")
    sys.modules.pop("stocky.ui", None)
    rc = main([str(csv_path), "--headless", "--export-pdf", "--export-xlsx", "--areas", "09"])
    assert rc == 0
    assert "stocky.ui" not in sys.modules
    assert any((tmp_path / "stock").glob("*.pdf"))
    assert any((tmp_path / "stock").glob("*.xlsx"))
