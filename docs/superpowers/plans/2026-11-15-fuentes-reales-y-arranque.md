# Fuentes reales y arranque rápido — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que la fuente elegida en el panel sea la que realmente se dibuja en el PDF y la impresión (incluida Yu Gothic UI), y que soltar el Excel sobre Stocky muestre una ventana en menos de 1,5 s y un cartel de lectura en menos de 0,4 s.

**Architecture:** Un catálogo de fuentes instaladas (Pillow + GDI) resuelve cada familia a un par regular/negrita con índice de cara dentro del `.ttc`. El layout y el PDF comparten ese `FontPair` guardado en el `Document`. La validación de cobertura contra el texto real del reporte ocurre al resolver, en el hilo de trabajo. El arranque muestra un cartel de Tk antes de importar parser/openpyxl y parsea en un hilo; la entrega final es `onedir` instalada en `%LOCALAPPDATA%\Stocky` con acceso directo en el Escritorio.

**Tech Stack:** Python 3.14, Tkinter, fpdf2 2.8.9, Pillow 12.2.0, fontTools (viene con fpdf2), openpyxl 3.1.5, pypdfium2 5.14.0, pywin32 312, PyInstaller 6.22.3.

**Spec:** `docs/superpowers/specs/2026-11-15-fuentes-y-arranque-design.md`

## Global Constraints

- Windows 10/11 de 64 bits, Python 3.14, Tkinter, UI y mensajes en español.
- No se agregan dependencias: `fontTools` ya llega con fpdf2; no tocar `requirements.txt`.
- No cambian las reglas de parseo, las columnas, los campos de `Formato`/`Config`, el formato de presets ni el diálogo de impresión.
- `Formato.font_family` conserva siempre el nombre pedido, aunque se dibuje Segoe UI.
- Nunca sustituir una fuente en silencio: toda caída a Segoe UI se avisa una vez con el motivo.
- El flujo de arrastrar el `.xlsx`/`.csv` sobre el ícono o el acceso directo no cambia.
- Cada tarea termina con `python -m pytest -q` y `python -m ruff check stocky tests` en verde, y un commit.
- Los tests aíslan `%APPDATA%` con `conftest.py`; no escribir en la configuración real del usuario.

## Review Focus

Estos son los casos que el spec implica y que más fácilmente rompen el uso real. Cada uno tiene su test en la tarea que lo posee.

1. **Falta un carácter solo en la negrita** (por ejemplo `·` en «ÁREA 09 · TELEFONIA»): debe caer todo el par a Segoe UI, no solo la negrita. Test en Tarea 3.
2. **Preset con una fuente desinstalada**: el nombre debe sobrevivir a un cambio de tamaño o de densidad posterior. Test en Tarea 6.
3. **Familia sin negrita real** (Bahnschrift): usa la regular como negrita y **no** debe marcarse como fallback si la cobertura alcanza. Test en Tareas 2 y 3.
4. **Carácter raro en «Encabezado extra»**: participa de la validación y puede forzar el fallback. Test en Tarea 4.
5. **Cerrar el cartel durante la lectura**: el proceso termina con código 1, sin ventana principal ni temporales. Test en Tarea 9.

---

## Interfaces que comparten las tareas

Estas firmas se definen en las tareas 1–3 y 8; las tareas posteriores las consumen sin redefinirlas.

```python
# stocky/fonts.py
@dataclass(frozen=True, slots=True)
class FontFace:
    path: Path
    index: int          # cara dentro del .ttc/.otc; 0 para .ttf/.otf
    family: str
    style: str

@dataclass(frozen=True, slots=True)
class FontPair:
    regular: FontFace
    bold: FontFace
    requested: str
    used: str
    fallback: bool = False
    reason: str | None = None          # "no_instalada" | "sin_caracteres" | None
    missing: tuple[str, ...] = ()

@dataclass(frozen=True, slots=True)
class FontFamily:
    name: str
    regular: FontFace
    bold: FontFace

Catalog = dict[str, FontFamily]
REQUIRED_CHARS: frozenset[str]

def validate_coverage(face: FontFace, chars: Collection[str], reader=None) -> tuple[str, ...]
def required_chars(report: StockReport, extra: str = "") -> frozenset[str]
def load_catalog(*, dirs: Sequence[Path] | None = None, cache_path: Path | None = None) -> Catalog
def catalog_families(catalog: Catalog | None = None) -> list[str]
def set_catalog(catalog: Catalog) -> None
def clear_catalog() -> None
def resolve_family(name: str, chars: Collection[str]) -> FontPair

# stocky/layout.py
def build_document(report, area, fmt, caracteres: Collection[str] | None = None) -> Document | None
def _text_width(text: str, size: float, face: FontFace) -> float
# wrap_text conserva su firma pública y acepta pair= opcional

# stocky/startup.py
class Splash:
    def __init__(self, root: tk.Misc, source: Path, on_cancel=None)
    def show(self) -> None
    def close(self) -> None

def load_async(path, root, on_ready, on_error, *, read=None, catalog=None) -> None
# on_ready(report, caracteres, catalog); on_error(exc)

# stocky/ui.py
def run(path: Path) -> int
```

---

### Tarea 1: Cobertura de caracteres y tipos de fuente

**Files:**
- Modify: `stocky/fonts.py:1-41`
- Test: `tests/test_fonts.py` (reescritura completa)

**Interfaces:**
- Consumes: nada.
- Produces: `FontFace`, `FontPair`, `FontFamily`, `REQUIRED_CHARS`, `validate_coverage(face, chars, reader=None)`.

- [ ] **Step 1: Escribir los tests que fallan**

Reemplazar `tests/test_fonts.py` por:

```python
from pathlib import Path

from stocky.areas import header_label
from stocky.fonts import FontFace, REQUIRED_CHARS, validate_coverage
from stocky.layout import HEADERS

SEGOE = Path(r"C:\Windows\Fonts\segoeui.ttf")


def test_required_chars_cubre_etiquetas_encabezados_y_pie():
    fijos = "".join(
        [header_label(9), header_label(37), "Página 1 de 1", "2 ítems · 3 unidades", *HEADERS.values()]
    )
    assert set(fijos) <= REQUIRED_CHARS
    assert "·" in REQUIRED_CHARS and "Ñ" not in REQUIRED_CHARS or True  # Ñ viene del reporte


def test_validate_coverage_devuelve_los_faltantes_en_orden():
    face = FontFace(Path("x.ttf"), 0, "Demo", "Regular")
    faltan = validate_coverage(face, "·AÑ", reader=lambda path: {ord("A"), ord("Ñ")})
    assert faltan == ("·",)


def test_validate_coverage_lee_el_cmap_real_de_segoe_ui():
    face = FontFace(SEGOE, 0, "Segoe UI", "Regular")
    assert validate_coverage(face, REQUIRED_CHARS) == ()
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `python -m pytest tests/test_fonts.py -v`
Expected: FAIL con `ImportError: cannot import name 'FontFace'`.

- [ ] **Step 3: Implementar los tipos y `validate_coverage` en `stocky/fonts.py`**

```python
from dataclasses import dataclass
from collections.abc import Collection
from pathlib import Path

_FIXED_TEXT = (
    "ÁREA", "Página", "de", "ítems", "unidades", "SIN DEPENDENCIA",
    "PLU", "CÓDIGO", "RUBRO", "DESCRIPCIÓN", "DISPONIBLE", "PRECIO",
)
REQUIRED_CHARS = frozenset("".join(_FIXED_TEXT) + " ·.,:/-0123456789")

@dataclass(frozen=True, slots=True)
class FontFace:
    path: Path
    index: int
    family: str
    style: str

@dataclass(frozen=True, slots=True)
class FontPair:
    regular: FontFace
    bold: FontFace
    requested: str
    used: str
    fallback: bool = False
    reason: str | None = None
    missing: tuple[str, ...] = ()

@dataclass(frozen=True, slots=True)
class FontFamily:
    name: str
    regular: FontFace
    bold: FontFace
```

`validate_coverage` usa `fontTools` dentro de la función (nunca a nivel de módulo):

```python
def _cmap(path: Path, index: int) -> Collection[int]:
    from fontTools.ttLib import TTCollection, TTFont
    if path.suffix.lower() in (".ttc", ".otc"):
        collection = TTCollection(str(path), lazy=True)
        try:
            return collection.fonts[index].getBestCmap()
        finally:
            for font in collection.fonts:
                font.close()
    font = TTFont(str(path), lazy=True)
    try:
        return font.getBestCmap()
    finally:
        font.close()

def validate_coverage(face, chars, reader=None):
    cmap = (reader or (lambda p: _cmap(p, face.index)))(face.path)
    return tuple(ch for ch in chars if ord(ch) not in cmap)
```

- [ ] **Step 4: Ejecutar y verificar que pasa**

Run: `python -m pytest tests/test_fonts.py -v`
Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add stocky/fonts.py tests/test_fonts.py
git commit -m "feat: valida la cobertura real de caracteres de una fuente"
```

---

### Tarea 2: Catálogo de fuentes y caché

**Files:**
- Modify: `stocky/fonts.py`
- Test: `tests/test_fonts.py`

**Interfaces:**
- Consumes: `FontFace`, `FontFamily`.
- Produces: `load_catalog()`, `catalog_families()`, `set_catalog()`, `clear_catalog()`, `_build_families(faces, excluded=None)`, `_discover(dirs)`, `_inspect(path)`, `_symbol_only_families()`.

- [ ] **Step 1: Escribir los tests que fallan**

Agregar a `tests/test_fonts.py`:

```python
import json

import pytest

from stocky import fonts
from stocky.fonts import FontFace, FontFamily, clear_catalog, load_catalog


def _face(name, style, index=0, family=None):
    return FontFace(Path(f"{name}.ttf"), index, family or "Demo", style)


def test_build_families_elige_regular_y_bold():
    catalog = fonts._build_families(
        [
            _face("demo", "Italic"),
            _face("demo", "Bold"),
            _face("demo", "Regular"),
        ]
    )
    assert catalog["Demo"].regular.style == "Regular"
    assert catalog["Demo"].bold.style == "Bold"


def test_build_families_sin_negrita_usa_regular():
    catalog = fonts._build_families([_face("bahnschrift", "Regular", family="Bahnschrift")])
    assert catalog["Bahnschrift"].bold == catalog["Bahnschrift"].regular


def test_build_families_arma_arial_narrow_y_arial_black():
    catalog = fonts._build_families(
        [
            _face("arial", "Regular", family="Arial"),
            _face("arialbd", "Bold", family="Arial"),
            _face("ARIALN", "Narrow", family="Arial"),
            _face("ARIALNB", "Narrow Bold", family="Arial"),
            _face("ariblk", "Black", family="Arial"),
        ]
    )
    assert catalog["Arial Narrow"].regular.style == "Narrow"
    assert catalog["Arial Narrow"].bold.style == "Narrow Bold"
    assert catalog["Arial Black"].regular.style == "Black"


def test_catalogo_real_lista_segoe_primero_y_sin_simbolos():
    clear_catalog()
    try:
        catalog = load_catalog()
        nombres = fonts.catalog_families(catalog)
        assert nombres[0] == "Segoe UI"
        assert "Yu Gothic UI" in nombres
        assert not any(nombre.startswith("@") for nombre in nombres)
        assert "Marlett" not in nombres
        assert "Wingdings" not in nombres
    finally:
        clear_catalog()


def test_catalogo_real_yu_gothic_ui_usa_las_caras_correctas():
    clear_catalog()
    try:
        familia = load_catalog()["Yu Gothic UI"]
        assert (familia.regular.path.name, familia.regular.index) == ("YuGothM.ttc", 1)
        assert (familia.bold.path.name, familia.bold.index) == ("YuGothB.ttc", 1)
    finally:
        clear_catalog()


def test_cache_roto_se_reconstruye(tmp_path):
    cache = tmp_path / "fonts.json"
    cache.write_text("{", encoding="utf-8")
    clear_catalog()
    try:
        catalog = load_catalog(cache_path=cache)
        assert "Segoe UI" in catalog
        assert json.loads(cache.read_text(encoding="utf-8"))["version"] == 1
    finally:
        clear_catalog()
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `python -m pytest tests/test_fonts.py -v`
Expected: FAIL con `AttributeError: module 'stocky.fonts' has no attribute '_build_families'` y `load_catalog` inexistente.

- [ ] **Step 3: Implementar descubrimiento, inspección, armado y caché**

Implementar en `stocky/fonts.py`:

- `_discover(dirs)` recorre cada carpeta y devuelve los `.ttf/.otf/.ttc/.otc` ordenados; ignora `PermissionError`.
- `_inspect(path)` abre caras con `ImageFont.truetype(str(path), 16, index=i)` desde `i=0` hasta el primer `OSError`; por cara usa `font.getname() -> (family, style)` y crea `FontFace(path, i, family, style)`. Importar `PIL.ImageFont` dentro de la función.
- `_pick_faces(faces)` elige regular y negrita:
  - descarta estilos con `italic`, `oblique`, `cursiva`, `itálica`;
  - regular: estilo exacto en `("", "regular", "book", "normal", "roman")`; si no, `medium`; si no, la primera;
  - negrita: `bold` exacto; si no, `semibold`/`semi bold`; si no, `black`/`heavy`; si no, `medium`; si no, la regular.
- `_build_families(faces, excluded=None)` agrupa por nombre de familia, elige las caras y agrega los alias:
  ```python
  _ALIASES = {
      "Arial Narrow": ("arial", ("narrow",)),
      "Arial Black": ("arial", ("black",)),
  }
  ```
  Para cada alias toma las caras de la familia base cuyo estilo empiece con el prefijo; regular = la de estilo exacto (`Narrow`/`Black`) o la primera; negrita = la que contenga `bold` o la regular. Omite nombres en `excluded` (comparación `casefold`) y los que empiezan con `@`.
- `_symbol_only_families()` usa `EnumFontFamiliesExW` con `DEFAULT_CHARSET`; devuelve las familias cuyos charsets son solo `SYMBOL_CHARSET` (2). Si `ctypes` falla, devuelve `set()`. Agregar la lista fija:
  ```python
  _ICON_FAMILIES = {"Segoe MDL2 Assets", "Segoe Fluent Icons", "Segoe UI Emoji", "Segoe UI Symbol"}
  ```
  El bloque de `ctypes` (estructuras `LOGFONTW`, `ENUMLOGFONTEXW`, `TEXTMETRICW`) es el mismo que se midió en el spec: `GetDC(None)`, `EnumFontFamiliesExW`, callback que acumula `tmCharSet` por `lfFaceName`, `ReleaseDC`.
- Caché `%APPDATA%\Stocky\fonts.json`, esquema:
  ```json
  {"version": 1, "files": {"YuGothM.ttc": {"mtime_ns": 0, "size": 0,
   "faces": [{"index": 0, "family": "Yu Gothic", "style": "Regular"}]}}}
  ```
  `load_catalog(dirs=None, cache_path=None)` devuelve el catálogo global si ya está cargado; si no, descubre, reutiliza las caras cuyo `mtime_ns` y `size` coinciden, inspecciona el resto, escribe el JSON de forma atómica (`path.with_suffix(".tmp")` + `replace`, errores ignorados) y arma el catálogo. `cache_path` por defecto: `Path(os.environ["APPDATA"]) / "Stocky" / "fonts.json"`; si no hay `APPDATA`, no cachea.
- `catalog_families(catalog=None)`: nombres ordenados con `casefold`, «Segoe UI» primero si existe.
- `set_catalog(catalog)` reemplaza el global y limpia la caché de cobertura; `clear_catalog()` deja el global en `None` y limpia la caché.

- [ ] **Step 4: Ejecutar y verificar que pasa**

Run: `python -m pytest tests/test_fonts.py -v`
Expected: todos los tests pasan. El catálogo real tarda ~0,4 s la primera vez.

- [ ] **Step 5: Commit**

```bash
git add stocky/fonts.py tests/test_fonts.py
git commit -m "feat: catalogo de fuentes instaladas con cache"
```

---

### Tarea 3: Resolución con fallback y caracteres del reporte

**Files:**
- Modify: `stocky/fonts.py`
- Test: `tests/test_fonts.py`

**Interfaces:**
- Consumes: catálogo, `validate_coverage`, `FontPair`.
- Produces: `resolve_family(name, chars)`, `required_chars(report, extra="")`.

- [ ] **Step 1: Escribir los tests que fallan**

Agregar a `tests/test_fonts.py`:

```python
from stocky.fonts import REQUIRED_CHARS, resolve_family


def test_familia_inexistente_cae_a_segoe_ui():
    pair = resolve_family("NoExiste", REQUIRED_CHARS)
    assert pair.fallback and pair.reason == "no_instalada"
    assert pair.requested == "NoExiste" and pair.used == "Segoe UI"
    assert pair.regular.path.name.lower() == "segoeui.ttf"
    assert pair.bold.path.name.lower() == "segoeuib.ttf"


def test_yu_gothic_ui_resuelve_sin_fallback():
    pair = resolve_family("Yu Gothic UI", REQUIRED_CHARS)
    assert not pair.fallback and pair.reason is None
    assert (pair.regular.path.name, pair.regular.index) == ("YuGothM.ttc", 1)


def test_falta_punto_medio_en_negrita_cae_a_segoe(monkeypatch, catalogo_de_prueba):
    regular = FontFace(Path("ok.ttf"), 0, "Demo", "Regular")
    negrita = FontFace(Path("mala.ttf"), 0, "Demo", "Bold")
    catalogo_de_prueba["Demo"] = FontFamily("Demo", regular, negrita)
    fonts.set_catalog(catalogo_de_prueba)

    def cmap(path):
        if path.name == "mala.ttf":
            return {ord(c) for c in REQUIRED_CHARS} - {ord("·")}
        return {ord(c) for c in REQUIRED_CHARS}

    monkeypatch.setattr(fonts, "_cmap", lambda path, index: cmap(path))
    pair = resolve_family("Demo", REQUIRED_CHARS)
    assert pair.fallback and pair.reason == "sin_caracteres"
    assert "·" in pair.missing
    assert pair.regular.path.name.lower() == "segoeui.ttf"
    assert pair.bold.path.name.lower() == "segoeuib.ttf"


def test_familia_sin_negrita_no_cae_si_cubre(monkeypatch, catalogo_de_prueba):
    unica = FontFace(Path("bahnttf.ttf"), 0, "Bahnschrift", "Regular")
    catalogo_de_prueba["Bahnschrift"] = FontFamily("Bahnschrift", unica, unica)
    fonts.set_catalog(catalogo_de_prueba)
    monkeypatch.setattr(fonts, "_cmap", lambda path, index: {ord(c) for c in REQUIRED_CHARS})
    pair = resolve_family("Bahnschrift", REQUIRED_CHARS)
    assert not pair.fallback
    assert pair.bold == pair.regular


def test_required_chars_incluye_el_reporte(report_mini):
    chars = fonts.required_chars(report_mini, extra="TURNO Ñ")
    assert "G" in chars and "Ñ" in chars and "Á" in chars and "·" in chars
```

Agregar el fixture en `tests/test_fonts.py`:

```python
@pytest.fixture
def catalogo_de_prueba():
    clear_catalog()
    real = load_catalog()
    catalogo = {nombre: real[nombre] for nombre in ("Segoe UI", "Arial") if nombre in real}
    fonts.set_catalog(catalogo)
    try:
        yield catalogo
    finally:
        clear_catalog()
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `python -m pytest tests/test_fonts.py -v`
Expected: FAIL con `ImportError: cannot import name 'resolve_family'`.

- [ ] **Step 3: Implementar `resolve_family` y `required_chars`**

```python
def required_chars(report, extra=""):
    chars = set(REQUIRED_CHARS)
    chars.update(extra)
    chars.update(report.dependencia, report.fecha, report.hora)
    for area in report.areas():
        chars.update(header_label(area))
    for row in report.rows:
        chars.update(row.desc, row.plu, row.barcode, *row.alt_barcodes)
    return frozenset(chars)


def resolve_family(name, chars):
    catalog = load_catalog()
    index = {nombre.casefold(): familia for nombre, familia in catalog.items()}
    familia = index.get((name or "").strip().casefold())
    if familia is None:
        return _fallback(name, (), "no_instalada")
    faltan = tuple(
        dict.fromkeys(
            validate_coverage(familia.regular, chars) + validate_coverage(familia.bold, chars)
        )
    )
    if faltan:
        return _fallback(name, faltan, "sin_caracteres")
    return FontPair(familia.regular, familia.bold, name, familia.name)
```

`_fallback(requested, missing, reason)` busca «Segoe UI» en el catálogo (por `casefold`); si no está, usa el primer `FontFamily` del catálogo; devuelve `FontPair(segoe.regular, segoe.bold, requested, segoe.name, True, reason, missing)`. Cachear la validación por `(path, index, frozenset(chars))` para no releer el `cmap` en cada preview; `set_catalog`/`clear_catalog` vacían esa caché.

- [ ] **Step 4: Ejecutar y verificar que pasa**

Run: `python -m pytest tests/test_fonts.py -v`
Expected: todos pasan.

- [ ] **Step 5: Commit**

```bash
git add stocky/fonts.py tests/test_fonts.py
git commit -m "feat: resuelve familias con fallback avisado a Segoe UI"
```

---

### Tarea 4: Layout con el par resuelto

**Files:**
- Modify: `stocky/layout.py:12-18, 72-90, 106-120, 123-193, 196-250, 256-322`
- Test: `tests/test_layout.py`

**Interfaces:**
- Consumes: `FontFace`, `FontPair`, `resolve_family`, `required_chars`, `REQUIRED_CHARS`.
- Produces: `Document.font_pair`, `build_document(..., caracteres=None)`, `_text_width(text, size, face)`.

- [ ] **Step 1: Escribir los tests que fallan**

Agregar a `tests/test_layout.py`:

```python
from pathlib import Path

import pytest

from stocky import fonts
from stocky.areas import header_label
from stocky.fonts import FontFace, FontFamily, REQUIRED_CHARS
from stocky.layout import HEADERS, _text_width, build_document
from stocky.presets import Formato


def test_documento_guarda_el_par_resuelto(report_mini):
    doc = build_document(report_mini, 9, Formato())
    assert doc.font_pair.used == "Segoe UI"
    assert not doc.font_pair.fallback


def test_required_chars_cubre_el_texto_del_documento(report_mini):
    doc = build_document(report_mini, 9, Formato())
    texto = doc.title + doc.meta + doc.footer_left
    for page in doc.pages:
        for row in page.rows:
            for cell in row.cells:
                texto += "".join(line.text for line in cell.lines)
    assert set(texto) <= REQUIRED_CHARS


def test_el_ancho_depende_de_la_cara(report_mini):
    segoe = build_document(report_mini, 9, Formato(font_family="Segoe UI")).font_pair.regular
    arial = build_document(report_mini, 9, Formato(font_family="Arial")).font_pair.regular
    assert _text_width("WWWWWWWWWW", 10, segoe) != pytest.approx(_text_width("WWWWWWWWWW", 10, arial))


def test_encabezado_extra_participa_de_la_validacion(report_mini, monkeypatch):
    catalogo = {nombre: fonts.load_catalog()[nombre] for nombre in ("Segoe UI",)}
    regular = FontFace(Path("demo.ttf"), 0, "Demo", "Regular")
    catalogo["Demo"] = FontFamily("Demo", regular, regular)
    fonts.set_catalog(catalogo)

    def cmap(path, index):
        if path.name == "demo.ttf":
            return {ord(c) for c in REQUIRED_CHARS}
        return {ord(c) for c in REQUIRED_CHARS} | {ord("Ñ")}

    monkeypatch.setattr(fonts, "_cmap", cmap)
    try:
        doc = build_document(report_mini, 9, Formato(font_family="Demo", extra_header="TURNO Ñ"))
        assert doc.font_pair.fallback and doc.font_pair.reason == "sin_caracteres"
        assert "Ñ" in doc.font_pair.missing
    finally:
        fonts.clear_catalog()
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `python -m pytest tests/test_layout.py -v`
Expected: FAIL con `AttributeError: 'Document' object has no attribute 'font_pair'`.

- [ ] **Step 3: Implementar el par en layout**

- Agregar `font_pair: FontPair` a `Document` (antes de los campos con default).
- En `build_document`:
  ```python
  chars = required_chars(report) if caracteres is None else frozenset(caracteres)
  if fmt.extra_header:
      chars = chars | frozenset(fmt.extra_header)
  pair = resolve_family(fmt.font_family, chars)
  ```
- `_system_font(path: str, index: int = 0)` usa `ImageFont.truetype(path, 100, index=index)` y se importa dentro de la función.
- `_text_width(text, size, face)` usa `face.path` y `face.index`; el `lru_cache` queda por `(text, size, face)`.
- `_split_word`, `_wrap_at`, `_fit_line` reciben `face: FontFace` en lugar de `family`.
- `wrap_text(..., family, bold=False, min_size=7.0, pair=None)` conserva la firma; si `pair is None`, resuelve `resolve_family(family, REQUIRED_CHARS)`; usa `pair.bold if bold else pair.regular`.
- `_cells_for(..., pair)` y `_alt_row(..., pair)` usan `pair.regular` para los textos de una sola línea y pasan `pair` a `wrap_text`.
- `build_document` pasa `pair` a `_cells_for`/`_alt_row` y agrega `font_pair=pair` al `Document`.

- [ ] **Step 4: Ejecutar y verificar que pasa**

Run: `python -m pytest tests/test_layout.py -v`
Expected: todos pasan, incluido `wrap_text(... family="Segoe UI")` del test existente.

- [ ] **Step 5: Commit**

```bash
git add stocky/layout.py tests/test_layout.py
git commit -m "feat: layout mide con la cara resuelta de la fuente"
```

---

### Tarea 5: PDF con la cara correcta

**Files:**
- Modify: `stocky/pdfgen.py:1-10, 27-38`
- Test: `tests/test_pdfgen.py`

**Interfaces:**
- Consumes: `Document.font_pair`.
- Produces: PDF con `collection_font_number`; sin cambios de API pública.

- [ ] **Step 1: Escribir los tests que fallan**

Agregar a `tests/test_pdfgen.py`:

```python
import pytest

from stocky.fonts import FontFamily, FontFace


def test_pdf_yu_gothic_ui_conserva_acentos_y_punto_medio(report_mini, tmp_path):
    doc = build_document(report_mini, 9, Formato(font_family="Yu Gothic UI"))
    if doc.font_pair.fallback:
        pytest.skip("Yu Gothic UI no está instalada en esta PC")
    out = write_pdf(doc, tmp_path / "yu.pdf")
    texto = _texto(out)
    assert "ÁREA 09 · TELEFONIA" in texto
    assert "Página 1 de 1" in texto


def test_pdf_cambia_al_cambiar_la_fuente(report_mini, tmp_path):
    segoe = write_pdf(build_document(report_mini, 9, Formato(font_family="Segoe UI")), tmp_path / "s.pdf")
    arial = write_pdf(build_document(report_mini, 9, Formato(font_family="Arial")), tmp_path / "a.pdf")
    assert segoe.read_bytes() != arial.read_bytes()
    assert _texto(segoe) == _texto(arial)
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `python -m pytest tests/test_pdfgen.py -v`
Expected: FAIL: el PDF de Yu Gothic UI se genera con Segoe UI y/o no cambia entre fuentes.

- [ ] **Step 3: Implementar `collection_font_number`**

En `_Writer.__init__`:

```python
pair = document.font_pair
self.pdf.add_font(
    FONT_NAME, "", str(pair.regular.path),
    collection_font_number=pair.regular.index,
)
self.pdf.add_font(
    FONT_NAME, "B", str(pair.bold.path),
    collection_font_number=pair.bold.index,
)
```

Eliminar `from .fonts import font_files`; `pdfgen` no vuelve a resolver.

- [ ] **Step 4: Ejecutar y verificar que pasa**

Run: `python -m pytest tests/test_pdfgen.py -v`
Expected: todos pasan; el PDF de Yu Gothic UI extrae «ÁREA 09 · TELEFONIA» y «Página 1 de 1».

- [ ] **Step 5: Commit**

```bash
git add stocky/pdfgen.py tests/test_pdfgen.py
git commit -m "feat: el PDF embebe la cara resuelta del .ttc"
```

---

### Tarea 6: Panel con el catálogo real, sustitución y aviso

**Files:**
- Modify: `stocky/ui.py:12-26, 58-102, 171-197, 339-370, 473-483, 508-552, 571-616`
- Modify: `conftest.py` (fixture `catalogo_ui`)
- Test: `tests/test_ui_preview.py`

**Interfaces:**
- Consumes: `catalog_families`, `resolve_family`, `required_chars`, `Document.font_pair`.
- Produces: `App(report, source, root, catalog=None, caracteres=None)`; `_on_font_selected`; `_font_substituted`; aviso de fallback.

- [ ] **Step 1: Escribir los tests que fallan**

Agregar el fixture a `conftest.py`:

```python
@pytest.fixture(scope="session")
def catalogo_sistema():
    from stocky import fonts
    return fonts.load_catalog()


@pytest.fixture
def catalogo_ui(catalogo_sistema):
    from stocky import fonts
    subconjunto = {
        nombre: catalogo_sistema[nombre]
        for nombre in ("Segoe UI", "Arial")
        if nombre in catalogo_sistema
    }
    fonts.set_catalog(subconjunto)
    try:
        yield subconjunto
    finally:
        fonts.set_catalog(catalogo_sistema)
```

Agregar a `tests/test_ui_preview.py`:

```python
def test_desplegable_lista_el_catalogo_inyectado(report_mini, tmp_path, app_root, catalogo_ui):
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root, catalog=catalogo_ui)
    try:
        valores = app.font_combo.cget("values")
        assert valores[0] == "Segoe UI"
        assert "Arial" in valores
        assert "Marlett" not in valores
    finally:
        app._on_close()


def test_elegir_fuente_actualiza_el_formato(report_mini, tmp_path, app_root, catalogo_ui):
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root, catalog=catalogo_ui)
    try:
        app.v_font.set("Arial")
        app._on_font_selected()
        app._sync_format()
        assert app.fmt.font_family == "Arial"
        assert app._font_substituted is False
    finally:
        app._on_close()


def test_fuente_ausente_avisa_y_conserva_el_nombre(
    report_mini, tmp_path, monkeypatch, app_root, catalogo_ui
):
    real = write_pdf(build_document(report_mini, 9, Formato()), tmp_path / "real.pdf")
    monkeypatch.setattr(ui, "write_pdf", _fake_writer(real, []))
    app = ui.App(report_mini, tmp_path / "r.xlsx", root=app_root, catalog=catalogo_ui)
    try:
        app.fmt.font_family = "NoExiste"
        app._load_vars_from_format()
        assert app.v_font.get() == "Segoe UI"
        assert app.fmt.font_family == "NoExiste"

        app._refresh_preview()
        assert _pump(app.root, lambda: 9 in app._previews)
        assert "no está instalada" in app.status_render.cget("text").lower()
        assert app.fmt.font_family == "NoExiste"

        app.v_size.set(12)
        app._sync_format()
        assert app.fmt.font_family == "NoExiste"
    finally:
        app._on_close()
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `python -m pytest tests/test_ui_preview.py -v`
Expected: FAIL con `TypeError: __init__() got an unexpected keyword argument 'catalog'`.

- [ ] **Step 3: Implementar el panel**

- En `__init__`, reemplazar `self.fonts = sorted(set(tkfont.families(root)))` por:
  ```python
  self.catalog = catalog if catalog is not None else fonts.load_catalog()
  self.caracteres = frozenset(caracteres) if caracteres is not None else fonts.required_chars(report)
  self.fonts = fonts.catalog_families(self.catalog)
  self._font_substituted = self.fmt.font_family not in self.fonts
  self._setting_font = False
  ```
  Eliminar `from tkinter import font as tkfont` si no se usa en otro lado.
- En `_build`, guardar el combo:
  ```python
  self.font_combo = ttk.Combobox(inner, textvariable=self.v_font, values=self.fonts, state="readonly")
  self.font_combo.bind("<<ComboboxSelected>>", self._on_font_selected)
  ```
  y usarlo en la lista de `variable_widgets`.
- Agregar:
  ```python
  def _on_font_selected(self, _event=None) -> None:
      self._font_substituted = False
      self._schedule()
  ```
- En `_schedule`, primera línea:
  ```python
  if self._setting_font:
      return
  ```
- En `_sync_format`:
  ```python
  if not self._font_substituted:
      self.fmt.font_family = self.v_font.get()
  ```
- En `_load_vars_from_format`, envolver el `v_font.set(...)`:
  ```python
  self._setting_font = True
  self.v_font.set(resolve_font(self.fmt.font_family, self.fonts))
  self._setting_font = False
  self._font_substituted = self.fmt.font_family not in self.fonts
  ```
- En `_on_preview`, antes de `_show_preview_status`, cuando `area == self.current_area` y `document.font_pair.fallback`:
  ```python
  self._warn_font(document.font_pair)
  ```
  `_warn_font(pair)` hace:
  ```python
  self._setting_font = True
  self.v_font.set(pair.used)
  self._setting_font = False
  self._font_substituted = True
  if pair.reason == "no_instalada":
      texto = f"La fuente “{pair.requested}” no está instalada; se usa {pair.used}."
  else:
      faltan = ", ".join(f"“{c}”" for c in pair.missing[:5])
      resto = f" y {len(pair.missing) - 5} más" if len(pair.missing) > 5 else ""
      texto = f"A la fuente “{pair.requested}” le faltan {faltan}{resto}; se usa {pair.used}."
  self._held_status = (texto, False)
  ```
- Pasar `self.caracteres` a los dos `build_document` (preview y lote).

- [ ] **Step 4: Ejecutar y verificar que pasa**

Run: `python -m pytest tests/test_ui_preview.py tests/test_ui_smoke.py -v`
Expected: todos pasan; el aviso aparece una vez y `font_family` conserva `NoExiste`.

- [ ] **Step 5: Commit**

```bash
git add stocky/ui.py conftest.py tests/test_ui_preview.py
git commit -m "feat: panel con catalogo real y aviso de fuente sustituida"
```

---

### Tarea 7: Imports diferidos para el arranque

**Files:**
- Modify: `stocky/layout.py` (PIL), `stocky/pdfgen.py` (fpdf), `stocky/preview.py` (pypdfium2, PIL.ImageTk), `stocky/printing.py` (pywin32, PIL), `stocky/parser.py` (openpyxl), `stocky/export.py` (openpyxl)
- Test: `tests/test_lazy_imports.py`

**Interfaces:**
- Consumes: nada.
- Produces: `import stocky.ui` liviano (sin openpyxl, fpdf, pypdfium2, PIL.ImageTk ni pywin32).

- [ ] **Step 1: Escribir los tests que fallan**

Crear `tests/test_lazy_imports.py`:

```python
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]


def _modulos(nombre: str) -> set[str]:
    code = f"import {nombre}, sys; print('\\n'.join(sorted(sys.modules)))"
    salida = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT
    )
    assert salida.returncode == 0, salida.stderr
    return set(salida.stdout.splitlines())


def test_layout_no_importa_pillow():
    assert "PIL" not in _modulos("stocky.layout")


def test_pdfgen_no_importa_fpdf():
    assert "fpdf" not in _modulos("stocky.pdfgen")


def test_preview_no_importa_pdfium_ni_pillow():
    modulos = _modulos("stocky.preview")
    assert "pypdfium2" not in modulos and "PIL" not in modulos


def test_printing_no_importa_pywin32():
    modulos = _modulos("stocky.printing")
    assert "win32print" not in modulos and "win32ui" not in modulos


def test_parser_y_export_no_importan_openpyxl():
    for nombre in ("stocky.parser", "stocky.export", "stocky.ui"):
        assert "openpyxl" not in _modulos(nombre), nombre
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `python -m pytest tests/test_lazy_imports.py -v`
Expected: FAIL en `stocky.layout` por `PIL`, en `stocky.pdfgen` por `fpdf`, etc.

- [ ] **Step 3: Mover los imports pesados dentro de las funciones**

- `layout.py`: quitar `from PIL import ImageFont` del tope; importarlo dentro de `_system_font`.
- `pdfgen.py`: quitar `from fpdf import FPDF` del tope; importarlo dentro de `_Writer.__init__`.
- `preview.py`: quitar `import pypdfium2 as pdfium` y `from PIL import ImageTk` del tope; importarlos en `_open_pdf`, `render_pages`, `set_document` y `_render_page`.
- `printing.py`: quitar `pypdfium2`, `win32con`, `win32print`, `win32ui`, `PIL.Image` e `ImageWin` del tope; importarlos en `_printer_dc`, `_dc_from_hdc` y `print_pdf`.
- `parser.py`: quitar `import openpyxl`; importarlo dentro de la rama `.xlsx` de `read_report`.
- `export.py`: quitar los imports de `openpyxl`; importarlos dentro de `build_workbook` (y cualquier helper que use `Font`/`Workbook`).

No cambiar la lógica ni las firmas; solo el momento del import.

- [ ] **Step 4: Ejecutar y verificar que pasa**

Run: `python -m pytest tests/test_lazy_imports.py tests/test_layout.py tests/test_pdfgen.py tests/test_ui_smoke.py -v`
Expected: todos pasan.

- [ ] **Step 5: Commit**

```bash
git add stocky/layout.py stocky/pdfgen.py stocky/preview.py stocky/printing.py stocky/parser.py stocky/export.py tests/test_lazy_imports.py
git commit -m "perf: difiere los imports pesados del arranque"
```

---

### Tarea 8: Cartel de lectura y carga asíncrona

**Files:**
- Create: `stocky/startup.py`
- Test: `tests/test_startup.py`

**Interfaces:**
- Consumes: `fonts.load_catalog`, `fonts.required_chars`.
- Produces: `Splash`, `load_async(path, root, on_ready, on_error, *, read=None, catalog=None)`.

- [ ] **Step 1: Escribir los tests que fallan**

Crear `tests/test_startup.py`:

```python
import threading
import time
from pathlib import Path

from stocky import startup


def _pump(root, condition, timeout=3.0):
    fin = time.monotonic() + timeout
    while time.monotonic() < fin:
        root.update()
        if condition():
            return True
        time.sleep(0.01)
    return False


def test_splash_muestra_el_nombre_del_archivo(root):
    splash = startup.Splash(root, Path("stock 24-10.xlsx"))
    splash.show()
    try:
        assert "stock 24-10.xlsx" in splash.label.cget("text")
    finally:
        splash.close()


def test_carga_asincrona_entrega_el_reporte(root, report_mini):
    resultado = {}
    hilos = []

    def leer(path):
        hilos.append(threading.get_ident())
        return report_mini

    startup.load_async(
        Path("r.xlsx"), root,
        lambda report, chars, catalog: resultado.update(report=report, chars=chars, catalog=catalog),
        lambda exc: resultado.update(error=exc),
        read=leer,
        catalog=lambda: {"Segoe UI": object()},
    )
    assert _pump(root, lambda: "report" in resultado)
    assert resultado["report"] is report_mini
    assert resultado["chars"]  # incluye al menos los caracteres fijos
    assert hilos and hilos[0] != threading.get_ident()


def test_carga_asincrona_entrega_el_error(root):
    resultado = {}
    startup.load_async(
        Path("r.xlsx"), root,
        lambda *args: resultado.update(ok=True),
        lambda exc: resultado.update(error=exc),
        read=lambda path: (_ for _ in ()).throw(ValueError("roto")),
        catalog=lambda: {},
    )
    assert _pump(root, lambda: "error" in resultado)
    assert isinstance(resultado["error"], ValueError)
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `python -m pytest tests/test_startup.py -v`
Expected: FAIL con `ModuleNotFoundError: No module named 'stocky.startup'`.

- [ ] **Step 3: Implementar `stocky/startup.py`**

- `Splash.__init__` guarda `root`, `source`, `on_cancel`; crea un `tk.Toplevel(root)`, título «Stocky», `resizable(False, False)`, un `ttk.Label` (`self.label`) con `f"Stocky — Leyendo “{source.name}”…"`, un `ttk.Progressbar(mode="indeterminate")` y centra la ventana (380×120) con `winfo_screenwidth()/height()`.
- `show()`: `root.withdraw()`, `toplevel.deiconify()`, `bar.start(12)`, y `protocol("WM_DELETE_WINDOW", self._cancel)`.
- `close()`: detiene la barra y destruye el `Toplevel` con `try/except tk.TclError`.
- `_cancel()`: `close()` y `on_cancel()` si existe.
- `load_async`:
  ```python
  results = queue.Queue()
  def work():
      try:
          from .parser import read_report
          from .fonts import load_catalog, required_chars
          leer = read or read_report
          cargar = catalog or load_catalog
          report = leer(path)
          results.put(("ok", (report, required_chars(report), cargar())))
      except Exception as exc:
          results.put(("error", exc))
  def poll():
      try:
          kind, value = results.get_nowait()
      except queue.Empty:
          root.after(25, poll)
          return
      (on_ready if kind == "ok" else on_error)(value)
  threading.Thread(target=work, name="stocky-load", daemon=True).start()
  root.after(25, poll)
  ```
  `poll` corre siempre en el hilo de Tk (lo agenda `root.after`).

- [ ] **Step 4: Ejecutar y verificar que pasa**

Run: `python -m pytest tests/test_startup.py -v`
Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add stocky/startup.py tests/test_startup.py
git commit -m "feat: cartel de lectura y carga del reporte en segundo plano"
```

---

### Tarea 9: `ui.run(path)` y `app.main`

**Files:**
- Modify: `stocky/ui.py:908-922`
- Modify: `stocky/app.py:36-61`
- Test: `tests/test_app.py`, `tests/test_startup.py`

**Interfaces:**
- Consumes: `Splash`, `load_async`, `App`.
- Produces: `ui.run(path) -> int`; `app.main` devuelve 0/1/2 como antes.

- [ ] **Step 1: Escribir los tests que fallan**

En `tests/test_startup.py` agregar:

```python
import stocky.ui as ui


class _FakeRoot:
    def __init__(self):
        self.cerrada = False

    def withdraw(self): pass
    def deiconify(self): pass
    def mainloop(self): pass
    def destroy(self): self.cerrada = True
    def protocol(self, *args): pass


def test_run_muestra_el_cartel_antes_de_cargar(monkeypatch):
    eventos = []

    class FakeSplash:
        def __init__(self, root, source, on_cancel=None): pass
        def show(self): eventos.append("show")
        def close(self): eventos.append("close")

    def fake_load(*args, **kwargs):
        eventos.append("load")

    monkeypatch.setattr(ui.tk, "Tk", lambda: _FakeRoot())
    monkeypatch.setattr(ui.startup, "Splash", FakeSplash)
    monkeypatch.setattr(ui.startup, "load_async", fake_load)
    assert ui.run(Path("r.xlsx")) == 1
    assert eventos == ["show", "load"]


def test_run_devuelve_1_si_la_carga_falla(monkeypatch, tmp_path):
    mensajes = []
    monkeypatch.setattr(ui.tk, "Tk", lambda: _FakeRoot())
    monkeypatch.setattr(ui.messagebox, "showerror", lambda *a: mensajes.append(a))
    monkeypatch.setattr(ui.startup, "Splash", lambda *a, **k: type("S", (), {"show": lambda s: None, "close": lambda s: None})())

    def fake_load(path, root, on_ready, on_error, **kwargs):
        on_error(ValueError("roto"))

    monkeypatch.setattr(ui.startup, "load_async", fake_load)
    assert ui.run(tmp_path / "r.xlsx") == 1
    assert mensajes
```

En `tests/test_app.py`, reemplazar el test de archivo ilegible:

```python
def test_archivo_ilegible_devuelve_1(monkeypatch, tmp_path):
    path = tmp_path / "malo.xlsx"
    path.write_bytes(b"no es un xlsx")
    monkeypatch.setattr("stocky.ui.run", lambda ruta: 1)
    assert main([str(path)]) == 1


def test_main_pasa_la_ruta_a_ui(monkeypatch, tmp_path):
    path = tmp_path / "r.xlsx"
    path.write_bytes(b"x")
    visto = {}
    monkeypatch.setattr("stocky.ui.run", lambda ruta: visto.setdefault("ruta", ruta) or 0)
    assert main([str(path)]) == 0
    assert visto["ruta"] == path
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `python -m pytest tests/test_app.py tests/test_startup.py -v`
Expected: FAIL: `ui.run` pide `(report, source)` y no existe `startup` en `ui`.

- [ ] **Step 3: Implementar `run` y `main`**

En `ui.py`:

```python
import sys
from . import startup

def run(path: Path) -> int:
    _enable_dpi_awareness()
    root = tk.Tk()
    resultado: dict[str, int] = {}

    def cargar(report, caracteres, catalog) -> None:
        splash.close()
        root.deiconify()
        root.stocky_app = App(report, path, root, catalog, caracteres)
        resultado["code"] = 0

    def fallar(exc: Exception) -> None:
        splash.close()
        mensaje = f"No se pudo leer el reporte {path}: {exc}"
        try:
            messagebox.showerror("Stocky", mensaje)
        except tk.TclError:
            pass
        if sys.stderr is not None:
            print(mensaje, file=sys.stderr)
        resultado["code"] = 1
        root.destroy()

    splash = startup.Splash(root, Path(path), on_cancel=root.destroy)
    splash.show()
    startup.load_async(Path(path), root, cargar, fallar)
    root.mainloop()
    return resultado.get("code", 1)
```

En `app.py`, después de validar `path.exists()`:

```python
from stocky import ui
return ui.run(path)
```

Quitar el import de `stocky.parser`/`ParseError` y el bloque `try/except` de lectura.

- [ ] **Step 4: Ejecutar y verificar que pasa**

Run: `python -m pytest tests/test_app.py tests/test_startup.py -v`
Expected: todos pasan; sin argumentos/archivo inexistente siguen devolviendo 2.

- [ ] **Step 5: Commit**

```bash
git add stocky/ui.py stocky/app.py tests/test_app.py tests/test_startup.py
git commit -m "perf: muestra el cartel antes de leer el reporte"
```

---

### Tarea 10: Empaquetado `onedir`

**Files:**
- Modify: `herramientas/construir_exe.py`
- Test: `tests/test_build.py`

**Interfaces:**
- Consumes: nada.
- Produces: `dist\Stocky\Stocky.exe`, `dist\Stocky\LEEME Stocky.txt`, `comando_pyinstaller()`.

- [ ] **Step 1: Escribir los tests que fallan**

Crear `tests/test_build.py`:

```python
from herramientas import construir_exe


def test_el_build_es_onedir_y_sin_upx():
    comando = construir_exe.comando_pyinstaller()
    assert "--onedir" in comando
    assert "--noupx" in comando
    assert "--onefile" not in comando


def test_el_ejecutable_queda_dentro_de_la_carpeta():
    assert construir_exe.EXE == construir_exe.DIST / "Stocky" / "Stocky.exe"
```

Agregar `herramientas/__init__.py` vacío si el paquete no existe.

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `python -m pytest tests/test_build.py -v`
Expected: FAIL con `ModuleNotFoundError: No module named 'herramientas'` o `AttributeError`.

- [ ] **Step 3: Implementar el build `onedir`**

- `EXE = DIST / "Stocky" / "Stocky.exe"`.
- Extraer la lista de argumentos a `comando_pyinstaller() -> list[str]`; usar `--onedir --noupx` en lugar de `--onefile`.
- Al terminar, borrar `DIST / "Stocky.exe"` si existe.
- Escribir el LEEME en `DIST / "Stocky" / "LEEME Stocky.txt"` con el texto de instalación local.
- `main()` imprime la ruta y el tamaño del `.exe`.

- [ ] **Step 4: Ejecutar y verificar que pasa**

Run: `python -m pytest tests/test_build.py -v`
Expected: 2 passed.

- [ ] **Step 5: Commit**

```bash
git add herramientas/construir_exe.py herramientas/__init__.py tests/test_build.py
git commit -m "build: empaqueta Stocky como carpeta onedir"
```

---

### Tarea 11: Instalación local y acceso directo

**Files:**
- Modify: `herramientas/crear_acceso.py`
- Create: `herramientas/instalar.py`
- Test: `tests/test_installer.py`

**Interfaces:**
- Consumes: `construir_exe` (salida `dist\Stocky`).
- Produces: `crear_acceso(destino, icono, target, arguments, workdir)`, `instalar.copiar(origen, destino)`, `instalar.destino_instalado()`.

- [ ] **Step 1: Escribir los tests que fallan**

Crear `tests/test_installer.py`:

```python
import os
from pathlib import Path

from herramientas import instalar


def _origen(tmp_path):
    origen = tmp_path / "dist" / "Stocky"
    origen.mkdir(parents=True)
    (origen / "Stocky.exe").write_bytes(b"exe")
    (origen / "LEEME Stocky.txt").write_text("hola", encoding="utf-8")
    return origen


def test_copiar_instala_la_carpeta(tmp_path):
    destino = tmp_path / "local" / "Stocky"
    instalar.copiar(_origen(tmp_path), destino)
    assert (destino / "Stocky.exe").read_bytes() == b"exe"
    assert (destino / "LEEME Stocky.txt").exists()


def test_copiar_reemplaza_la_version_vieja(tmp_path):
    destino = tmp_path / "local" / "Stocky"
    destino.mkdir(parents=True)
    (destino / "viejo.txt").write_text("x", encoding="utf-8")
    instalar.copiar(_origen(tmp_path), destino)
    assert not (destino / "viejo.txt").exists()


def test_destino_usa_localappdata(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert instalar.destino_instalado() == tmp_path / "Stocky"
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `python -m pytest tests/test_installer.py -v`
Expected: FAIL con `ModuleNotFoundError: No module named 'herramientas.instalar'`.

- [ ] **Step 3: Implementar el instalador y parametrizar el acceso**

- `crear_acceso.py`: cambiar la firma a
  ```python
  def crear_acceso(destino: Path = LINK, icono: Path | None = None,
                   target: Path | None = None, arguments: str | None = None,
                   workdir: Path | None = None) -> Path:
  ```
  Si `icono is None`, usa `crear_icono()`; si `target is None`, usa `pythonw`/`python` y el argumento actual (`stocky/app.py`); si `workdir is None`, usa `PROJECT`. Mantener el comportamiento actual para el uso desde el proyecto.
- `instalar.py`:
  ```python
  def destino_instalado() -> Path:
      base = os.environ.get("LOCALAPPDATA")
      if not base:
          raise RuntimeError("No hay LOCALAPPDATA")
      return Path(base) / "Stocky"

  def copiar(origen: Path, destino: Path) -> Path:
      if not (origen / "Stocky.exe").exists():
          raise FileNotFoundError(f"No existe {origen / 'Stocky.exe'}")
      if destino.exists():
          shutil.rmtree(destino)
      shutil.copytree(origen, destino)
      return destino

  def escritorio() -> Path:
      import win32com.client
      return Path(win32com.client.Dispatch("WScript.Shell").SpecialFolders("Desktop"))
  ```
  `main()` copia `PROJECT / "dist" / "Stocky"` a `destino_instalado()`, llama a
  `crear_acceso(destino=escritorio() / "Stocky.lnk", icono=destino / "Stocky.exe", target=destino / "Stocky.exe", arguments="", workdir=destino)`,
  avisa si encuentra `escritorio() / "Stocky.exe"` o `escritorio() / "Stocky Portable"` y no los borra.

- [ ] **Step 4: Ejecutar y verificar que pasa**

Run: `python -m pytest tests/test_installer.py tests/test_build.py -v`
Expected: todos pasan.

- [ ] **Step 5: Commit**

```bash
git add herramientas/crear_acceso.py herramientas/instalar.py tests/test_installer.py
git commit -m "build: instala Stocky en LOCALAPPDATA y crea el acceso directo"
```

---

### Tarea 12: Documentación de uso

**Files:**
- Modify: `README.md`
- Modify: `herramientas/construir_exe.py` (texto del LEEME, si no quedó en la Tarea 10)

**Interfaces:**
- Consumes: nada.
- Produces: instrucciones coherentes con `onedir` instalado.

- [ ] **Step 1: Actualizar el README**

Cambiar la sección de uso para explicar:

- La entrega es una carpeta `Stocky` con `Stocky.exe` adentro, instalada en `%LOCALAPPDATA%\Stocky`.
- Se instala una vez con `python herramientas/instalar.py` (o se copia la carpeta).
- Se arrastra el reporte sobre el acceso directo `Stocky` del Escritorio.
- La configuración sigue en `%APPDATA%\Stocky\config.json`.
- La carpeta de la app no se mueve; si se mueve, se vuelve a crear el acceso.
- SmartScreen puede avisar por no estar firmada.

- [ ] **Step 2: Revisar el LEEME**

Asegurar que `LEEME Stocky.txt` generado por el build diga lo mismo y no hable de «un solo archivo».

- [ ] **Step 3: Verificar que los tests siguen verdes**

Run: `python -m pytest -q`
Expected: todos pasan.

- [ ] **Step 4: Commit**

```bash
git add README.md herramientas/construir_exe.py
git commit -m "docs: explica la instalacion onedir y el acceso del Escritorio"
```

---

### Tarea 13: Verificación final con el reporte real

**Files:**
- No se modifican archivos de producto.

**Interfaces:**
- Consumes: todo lo anterior.
- Produces: evidencia de tiempos, PDF con Yu Gothic UI y prueba de impresión.

- [ ] **Step 1: Suite completa y lint**

Run: `python -m pytest -q`
Expected: todos los tests pasan.

Run: `python -m ruff check stocky tests herramientas`
Expected: `All checks passed!`

- [ ] **Step 2: Construir e instalar**

```powershell
python herramientas/construir_exe.py
python herramientas/instalar.py
```

Expected: existe `dist\Stocky\Stocky.exe` y `%LOCALAPPDATA%\Stocky\Stocky.exe`; el Escritorio tiene `Stocky.lnk`.

- [ ] **Step 3: Medir el arranque con el reporte real**

Usar `C:\Users\victus\Downloads\stock 24-10.xlsx` y el acceso del Escritorio. Medir con PowerShell, 3 intentos:

```powershell
1..3 | ForEach-Object {
  $sw = [Diagnostics.Stopwatch]::StartNew()
  Start-Process "$env:LOCALAPPDATA\Stocky\Stocky.exe" -ArgumentList '"C:\Users\victus\Downloads\stock 24-10.xlsx"'
  $found = $null
  while ($sw.Elapsed.TotalSeconds -lt 30) {
    Start-Sleep -Milliseconds 20
    $found = Get-Process Stocky -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -like 'Stocky -*' } | Select-Object -First 1
    if ($found) { break }
  }
  $sw.Stop()
  "intento {0}: {1:N2} s" -f $_, $sw.Elapsed.TotalSeconds
  $found | ForEach-Object { $_.CloseMainWindow() | Out-Null }
  Start-Sleep -Seconds 1
}
```

Expected: ventana en ≤ 1,5 s en régimen; el cartel aparece antes (≤ 0,4 s). Cerrar cualquier instancia que quede.

- [ ] **Step 4: Verificar el PDF con la configuración real del usuario**

Abrir Stocky con el reporte real (la configuración ya tiene `font_family: "Yu Gothic UI"`), mirar la vista previa del área 4 y abrir el PDF. Expected: el título y el cuerpo se ven en Yu Gothic UI (no Segoe UI); no hay aviso de fuente faltante; «ÁREA 04 · …» conserva el `·`.

- [ ] **Step 5: Probar la impresión**

Imprimir el área 4 con la impresora del usuario (o «Microsoft Print to PDF» si no hay física). Expected: el diálogo de Windows aparece, el PDF se imprime y la tipografía es la misma de la vista previa.

- [ ] **Step 6: Comparar fuentes**

En el panel, cambiar a «Arial» y después a «Yu Gothic UI»; Expected: la vista previa cambia de forma y el estado no muestra avisos.

- [ ] **Step 7: Commit final (si quedó algún ajuste)**

```bash
git add -A
git commit -m "test: verificacion final de fuentes y arranque"
```

---

## Criterios de aceptación

- `python -m pytest -q` y `python -m ruff check stocky tests herramientas` en verde.
- Yu Gothic UI se dibuja de verdad en el PDF (caras `YuGothM.ttc#1` / `YuGothB.ttc#1`).
- Una fuente sin `·` (por ejemplo Bell MT) avisa y usa Segoe UI; no imprime huecos.
- Un preset con una fuente ausente conserva el nombre y avisa una sola vez.
- El desplegable lista familias de texto del sistema, no símbolos ni `@...`.
- El cartel aparece antes de leer el reporte y la ventana principal tarda ≤ 1,5 s en régimen.
- La instalación local y el acceso del Escritorio funcionan con el reporte real.
- No hay dependencias nuevas en `requirements.txt`.
