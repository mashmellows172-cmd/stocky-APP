# Stocky: fuentes reales y arranque rápido — Diseño

**Fecha:** 2026-11-15
**Estado:** propuesto, pendiente de aprobación del usuario.
**Origen:** pedido del usuario ("no puedo cambiar las fuentes de manera real" y "que sea
más rápida su apertura y funcionamiento") y mediciones sobre su reporte real
`stock 24-10.xlsx`.

## Intención

Que la fuente elegida en el panel sea la que realmente se usa en el PDF y en la
impresión, para cualquier fuente instalada en Windows (incluida Yu Gothic UI, que el
usuario ya tiene seleccionada); y que soltar el Excel sobre Stocky deje de tener una
espera muda de casi 4 segundos.

No se rediseña la tabla ni se cambia el flujo de uso: se sigue arrastrando el reporte
sobre el ícono y se sigue eligiendo el área y el formato en el panel.

## Lo que se midió (punto de partida)

Con `C:\Users\victus\Downloads\stock 24-10.xlsx` (32.399 ítems, 66 áreas):

| Medición | Hoy |
|---|---|
| Lectura del `.xlsx` | 0,92 s |
| Área 4 (940 ítems, 23 páginas): layout + PDF | 0,09 s + 0,16 s |
| Arrastrar sobre `Stocky.exe` del Escritorio → ventana | **3,80 s** |
| Abrir el mismo reporte desde el código fuente (acceso directo) | **1,67 s** |
| Extracción del `.exe` de un solo archivo a `%TEMP%` | ~2 s (70,5 MB, 1.059 archivos) |
| Familias en el desplegable «Fuente» | 370 |
| Familias que el PDF sabe dibujar | **6** (Segoe UI, Calibri, Arial, Tahoma, Verdana, Consolas) |
| `font_family` guardada en `%APPDATA%\Stocky\config.json` | **Yu Gothic UI** (se dibuja con Segoe UI) |
| Familias de texto sin `·` (U+00B7, va en «ÁREA 09 · TELEFONIA») | 40 (Bell MT, Lucida Sans, Baskerville Old Face, Goudy Old Style…) |
| Familias de texto sin `A`/`Ñ`/`0` | 23 (Noto Sans Arabic, CLM…) |

Conclusión: el PDF ignora la fuente elegida porque `fonts.py` tiene una lista fija de
seis familias, y el arranque paga la extracción de un `.exe` onefile de 38,9 MB en cada
arrastre. La lectura del Excel y la vista previa no son el cuello de botella para el uso
normal (sí lo serían para "Generar todos" con muchas áreas).

Además, fpdf2 **no falla** cuando a una fuente le falta un carácter: registra un aviso y
dibuja el glifo `.notdef` (un cuadradito o un blanco). Por eso Stocky tiene que validar
la cobertura antes de usar la fuente, y no confiar en que el PDF avise.

## Objetivos

- Que elegir una fuente instalada cambie de verdad el PDF y la impresión.
- Soportar colecciones `.ttc`/`.otc` (Yu Gothic UI vive en `YuGothM.ttc`/`YuGothB.ttc`)
  y elegir la cara correcta por nombre, sin índices hardcodeados.
- Mostrar las familias de texto instaladas y validar la elegida contra **todos** los
  caracteres que se van a dibujar; nunca sustituir en silencio.
- Si la fuente elegida no cubre algún carácter (por ejemplo `·` en «ÁREA 09 · TELEFONIA»),
  decir cuál falta y usar Segoe UI.
- Si una fuente guardada ya no está instalada, conservar su nombre en el preset y avisar;
  no pisarlo con Segoe UI.
- Primer feedback visual al soltar el Excel en **≤ 0,4 s**.
- Ventana principal en **≤ 1,5 s** (caliente) con el `.exe` empaquetado.
- Primera vista previa del área activa **≤ 0,6 s** después de la ventana.
- Mantener el PDF, la vista previa y la impresión idénticos entre sí.
- Un solo artefacto canónico de instalación (hoy hay tres `Stocky.exe` distintos).

## No objetivos

- No cambian las reglas de parseo, las columnas, la estética de la tabla, los presets
  ni la impresión.
- No se agregan tamaños de fuente nuevos (sigue 8–16 de cuerpo y 8–24 de título).
- No se cambia la tipografía del panel de la app (sigue Segoe UI).
- No hay versión web, instalador con administrador ni firma digital.
- No se agregan dependencias nuevas: Pillow, fpdf2 y openpyxl ya están, y `fontTools`
  ya llega con fpdf2 (se usa solo para leer el `cmap`).

## Anti-objetivos (fracaso aunque "funcione")

- Que el desplegable muestre una fuente y la app la sustituya sin decir cuál ni por qué.
- Que una fuente sin `·` imprima «ÁREA 09  TELEFONIA» con un hueco y sin aviso.
- Que un preset pierda el nombre de la fuente elegida solo porque hoy no está instalada.
- Que la vista previa y el PDF embebido difieran.
- Que se pierda una fila, un código o un acento por cambiar de fuente.
- Que imprimir deje de funcionar en la impresora del usuario.
- Que abrir Stocky tarde más que hoy.

## Restricciones

- Windows 10/11 de 64 bits, Python 3.14, Tkinter, UI en español.
- fpdf2 2.8.9 (`add_font(..., collection_font_number=...)` disponible), Pillow 12.2.0,
  openpyxl 3.1.5, pypdfium2 5.14.0, pywin32 312.
- La entrega sigue siendo portable, pero pasa de un archivo único a una carpeta con
  `Stocky.exe` adentro; se instala en `%LOCALAPPDATA%\Stocky` y se crea un acceso
  directo en el Escritorio para seguir arrastrando el Excel. Esto **reemplaza** la
  restricción de «un solo `.exe` portable» del diseño `2026-10-25-stocky-rapida-liviana`;
  el usuario aprobó el cambio.
- Los reportes reales de prueba están en `C:\Users\victus\Downloads`.
- El proyecto y el build viven en OneDrive; la instalación final no.

## Enfoques considerados

### Fuentes

1. **Catálogo real de fuentes instaladas (elegido).** Se inspeccionan los archivos de
   `%WINDIR%\Fonts` y `%LOCALAPPDATA%\Microsoft\Windows\Fonts`, se arma una familia por
   fuente con su cara regular y negrita (incluye `.ttc`), se cachea y se listan solo las
   familias de texto (se excluyen símbolos e íconos). Costo medido: 0,39 s la primera
   vez, ~10 ms con caché. La cobertura de caracteres **no** se precalcula para todo el
   catálogo: se valida la familia elegida contra el texto real del reporte en el momento
   de aplicarla (~10 ms), que es donde importa.
2. **Lista corta curada.** 12–15 familias mapeadas a mano. Es simple, pero el usuario ya
   eligió Yu Gothic UI: una lista curada volvería a dejar su elección afuera.
3. **Selector de archivo `.ttf` manual.** Cubre todo, pero es incómodo para el uso diario
   y no resuelve la negrita por sí solo. Se descarta como camino principal.

### Arranque

1. **Empaquetado `onedir` + instalación local (elegido).** Se elimina la extracción de
   70 MB por apertura (~2 s medidos). La carpeta se copia fuera de OneDrive a
   `%LOCALAPPDATA%\Stocky` para evitar la lectura en frío, y un acceso directo en el
   Escritorio sigue siendo el destino del arrastre.
2. **Mantener onefile + pantalla de carga.** Mejora lo percibido, pero el tiempo real
   sigue siendo ~3,8 s y el antivirus puede empeorarlo. Se conserva la opción de
   compilar onefile para otra PC, no como entrega principal.
3. **Carga diferida y lectura en segundo plano (elegido, complementario).** La ventana
   aparece con un cartel "Leyendo reporte…" antes de importar openpyxl/fpdf/pdfium; la
   lectura del Excel corre en un hilo y no congela la ventana. Recorta ~0,5–1 s de
   trabajo previo a la ventana y da feedback inmediato.

## Diseño

### 1. Catálogo de fuentes (`stocky/fonts.py`)

Se reemplaza la lista fija por un catálogo construido desde los archivos instalados.
`fonts.py` no importa Pillow ni fontTools a nivel de módulo: se importan dentro de las
funciones, para no encarecer el arranque de `stocky.ui`.

- **Descubrimiento:** recorrer `%WINDIR%\Fonts` y `%LOCALAPPDATA%\Microsoft\Windows\Fonts`
  buscando `.ttf`, `.otf`, `.ttc` y `.otc`.
- **Inspección con Pillow:** para cada archivo, abrir cada cara con
  `ImageFont.truetype(ruta, 16, index=i)` (hasta que el índice falle) y leer
  `font.getname() -> (familia, estilo)`. Esto resuelve las caras de un `.ttc` sin
  hardcodear índices. Medido: 479 archivos / 492 caras en 390 ms.
- **Armado de familia:** para cada familia se elige
  - **regular:** la cara no itálica con estilo `Regular` (o `Book`/`Normal`); si no hay,
    la de peso más cercano a 400;
  - **negrita:** la cara no itálica `Bold`; si no hay, `Semibold`, `Black`/`Heavy` o la
    más pesada; si no hay ninguna, se usa la regular también para negrita.
  - Se guarda la ruta, el índice de cara y el estilo de cada una.
- **Alias de Windows:** Pillow pliega algunos nombres que Windows muestra como familia
  propia. Se agrega una tabla chica y explícita para los casos visibles en este equipo:
  `Arial Narrow` (caras `Narrow`/`Narrow Bold` de Arial) y `Arial Black`. Los pesos que
  Windows muestra como sufijo (`Segoe UI Semibold`, `Yu Gothic UI Semilight`) no se
  agregan como familias: se usan como pesos dentro de su familia.
- **Qué entra en la lista:** se excluyen las familias cuyo único charset GDI es
  `SYMBOL_CHARSET` (Marlett, Wingdings, Webdings, Symbol, MT Extra, etc.) y una lista
  corta de fuentes de íconos (`Segoe MDL2 Assets`, `Segoe Fluent Icons`, `Segoe UI
  Emoji`, `Segoe UI Symbol`). Se excluyen también las variantes verticales `@...`.
  La consulta GDI (`EnumFontFamiliesExW` por `ctypes`) tarda ~3 ms y no agrega
  dependencias. Este filtro decide **qué se lista**, no si la fuente cubre el reporte:
  eso se valida al elegirla, porque depende del texto cargado.
- **Qué caracteres cuentan como «dibujables»:** no alcanza con `A`/`Ñ`/`0`. Se valida
  contra **todos** los caracteres que Stocky va a dibujar:
  - **Fijos:** etiquetas, encabezados de columna, «Página N de M», el separador `·`,
    comillas, guiones, `€`, `%`, dígitos y puntuación. Viven en una constante
    `fonts.REQUIRED_CHARS`; un test arma un documento con un reporte que solo usa `A–Z` y
    dígitos y exige que todo carácter extra del `Document` esté en la constante.
  - **Del reporte:** los caracteres de los nombres de área, descripciones y códigos de
    todos los ítems. Es un supraconjunto barato (se calcula una vez al leer el reporte y
    se pasa como conjunto), así no hay que recalcularlo si cambia `min_stock`; no se
    recalcula en cada preview.
  - Se validan **las dos caras** (regular y negrita) contra el mismo conjunto: el
    título y los encabezados van en negrita y también llevan `·`, acentos y dígitos.
  - La lectura del `cmap` se hace con `fontTools` (`TTFont(ruta, lazy=True)
    .getBestCmap()`), que ya viene con fpdf2 y no agrega dependencia. Medido: ~4 ms por
    cara, ~10 ms por familia elegida. Se cachea por `(ruta, índice, hash del conjunto)`
    para no repetirlo en cada preview.
  - No se precalcula la cobertura de las ~230 familias al arrancar: recorrer todos los
    `cmap` costó 1,9 s y no hace falta, porque solo importa la fuente que se va a usar.
- **Regla de resolución:** `resolve_family(nombre, caracteres) -> FontPair` siempre
  devuelve un par utilizable, nunca `None`:

  ```python
  FontFace(path, index, family, style)
  FontPair(regular, bold, requested, used, fallback, reason, missing)
  ```

  - Familia instalada y con cobertura completa: `fallback=False`, `reason=None`,
    `used=requested`.
  - Familia instalada pero falta algún carácter en la regular **o** en la negrita:
    `fallback=True`, `reason="sin_caracteres"`, `missing=("·", "€", …)`,
    `used="Segoe UI"` y **las dos caras** son el par real de Segoe UI (no una negrita
    inventada).
  - Familia no instalada: `fallback=True`, `reason="no_instalada"`, `missing=()`,
    `used="Segoe UI"`.
  - `requested` conserva siempre el nombre pedido; el par no lo pisa con «Segoe UI».
- **Caché:** `%APPDATA%\Stocky\fonts.json` con versión de esquema y, por archivo,
  `mtime` + tamaño + caras. Al arrancar se hace `stat` de los archivos (4 ms) y solo se
  inspeccionan los nuevos o cambiados. Si el JSON está roto o la versión no coincide, se
  reconstruye. Un cambio de fuente en caliente no se detecta hasta el próximo arranque.
- **API del catálogo:** `load_catalog()`, `catalog_families()`, `set_catalog()` y
  `clear_catalog()` (los dos últimos para tests). El catálogo se carga una vez por
  proceso y la validación se cachea por familia y conjunto de caracteres.

### 2. Layout y PDF usan la misma cara

- `layout._system_font(ruta, índice)` cachea `ImageFont.truetype(ruta, 100, index=índice)`.
- `build_document(report, area, fmt, caracteres=None)` resuelve una sola vez
  `fonts.resolve_family(fmt.font_family, caracteres or req_chars(report))` y guarda el
  `FontPair` en el `Document`. `layout._text_width(...)` usa `pair.regular` o
  `pair.bold` según corresponda, con la ruta **y el índice** de la cara.
- `write_pdf(document)` usa `document.font_pair`; no vuelve a resolver ni a validar. Así
  el ancho que calcula el layout, la cara que embebe el PDF y el aviso de la UI hablan
  siempre del mismo par.
- `pdfgen._Writer` registra las dos caras con
  `pdf.add_font("Stocky", "", str(pair.regular.path), collection_font_number=pair.regular.index)`
  y lo mismo para `"B"` con `pair.bold`.
- Verificado con Yu Gothic UI: `YuGothM.ttc` cara 1 (Regular) y `YuGothB.ttc` cara 1
  (Bold) generan un PDF de 20 KB (subset), el texto se extrae con `Ñ` y `Ú` correctos y
  el ancho calculado por Pillow y por fpdf2 difiere menos del 0,1 %.
- Si no hay negrita real, la cabecera y el título van en regular. Se documenta; no se
  sintetiza negrita en esta etapa.

### 3. Panel

- `App` recibe el catálogo ya cargado y el conjunto de caracteres del reporte. Llena el
  desplegable con `catalog_families()`, **Segoe UI primero** y el resto alfabético.
  Ambos parámetros son opcionales: si faltan, `App` llama a `load_catalog()` y calcula
  los caracteres del reporte, para no romper los usos existentes ni los tests.
- Al aplicar un preset o abrir con una fuente guardada, el resultado de la resolución
  decide qué se ve:
  - **Sin fallback:** el desplegable muestra la familia y se usa.
  - **Fallback:** el desplegable muestra **Segoe UI** (lo que realmente se dibuja) y el
    estado avisa una sola vez, con el motivo:
    - «La fuente “X” no está instalada; se usa Segoe UI.»
    - «A la fuente “X” le faltan “·”, “€”; se usa Segoe UI.»
  - El aviso se publica con `_held_status` antes de mostrar el resultado del preview,
    para que el «Área NN · N páginas» del primer preview no lo borre. La sustitución
    programática del desplegable no dispara otro preview (`_setting_font` evita el rebote
    del `trace_add`): el par que se está mostrando ya es el resuelto.
- **Se conserva la elección:** `Formato.font_family` (y por lo tanto el preset y
  `config.json`) sigue guardando el nombre pedido, aunque se esté dibujando Segoe UI.
  Un cambio programático del desplegable no reescribe `font_family`: la bandera
  `_font_substituted` se activa al sustituir y solo la desactiva una selección real
  (`<<ComboboxSelected>>`). Aplicar un preset o restablecer el formato recarga el nombre
  y limpia la bandera. Si la fuente se reinstala, el preset vuelve a usarla.
- `_fmt_hash` sigue siendo `json.dumps(fmt.to_dict())`: el catálogo se carga una vez por
  proceso, así que el nombre pedido determina el par resuelto. No hace falta resolver
  en el hilo de Tk para calcular el hash.
- El selector de tamaño y el resto de los controles no cambian.

### 4. Arranque

Flujo nuevo al soltar el Excel:

1. `app.main` valida que el argumento exista (sin importar parser ni UI) y llama a
   `ui.run(ruta)`, que devuelve el código de salida (`0` normal, `1` si no se pudo leer
   el reporte).
2. `ui.run` crea la raíz de Tk y muestra una ventana chica y centrada:
   **«Stocky — Leyendo ‹archivo›…»** con una barra indeterminada. Aparece en ~0,3 s.
3. Un hilo de trabajo (nunca toca Tk):
   - importa `stocky.parser` (y openpyxl solo si el archivo es `.xlsx`);
   - lee el reporte;
   - calcula el conjunto de caracteres que se van a dibujar (`req_chars(report)`);
   - carga o construye el catálogo de fuentes.
4. Al terminar, el resultado vuelve al hilo de Tk con `root.after`/cola: se destruye el
   cartel y se construye `App(report, source, root, catalog, caracteres)`. La ventana
   real queda visible con la pestaña activa y dispara el primer preview.
5. Si la lectura falla: en modo GUI se muestra `messagebox.showerror("Stocky", ...)`; en
   consola se escribe en `stderr`. `ui.run` devuelve `1` y `app.main` lo propaga. Cerrar
   el cartel durante la lectura termina el proceso sin dejar temporales.

Imports que se mueven detrás del cartel o al primer uso:

| Módulo | Hoy | Después |
|---|---|---|
| `openpyxl` (parser/export) | al importar `parser` | dentro de la rama `.xlsx` y de las funciones de export |
| `fpdf` (`pdfgen`) | al importar `ui` | dentro de `write_pdf` |
| `pypdfium2` + `PIL.ImageTk` (`preview`) | al importar `ui` | al abrir el primer PDF en el canvas |
| `pywin32` (`printing`) | al importar `ui` | dentro de `print_pdf`/`ask_print_settings` |
| `PIL.ImageFont` (`layout`) | al importar `ui` | dentro de `_system_font` |
| `fontTools` (validación de cobertura) | no se usa | dentro de la validación, en el hilo del preview |

`stocky.ui` queda liviano (tkinter + presets + theme + jobs + ui_state); el catálogo y el
parseo se pagan detrás del cartel o en el primer preview.

### 5. Empaquetado e instalación

- `herramientas/construir_exe.py` pasa a `--onedir --noupx`, salida
  `dist\Stocky\Stocky.exe`; se elimina el `dist\Stocky.exe` onefile viejo al terminar.
  Se conserva `--collect-all pypdfium2`, los hidden imports de pywin32, el ícono y
  `--windowed`.
- Nuevo `herramientas/instalar.py`: copia `dist\Stocky\*` a `%LOCALAPPDATA%\Stocky\`
  (sin administrador) y crea/actualiza `Stocky.lnk` en el Escritorio real de Windows.
  Reutiliza la creación del acceso de `herramientas/crear_acceso.py` (se parametriza
  destino, objetivo e ícono), apuntando a `%LOCALAPPDATA%\Stocky\Stocky.exe`. Se usa
  `WScript.Shell.SpecialFolders("Desktop")` porque `%USERPROFILE%\Desktop` no existe en
  este equipo.
- `LEEME Stocky.txt` se genera dentro de `dist\Stocky\` y el instalador lo copia junto
  con el resto. El instalador no borra archivos del usuario: avisa si encuentra el
  `Stocky.exe` viejo del Escritorio o la carpeta `Stocky Portable` y sugiere eliminarlos.
- `LEEME Stocky.txt` y el README explican: instalar una vez, arrastrar el Excel sobre
  `Stocky` del Escritorio, y que la app ya no es un archivo único.

## Compatibilidad

- `Formato` y `Config` conservan todos sus campos y el JSON actual; los presets guardados
  siguen siendo válidos.
- Un preset con una fuente que ya no existe (o a la que le faltan caracteres) se dibuja
  con Segoe UI, avisa el motivo y **conserva el nombre** en el preset.
- La exportación a Excel sigue pasando el nombre a `openpyxl`; Excel decide su propia
  sustitución y no se toca en esta etapa.
- El flujo de arrastrar el `.xlsx`/`.csv` sobre el ícono o el acceso directo no cambia.
- `app.main` sigue devolviendo 2 sin argumentos o con archivo inexistente y 1 con un
  reporte ilegible; los mensajes se conservan.
- La impresión sigue rasterizando el mismo PDF; no cambia el diálogo de Windows.
- Se elimina `fonts.font_files`; los tests que lo usan se actualizan a
  `fonts.resolve_family`.

## Rendimiento y verificación

| Métrica | Hoy | Objetivo | Cómo se verifica |
|---|---|---|---|
| Cartel al soltar el Excel | no existe | ≤ 0,4 s | cronómetro + `MainWindowTitle` sobre el `.exe` instalado |
| Ventana principal (caliente) | 3,80 s (exe) / 1,67 s (fuente) | ≤ 1,5 s | misma medición, 3 intentos |
| Primera vista previa (área 4 real) | 0,26 s tras la ventana | ≤ 0,6 s | marca de tiempo en el callback del preview |
| Cambio de fuente (área 4) | 0,26 s | ≤ 0,6 s | benchmark `build_document` + `write_pdf` |
| Catálogo de fuentes, primera vez | — | ≤ 0,6 s | `time.perf_counter` en `load_catalog()` |
| Catálogo con caché | — | ≤ 30 ms | idem |
| Validación de cobertura al cambiar de fuente | — | ≤ 60 ms en régimen; la primera incluye importar `fontTools` (~150 ms, dentro del primer preview) | `perf_counter` en `resolve_family` con los caracteres del reporte real |
| Familias de texto ofrecidas | 370 (6 reales) | todas las de texto (~230); símbolos e íconos excluidos | test del catálogo |
| Memoria pico | < 150 MB | igual | `tracemalloc` en preview de 23 páginas |

## Plan de pruebas

- **`test_fonts.py` (reescrito):**
  - `REQUIRED_CHARS` cubre los textos fijos: un documento armado con un reporte que
    solo usa `A–Z` y dígitos no introduce caracteres fuera de la constante.
  - Segoe UI y Yu Gothic UI resuelven a archivos existentes y a caras distintas para
    regular y negrita (Yu Gothic UI: `YuGothM.ttc#1` / `YuGothB.ttc#1`).
  - Cambria, Arial y Trebuchet MS resuelven a sus propios archivos (no a Segoe UI).
  - Con un reporte de prueba que incluya `·`, `Ñ`, `Ú` y `€`, Yu Gothic UI resuelve sin
    fallback.
  - `resolve_family("NoExiste", …)` devuelve el par de Segoe UI, `fallback=True`,
    `reason="no_instalada"` y `requested="NoExiste"`.
  - Con un lector de `cmap` falso: si falta `·` (o un acento) en la regular **o** en la
    negrita, devuelve `reason="sin_caracteres"`, `missing` con esos caracteres y el par
    completo de Segoe UI.
  - Una familia sin negrita real usa la regular para negrita y no se marca como fallback
    si la cobertura alcanza.
  - El catálogo excluye Marlett/Wingdings, `Segoe MDL2 Assets` y los alias `@...`.
  - El caché se invalida al cambiar el `mtime` de un archivo y se reconstruye si el JSON
    está roto.
  - Se puede inyectar un catálogo falso con `set_catalog()` para no depender del sistema.
- **`test_pdfgen.py`:** el PDF de Yu Gothic UI se extrae con `pypdfium2` sin perder
  acentos, `·` ni filas; el ancho de una misma cadena difiere entre Segoe UI y Arial
  (prueba de que la fuente se aplicó, no solo se guardó). Si el par resuelto es el de
  Segoe UI por falta de cobertura, el PDF se genera igual y nunca se registra la fuente
  incompleta.
- **`test_layout.py`:** los anchos de columna y los cortes de línea usan
  `document.font_pair` (la misma ruta e índice que el PDF); una fuente más ancha genera
  más líneas o más páginas.
- **`test_ui_preview.py`:** el desplegable contiene las familias del catálogo inyectado y
  no las de símbolos; elegir una fuente cambia `fmt.font_family` y dispara un preview
  nuevo; una fuente guardada no disponible muestra el aviso una vez, deja el desplegable
  en Segoe UI y **conserva el nombre** en `Formato`; un cambio de tamaño después del
  aviso no pisa ese nombre; elegir otra fuente a mano sí lo reemplaza; el aviso
  sobrevive al primer estado «Área NN · N páginas».
- **`test_app.py` / `test_ui_startup.py`:** sin argumentos y archivo inexistente siguen
  devolviendo 2; archivo ilegible devuelve 1 con el mensaje; `import stocky.app` no
  importa openpyxl ni la UI. Se agrega una prueba con una raíz Tk falsa de que el cartel
  aparece antes de parsear y de que un error cierra el cartel.
- **Empaquetado:** build manual, instalación en `%LOCALAPPDATA%\Stocky`, arrastre del
  reporte real, medición de tiempos y verificación visual de Yu Gothic UI en el PDF.
  Se documenta en la verificación final.

## Etapas

1. **Motor de fuentes.** Catálogo, resolución de caras, layout/pdf con índices, lista en
   el panel, aviso de fuente faltante y tests. Al terminar, Yu Gothic UI se dibuja de
   verdad.
2. **Arranque.** Cartel, parseo en hilo, imports diferidos, manejo de errores y tests de
   arranque. Al terminar, soltar el Excel muestra feedback inmediato.
3. **Empaquetado e instalación.** Build `onedir`, instalador en `%LOCALAPPDATA%`, acceso
   directo en el Escritorio, limpieza de artefactos viejos y documentación.
4. **Verificación final.** Medir con el reporte real, comparar PDFs (Segoe UI vs Yu
   Gothic UI vs Arial), probar impresión y dejar el README/LEEME al día.

Cada etapa deja la app funcionando y los tests verdes.

## Riesgos y mitigaciones

- **Primera construcción del catálogo en una PC lenta:** 0,39 s medidos acá; si tarda
  más, ocurre detrás del cartel de lectura y queda cacheada. Si falla, se usan las seis
  familias históricas y la app sigue funcionando.
- **Fuentes sin negrita o variables (Bahnschrift):** se usa la regular para negrita en
  esta etapa; se documenta. Una etapa futura puede usar `variations` de fpdf2.
- **`cmap` sin caracteres del reporte:** se valida la fuente elegida (regular y negrita)
  contra el texto real y se cae a Segoe UI con aviso, en vez de imprimir cuadraditos.
  El aviso nombra los caracteres faltantes; si son muchos, muestra los primeros y el
  total.
- **Un carácter raro en una descripción invalida toda la fuente:** por ejemplo un emoji
  suelto. Es el precio de no imprimir en blanco; el aviso dice cuál es y el usuario puede
  elegir otra fuente. Se acepta en esta etapa.
- **`fontTools` no importa o falla al leer un `cmap`:** la validación devuelve fallo y se
  usa Segoe UI con aviso, en vez de arriesgar un PDF con huecos. El catálogo y la app
  siguen funcionando.
- **Nombres de familia distintos entre versiones de Windows/Pillow:** la resolución es
  por nombre leído en tiempo de ejecución y los tests cubren Yu Gothic UI, Arial Narrow
  y los seis históricos; nunca se hardcodean índices de `.ttc`.
- **GDI por `ctypes` falla en un Windows raro:** se cae a una lista de nombres de fuentes
  de símbolos; el catálogo sigue funcionando.
- **Caché viejo o corrupto:** se valida la versión del esquema y se reconstruye.
- **OneDrive/Defender:** la instalación local evita la lectura en frío; si el usuario
  igual ejecuta desde OneDrive, se elimina la extracción pero puede quedar algo de
  escaneo.
- **Falso positivo de antivirus:** `--noupx` y la carpeta `onedir` reducen el riesgo;
  SmartScreen puede seguir apareciendo por no estar firmado (se documenta).
- **Cambio de flujo de error:** leer el reporte después de mostrar Tk obliga a manejar
  errores en el cartel; se prueban archivo corrupto, `.xls` viejo, CSV inválido y cierre
  durante la lectura.
- **Acceso directo roto si se mueve la carpeta:** el instalador vuelve a crear el acceso
  y el LEEME explica que la carpeta no se mueve sola.

## Decisiones del constructor

- Esquema exacto del JSON de caché y su versión.
- Algoritmo fino de elección de pesos y tabla final de alias (Arial Narrow, Arial Black
  y los que aparezcan en la PC del usuario).
- Diseño visual del cartel de lectura (tamaño, colores, barra).
- Si conviene precalentar fpdf2/pdfium en segundo plano después de la ventana.
- Nombre y ubicación exacta de la carpeta instalada (`%LOCALAPPDATA%\Stocky` propuesto).
- Si se conserva un script aparte para compilar onefile como portable opcional.

## Decisiones tomadas tras la revisión del diseño

1. **Cobertura de caracteres (qué es «dibujable»).** Se valida contra todos los
   caracteres que Stocky dibuja —`REQUIRED_CHARS` fijos + los del reporte— y contra las
   dos caras, regular y negrita. No se usa `A`/`Ñ`/`0` como muestra ni se precalcula la
   cobertura de todo el catálogo: la validación corre al elegir la fuente, dentro del
   trabajador del preview, y cuesta ~10 ms por familia (~4 ms por cara con fontTools).
2. **Contrato de resolución y fallback.** `resolve_family` siempre devuelve un
   `FontPair` con `requested`, `used`, `fallback`, `reason` y `missing`. Cuando hay
   fallback, el par es el de Segoe UI completo (regular y negrita reales). No se
   devuelve `None` ni se sustituye solo la negrita.
3. **La elección se conserva.** `Formato.font_family` y los presets guardan el nombre
   pedido aunque se esté dibujando Segoe UI. El desplegable muestra lo que se usa y el
   estado avisa una sola vez con el motivo; un cambio programático del desplegable no
   reescribe el nombre guardado.

## Decisiones ya tomadas con el usuario

- Catálogo real de fuentes instaladas, no una lista curada.
- Carpeta `onedir` instalada localmente en vez de un `.exe` único como entrega principal.
- Carga diferida con cartel "Leyendo reporte…" y lectura en segundo plano.
- El arrastre del Excel sobre el acceso directo del Escritorio se mantiene igual.
