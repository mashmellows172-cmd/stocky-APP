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


def test_sin_argumentos_explica_el_uso(capsys):
    assert main([]) == 2
    assert "arrastra" in capsys.readouterr().err.lower()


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
