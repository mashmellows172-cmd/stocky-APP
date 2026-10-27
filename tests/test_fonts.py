from stocky.fonts import font_files


def test_segoe_ui_existe():
    regular, bold = font_files("Segoe UI")
    assert regular.exists() and bold.exists() and regular.suffix == ".ttf"


def test_familia_desconocida_cae_en_segoe_ui():
    assert font_files("NoExiste") == font_files("Segoe UI")
