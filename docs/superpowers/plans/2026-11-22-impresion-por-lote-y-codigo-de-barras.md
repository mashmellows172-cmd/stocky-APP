# Impresión por lote y código de barras — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Agregar a Stocky una ventana de impresión por lote (copias por área, sin diálogo de Windows) y un código de barras EAN-13 opcional debajo de los 14 dígitos de la columna CÓDIGO.

**Architecture:** El código de barras se codifica en un módulo puro (`ean13.py`), se modela como un campo de `Cell` en el layout y se dibuja con rectángulos de fpdf2. La ventana de lote vive en `print_batch.py`, usa el `JobRunner` de la app para generar PDFs y miniaturas, y llama a `print_pdf(..., copies=N)` sin `settings` para imprimir sin diálogo. La impresión individual no cambia.

**Tech Stack:** Python 3.14, Tkinter/ttk, fpdf2 2.8.9, pypdfium2, Pillow, pywin32, pytest, ruff.

**Spec:** `docs/superpowers/specs/2026-11-20-impresion-por-lote-y-codigo-de-barras-design.md`

## Global Constraints

- Sin dependencias nuevas en `requirements.txt`; el EAN-13 se implementa localmente.
- Español en toda la UI y los mensajes de error.
- No cambiar el parser, el formato del reporte, la exportación a Excel ni el diálogo de impresión individual.
- El código de barras va **solo** en el PDF/impresión, nunca en el Excel.
- El texto de CÓDIGO conserva los 14 dígitos; las barras codifican el EAN-13 de 13 dígitos.
- 6 mm de alto de barras, módulo 0,264 mm (80 %) como mínimo, con zonas quietas de 10 módulos.
- Copias por defecto: 9→5, 8→2, 46→2, 99→3; el resto 1.
- Windows 10/11, impresoras con driver de Windows; la app se ejecuta con `python stocky/app.py <reporte>`.

## Review Focus

- Un código de 14 dígitos que no sea GTIN válido: debe imprimir el texto sin barras y avisar, nunca inventar barras.
- Una impresora horizontal o con márgenes distintos: la hoja no debe encogerse al 75 % ni dejar el código por debajo de 0,26 mm.
- Un área sin ítems con stock: no debe poder incluirse ni romper el total.
- Cambiar el código de barras mientras se generan las miniaturas: la fila no puede quedar «Actualizando…» para siempre ni imprimir un PDF viejo.
- Una impresora virtual (PDF/OneNote): no debe colgar el lote sin avisar.

---

### Task 1: Codificador EAN-13

**Files:**
- Create: `stocky/ean13.py`
- Test: `tests/test_ean13.py`

**Interfaces:**
- Produces:
  - `ean13_check_digit(code12: str) -> str`
  - `is_valid_ean13(code: str) -> bool`
  - `gtin14_to_ean13(code14: str) -> str` (acepta 14 con cero inicial o 13; `ValueError` si no es válido)
  - `ean13_bits(code: str) -> str` (95 caracteres `0`/`1`; `ValueError` si no es EAN-13)

- [ ] **Step 1: Write the failing tests**

```python
import pytest

from stocky.ean13 import ean13_bits, ean13_check_digit, gtin14_to_ean13, is_valid_ean13


def test_patron_exacto_del_codigo_real():
    assert ean13_bits("0200019070135") == (
        "101001001100011010001101000110100110010001011010101110010100"
        "01001110010110011010000101001110101"
    )


def test_digito_verificador():
    assert ean13_check_digit("020001907013") == "5"
    assert is_valid_ean13("0200019070135")
    assert not is_valid_ean13("0200019070136")


def test_gtin14_saca_el_cero_inicial():
    assert gtin14_to_ean13("00200019070135") == "0200019070135"
    assert gtin14_to_ean13("0200019070135") == "0200019070135"


@pytest.mark.parametrize("codigo", ["", "123", "020001907013X", "0200019070136"])
def test_codigos_invalidos_no_generan_barras(codigo):
    assert not is_valid_ean13(codigo)
    with pytest.raises(ValueError):
        ean13_bits(codigo)
    with pytest.raises(ValueError):
        gtin14_to_ean13(codigo)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_ean13.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'stocky.ean13'`.

- [ ] **Step 3: Implement `stocky/ean13.py`**

Tablas L/G/R y paridad del primer dígito copiadas del estándar. `ean13_bits` arma `101` + 6 dígitos izquierdos según paridad + `01010` + 6 derechos + `101`. `ean13_check_digit` usa pesos 1 y 3 sobre los 12 dígitos. `gtin14_to_ean13` quita el primer dígito si hay 14 y valida con `is_valid_ean13`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_ean13.py -q`
Expected: 6 passed.

- [ ] **Step 5: Commit**

```bash
git add stocky/ean13.py tests/test_ean13.py
git commit -m "feat: codificador EAN-13 sin dependencias"
```

---

### Task 2: Celdas de código de barras en el layout

**Files:**
- Modify: `stocky/layout.py` (`Cell`, `Document`, `_columns`, `_cell_height`, `_cells_for`, `_alt_row`, `build_document`)
- Test: `tests/test_layout.py`

**Interfaces:**
- Consumes: `stocky.ean13.gtin14_to_ean13`.
- Produces:
  - `BARCODE_HEIGHT = 6.0`, `BARCODE_GAP = 0.6`, `BARCODE_COLUMN_MIN = 32.9`.
  - `Cell(..., barcode: str = "")`.
  - `Document.barcode_enabled: bool = False`, `Document.barcode_skipped: int = 0`.
  - `build_document(report, area, fmt, barcode: bool = False) -> Document | None`.
  - `_columns(fmt, content_width, barcode=False) -> list[Column]`.
  - `_cells_for(row, columns, fmt, barcode=False) -> tuple[list[Cell], int]`.
  - `_alt_row(alt, columns, fmt, zebra, barcode=False) -> tuple[Row, int]`.

- [ ] **Step 1: Write the failing tests**

```python
import pytest

from stocky.layout import BARCODE_COLUMN_MIN, build_document
from stocky.presets import Formato


def test_codigo_de_barras_en_celda_principal_y_alternativa(report_mini):
    doc = build_document(report_mini, 9, Formato(), barcode=True)
    codigos = [
        cell.barcode
        for page in doc.pages
        for row in page.rows
        for cell in row.cells
        if cell.barcode
    ]
    assert "0200026726735" in codigos   # 00200026726735
    assert "7501068898989" in codigos   # alternativa 07501068898989
    assert doc.barcode_enabled and doc.barcode_skipped == 0


def test_fila_con_barras_no_cuenta_dos_veces_el_margen(report_mini):
    doc = build_document(report_mini, 9, Formato(), barcode=True)
    fila = doc.pages[0].rows[0]
    assert fila.height == pytest.approx(11.857, abs=0.01)


def test_codigo_invalido_imprime_texto_y_cuenta(report_mini):
    report_mini.rows[0].barcode = "00200000000000"
    doc = build_document(report_mini, 9, Formato(), barcode=True)
    assert doc.barcode_skipped >= 1
    texto = [c.lines[0].text for r in doc.pages[0].rows for c in r.cells]
    assert "00200000000000" in texto


def test_sin_barcode_el_documento_no_cambia(report_mini):
    normal = build_document(report_mini, 9, Formato())
    con_flag = build_document(report_mini, 9, Formato(), barcode=False)
    assert [r.height for p in normal.pages for r in p.rows] == [
        r.height for p in con_flag.pages for r in p.rows
    ]
    assert all(not c.barcode for p in normal.pages for r in p.rows for c in r.cells)


def test_piso_de_ancho_con_rubro_y_margen_grande(report_mini):
    doc = build_document(
        report_mini, 9,
        Formato(show_rubro=True, margin_cm=2.0),
        barcode=True,
    )
    codigo = next(c for c in doc.columns if c.key == "codigo")
    assert codigo.width >= BARCODE_COLUMN_MIN


def test_piso_de_ancho_en_horizontal(report_mini):
    doc = build_document(
        report_mini, 9,
        Formato(show_rubro=True, margin_cm=2.0, orientation="horizontal"),
        barcode=True,
    )
    codigo = next(c for c in doc.columns if c.key == "codigo")
    assert codigo.width >= BARCODE_COLUMN_MIN
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_layout.py -q`
Expected: FAIL with `TypeError: build_document() got an unexpected keyword argument 'barcode'`.

- [ ] **Step 3: Implement the layout changes**

En `_cells_for`, para `column.key == "codigo"` y `barcode=True`, convertir con `gtin14_to_ean13`; si falla, dejar `barcode=""` y sumar 1 al contador. Hacer lo mismo en `_alt_row`. `_cell_height` suma `BARCODE_GAP + BARCODE_HEIGHT` solo si `cell.barcode`. `_row_height` no cambia. `_columns` aplica el piso de 32,9 mm solo con `barcode=True`, reescalando las demás columnas para conservar `content_width`. `build_document` acumula `barcode_skipped` y setea `barcode_enabled`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_layout.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add stocky/layout.py tests/test_layout.py
git commit -m "feat: celdas de codigo de barras en el layout"
```

---

### Task 3: Dibujo de las barras en el PDF

**Files:**
- Modify: `stocky/pdfgen.py` (`_Writer._row`, `_Writer._cell_text`, nuevo `_Writer._barcode`, nuevo `_barcode_rects`)
- Test: `tests/test_pdfgen.py`

**Interfaces:**
- Consumes: `ean13_bits`, `BARCODE_HEIGHT`, `BARCODE_GAP`.
- Produces:
  - `_barcode_rects(code: str, x: float, y: float, module: float, height: float, quiet: int = 10) -> list[tuple[float, float, float, float]]`.
  - `_Writer._barcode(cell, x, y, width) -> None`.

- [ ] **Step 1: Write the failing tests**

```python
import pypdfium2 as pdfium

from stocky.layout import build_document
from stocky.pdfgen import _barcode_rects, write_pdf
from stocky.presets import Formato


def test_los_rectangulos_quedan_dentro_del_ancho():
    rects = _barcode_rects("0200019070135", x=0, y=0, module=0.264, height=6)
    assert len(rects) > 30
    assert rects[0][0] == pytest.approx(10 * 0.264)
    assert all(0 <= r[0] and r[0] + r[2] <= 115 * 0.264 for r in rects)


def test_pdf_con_barras_conserva_el_texto(report_mini, tmp_path):
    doc = build_document(report_mini, 9, Formato(), barcode=True)
    out = write_pdf(doc, tmp_path / "barras.pdf")
    texto = "\n".join(
        page.get_textpage().get_text_range()
        for page in pdfium.PdfDocument(str(out))
    )
    assert "00200026726766" in texto
    assert "07501068898989" in texto
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_pdfgen.py -q`
Expected: FAIL with `ImportError: cannot import name '_barcode_rects'`.

- [ ] **Step 3: Implement the drawing**

`_barcode_rects` agrupa los `1` consecutivos de `ean13_bits` y devuelve rectángulos; `x` es el borde izquierdo de la zona quieta. `_barcode` calcula `module = min(0.33, (width - 2 * CELL_PADDING) / 115)`, centra el bloque de 115 módulos y dibuja con `pdf.rect(..., style="F")` en negro. En `_row`, si `cell.barcode`, dibujar el texto arriba (nuevo parámetro `top=True` de `_cell_text`) y luego las barras debajo, con 0,5 mm de aire arriba y 0,5 mm entre texto y barras.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_pdfgen.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add stocky/pdfgen.py tests/test_pdfgen.py
git commit -m "feat: dibuja el codigo de barras en el PDF"
```

---

### Task 4: Configuración de copias, códigos e impresora

**Files:**
- Modify: `stocky/presets.py` (`Config`)
- Test: `tests/test_presets.py`

**Interfaces:**
- Produces:
  - `Config.copies_by_area: dict[int, int]`
  - `Config.barcode_by_area: dict[int, bool]`
  - `Config.last_printer: str`

- [ ] **Step 1: Write the failing tests**

```python
from stocky.presets import Config, load_config, save_config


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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_presets.py -q`
Expected: FAIL with `TypeError: Config.__init__() got an unexpected keyword argument 'copies_by_area'`.

- [ ] **Step 3: Implement the config fields**

Agregar los campos al dataclass, a `to_dict` y a `from_dict`. En `from_dict`, aceptar claves de área como `int` o `str` de dígitos; copias con `_clamp_int(value, 1, 99, 1)`; booleanos solo si son `bool`; impresora solo si es `str`. Un JSON sin las claves deja los valores por defecto.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_presets.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add stocky/presets.py tests/test_presets.py
git commit -m "feat: configuracion de copias y codigos por area"
```

---

### Task 5: Impresión sin diálogo con copias y orientación

**Files:**
- Modify: `stocky/printing.py`
- Test: `tests/test_printing.py`

**Interfaces:**
- Produces:
  - `list_printers() -> list[str]` (físicas primero)
  - `default_printer() -> str`
  - `_is_virtual(name: str) -> bool`
  - `_printer_dc(printer: str, landscape: bool = False)`
  - `print_pdf(pdf, dpi=300, printer=None, settings=None, copies=1) -> int` (devuelve páginas enviadas contando copias)

- [ ] **Step 1: Write the failing tests**

```python
import stocky.printing as printing
from stocky.printing import _is_virtual, print_pdf


def test_copias_compaginadas_repiten_cada_pagina(pdf_mini, monkeypatch):
    llamadas = []
    fake = FakeDc(llamadas)
    monkeypatch.setattr(printing, "_printer_dc", lambda name, landscape=False: fake)
    monkeypatch.setattr(printing, "_send_page", lambda dc, img, rect=None: llamadas.append("page"))
    total = _page_count(pdf_mini)
    assert print_pdf(pdf_mini, copies=2) == total * 2
    assert llamadas.count("page") == total * 2
    assert llamadas.count("startdoc") == 1


def test_impresoras_virtuales_se_detectan():
    assert _is_virtual("Microsoft Print to PDF")
    assert _is_virtual("OneNote (Desktop)")
    assert not _is_virtual("EPSON169B3A (L4260 Series)")


def test_lista_de_impresoras_no_rompe_sin_spooler(monkeypatch):
    monkeypatch.setattr(printing.win32print, "EnumPrinters", lambda level: (_ for _ in ()).throw(OSError()))
    assert printing.list_printers() == []
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_printing.py -q`
Expected: FAIL with `TypeError: print_pdf() got an unexpected keyword argument 'copies'`.

- [ ] **Step 3: Implement**

`_is_virtual` busca `pdf`, `onenote`, `xps` o `fax` en el nombre. `list_printers` usa `EnumPrinters(2)`, ordena con las físicas primero y devuelve `[]` ante cualquier excepción. `_printer_dc` usa el DEVMODE ya verificado (`DocumentPropertiesW` + `CreateDCW`) para fijar `dmOrientation` (1 vertical, 2 horizontal) y cae a `CreatePrinterDC` si algo falla. `print_pdf` abre el PDF antes del DC, deduce la orientación del tamaño de la página 0, ajusta cada página con `_page_rect` en ambos caminos y, sin `settings`, recorre `for copia in range(copies): for pagina in paginas`. Con `settings` conserva el comportamiento actual y no multiplica copias.

Actualizar los monkeypatches existentes de `_printer_dc` en `test_printing.py` para aceptar `landscape=False` (`lambda name, landscape=False: fake` y `lambda *_: ...`); si no, los tests viejos fallan por el argumento nuevo.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_printing.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add stocky/printing.py tests/test_printing.py
git commit -m "feat: impresion sin dialogo con copias y orientacion"
```

---

### Task 6: Núcleo del lote (sin ventana)

**Files:**
- Create: `stocky/print_batch.py`
- Test: `tests/test_print_batch.py`

**Interfaces:**
- Consumes: `build_document`, `write_pdf`, `pypdfium2`, `Config`.
- Produces:
  - `DEFAULT_COPIES = {9: 5, 8: 2, 46: 2, 99: 3}`
  - `copies_for(cfg: Config, area: int) -> int`
  - `barcode_for(cfg: Config, area: int) -> bool`
  - `total_sheets(rows: list[AreaPreview]) -> int`
  - `AreaPreview` (dataclass con `area`, `pages`, `pdf`, `thumbnail`, `barcode`, `copies`, `include`, `preparing`, `skipped`, `error`)
  - `build_preview(report, area, fmt, barcode, folder, seq) -> AreaPreview`
  - `render_thumbnail(pdf: Path, width: int = 180) -> bytes`

- [ ] **Step 1: Write the failing tests**

```python
from stocky.print_batch import (
    AreaPreview, build_preview, copies_for, render_thumbnail, total_sheets,
)
from stocky.presets import Config, Formato


def test_copias_por_defecto():
    cfg = Config()
    assert copies_for(cfg, 9) == 5
    assert copies_for(cfg, 8) == 2
    assert copies_for(cfg, 46) == 2
    assert copies_for(cfg, 99) == 3
    assert copies_for(cfg, 4) == 1
    cfg.copies_by_area[4] = 7
    assert copies_for(cfg, 4) == 7


def test_total_solo_incluye_filas_listas():
    filas = [
        AreaPreview(9, pages=3, copies=5, include=True),
        AreaPreview(4, pages=23, copies=1, include=False),
        AreaPreview(8, pages=2, copies=2, include=True, preparing=True),
    ]
    assert total_sheets(filas) == 15


def test_build_preview_genera_pdf_y_miniatura(report_mini, tmp_path):
    fila = build_preview(report_mini, 9, Formato(), True, tmp_path, 1)
    assert fila.pages >= 1 and fila.pdf.exists() and fila.skipped == 0
    assert fila.thumbnail.startswith(b"\x89PNG")


def test_miniatura_tiene_el_ancho_pedido(report_mini, tmp_path):
    fila = build_preview(report_mini, 9, Formato(), False, tmp_path, 1)
    assert render_thumbnail(fila.pdf, width=180)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_print_batch.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'stocky.print_batch'`.

- [ ] **Step 3: Implement the core**

`copies_for` y `barcode_for` leen la config con los valores por defecto. `total_sheets` suma `pages * copies` de las filas incluidas, no preparando y sin error. `build_preview` arma el documento con `barcode`, escribe `lote-<area>-<seq>.pdf` en `folder`, cuenta páginas y `barcode_skipped`, y renderiza la página 0 a PNG con pdfium. `render_thumbnail` devuelve los bytes PNG.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_print_batch.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add stocky/print_batch.py tests/test_print_batch.py
git commit -m "feat: nucleo de vistas previas del lote"
```

---

### Task 7: Ventana de lote e integración con la app

**Files:**
- Modify: `stocky/print_batch.py` (agregar `BatchWindow`)
- Modify: `stocky/ui.py` (botón, `_print_batch`, cierre)
- Test: `tests/test_print_batch.py`, `tests/test_ui_smoke.py`

**Interfaces:**
- Consumes: todo lo anterior; `App.report`, `App.fmt`, `App.cfg`, `App._runner`, `App.temp_dir`.
- Produces:
  - `BatchWindow(app, parent=None, runner=None)`; `runner` por defecto `app._runner`.
  - `App.batch_print_button`, `App._print_batch()`, `App._batch_window`.

- [ ] **Step 1: Write the failing tests**

```python
def test_la_ventana_lista_las_areas_marcadas(report_mini, tmp_path, monkeypatch, app_root):
    from stocky.print_batch import BatchWindow
    from stocky.ui import App

    class SyncRunner:
        def submit(self, fn, done):
            done(fn())

    app = App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        ventana = BatchWindow(app, runner=SyncRunner())
        assert [fila.area for fila in ventana.rows] == [9]
        assert ventana.rows[0].copies == 5
        assert ventana.rows[0].barcode is False
        ventana.close(silent=True)
    finally:
        app._on_close()


def test_el_boton_existe_y_se_deshabilita_sin_areas(report_mini, tmp_path, monkeypatch, app_root):
    from stocky.ui import App

    app = App(report_mini, tmp_path / "r.xlsx", root=app_root)
    try:
        assert app.batch_print_button.cget("text") == "Imprimir seleccionadas"
        app.selection = []
        app._update_batch_button()
        assert "disabled" in app.batch_print_button.state()
    finally:
        app._on_close()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_print_batch.py tests/test_ui_smoke.py -q`
Expected: FAIL with `ImportError: cannot import name 'BatchWindow'`.

- [ ] **Step 3: Implement the window and the button**

La ventana es un `Toplevel` modal con:
- `Combobox` de impresoras (`list_printers`, `default_printer`, `last_printer`) y botón «Actualizar».
- Lista desplazable de filas: «Incluir», área y páginas, miniatura, `Spinbox` de copias, check «Código de barras», estado.
- Pie con total (`total_sheets`), estado y botones Cancelar/Imprimir.

Al abrir, un solo trabajo del runner construye todas las filas incluidas. Cambiar el check de código de barras marca la fila `preparing` y encola **un solo trabajo coalescido** que reconstruye todas las filas preparando (el último gana); al terminar, actualiza páginas, miniatura y total. Si `fila.skipped > 0`, la fila muestra «N código(s) sin barras» y el estado lo repite una vez; nunca se inventan barras. Imprimir se deshabilita si hay filas preparando o errores. Imprimir recorre las filas en orden ascendente, un trabajo por área con `print_pdf(fila.pdf, printer=..., copies=fila.copies)`, y avanza en el callback; cancelar detiene entre áreas. Al cerrar guarda `copies_by_area`, `barcode_by_area` y `last_printer`, libera el `grab_set`, borra los `lote-*.pdf` si no está imprimiendo y llama a `app._schedule_after_job()`. `close(silent=False) -> bool` devuelve `False` si el usuario cancela el cierre durante una impresión.

En `ui.py`, agregar el botón entre «Imprimir» y «Generar todos», `_update_batch_button()` (habilitado si hay selección con stock y no está ocupado), incluirlo en `_set_actions_enabled`, abrir la ventana con `self._printing = True` y guardar la referencia en `self._batch_window`. En `_on_close`, si hay ventana de lote, llamar `close()` y abortar el cierre si devuelve `False`; si se cierra, apagar el runner después.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_print_batch.py tests/test_ui_smoke.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add stocky/print_batch.py stocky/ui.py tests/test_print_batch.py tests/test_ui_smoke.py
git commit -m "feat: ventana de impresion por lote con copias y codigos"
```

---

### Task 8: Verificación completa y muestra real

**Files:**
- Modify: `docs/superpowers/specs/2026-11-20-impresion-por-lote-y-codigo-de-barras-design.md` solo si la implementación revela un número distinto.
- No test file.

- [ ] **Step 1: Run the full suite**

Run: `python -m pytest -q`
Expected: all pass.

- [ ] **Step 2: Run the linter**

Run: `python -m ruff check stocky tests`
Expected: `All checks passed!`

- [ ] **Step 3: Generate a real sample**

```bash
python - <<'PY'
from pathlib import Path
from stocky.layout import build_document
from stocky.parser import read_report
from stocky.pdfgen import write_pdf
from stocky.presets import Formato

report = read_report(Path(r"C:\Users\victus\Downloads\stock 24-10.xlsx"))
doc = build_document(report, 9, Formato(), barcode=True)
out = Path(r"C:\Users\victus\AppData\Local\Temp\opencode\stocky_area09_barras.pdf")
write_pdf(doc, out)
print(out, len(doc.pages), doc.barcode_skipped)
PY
```

Expected: PDF generated, 6 pages for area 09, 0 skipped. Open it in the review pane.

- [ ] **Step 4: Launch the app for the manual test**

Run: `python stocky/app.py "C:\Users\victus\Downloads\stock 24-10.xlsx"`
Expected: the window opens; «Imprimir seleccionadas» shows the area rows, 09 with 5 copies, 08 with 2, 46 with 2, 99 with 3; toggling «Código de barras» updates the thumbnail and the total.

- [ ] **Step 5: Commit any fix and the design numbers**

```bash
git add -A
git commit -m "test: verificacion de impresion por lote y codigo de barras"
```
