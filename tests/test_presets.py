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
    assert cfg.mail_recipient == "mashmellows172@gmail.com"
    assert cfg.mail_auto_prompt_csv is True


def test_config_correo_y_smtp_ida_y_vuelta(tmp_path):
    cfg = Config(
        mail_recipient="destino@ejemplo.com",
        mail_mode="smtp",
        mail_auto_prompt_csv=False,
        smtp_host="smtp.gmail.com",
        smtp_port=465,
        smtp_user="emisor@gmail.com",
        smtp_password="app-password",
        smtp_use_ssl=True,
    )
    save_config(cfg, tmp_path / "config.json")
    again = load_config(tmp_path / "config.json")
    assert again.mail_recipient == "destino@ejemplo.com"
    assert again.mail_mode == "smtp"
    assert again.mail_auto_prompt_csv is False
    assert (again.smtp_host, again.smtp_port, again.smtp_use_ssl) == ("smtp.gmail.com", 465, True)
    assert (again.smtp_user, again.smtp_password) == ("emisor@gmail.com", "app-password")


def test_config_sync_defaults_y_ida_y_vuelta(tmp_path):
    base = Config()
    assert base.sync_auto_on_load is False
    assert base.sync_include_zero_stock is True
    assert base.sync_include_raw_csv is True
    assert base.sync_cloud_provider == "webhook"
    assert base.sync_github_branch == "main"
    assert base.sync_webhook_method == "POST"
    assert base.sync_webhook_auth_header == "Authorization"
    assert base.sync_watch_interval_sec == 5
    assert base.sync_watch_debounce_ms == 1200

    cfg = Config(
        sync_auto_on_load=True,
        sync_include_zero_stock=False,
        sync_include_raw_csv=False,
        sync_folder_enabled=True,
        sync_folder_path=r"C:\Stock\Sync",
        sync_telegram_enabled=True,
        sync_telegram_token="12345:ABC",
        sync_telegram_chat_id="-100123",
        sync_telegram_send_json=True,
        sync_cloud_enabled=True,
        sync_cloud_provider="github",
        sync_github_owner="acme",
        sync_github_repo="stock-db",
        sync_github_branch="prod",
        sync_github_dir="exports/tienda",
        sync_github_token="ghp_secret",
        sync_webhook_url="https://example.com/hook",
        sync_webhook_method="PUT",
        sync_webhook_auth_header="X-API-Key",
        sync_webhook_token="wh-secret",
        sync_watch_enabled=True,
        sync_watch_folder=r"C:\SAI\Inbox",
        sync_watch_interval_sec=15,
        sync_watch_debounce_ms=2500,
    )
    save_config(cfg, tmp_path / "config.json")
    again = load_config(tmp_path / "config.json")
    assert again == cfg


def test_config_sync_sanitiza_rangos_y_enums():
    cfg = Config.from_dict(
        {
            "sync_cloud_provider": "s3",
            "sync_webhook_method": "DELETE",
            "sync_watch_interval_sec": 1,
            "sync_watch_debounce_ms": 50,
            "sync_github_branch": "   ",
            "sync_webhook_auth_header": "",
            "sync_auto_on_load": "si",
        }
    )
    assert cfg.sync_cloud_provider == "webhook"
    assert cfg.sync_webhook_method == "POST"
    assert cfg.sync_watch_interval_sec == 2
    assert cfg.sync_watch_debounce_ms == 300
    assert cfg.sync_github_branch == "main"
    assert cfg.sync_webhook_auth_header == "Authorization"
    assert cfg.sync_auto_on_load is False

    cfg_high = Config.from_dict(
        {
            "sync_cloud_provider": " GitHub ",
            "sync_webhook_method": " put ",
            "sync_watch_interval_sec": 999,
            "sync_watch_debounce_ms": 99999,
        }
    )
    assert cfg_high.sync_cloud_provider == "github"
    assert cfg_high.sync_webhook_method == "PUT"
    assert cfg_high.sync_watch_interval_sec == 300
    assert cfg_high.sync_watch_debounce_ms == 10000


def test_perfil_orden_y_conteo_por_defecto_y_saneamiento():
    from stocky.presets import COLOR_MODES, PDF_PROFILES, SORT_MODES

    f = Formato()
    assert (f.pdf_profile, f.color_mode, f.sort_mode, f.show_checklist) == ("nordico", "bn", "desc", False)

    malo = Formato.from_dict(
        {
            "pdf_profile": "desconocido",
            "color_mode": "sepia",
            "sort_mode": "aleatorio",
            "show_checklist": "si",
        }
    )
    assert (malo.pdf_profile, malo.color_mode, malo.sort_mode, malo.show_checklist) == (
        "nordico",
        "bn",
        "desc",
        False,
    )

    for profile in PDF_PROFILES:
        assert Formato.from_dict({"pdf_profile": profile}).pdf_profile == profile
    for mode in COLOR_MODES:
        assert Formato.from_dict({"color_mode": mode}).color_mode == mode
    for mode in SORT_MODES:
        assert Formato.from_dict({"sort_mode": mode}).sort_mode == mode
    assert Formato.from_dict({"show_checklist": True}).show_checklist is True


def test_perfil_orden_y_conteo_ida_y_vuelta(tmp_path):
    cfg = Config(
        last_format=Formato(pdf_profile="tactico", sort_mode="stock_asc", show_checklist=True),
        presets={
            "Almacén": Formato(pdf_profile="editorial", sort_mode="precio_desc", show_checklist=True),
        },
    )
    save_config(cfg, tmp_path / "config.json")
    again = load_config(tmp_path / "config.json")
    assert (
        again.last_format.pdf_profile,
        again.last_format.sort_mode,
        again.last_format.show_checklist,
    ) == ("tactico", "stock_asc", True)
    assert (
        again.presets["Almacén"].pdf_profile,
        again.presets["Almacén"].sort_mode,
        again.presets["Almacén"].show_checklist,
    ) == ("editorial", "precio_desc", True)
