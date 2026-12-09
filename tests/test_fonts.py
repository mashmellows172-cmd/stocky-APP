from stocky.fonts import available_pdf_fonts, font_files


def test_segoe_ui_existe():
    regular, bold = font_files("Segoe UI")
    assert regular.exists() and bold.exists() and regular.suffix == ".ttf"


def test_familia_desconocida_cae_en_segoe_ui():
    assert font_files("NoExiste") == font_files("Segoe UI")


def test_available_pdf_fonts_lista_familias_validas(tmp_path, monkeypatch):
    import stocky.fonts as fonts

    (tmp_path / "arial.ttf").write_bytes(b"ttf")
    (tmp_path / "arialbd.ttf").write_bytes(b"ttf")
    (tmp_path / "segoeui.ttf").write_bytes(b"ttf")  # falta bold -> no debe aparecer
    monkeypatch.setattr(fonts, "FONT_DIR", tmp_path)
    assert available_pdf_fonts() == ["Arial"]
