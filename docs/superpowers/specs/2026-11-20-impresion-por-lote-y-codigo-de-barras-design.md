# Stocky: impresión por lote y código de barras — Diseño

**Fecha:** 2026-11-20
**Estado:** propuesto, pendiente de aprobación del usuario.
**Origen:** pedido del usuario (imprimir siempre las mismas áreas con copias fijas por
área, saltándose el diálogo de Windows, con una vista previa de cada hoja) y prueba de
lectura de EAN-13 sobre el reporte real `stock 24-10.xlsx`.

## Intención

Que imprimir el lote diario sea una sola acción: elegir las áreas ya marcadas, ver cómo
queda cada hoja, ajustar las copias por área y mandar todo a la impresora sin abrir el
diálogo de Windows una vez por área. Opcionalmente, que la columna CÓDIGO lleve debajo
un código de barras EAN-13 para escanear la hoja en la caja.

No se cambia el flujo de arrastrar el reporte, ni la tabla, ni la impresión individual
actual: el botón «Imprimir» sigue abriendo el diálogo de Windows para el área activa.

## Lo que se midió

Con `C:\Users\victus\Downloads\stock 24-10.xlsx` (32.399 ítems, 66 áreas):

| Área | Nombre | Ítems | Páginas | Copias habituales |
|---|---|---:|---:|---:|
| 01 | (sin nombre) | 1 | 1 | 1 |
| 04 | (sin nombre) | 940 | 23 | 1 |
| 08 | AUDIO | 49 | 2 | 2 |
| 09 | TELEFONÍA | 99 | 3 | 5 |
| 46 | COMPUTACIÓN | 36 | 1 | 2 |
| 99 | TELEVISIÓN | 80 | 2 | 3 |

- **Copias:** el usuario confirmó 5 para TELEFONÍA (09), 2 para AUDIO (08), 2 para
  COMPUTACIÓN (46) y 3 para TELEVISIÓN (99). El resto va con 1 copia por defecto,
  editable en la ventana y recordado.
- **Códigos:** los 32.399 principales y los 4.098 alternativos son **GTIN-14 válidos**
  (dígito verificador correcto). Al quitarles el cero inicial quedan **EAN-13 válidos**
  (`00200019070135` → `0200019070135`), que es el formato `02000xxxxxxxx` que acepta la
  caja.
- **PLU vs código:** solo 3.252 códigos coinciden con `02000` + PLU; el resto lleva un
  código interno de 8 dígitos bajo el mismo prefijo. El código de barras debe llevar el
  **código real del artículo**, no el PLU. La cola de 8 dígitos es única, pero no es el
  PLU en 29.147 casos, así que tampoco se usa.
- **Prueba de lectura:** el usuario imprimió la hoja de prueba y confirmó que **6 mm de
  alto y 80 % de ancho** (módulo 0,264 mm) se leen sin fallar con su lector de caja.
- **Ancho disponible:** en la tabla vertical de cinco columnas, la columna CÓDIGO mide
  32,9 mm y su contenido 30,5 mm. Un EAN-13 al 80 % ocupa 30,36 mm: entra exacto.
- **Costo en páginas:** con 6 mm de barras la fila normal pasa de 5,3 a 11,9 mm y la de
  código alternativo de 4,2 a 11,0 mm. Medido con el layout real: el área 04 pasa de 23
  a **53** páginas; 08 de 2 a 3, 09 de 3 a 6, 46 de 1 a 2 y 99 de 2 a 5. El lote habitual
  con copias pasa de 51 a 79 hojas. Por eso el código se activa por área y el área 04
  puede quedar sin él.

## Objetivos

- Un botón «Imprimir seleccionadas» que abra una ventana con las áreas marcadas, la
  cantidad de páginas, una miniatura de la primera hoja y las copias por área.
- Imprimir todas las áreas incluidas, cada una con sus copias, **sin el diálogo de
  Windows**, con progreso y cancelación entre áreas.
- Recordar copias, código de barras y última impresora en `config.json`.
- Código de barras EAN-13 opcional, debajo de los 14 dígitos, a 6 mm de alto y 80 % de
  ancho, sin solaparse con el texto ni con el borde de la fila.
- No agregar dependencias: `fontTools` ya viene con fpdf2; el EAN-13 se dibuja con
  primitivas de fpdf2.

## No objetivos

- No se guarda un «kit» de un solo clic en esta etapa. La ventana recuerda los valores,
  que es el 90 % del ahorro; el acceso de un clic queda para después.
- No se imprime una columna de código de barras en el Excel exportado.
- No se cambia el diálogo de impresión de Windows ni la impresión individual.
- No se agrega código de barras 2D (QR/DataMatrix) ni etiquetas autoadhesivas.
- No se toca el parser ni el formato del reporte.

## Anti-objetivos (fracaso aunque «funcione»)

- Que el usuario tenga que abrir el diálogo de Windows una vez por área.
- Que una copia salga mezclada con otra área o que se pierda una hoja.
- Que el código de barras se solape con el texto o el borde, o que no se lea.
- Que activar el código de barras cambie la tabla sin que el usuario lo note.
- Que el área 04 pase de 23 a 53 páginas sin que la ventana lo advierta.
- Que un cambio de código de barras deje la miniatura y las páginas mostrando otra cosa.
- Que imprimir dos veces por error duplique el lote sin forma de cancelar.
- Que se imprima con una impresora distinta de la elegida sin avisar.

## Enfoques considerados

### Impresión por lote

1. **Ventana de lote cada vez (elegido).** Un botón abre la ventana, el usuario revisa y
   confirma. Flexible y con preview real; cuesta unos clics diarios.
2. **Kit guardado de un solo clic.** Guarda «Apertura = áreas 1, 4, 8, 9, 46, 99 con sus
   copias» y lo repite. Es el menor esfuerzo diario, pero no muestra el preview antes de
   imprimir y no permite un cambio puntual sin editar el kit.
3. **Híbrido.** La ventana de lote con «Guardar como kit» y un acceso «Imprimir lo de
   siempre». Es el destino natural, pero agrega estado y UI.

Se elige **1** ahora. La ventana ya recuerda copias, código de barras e impresora, así
que el uso diario es: botón, revisar, Imprimir. El kit de un clic se evalúa después con
el uso real.

### Ubicación del código de barras

1. **Última columna independiente.** Es lo que el usuario pidió al principio, pero quita
   ~32 mm a la descripción y obliga a recalcular todos los anchos.
2. **Debajo de los 14 dígitos, dentro de CÓDIGO (elegido).** No quita ancho, el código
   que se escanea queda junto al número que se lee, y la fila crece lo necesario. El
   usuario aprobó esta opción tras ver el spike.
3. **Hoja de etiquetas aparte.** Barras a tamaño completo y sin tocar la tabla, pero es
   otro documento y no permite escanear la hoja de stock directamente.

Se elige **2** con **6 mm de alto y 80 % de ancho**, medido con el lector del usuario.

## Diseño

### 1. Botón y ventana de lote (`stocky/print_batch.py` nuevo)

- En la barra inferior, entre «Imprimir» y «Generar todos», un botón
  **«Imprimir seleccionadas»** (estilo `Accent.TButton`). Se habilita solo si hay áreas
  marcadas y al menos una tiene ítems con stock.
- Abre un `Toplevel` modal (`grab_set`) de ~920×640, centrado, con el estilo actual:
  - **Cabecera:** «Imprimir seleccionadas» y la impresora en un `Combobox` con las
    impresoras instaladas (`win32print.EnumPrinters(2)`), las físicas primero y la última
    usada o la predeterminada preseleccionada. Botón «Actualizar» para releer la lista.
    Las virtuales («Microsoft Print to PDF», OneNote, XPS) se muestran con la leyenda
    «pide un nombre de archivo»: si se elige una, el lote se detiene hasta que el usuario
    complete ese diálogo. Así nadie elige una virtual sin saber que rompe el flujo sin
    diálogos.
  - **Lista desplazable** con una fila por área marcada:
    - check «Incluir» (marcado por defecto);
    - «09 · TELEFONÍA», «99 ítems · 3 páginas»;
    - miniatura de la **primera página** (90×117 px), generada del PDF real;
    - `Spinbox` de copias (1–99);
    - check «Código de barras», inicializado con `barcode_by_area.get(area, False)`.
  - **Pie:** total «6 áreas · 51 hojas · 14 copias», un estado («Preparando vistas
    previas…», «Imprimiendo área 09 (5 copias)…») y los botones **Cancelar** e
    **Imprimir**.
- La ventana se abre de inmediato y muestra «Preparando vistas previas…»; el worker
  genera un PDF por área con el formato actual y el código de barras de esa fila.
  Cuando termina, aparecen las miniaturas y se habilita Imprimir.
- **Cambiar el código de barras de una fila regenera esa área en el acto** (un trabajo
  por área, el último pedido gana): la fila muestra «Actualizando…», se recalcula el
  total y **Imprimir queda deshabilitado hasta que no haya filas actualizándose**. Así
  la miniatura, las páginas y lo que se imprime nunca discrepan. Cambiar copias o
  «Incluir» solo recalcula el total, sin regenerar.
- El código de barras es **solo de esta ventana**: la pestaña, su vista previa,
  «Imprimir» y «Generar todos» siguen usando el formato sin barras. No se agrega un
  control de código de barras al panel de formato.
- Si un área no tiene ítems con stock, la fila queda visible con «Sin ítems con stock»,
  el check deshabilitado y no suma al total.
- Al cerrar (Imprimir o Cancelar) se guardan copias, código de barras por área y última
  impresora. Si se cierra durante la impresión, se pregunta y se cancela **después de
  terminar el área en curso**.
- `Imprimir` envía las áreas incluidas en orden de área ascendente, una por una. Al
  terminar, cierra la ventana y muestra en la barra de estado:
  «Listo: 6 áreas, 51 hojas enviadas» o «Listo: 5 de 6 áreas; error en 46: …».
- Escape cancela; Enter imprime si está habilitado y no hay filas actualizándose.

### 2. Configuración (`stocky/presets.py`)

Se agregan a `Config`, con compatibilidad hacia atrás (si faltan, quedan vacíos):

```python
copies_by_area: dict[int, int] = field(default_factory=dict)      # 1..99
barcode_by_area: dict[int, bool] = field(default_factory=dict)
last_printer: str = ""
```

- `to_dict`/`from_dict` los leen y sanitizan: las claves de área llegan como texto desde
  JSON y se convierten a entero (solo dígitos), copias 1–99, bool, impresora string. Un
  JSON viejo sin estas claves sigue funcionando.
- `DEFAULT_COPIES = {9: 5, 8: 2, 46: 2, 99: 3}` vive en `print_batch.py`; el valor de una
  fila es `cfg.copies_by_area.get(area, DEFAULT_COPIES.get(area, 1))`.
- **No se agrega `Formato.barcode`.** El código de barras es una opción de la ventana de
  lote, no del formato persistente: `barcode_by_area` es la única fuente de verdad
  (ausente = apagado). La impresión individual y «Generar todos» no cambian. Para que el
  layout lo dibuje, `build_document` recibe `barcode: bool = False` como argumento.

### 3. Motor de impresión (`stocky/printing.py`)

- `print_pdf(pdf, dpi=300, printer=None, settings=None, copies=1)`:
  - Abre el PDF primero y lee el tamaño de la primera página para saber si es vertical u
    horizontal; después crea el DC.
  - **Sin `settings`** (camino nuevo): crea el DC de la impresora elegida con
    **orientación fijada por DEVMODE** (`DocumentPropertiesW` + `CreateDCW`, verificado
    con las cuatro impresoras instaladas) y **no abre ningún diálogo**. Deja el tamaño de
    papel en el predeterminado del driver: en estas máquinas ya es Carta, el mismo del
    PDF. Si el driver rechaza el DEVMODE, cae a `CreatePrinterDC` y la ventana avisa que
    la orientación puede no respetarse.
  - Ajusta cada página al área imprimible con `_page_rect` (hoy el camino sin diálogo
    dibuja a tamaño de imagen; se corrige). Con la orientación correcta, una hoja
    horizontal ya no se encoge al 75 %.
  - **Con `settings`** (camino actual del botón «Imprimir»): no cambia; el driver maneja
    las copias con `PD_USEDEVMODECOPIESANDCOLLATE`.
  - **Copias:** para el camino sin diálogo, un solo job por área y orden **por copia**
    (1, 2, 3…), de modo que cada juego salga compaginado. Se vuelve a renderizar cada
    página por copia; para 3 páginas × 5 copias son 15 renders, aceptable. No se usa
    DEVMODE para copias; el DEVMODE es solo para orientación.
  - Devuelve la cantidad de páginas enviadas, contando las copias (el llamador ya no
    multiplica) y el llamador calcula las hojas.
- `list_printers() -> list[str]` envuelve `win32print.EnumPrinters(2)`, pone primero las
  físicas y devuelve `[]` si falla. `default_printer() -> str` envuelve
  `GetDefaultPrinter`. La ventana muestra el error al imprimir, no al abrir.
- Cada área es un `StartDoc`/`EndDoc` independiente. Si un área falla, se registra el
  error y se sigue con la siguiente; al final se resumen los errores. Cancelar detiene
  entre áreas, nunca en medio de una página.
- El `PrintSettings` del diálogo no se toca.

### 4. Código de barras EAN-13 (`stocky/ean13.py` nuevo)

- Sin dependencias. Tablas L/G/R y paridad del primer dígito; funciones:
  ```python
  def ean13_bits(code: str) -> str            # 95 módulos, "0"/"1"
  def ean13_check_digit(code12: str) -> str
  def gtin14_to_ean13(code14: str) -> str     # quita el cero inicial y valida
  def is_valid_ean13(code: str) -> bool
  ```
- `ean13_bits("0200019070135")` debe devolver exactamente:
  `10100100110001101000110100011010011001000101101010111001010001001110010110011010000101001110101`
  (verificado contra `python-barcode` en el spike).
- En `layout`, `build_document(report, area, fmt, barcode: bool = False)`; el documento
  guarda `barcode_enabled` y `barcode_skipped`. La celda CÓDIGO conserva los 14 dígitos
  como texto y, si `barcode` y el código se convierte a EAN-13 válido, suma
  `Cell.barcode` con el EAN-13.
  - Las **filas de códigos alternativos también llevan barras** cuando la opción está
    activa: son códigos reales del producto y la hoja debe poder escanearse por
    cualquiera de ellos. En las áreas habituales el costo es nulo (08 tiene 10 filas
    alternativas, 99 tiene 5, las demás ninguna) y el total de páginas no cambia.
  - Si un código no es válido, se imprime el texto sin barras y se cuenta en
    `Document.barcode_skipped`; la UI avisa una vez si es mayor que 0.
  - `_cell_height` de la celda con barras suma **0,6 mm de separación + 6 mm de barras**
    al bloque de texto. `_row_height` sigue agregando su **1,2 mm** una sola vez: la fila
    normal queda en 11,9 mm y la alternativa en 11,0 mm, sin contar dos veces el margen.
    El texto va arriba y las barras abajo, con aire arriba y abajo; nada se solapa.
- En `pdfgen`, para una celda con `barcode`:
  - el texto va arriba, con el tamaño de cuerpo actual;
  - las barras van debajo, centradas, con
    `module = min(0.33, ancho_contenido / 115)` mm (115 = 95 + 20 de zonas quietas);
  - alto de barras 6 mm; negro; sin texto debajo (los 14 dígitos ya están arriba).
- **Ancho de CÓDIGO:** cuando el código de barras está activo, la columna CÓDIGO tiene un
  piso de **32,9 mm** (contenido 30,5 mm → módulo 0,265 mm, 80,4 %). Las demás columnas
  se reparten el resto por peso. El piso se aplica en todas las orientaciones y márgenes
  —con 2 cm de margen la columna normal bajaría a 31,1 mm— y es lo que evita que el
  código quede por debajo del 80 % medido. Con el código apagado los anchos no cambian,
  así que activarlo se nota en la miniatura y en el total, nunca en silencio.
- El código de barras **no** se exporta al Excel.

### 5. Vista previa y worker

- La ventana usa el `JobRunner` de la app y marca `app._printing = True` mientras está
  abierta, para que no se dispare un preview nuevo ni otra acción.
- Un trabajo inicial del worker recorre las áreas incluidas y devuelve, por área:
  `(area, pdf, pages, thumbnail_png, skipped_barcodes)`. El PDF se arma con
  `build_document(report, area, fmt, barcode=fila.barcode)` y se escribe en el
  `temp_dir` de la app como `lote-<area>.pdf`.
- Cambiar el check de una fila encola un **trabajo de esa sola área** que reemplaza su
  PDF, su miniatura y sus páginas; el último pedido de cada área gana y los anteriores se
  descartan al terminar. Mientras haya trabajos de fila pendientes, Imprimir está
  deshabilitado y el total no cuenta esa fila.
- La miniatura se renderiza con `pypdfium2` en el worker (PNG de la página 1, ancho
  ~180 px); el hilo de Tk solo crea el `PhotoImage` y lo muestra.
- Al cerrar la ventana se borran los PDFs `lote-*.pdf`. Si se imprimió, se conservan
  hasta que el job de impresión termine.
- El total de hojas se recalcula al cambiar copias, «Incluir» o código de barras:
  `Σ páginas × copias` de las filas incluidas y actualizadas.
- La vista previa de la pestaña actual no se toca; al cerrar la ventana se reprograma el
  preview normal.

### 6. Secuencia con el plan de fuentes y arranque

El plan `2026-11-15-fuentes-reales-y-arranque` (catálogo real de fuentes, arranque con
cartel, `onedir`) sigue pendiente y toca `ui.py`, `layout.py` y `pdfgen.py`, igual que
este diseño. Para no pisarse:

1. primero se implementa **impresión por lote + código de barras** (este diseño);
2. después se retoma el plan de fuentes y arranque, rebasado sobre el código nuevo.

El código de barras usa el `FontPair` actual o el que resulte del plan de fuentes; la
celda CÓDIGO no depende de la familia elegida.

## Pruebas

- **`test_ean13.py`:** patrón exacto de `0200019070135`; dígito verificador; códigos
  inválidos (largo, no dígitos, verificador malo); `gtin14_to_ean13` con el cero inicial
  y sin él.
- **`test_layout.py`:** con `build_document(..., barcode=True)` la celda CÓDIGO y las
  alternativas tienen `barcode`, la fila crece y el alto de la celda alcanza para texto +
  barras + aire; el área 04 pasa de 23 a 53 páginas; con `show_rubro`, 2 cm de margen y
  orientación horizontal la columna CÓDIGO nunca baja de 32,9 mm; sin `barcode` el
  documento es idéntico al actual; un código inválido no rompe y cuenta en
  `barcode_skipped`.
- **`test_pdfgen.py`:** el PDF con código se genera, conserva el texto y los 14 dígitos,
  y contiene los rectángulos de las barras (se puede comparar el tamaño o contar
  operaciones `re`); el PDF sin código no cambia.
- **`test_printing.py`:** con un DC falso, `copies=2` llama `StartPage` dos veces por
  página y `EndDoc` una vez; el camino sin diálogo ajusta la página; con `settings` no
  cambia; la orientación se deduce del tamaño del PDF (vertical/horizontal); un error de
  impresora se envuelve en `PrintError`.
- **`test_presets.py`:** `Config` lee y escribe `copies_by_area`, `barcode_by_area` y
  `last_printer`; las claves de área en texto se convierten a entero; copias fuera de
  1–99 se recortan; un JSON viejo no rompe.
- **`test_print_batch.py`:** la ventana lista solo las áreas marcadas; copias por defecto
  9→5, 8→2, 46→2, 99→3, resto 1; el total es Σ páginas × copias; cambiar copias o
  «Incluir» actualiza el total; cambiar código de barras regenera solo esa área y bloquea
  Imprimir hasta que termina; un área sin stock no se puede incluir; al imprimir se llama
  una vez por área en orden ascendente con la impresora y las copias elegidas; cancelar
  entre áreas no imprime la siguiente; al cerrar se guardan copias, códigos e impresora.
- **`test_ui_smoke.py`:** el botón existe y se deshabilita sin áreas; no se dispara el
  diálogo de Windows en el camino de lote.

## Criterios de aceptación

- `python -m pytest -q` y `python -m ruff check stocky tests` en verde.
- El botón «Imprimir seleccionadas» abre la ventana con las áreas marcadas, páginas,
  miniatura y copias; los valores 9→5, 8→2, 46→2, 99→3 se recuerdan.
- Imprimir el lote no abre el diálogo de Windows ni una vez; cada área sale con sus
  copias, compaginada, y el resumen dice cuántas hojas se enviaron. La orientación
  horizontal se respeta (no se encoge al 75 %).
- El código de barras EAN-13 se lee a 6 mm y 80 % con el lector del usuario, debajo de
  los 14 dígitos, sin solaparse con el texto ni el borde, también en las filas de
  códigos alternativos.
- El área 04 sin código sigue en 23 páginas; con código da 53 y la ventana lo muestra en
  el total de hojas (el lote habitual con copias pasa de 51 a 79 hojas).
- No hay dependencias nuevas y la impresión individual sigue funcionando igual.

## Riesgos

- **Copias por re-render:** 5 copias de 3 páginas son 15 renders a 300 dpi; puede tardar.
  Se mitiga mostrando progreso por área y permitiendo cancelar entre áreas. Si molesta,
  se puede bajar el dpi o usar las copias del driver (DEVMODE) en una segunda etapa.
- **Driver sin DEVMODE:** cae a `CreatePrinterDC`; la ventana avisa que la orientación
  puede no respetarse y la hoja horizontal se reduciría. No se imprime en silencio con
  el tamaño equivocado.
- **Impresora virtual elegida:** el driver puede abrir «Guardar como»; la leyenda de la
  lista lo avisa antes de imprimir y el lote espera a que se complete.
- **Miniaturas de muchas áreas:** 66 áreas pueden tardar ~15 s en preparar los PDFs. La
  ventana muestra progreso y Cancelar; el caso normal son 6 áreas.
- **Impresora ocupada o sin papel:** el error se muestra por área y el lote sigue; el
  usuario puede reintentar. No se reintenta automáticamente para no duplicar hojas.
- **Código inválido en un reporte futuro:** se imprime el texto sin barras y se avisa;
  nunca se inventa un código.
- **Confusión con el cero inicial:** el texto dice 14 dígitos y las barras 13; la ventana
  y la leyenda lo explican. Si el usuario prefiere, se puede cambiar el texto a 13 en
  una etapa posterior.
