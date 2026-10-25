# Stocky rápida y liviana — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reemplazar el pipeline Excel/COM por un generador de PDF propio, con preview instantánea desde ese mismo PDF, impresión nativa y un único worker cancelable.

**Architecture:** `layout.py` arma un `Document` paginado con métricas de fuente reales; `pdfgen.py` lo escribe con fpdf2; `preview.py` renderiza solo las páginas visibles con pypdfium2; `printing.py` rasteriza a la impresora de Windows. `ui.py` orquesta con un `JobRunner` de un solo hilo y reutiliza PDFs ya generados al cambiar de pestaña.

**Tech Stack:** Python 3.14, Tkinter, fpdf2 2.8.9 (nueva), pypdfium2 5.14.0, Pillow 12.2.0, openpyxl 3.1.5, pywin32 312, pytest 9.1.1.

**Spec:** `docs/superpowers/specs/2026-10-25-stocky-rapida-liviana-design.md`

## Global Constraints

- Windows 10/11 x64; UI y mensajes en español; papel Carta; sin selector de impresora.
- La app **no importa `win32com`** ni depende de Excel para preview, PDF ni impresión.
- `Formato` conserva campos y semántica; los presets guardados deben seguir cargando.
- Toda la información impresa: PLU, código, alternativos, rubro (si aplica), descripción completa, disponible, precio, totales, metadatos y "Página X de Y".
- `fpdf2==2.8.9`; fuentes Segoe UI desde `C:\Windows\Fonts` con fallback.
- Debounce de preview: 150 ms. Objetivos: preview ≤ 0,4 s; PDF 3.685 ítems ≤ 1,5 s; pestaña ≤ 0,05 s.
- Caché de páginas de preview: máximo 12 `PhotoImage` por canvas.
- DPI de impresión: 300.
- Commits chicos por tarea; no mezclar refactors ajenos.

## Review Focus

1. **Descripción vacía, con `|`, saltos de línea o acentos**: debe imprimirse igual y no romper la paginación.
2. **Descripción de 200+ caracteres**: debe envolverse completa, nunca recortarse ni desbordar la columna.
3. **Área sin ítems con stock o reporte vacío**: no debe generar PDF vacío ni detener el lote.
4. **Impresora ausente/cancelada**: mensaje claro en la barra de estado, sin cerrar la app ni imprimir parcial.
5. **Cierre durante generación**: sin `TclError`, sin hilos vivos y sin carpetas `stocky_*` nuevas.

---

### Task 1: Fuentes y motor de layout

**Files:**
- Create: `stocky/fonts.py`
- Create: `stocky/layout.py`
- Test: `tests/test_fonts.py`, `tests/test_layout.py`

**Interfaces:**
- Produces:
  - `stocky.fonts.font_files(family: str) -> tuple[Path, Path]` (regular, bold)
  - `stocky.layout.build_document(report: StockReport, area: int, fmt: Formato) -> Document | None`
  - `stocky.layout.wrap_text(text: str, width_mm: float, size: float, family: str, bold: bool = False, min_size: float = 7.0) -> list[TextLine]`
  - Dataclasses `TextLine(text: str, size: float)`, `Cell(lines: list[TextLine], align: str)`, `Row(cells: list[Cell], height: float)`, `Page(rows: list[Row])`, `Column(key: str, header: str, width: float, align: str)`, `Document(area, fmt, columns, pages, title, meta, footer_left, page_width, page_height, margin, title_h, meta_h, header_h, footer_h, body_size, title_size, meta_size)`.

- [ ] **Step 1: Write failing font tests**

```python
def test_segoe_ui_existe():
    regular, bold = font_files("Segoe UI")
    assert regular.exists() and bold.exists() and regular.suffix == ".ttf"

def test_familia_desconocida_cae_en_segoe_ui():
    assert font_files("NoExiste") == font_files("Segoe UI")
```

- [ ] **Step 2: Run and verify failure**

Run: `pytest tests/test_fonts.py -v` → FAIL (`ModuleNotFoundError`).

- [ ] **Step 3: Implement `fonts.py`** mapping Segoe UI/Calibri/Arial/Tahoma/Verdana/Consolas to `%WINDIR%\Fonts`; unknown → Segoe UI.

- [ ] **Step 4: Write failing layout tests**

```python
def test_documento_mini_tiene_alt_y_orden(report_mini):
    doc = build_document(report_mini, 9, Formato())
    filas = [c.lines[0].text for page in doc.pages for r in page.rows for c in r.cells]
    assert "00001234" in filas                    # PLU
    assert "07501068898989" in filas              # código alternativo
    assert doc.columns[0].key == "plu" and doc.columns[-1].key == "precio"

def test_descripcion_larga_se_envuelve_sin_perder_texto():
    texto = "PRODUCTO CON DESCRIPCION MUY LARGA " * 8
    lineas = wrap_text(texto.strip(), width_mm=60, size=10, family="Segoe UI")
    assert len(lineas) > 1
    assert "".join(l.text.replace(" ", "") for l in lineas) == texto.strip().replace(" ", "")

def test_pagina_se_llena_y_no_pierde_filas(report_mini):
    report_mini.rows = [StockRow(9, "X", f"{i:08d}", f"0020{i:010d}", f"ITEM {i}", 1, 1, 1, 1, 100, 0) for i in range(300)]
    doc = build_document(report_mini, 9, Formato())
    assert len(doc.pages) > 1
    assert sum(len(p.rows) for p in doc.pages) == 300

def test_orientacion_horizontal_y_margenes(report_mini):
    doc = build_document(report_mini, 9, Formato(orientation="horizontal", margin_cm=0.8))
    assert doc.page_width > doc.page_height
    assert doc.margin == pytest.approx(8.0)

def test_area_sin_stock_devuelve_none(report_mini):
    assert build_document(report_mini, 8, Formato()) is None

def test_descripcion_vacia_y_acentos_no_rompen(report_mini):
    report_mini.rows[0].desc = ""
    report_mini.rows[1].desc = "CAFÉ ÁMBAR · NIÑO"
    doc = build_document(report_mini, 9, Formato())
    assert doc is not None and doc.pages[0].rows
    assert any(c.lines[0].text == "CAFÉ ÁMBAR · NIÑO" for r in doc.pages[0].rows for c in r.cells)

def test_rubro_opcional_agrega_columna(report_mini):
    doc = build_document(report_mini, 9, Formato(show_rubro=True))
    assert [c.key for c in doc.columns][2] == "rubro"
```

- [ ] **Step 5: Run and verify failure** → `pytest tests/test_layout.py -v` FAIL.

- [ ] **Step 6: Implement `layout.py`**
  - Carta: vertical `(215.9, 279.4)`, horizontal `(279.4, 215.9)`.
  - Pesos de columna base: PLU 11, código 17, rubro 24 (si aplica), descripción 44 (56 si `wide_desc`), disponible 11, precio 13; escalar al ancho útil. Números con `disponible`/`precio` alineados a la derecha; PLU/código centrados; texto a la izquierda.
  - `wrap_text`: medir con PIL `ImageFont.truetype(font_files(...)[bold], size_px)`; reducir hasta `min_size`; luego cortar por palabras (una palabra más larga que el ancho se parte por caracteres) y devolver todas las líneas.
  - Alturas: `title_h = 12`, `meta_h = 5`, `header_h = 7.5`, `footer_h = 6`; alto de fila `= mm(pt) * font_size * factor`, factor 1.2/1.5/1.8 por densidad; fila de código alternativo = 80 %.
  - Metadatos y pie: `dependencia or "SIN DEPENDENCIA"`, fecha, hora, `N ítems`, `U unidades`.
  - `min_stock` filtra con `rows_for` (importar de `export.py`).
  - Título: `header_label(area)` + `fmt.extra_header` si existe.

- [ ] **Step 7: Run layout + font tests** → PASS; run `pytest -q` (los existentes siguen verdes).

- [ ] **Step 8: Commit** `feat: agrega motor de layout con fuentes reales`

---

### Task 2: Escritor de PDF nativo

**Files:**
- Create: `stocky/pdfgen.py`
- Modify: `requirements.txt` (agregar `fpdf2==2.8.9`)
- Test: `tests/test_pdfgen.py`

**Interfaces:**
- Consumes: `Document`, `Column`, `Row`, `Cell`, `TextLine` de Task 1.
- Produces: `stocky.pdfgen.write_pdf(document: Document, path: Path) -> Path`.

- [ ] **Step 1: Instalar dependencia** `python -m pip install fpdf2==2.8.9` y agregarla a `requirements.txt`.

- [ ] **Step 2: Write failing PDF tests**

```python
def _doc(report_mini, fmt=Formato()):
    return build_document(report_mini, 9, fmt)

def _texto(pdf_path):
    doc = pdfium.PdfDocument(str(pdf_path))
    try:
        return "\n".join(p.get_textpage().get_text_range() for p in doc)
    finally:
        doc.close()

def test_pdf_carta_y_texto_completo(report_mini, tmp_path):
    out = write_pdf(_doc(report_mini), tmp_path / "a.pdf")
    doc = pdfium.PdfDocument(str(out))
    try:
        ancho, alto = doc[0].get_size()
        assert round(ancho) == 612 and round(alto) == 792
    finally:
        doc.close()
    texto = _texto(out)
    for esperado in ("00001234", "00200026726766", "07501068898989", "ALFA", "Página 1 de 1", "10 MAIPU"):
        assert esperado in texto

def test_horizontal_y_encabezado_extra(report_mini, tmp_path):
    out = write_pdf(_doc(report_mini, Formato(orientation="horizontal", extra_header="TURNO NOCHE")), tmp_path / "b.pdf")
    doc = pdfium.PdfDocument(str(out)); ancho, alto = doc[0].get_size(); doc.close()
    assert ancho > alto
    assert "TURNO NOCHE" in _texto(out)

def test_300_filas_paginan_y_repten_cabecera(report_mini, tmp_path):
    report_mini.rows = [StockRow(9, "X", f"{i:08d}", f"0020{i:010d}", f"ITEM {i}", 1, 1, 1, 1, 100, 0) for i in range(300)]
    out = write_pdf(_doc(report_mini), tmp_path / "c.pdf")
    doc = pdfium.PdfDocument(str(out))
    try:
        assert len(doc) > 1
        for page in doc:
            assert "PLU" in page.get_textpage().get_text_range()
    finally:
        doc.close()
    assert all(f"{i:08d}" in _texto(out) for i in range(0, 300, 17))
    assert f"Página 1 de {len(pdfium.PdfDocument(str(out)))}" in _texto(out)
```

- [ ] **Step 3: Run and verify failure** → FAIL (`No module named stocky.pdfgen`).

- [ ] **Step 4: Implement `pdfgen.py`** con fpdf2:
  - Registrar TTF regular/bold de `font_files(doc.fmt.font_family)` como `"Stocky"`.
  - Banda de título con relleno `#ECFDF5` y línea de acento `#059669`; título bold `title_size`, extra header alineado a la derecha.
  - Metadatos en `#64748B`, 8,5 pt.
  - Cabecera de tabla: relleno según `header_fill` (`gris` → `#D9D9D9`, `verde` → `#C6EFCE`, ninguna → blanco), texto bold centrado.
  - Filas: zebra `#F2F2F2` en posición impar; bordes según estilo (`fino` 0,2 mm, `medio` 0,4, `grueso` 0,6, `punteado` 0,3 con `set_dash_pattern`); contorno de tabla en el perímetro.
  - Cada `TextLine` dibujada con su tamaño; celdas verticalmente centradas; números a la derecha.
  - Pie: texto izquierdo y `Página {nb}` con `alias_nb_pages()`.
  - `path.parent.mkdir(parents=True, exist_ok=True)`; `pdf.output(str(path))`.

- [ ] **Step 5: Run PDF tests** → PASS.

- [ ] **Step 6: Commit** `feat: genera PDF nativo con fpdf2`

---

### Task 3: Preview de páginas bajo demanda

**Files:**
- Modify: `stocky/preview.py` (reemplazo completo)
- Modify: `conftest.py` (fixtures nativas sin Excel)
- Test: `tests/test_preview.py` (reemplazo)

**Interfaces:**
- Consumes: `write_pdf` de Task 2.
- Produces: `stocky.preview.PreviewCanvas(tk.Canvas)` con:
  - `set_document(pdf: Path, page_count: int) -> None`
  - `clear() -> None`
  - atributo público `loaded_pages: set[int]` (para tests)
  - constante `MAX_PAGE_CACHE = 12`.

- [ ] **Step 1: Reemplazar fixtures en `conftest.py`**
  - `root`: `tk.Tk()` oculto (`withdraw`), `yield`, `destroy`.
  - `pdf_mini`: `write_pdf(build_document(report_mini, 9, Formato()), tmp_path / "mini.pdf")`.
  - `pdf_300`: reporte sintético de 300 filas del área 9 → PDF.
  - `pdf_1200`: 1.200 filas → PDF de ~30 páginas.
  - Quitar de `pdf_mini` el `skipif` de Excel.

- [ ] **Step 2: Write failing tests**

```python
def test_preview_carga_solo_paginas_visibles(pdf_300, root):
    canvas = PreviewCanvas(root)
    canvas.pack(); canvas.configure(width=420, height=500)
    root.update_idletasks()
    canvas.set_document(pdf_300, page_count=8)
    root.update()
    assert 1 <= len(canvas.loaded_pages) <= 3

def test_preview_libera_paginas_lejanas(pdf_1200, root):
    canvas = PreviewCanvas(root); canvas.pack(); canvas.configure(width=420, height=500); root.update()
    total = _page_count(pdf_1200)
    canvas.set_document(pdf_1200, page_count=total)
    for i in range(0, total, 2):
        canvas.yview_moveto(min(1.0, i / total)); root.update()
    assert len(canvas.loaded_pages) <= 12

def test_preview_cambia_de_documento_limpia_cache(pdf_mini, pdf_300, root):
    canvas = PreviewCanvas(root); canvas.pack(); root.update()
    canvas.set_document(pdf_mini, 1); root.update()
    canvas.set_document(pdf_300, 8); root.update()
    assert canvas.loaded_pages <= {0}
```

- [ ] **Step 3: Run and verify failure** → FAIL. Definir en el módulo de test el helper `_page_count(path)` con pypdfium2.

- [ ] **Step 2: Run and verify failure** → FAIL.

- [ ] **Step 4: Implement `PreviewCanvas`**
  - `tk.Canvas` con `bg=#EEF1F4`; scrollbar vertical externa (la crea `ui.py`).
  - `set_document`: abrir con pypdfium2 para leer tamaño de página; calcular `scale` para que el ancho de página entre en el canvas (mínimo 0,8); alto total = `pages * page_h + gaps`; crear placeholders; `yview_moveto(0)`.
  - `_visible_pages`: índices cuyo rango vertical intersecta el viewport ±1 página.
  - Renderizar con `page.render(scale=...)`, convertir a `PIL.ImageTk.PhotoImage` (sin base64), insertar en canvas.
  - Evictar por distancia al centro del viewport hasta quedar ≤ `MAX_PAGE_CACHE`.
  - `clear()`/`set_document()` eliminan imágenes y `delete("all")`.
  - Reaccionar a `<Configure>` y al `yscrollcommand` (envolver el command original).

- [ ] **Step 5: Run preview tests** → PASS.

- [ ] **Step 6: Commit** `feat: preview nativa por pagina visible`

---

### Task 4: Impresión nativa sin Excel

**Files:**
- Create: `stocky/printing.py`
- Test: `tests/test_printing.py`

**Interfaces:**
- Produces: `stocky.printing.print_pdf(pdf: Path, dpi: int = 300, printer: str | None = None) -> int` (devuelve páginas impresas); `PrintError(Exception)`; seam `_send_page(dc, image) -> None`.

- [ ] **Step 1: Write failing tests con DC falso**

```python
def test_imprime_todas_las_paginas(pdf_300, monkeypatch):
    llamadas = []
    fake = FakeDc(llamadas)                  # SetMapMode/StartDoc/StartPage/EndPage/EndDoc
    monkeypatch.setattr(printing, "_printer_dc", lambda name: fake)
    monkeypatch.setattr(printing, "_send_page", lambda dc, img: llamadas.append("page"))
    total = _page_count(pdf_300)
    assert print_pdf(pdf_300) == total
    assert llamadas.count("page") == total and llamadas[-1] == "enddoc"

def test_sin_impresora_lanza_error_controlado(pdf_mini, monkeypatch):
    def boom(_): raise OSError("no hay impresora")
    monkeypatch.setattr(printing, "_printer_dc", boom)
    with pytest.raises(PrintError, match="impresora"):
        print_pdf(pdf_mini)

def test_pdf_inexistente_no_abre_dc(tmp_path):
    with pytest.raises(PrintError, match="no existe"):
        print_pdf(tmp_path / "nada.pdf")
```

- [ ] **Step 2: Run and verify failure** → FAIL.

- [ ] **Step 3: Implement `printing.py`**
  - Validar existencia antes de tocar GDI.
  - `_printer_dc(name)` con `win32ui.CreateDC()` + `CreatePrinterDC(printer or win32print.GetDefaultPrinter())`.
  - `_send_page(dc, image)`: `PIL.ImageWin.Dib(image.convert("RGB"))` y `Dib.draw(dc, (0, 0, *image.size))`.
  - `print_pdf`: `SetMapMode(MM_TEXT)`; por página `page.render(scale=dpi/72)` → imagen → `StartPage`, `_send_page`, `EndPage`; liberar bitmap por página; `StartDoc("Stocky")`/`EndDoc` en `try/finally`; envolver `OSError`/`win32print.error` en `PrintError("No se pudo imprimir en la impresora: ...")`.

- [ ] **Step 4: Run tests** → `pytest tests/test_printing.py -v` PASS. La app sigue usando el camino Excel hasta Task 6.

- [ ] **Step 5: Commit** `feat: agrega impresion nativa de PDF`

---

### Task 5: JobRunner de un solo hilo

**Files:**
- Create: `stocky/jobs.py`
- Test: `tests/test_jobs.py`

**Interfaces:**
- Produces:
  - `JobRunner(root: tk.Misc)`; `submit(fn: Callable[[], object], on_done: Callable[[object], None]) -> int`; `cancel_pending() -> None`; `shutdown(timeout: float = 3.0) -> None`; `busy: bool`.
  - Los callbacks se ejecutan siempre en el hilo de Tk, nunca en el worker.

- [ ] **Step 1: Write failing tests**

```python
def test_ejecuta_y_entrega_en_hilo_tk(root):
    runner = JobRunner(root); visto = []
    runner.submit(lambda: 42, lambda v: visto.append((v, threading.current_thread() is threading.main_thread())))
    _pump(root, lambda: visto)
    assert visto == [(42, True)]

def test_trabajo_viejo_no_entrega_si_hay_uno_nuevo(root):
    runner = JobRunner(root); visto = []
    inicio = threading.Event()
    runner.submit(lambda: (inicio.wait(2), "viejo")[1], lambda v: visto.append(v))
    runner.submit(lambda: "nuevo", lambda v: visto.append(v))
    _pump(root, lambda: visto)
    assert visto == ["nuevo"]

def test_shutdown_no_deja_hilos(root):
    runner = JobRunner(root); runner.submit(lambda: 1, lambda v: None); _pump(root, lambda: False, 0.2)
    runner.shutdown(); assert not runner._thread.is_alive()
```

`_pump` llama `root.update()` en bucle hasta condición o timeout.

- [ ] **Step 2: Run and verify failure** → FAIL.

- [ ] **Step 3: Implement `jobs.py`**
  - Cola de pendientes con lock; máximo un pendiente (el nuevo descarta el anterior y su callback).
  - Worker daemon: toma pendiente, ejecuta, guarda `(id, value/error)` en `queue.Queue`; un `root.after(30, _drain)` lee y llama callbacks solo si `id == last_submitted`.
  - `cancel_pending` vacía pendientes; el trabajo en vuelo termina pero su callback se descarta.
  - `shutdown`: cancelar, `join(timeout)`, marcar cerrado.

- [ ] **Step 4: Run tests** → PASS.

- [ ] **Step 5: Commit** `feat: agrega runner de trabajos cancelable`

---

### Task 6: Integración en la UI

**Files:**
- Modify: `stocky/ui.py` (reemplazo del pipeline de preview, lote, impresión, Excel, cierre)
- Delete: `stocky/pdf.py`, `tests/test_pdf.py`
- Modify: `tests/test_ui_smoke.py`, `tests/test_ui_state.py` (si aplica)
- Test: `tests/test_ui_preview.py` (nuevo)

**Interfaces:**
- Consumes: `build_document`, `write_pdf`, `PreviewCanvas`, `print_pdf`, `JobRunner`, `write_area_xlsx`.
- Produces:
  - `App._fmt_hash() -> str` (`json.dumps(fmt.to_dict(), sort_keys=True)`)
  - `App._previews: dict[int, PreviewState]` con `@dataclass PreviewState(pdf: Path, pages: int, fmt_hash: str, canvas: PreviewCanvas | None)`
  - `App._current_preview() -> PreviewState | None`
  - `App._save_excel() -> None` (área activa → `output_dir`)

- [ ] **Step 1: Write failing UI tests**

```python
def _pump(root, condition, timeout=3.0):
    fin = time.monotonic() + timeout
    while time.monotonic() < fin:
        root.update()
        if condition():
            return True
        time.sleep(0.01)
    return False

def test_no_regenera_al_volver_a_una_pestana(report_mini, tmp_path, monkeypatch):
    real = write_pdf(build_document(report_mini, 9, Formato()), tmp_path / "real.pdf")
    llamadas = []
    def fake_write(doc, path):
        llamadas.append(doc.area)
        Path(path).write_bytes(real.read_bytes())
        return Path(path)
    monkeypatch.setattr(ui, "write_pdf", fake_write)
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=tk.Tk())
    try:
        app._refresh_preview()
        assert _pump(app.root, lambda: 9 in app._previews)
        app._refresh_preview(); app.root.update()
        assert llamadas == [9]
    finally:
        app._on_close()

def test_cambio_de_formato_regenera(report_mini, tmp_path, monkeypatch):
    real = write_pdf(build_document(report_mini, 9, Formato()), tmp_path / "real.pdf")
    llamadas = []
    def fake_write(doc, path):
        llamadas.append(doc.area)
        Path(path).write_bytes(real.read_bytes())
        return Path(path)
    monkeypatch.setattr(ui, "write_pdf", fake_write)
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=tk.Tk())
    try:
        app._refresh_preview(); assert _pump(app.root, lambda: 9 in app._previews)
        app.v_title.set(12); app._refresh_preview()
        assert _pump(app.root, lambda: llamadas == [9, 9])
    finally:
        app._on_close()

def test_lote_escribe_solo_pdf_y_progreso(report_mini, tmp_path, monkeypatch):
    real = write_pdf(build_document(report_mini, 9, Formato()), tmp_path / "real.pdf")
    def fake_write(doc, path):
        Path(path).write_bytes(real.read_bytes())
        return Path(path)
    xlsx = []
    monkeypatch.setattr(ui, "write_pdf", fake_write)
    monkeypatch.setattr(ui, "write_area_xlsx", lambda *a, **k: xlsx.append(a) or None)
    monkeypatch.setattr(ui.os, "startfile", lambda _p: None)
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=tk.Tk())
    try:
        app._generate_all()
        assert _pump(app.root, lambda: not app._busy)
        assert xlsx == [] and "1 de 1" in app.status_render.cget("text")
    finally:
        app._on_close()

def test_lote_salta_area_sin_stock(report_mini, tmp_path, monkeypatch):
    real = write_pdf(build_document(report_mini, 9, Formato()), tmp_path / "real.pdf")
    pdf_llamadas = []
    def fake_write(doc, path):
        pdf_llamadas.append(doc.area)
        Path(path).write_bytes(real.read_bytes())
        return Path(path)
    monkeypatch.setattr(ui, "write_pdf", fake_write)
    monkeypatch.setattr(ui.os, "startfile", lambda _p: None)
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=tk.Tk())
    try:
        app.selection = [8, 9]
        app._generate_all()
        assert _pump(app.root, lambda: not app._busy)
        assert pdf_llamadas == [9]
    finally:
        app._on_close()

def test_imprimir_pide_confirmacion_y_usa_area_activa(report_mini, tmp_path, monkeypatch):
    impresas = []
    monkeypatch.setattr(ui.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(ui, "print_pdf", lambda pdf, dpi=300: (impresas.append(pdf), 1)[1])
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=tk.Tk())
    try:
        app._previews[9] = ui.PreviewState(pdf=tmp_path / "a.pdf", pages=1,
                                          fmt_hash=app._fmt_hash(), canvas=None)
        app._print()
        assert _pump(app.root, lambda: len(impresas) == 1)
    finally:
        app._on_close()

def test_guardar_excel_escribe_area_activa(report_mini, tmp_path, monkeypatch):
    llamadas = []
    monkeypatch.setattr(ui, "write_area_xlsx",
                        lambda report, area, fmt, out: llamadas.append(area) or (out / "x.xlsx"))
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=tk.Tk())
    try:
        app._save_excel()
        assert llamadas == [9]
    finally:
        app._on_close()

def test_cerrar_limpia_temporales(report_mini, tmp_path):
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=tk.Tk())
    tmp = app.temp_dir
    app._on_close()
    assert not tmp.exists()

def test_cerrar_con_trabajo_en_vuelo_no_falla(report_mini, tmp_path):
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=tk.Tk())
    app._refresh_preview()
    app._on_close()
    assert not app._runner._thread.is_alive()
```

Completar el helper `_page_count` compartido; ninguna aserción puede quedar como comentario.

- [ ] **Step 2: Run and verify failure** → FAIL.

- [ ] **Step 3: Reemplazar el pipeline en `ui.py`**
  - `__init__`: `self._runner = JobRunner(root)`, `self._previews = {}`, `self._job_pdf = None`.
  - `_schedule`: debounce 150 ms; al disparar, `_refresh_preview`.
  - `_refresh_preview`: si `previews[current].fmt_hash == self._fmt_hash()` → mostrar y salir (0 ms). Si no, set status "Actualizando…" y `runner.submit(lambda: write_pdf(build_document(...), temp/area.pdf), self._on_preview)`.
  - `_on_preview(state)`: crear/reusar `PreviewCanvas` en la pestaña del área, `set_document`, guardar `PreviewState`, status con páginas.
  - `_rebuild_tabs`: reutilizar el `Frame` de cada área que sigue marcada (no recrear canvas); eliminar solo las desmarcadas y sus `PreviewState`.
  - `_print`: si no hay preview → mensaje; `askyesno("Imprimir", f"¿Imprimir {header_label(area)}? ({pages} página/s)")`; job → `print_pdf(pdf)`; estado "Área NN enviada a la impresora".
  - `_generate_all`: PDF-only; guarda en `output_dir`; recorre áreas con jobs encadenados; estado "Generando área i de N…"; el botón pasa a "Cancelar" y cancela el encadenado (`_batch_cancel`); al terminar abre la carpeta.
  - `_save_excel`: botón "Guardar Excel" (nuevo, junto a "Abrir PDF") → `write_area_xlsx(self.report, area, fmt, output_dir(...))`; estado con ruta.
  - `_open_pdf`: abre el PDF de `previews[current_area]`.
  - `_on_close`: `runner.shutdown()`, `shutil.rmtree(self.temp_dir, ignore_errors=True)`, guardar config, `root.destroy()`.
  - Eliminar `_photos`, `_pdfs`, `_render_worker`, `_paint`, `_cleanup_temp`, `_print_worker`, `_generate_worker`, `_after_generate`, `_busy` (reemplazados).

- [ ] **Step 4: Run UI tests** → PASS; corregir `test_ui_smoke.py` para la nueva API.

- [ ] **Step 5: Verificación manual rápida** `python -m pytest -q` y abrir la app con el reporte real; comprobar preview, pestañas, imprimir (cancelar diálogo), guardar Excel.

- [ ] **Step 6: Commit** `feat: integra preview, lote y impresion nativos en la UI`

---

### Task 7: Pulido de desempeño, limpieza y documentación

**Files:**
- Modify: `stocky/app.py` (imports diferidos)
- Modify: `stocky/parser.py` (streaming)
- Modify: `stocky/export.py` (bordes bajo demanda)
- Modify: `stocky/ui.py` (usar `ui_state._miles`; sin duplicado)
- Modify: `requirements.txt`, create `requirements-dev.txt`, `README.md`
- Modify: `tests/test_app.py` (el monkeypatch de `read_report` debe apuntar a `stocky.parser`)
- Modify: `docs/auditorias/2026-10-25-auditoria-stocky.md` (nota de cierre)
- Test: `tests/test_parser.py` (sin cambios de expectativa), `tests/test_export.py` (bordes)

**Interfaces:** sin nuevas.

- [ ] **Step 1: Test de arranque liviano**

```python
ROOT = Path(__file__).parents[1]

def test_app_no_importa_openpyxl_para_mostrar_uso():
    code = "import stocky.app, sys; print('openpyxl' in sys.modules)"
    salida = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT)
    assert salida.stdout.strip() == "False"
```

- [ ] **Step 2: Implementar import diferido** (`app.py`: importar `ui`/`read_report` dentro de `main` después de validar `argv`).

- [ ] **Step 3: Parser por streaming**
  - `read_report`: abrir workbook `read_only=True`, leer las primeras 60 filas para detectar formato; si es tabla, iterar `sheet.iter_rows(values_only=True)` consumiendo la hoja una vez; si es pipes, construir líneas durante la misma iteración (sin `list()` previo ni segunda pasada).
  - Mantener exactamente los mismos resultados de los tests actuales (incluidos los reales).

- [ ] **Step 4: Bordes bajo demanda en `export.py`**
  - Si `cell_border == "ninguno"` y `table_border == "ninguno"`, aplicar solo la línea inferior del encabezado y no recorrer todas las celdas.
  - Test:

```python
def test_sin_bordes_no_crea_estilos_por_celda(report_mini, monkeypatch):
    from openpyxl.worksheet.worksheet import Worksheet
    llamadas = []
    original = Worksheet.cell
    def spy(self, *a, **k):
        llamadas.append(a[:2]); return original(self, *a, **k)
    monkeypatch.setattr(Worksheet, "cell", spy)
    build_workbook(rows_for(report_mini, 9), 9, report_mini, Formato())
    assert len(llamadas) < 50          # antes: filas × columnas
```

- [ ] **Step 5: Medir y registrar**
  - Script temporal (no commitear) con el reporte real: preview área 9/28/99, PDF área 28, memoria con `tracemalloc`; anotar resultados en el informe de auditoría (sección "Cierre post-rediseño") comparando con la tabla de objetivos. Si algún objetivo no se cumple, abrir un hallazgo y no cerrar la tarea.

- [ ] **Step 6: Documentación**
  - `README.md`: qué es, requisitos (ya no Excel), cómo usar, cómo correr tests, cómo construir el exe.
  - `requirements.txt`: `fpdf2==2.8.9`; `requirements-dev.txt`: `pytest`, `pyinstaller==6.22.3`, `ruff`, `pytest-cov`.
  - Nota en el informe: Excel ya no es requisito.

- [ ] **Step 7: Suite completa + build**
  - `python -m pytest -q` → todo verde, sin tests saltados por Excel.
  - `python herramientas/construir_exe.py` → `dist/Stocky.exe` generado; abrir con el reporte real y verificar preview/PDF.
  - Commit `perf: arranque, parser y bordes; docs de la version nativa`.

---

## Verificación final (después de Task 7)

- [ ] `pytest -q` verde y sin `win32com` en `stocky/` (`grep -r win32com stocky` → 0).
- [ ] Preview área 28 ≤ 0,4 s; PDF área 28 ≤ 1,5 s; cambio de pestaña ≤ 0,05 s.
- [ ] Imprimir en la impresora real del usuario (una página y un área completa).
- [ ] Cerrar durante un lote: sin errores en consola, sin `EXCEL.EXE`, sin carpetas `stocky_*` nuevas.
- [ ] Comparación visual de áreas 9, 28 y 99 contra el PDF viejo: sin pérdida de datos.
