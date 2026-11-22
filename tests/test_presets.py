from stocky.presets import Config, Formato, load_config, save_config


def test_defaults_del_formato():
    f = Formato()
    assert (f.font_family, f.font_size, f.margin_cm, f.orientation) == ("Segoe UI", 10, 1.5, "vertical")


def test_from_dict_recorta_valores_fuera_de_rango():
    f = Formato.from_dict({"font_size": 99, "margin_cm": 9, "orientation": "diagonal"})
    assert f.font_size == 16 and f.margin_cm == 2.0 and f.orientation == "vertical"


def test_ida_y_vuelta_a_json(tmp_path):
    cfg = Config()
    cfg.presets["Sala"] = Formato(font_size=12)
    cfg.last_areas = [9, 99]
    save_config(cfg, tmp_path / "config.json")
    again = load_config(tmp_path / "config.json")
    assert again.presets["Sala"].font_size == 12 and again.last_areas == [9, 99]


def test_config_corrupta_devuelve_defaults(tmp_path):
    p = tmp_path / "config.json"
    p.write_text("{ roto", encoding="utf-8")
    cfg = load_config(p)
    assert cfg.presets == {} and cfg.last_format.font_size == 10


def test_guardado_es_atomico_sin_dejar_temporales(tmp_path):
    save_config(Config(), tmp_path / "config.json")
    assert [p.name for p in tmp_path.iterdir()] == ["config.json"]


def test_bordes_por_defecto_y_saneamiento():
    f = Formato()
    assert (f.cell_border, f.table_border) == ("ninguno", "ninguno")
    malo = Formato.from_dict({"cell_border": "doble", "table_border": "grueso"})
    assert (malo.cell_border, malo.table_border) == ("ninguno", "grueso")


def test_bordes_ida_y_vuelta(tmp_path):
    cfg = Config()
    cfg.last_format = Formato(cell_border="punteado", table_border="grueso")
    save_config(cfg, tmp_path / "config.json")
    again = load_config(tmp_path / "config.json")
    assert (again.last_format.cell_border, again.last_format.table_border) == ("punteado", "grueso")

def test_config_guarda_copias_codigos_e_impresora(tmp_path):
    cfg = Config(
        copies_by_area={9: 5, 8: 2, 46: 2, 99: 3},
        barcode_by_area={9: True, 46: True},
        last_printer="EPSON169B3A",
    )
    save_config(cfg, tmp_path / "config.json")
    again = load_config(tmp_path / "config.json")
    assert again.copies_by_area == {9: 5, 8: 2, 46: 2, 99: 3}
    assert again.barcode_by_area == {9: True, 46: True}
    assert again.last_printer == "EPSON169B3A"


def test_config_sanitiza_copias_y_claves_de_texto(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(
        '{"copies_by_area": {"9": 0, "8": 999, "x": 4}, '
        '"barcode_by_area": {"9": true, "8": "si"}, "last_printer": 7}',
        encoding="utf-8",
    )
    cfg = load_config(p)
    assert cfg.copies_by_area == {9: 1, 8: 99}
    assert cfg.barcode_by_area == {9: True}
    assert cfg.last_printer == ""


def test_json_viejo_sigue_funcionando(tmp_path):
    p = tmp_path / "config.json"
    p.write_text('{"last_areas": [9]}', encoding="utf-8")
    cfg = load_config(p)
    assert cfg.last_areas == [9] and cfg.copies_by_area == {}
