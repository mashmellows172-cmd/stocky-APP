# Auditoría técnica de Stocky — desempeño, flujo de trabajo y arquitectura

**Fecha:** 2026-10-25
**Alcance:** `stocky/`, `tests/`, `herramientas/`, empaquetado `dist/` y datos reales del usuario.
**Modo:** solo lectura del código; sin modificar la app ni ejecutar el empaquetado.
**Entorno:** Windows, Python 3.14.5, pytest 9.1.1, Excel de Microsoft 365 disponible.

---

## 1. Resumen ejecutivo

Stocky es funcional, está bien probada en su núcleo de datos y su flujo principal (arrastrar → configurar → previsualizar → exportar) funciona. El problema central es el costo del ciclo de vista previa: **cada cambio de opción vuelve a generar el xlsx completo y lo convierte a PDF mediante una instancia nueva de Excel**, tardando entre 3,6 s y 10 s por ajuste, sin cancelar los trabajos anteriores y con una caché de imágenes que no reutiliza nada y puede retener ~500 MB. A eso se suman fugas de temporales (23 carpetas encontradas), dos procesos de Excel huérfanos, falta de aviso previo si Excel no está disponible y ausencia de progreso o cancelación en "Generar todos". La base es sólida; el mayor riesgo es la experiencia de edición y el consumo de recursos en equipos modestos.

---

## 2. Salud general

| Área | Estado | Evidencia |
|---|---|---|
| Tests | ✅ 62 passed, 0 failed, 31,12 s | `pytest -q --tb=short --durations=10` |
| Pruebas lentas | ⚠ 8,49 s una exportación COM; 4,0 s de setup por cada test de preview; 3,18 s y 2,05 s los reportes reales | durations de pytest |
| Compilación | ✅ OK | `python -m compileall -q stocky` |
| Lint / cobertura | ⚠ No medible: `ruff`, `pyflakes` y `coverage` no están instalados | `No module named ...` |
| Dependencias | ✅ Vigentes: openpyxl 3.1.5 (última), pypdfium2 5.14.0 (última), pywin32 312 (última). ⚠ Pillow 12.2.0 con 13.0.0 disponible | `pip list`, `pip index versions` |
| Vulnerabilidades | ✅ Sin CVE directos conocidos en openpyxl 3.1.5 (Snyk); Pillow 12.2.0 ya incluye los parches de 2026 (CVE-2026-42308/42310/42311). No hay escáner local (`pip-audit`) | consulta Snyk/NVD |
| Empaquetado | ✅ `dist/Stocky.exe` 34,1 MB; PyInstaller 6.22.3 instalado. ⚠ PyInstaller no está en `requirements.txt` | `dist/` |
| Higiene del entorno | ⚠ 23 carpetas `stocky_*` en `%TEMP%` y 2 procesos `EXCEL.EXE /automation` vivos desde el 22-10 | listados de procesos y temp |

---

## 3. Hallazgos de desempeño

### P-01 — Crítico — Cada ajuste de formato rehace todo el pipeline (xlsx → Excel → PDF → PNG)
**Ubicación:** `stocky/ui.py:383-408` (`_schedule`, `_refresh_preview`), `stocky/ui.py:410-426` (`_render_worker`), `stocky/ui.py:232-248` (traza de las 14 variables).
**Evidencia medida** (reporte real de 30.424 filas, `C:\Users\victus\Downloads\stock19-10.xlsx`):

| Área | Ítems | xlsx | PDF (Excel) | Render | **Total** |
|---|---|---|---|---|---|
| 09 | 107 | 0,05 s | 3,61 s | 0,20 s | **3,85 s** |
| 99 | 74 | 0,06 s | 3,39 s | 0,11 s | **3,56 s** |
| 28 | 3.685 | 1,64 s | 4,50 s | 3,87 s | **10,01 s** |

Cada tecla en "Encabezado extra", cada clic de spinbox o cada cambio de pestaña espera 400 ms y vuelve a ejecutar el ciclo completo, aunque el PDF para ese formato ya exista (`self._pdfs[area]`).
**Corrección:** cachear por `(área, hash del Formato)`; al cambiar de pestaña repintar desde `_pdfs`/imágenes ya generadas; en cambios de formato, regenerar solo el área visible y descartar previews con hash viejo. Alternativa más barata: separar "Vista previa" (baja resolución y bajo costo) de "Actualizar" explícito.

### P-02 — Alto — Una instancia nueva de Excel por cada render y por cada área de "Generar todos"
**Ubicación:** `stocky/pdf.py:12-15` (`DispatchEx`), `stocky/ui.py:417` (preview) y `stocky/ui.py:574` (generación).
**Evidencia:** la exportación COM cuesta 2,75–4,50 s por archivo incluso de 2 páginas; con 68 áreas el arranque/cierre de Excel se paga 68 veces.
**Corrección:** una única instancia de Excel reutilizada durante el lote (`Dispatch` con `CoInitialize` en un solo hilo dedicado), o exportación por lotes con `Excel.Application` abierta una vez; idealmente evaluar un conversor sin Excel (LibreOffice headless) para la vista previa.

### P-03 — Alto — Trabajos concurrentes sin cancelación ni serialización; riesgo de borrar la carpeta de un trabajo en curso
**Ubicación:** `stocky/ui.py:400-408` (hilo por refresco), `stocky/ui.py:459` (`_cleanup_temp` al pintar), `stocky/ui.py:463-468` (borra todo lo que no esté en `_pdfs`).
**Evidencia:** `_job` invalida el resultado, pero **no detiene** el hilo anterior; dos renders seguidos dejan dos exportaciones COM en paralelo. Si el trabajo B termina antes que A, `_cleanup_temp` borra el directorio de A mientras Excel lo está leyendo → `PdfError` intermitente o PDF corrupto. Reproducible conceptualmente con 5 clics rápidos en "Tamaño del cuerpo" (cada uno a >400 ms).
**Corrección:** un solo worker con cola (o `concurrent.futures.ThreadPoolExecutor(max_workers=1)`), token de cancelación comprobado antes de exportar, y limpieza únicamente de trabajos ya finalizados.

### P-04 — Alto — La caché de previews no acierta nunca y puede retener ~500 MB
**Ubicación:** `stocky/preview.py:10-46`.
**Evidencia:** la clave incluye la ruta completa, y cada refresco crea una carpeta nueva (`temp_dir/f"{job:04d}"`), por lo que **ninguna entrada se reutiliza**; además se expulsa FIFO, no LRU, y no hay límite por bytes. Medición: área 28 = 89 páginas PNG = **25,6 MB por entrada** (294 KB/página); 20 entradas de ese tipo ≈ **511 MB**.
**Corrección:** cachear por `(área, hash Formato, escala)` con presupuesto en MB y política LRU; o eliminar la caché si el repintado usará los `PhotoImage` ya cargados.

### P-05 — Medio — `read_report` materializa toda la hoja y la recorre 2–3 veces
**Ubicación:** `stocky/parser.py:192-214` (`list(sheet.iter_rows(...))`, luego `_looks_like_table`, luego reconstrucción de líneas).
**Evidencia:** 30.424 filas → **2,09 s de mediana** (1,47 / 2,09 / 2,25 s) y **29,3 MB de pico**; el sintético de 5.000 filas tarda 0,22 s. La detección de tabla recorre todas las filas construyendo un `set` por fila; si el formato es de pipes, después se vuelve a recorrer todo para armar las líneas.
**Corrección:** detectar el formato mirando solo las primeras ~50 filas; procesar por streaming (`iter_rows`) sin `list()` y sin crear `lines` intermedias.

### P-06 — Medio — `_apply_table_borders` crea un `Border` por celda incluso con todos los estilos en "ninguno"
**Ubicación:** `stocky/export.py:55-69`.
**Evidencia:** `build_workbook` para el área 28 (3.685 filas): **1,17 s** por defecto y **2,46 s** con bordes fino+grueso; el bucle recorre filas × columnas siempre. 20.000 objetos `Border` cuestan 0,13 s, pero el costo real está en asignarlos celda por celda en openpyxl.
**Corrección:** si `cell_border == "ninguno"` y `table_border == "ninguno"`, aplicar solo la línea histórica bajo el encabezado y salir; para el resto, asignar por fila/rango y compartir objetos `Border`.

### P-07 — Bajo — PNG → base64 → `PhotoImage` duplica memoria y CPU
**Ubicación:** `stocky/ui.py:419` (encode) y `stocky/ui.py:448` (decode).
**Evidencia:** 25,6 MB de PNG se convierten en ~34 MB de texto base64 antes de decodificarse de nuevo a imagen.
**Corrección:** usar `PIL.ImageTk.PhotoImage` sobre el `Image` ya renderizado, o pasar bytes directamente con `data=` evitando el encode manual.

### P-08 — Bajo — Importar `openpyxl` al arrancar cuesta ~0,64 s incluso sin archivo
**Ubicación:** `stocky/app.py:11-12` importa `stocky.ui` y `stocky.parser` (que importa `openpyxl` al tope).
**Evidencia:** arranque base de Python 0,05 s; `import stocky.parser` 0,69 s; `import stocky.ui` 0,96 s. Con un ejecutable onefile se suma la extracción.
**Corrección:** importar `read_report` dentro de `main()` después de validar `argv`, y `openpyxl` dentro de `read_report`.

### P-09 — Bajo — `workbook.save` tarda 2,44 s para 3.685 filas (parte de cada preview)
**Ubicación:** `stocky/export.py:196-205`.
**Evidencia:** medición directa sobre el área 28; el archivo resultante pesa solo 116 KB, el costo es de openpyxl aplicando estilos.
**Corrección:** aliviar estilos por celda (ver P-06) y, si se adopta caché por formato, escribir una vez por combinación.

---

## 4. Hallazgos de flujo de trabajo

### Recorrido del usuario

| Paso | Estado | Observación |
|---|---|---|
| Arrastrar el reporte sobre el ícono / `.exe` | ✅ | Funciona; error claro si no existe o no es Excel. |
| Parseo y validación | ✅ | Mensajes claros; archivo abierto en Excel se lee sin problema (verificado: 5.000 filas en 0,21 s). |
| Abrir el panel | ✅ | `App.__init__` 0,13 s con 30.424 filas; ventana centrada y con tamaño mínimo. |
| Elegir áreas | ⚠ | Cambiar un área borra las previews ya pintadas de las demás y reinicia el scroll (F-03). |
| Ajustar formato | ⚠ | 3,6–10 s por cambio; sin indicador de progreso real, solo texto "Actualizando…" (P-01). |
| Previsualizar | ⚠ | Requiere Excel; sin él no hay preview ni aviso previo (F-01). |
| Imprimir | ⚠ | Sin confirmación ni bloqueo de doble clic; usa la impresora predeterminada y puede imprimir decenas de páginas (F-02). |
| Generar todos | ⚠ | Sin progreso por área ni cancelación; 68 áreas × ~3 s = varios minutos (F-04). |
| Cerrar | ⚠ | No limpia temporales; si hay trabajo en curso puede dejar Excel huérfano (F-05/F-06). |

### F-01 — Alto — Sin Excel no hay vista previa y la app nunca avisa de antemano
**Ubicación:** `stocky/pdf.py:18-28` (`excel_available` existe), `stocky/ui.py:410-426` (mensaje genérico de `PdfError`).
**Evidencia:** `excel_available()` solo se usa en tests; la UI no lo consulta. Sin Excel, el usuario ve "No se pudo generar el PDF: Excel no pudo exportar el PDF: …" en cada intento.
**Corrección:** comprobar `excel_available()` al abrir; si falta, mostrar un aviso persistente ("La vista previa y el PDF necesitan Excel; podés guardar el .xlsx igual") y deshabilitar Imprimir/Generar PDF.

### F-02 — Alto — "Imprimir" no tiene guardia de reentrada ni confirmación
**Ubicación:** `stocky/ui.py:523-531` y `_print_worker` 533-550.
**Evidencia:** no consulta `self._busy` ni lo activa; dos clics lanzan dos hilos y dos instancias de Excel imprimiendo el área completa (área 28 = 89 páginas) sin diálogo de confirmación.
**Corrección:** usar un flag ocupado compartido, deshabilitar el botón mientras imprime, y pedir confirmación con el número de páginas/área.

### F-03 — Medio — Cambiar áreas o pestañas descarta previews ya generadas
**Ubicación:** `stocky/ui.py:346-365` (`_rebuild_tabs` destruye y recrea todo), `stocky/ui.py:391-408` (solo repinta el área actual).
**Evidencia:** al marcar/desmarcar un área se pierden las imágenes y el scroll de todas las pestañas; volver a una pestaña ya vista dispara otro ciclo de 3,6–10 s aunque el PDF siga existiendo en `_pdfs`.
**Corrección:** conservar los canvases por área y repintar desde `_pdfs` cuando el formato no cambió.

### F-04 — Medio — "Generar todos" sin progreso ni cancelación; el bloqueo es silencioso
**Ubicación:** `stocky/ui.py:552-594`.
**Evidencia:** el botón queda habilitado; un segundo clic no hace nada visible (`if self._busy: return`). El estado solo muestra "Generando N área(s)…" hasta terminar, y no hay forma de cancelar.
**Corrección:** deshabilitar el botón, mostrar "Área 12 de 68", permitir cancelar entre áreas (comprobar un `Event`).

### F-05 — Medio — Fuga de temporales entre sesiones
**Ubicación:** `stocky/ui.py:63` (`mkdtemp`), `stocky/ui.py:602-608` (`_on_close` no borra `temp_dir`).
**Evidencia:** 23 carpetas `stocky_*` en `%TEMP%` (varias del 22 al 25 de octubre), hasta 2,6 MB cada una, con xlsx/PDF de previews; "Abrir PDF" abre desde una de ellas.
**Corrección:** `shutil.rmtree(self.temp_dir, ignore_errors=True)` en `_on_close` (o limpieza de carpetas `stocky_*` de sesiones anteriores al arrancar).

### F-06 — Medio — Cerrar durante un trabajo deja procesos de Excel huérfanos
**Ubicación:** hilos daemon en `stocky/ui.py:408`, `531`, `564`; cierre `602-608`.
**Evidencia:** hay 2 `EXCEL.EXE /automation -Embedding` vivos desde el 22-10 (coinciden con instancias de automatización de `DispatchEx`). Al destruir la raíz con un hilo en curso, el `finally` de `pdf.py:49-60` puede no ejecutarse.
**Corrección:** apagar de forma ordenada (señal de cancelación + `join` con timeout antes de `root.destroy`); en el arranque, opcionalmente detectar y cerrar instancias invisibles propias.

### F-07 — Medio — Reporte con ítems pero sin stock: mensaje imposible de cumplir
**Ubicación:** `stocky/models.py:31-37` (`areas()` solo cuenta `disponible >= 1`), `stocky/ui_state.py:10-18`, `stocky/ui.py:394-396`.
**Evidencia:** con 10 ítems y `disponible = 0`, `report.areas() == {}` y `initial_selection(...) == []`; no hay casillas para marcar, pero el estado dice "Marca al menos un área para ver la vista previa".
**Corrección:** si `rows` existe y `areas()` está vacío, mostrar "El reporte no tiene ítems con stock disponible" y ofrecer ajustar el mínimo de stock.

### F-08 — Bajo — Presets sin gestión
**Ubicación:** `stocky/ui.py:472-489`.
**Evidencia:** no se pueden borrar ni renombrar; guardar un nombre existente sobrescribe sin confirmar; se crea un `tk.Menu` nuevo en cada clic (nunca se destruye).
**Corrección:** menú persistente con "Renombrar/Eliminar" y confirmación de sobrescritura.

### F-09 — Bajo — Sin atajos de teclado ni menú
**Ubicación:** `stocky/ui.py:95-106`.
**Evidencia:** todo el flujo exige ratón (Ctrl+O, Ctrl+P, Ctrl+G no existen); en uso intensivo de mostrador esto ralentiza.
**Corrección:** atajos mínimos y `root.bind`.

### F-10 — Bajo — El `.exe` es portable pero la configuración no
**Ubicación:** `stocky/presets.py:10`, `stocky/ui.py:80-83`, `stocky/ui.py:606`.
**Evidencia:** presets y formato viven en `%APPDATA%\Stocky\config.json`; al copiar el exe a otra PC no viajan. `last_folder` se guarda/carga y nunca se usa (campo muerto); `min_stock` existe en `Formato` pero no tiene control en la UI.
**Corrección:** decidir explícitamente (config junto al .exe en modo portable) o documentar que la config es por máquina; usar o eliminar `last_folder`; exponer `min_stock` o quitarlo del modelo.

---

## 5. Hallazgos de arquitectura y calidad

### A-01 — Alto — `ui.py` concentra presentación, estado, hilos, I/O y orquestación COM
**Ubicación:** `stocky/ui.py` (625 líneas) frente a 1.578 líneas totales del paquete.
**Evidencia:** ratio tests/código 0,39; la UI solo tiene un smoke test (`tests/test_ui_smoke.py`), que llama métodos privados (`_render_worker`, `_print_worker`) en vez de ejercitar el flujo.
**Corrección:** extraer `PreviewController` (generación/caché/cancelación) y `GenerationService` (lote, progreso), dejando `ui.py` como composición de widgets y binding.

### A-02 — Medio — La vista previa depende de Excel por diseño, sin alternativa
**Ubicación:** `stocky/ui.py:417` y `stocky/pdf.py`.
**Evidencia:** el diseño portable lo reconoce (`docs/superpowers/specs/2026-10-23-stocky-portable-design.md:23-24,71-72`), pero convierte cada ajuste visual en automatización COM.
**Corrección:** mantener Excel para PDF final e impresión, y evaluar un render de preview sin COM (p. ej. generar un HTML/imagen aproximada, o LibreOffice si está disponible).

### A-03 — Medio — `root.after` se invoca desde hilos trabajadores
**Ubicación:** `stocky/ui.py:428-437` (`_post`), `539-548` (`_print_worker`), `578` (`_generate_worker`).
**Evidencia:** Tkinter no garantiza llamadas seguras desde otros hilos; solo `_post` captura `TclError`, los otros dos no. Al cerrar durante un trabajo puede aparecer "main thread is not in main loop".
**Corrección:** cola `queue.Queue` drenada por un `after` periódico en el hilo principal; los workers solo encolan mensajes.

### A-04 — Medio — Proyecto sin README, sin PyInstaller en requirements y sin CI/lint
**Ubicación:** raíz del repo; `requirements.txt:1-4`; `herramientas/construir_exe.py:37-64`.
**Evidencia:** no existe `README.md`, `pyproject.toml` ni workflow de CI; `PyInstaller` (instalado 6.22.3) no está declarado, así que un clon limpio no puede construir `dist/Stocky.exe`.
**Corrección:** README con flujo de uso y build, `requirements-dev.txt` o extras con `pyinstaller`, `ruff` y `pytest-cov`, y un workflow que corra tests sin Excel (los tests COM se saltan solos).

### A-05 — Bajo — Duplicación y código muerto
**Ubicación:** `_miles` en `stocky/ui.py:46-47` y `stocky/ui_state.py:21-22`; `FONT_STACK` en `stocky/theme.py:22` sin uso.
**Evidencia:** `grep FONT_STACK` solo lo encuentra en su definición y en el plan histórico.
**Corrección:** unificar `_miles` en `ui_state` y eliminar `FONT_STACK` o usarlo en `resolve_font`.

### A-06 — Bajo — Tests dependientes de rutas absolutas y del Excel local; cobertura sin medir
**Ubicación:** `tests/test_parser.py:80,218` (`C:\Users\victus\Downloads\...`), `tests/test_pdf.py:6`.
**Evidencia:** fuera de esta PC, los dos tests de reporte real se saltan; la cobertura no se puede calcular (falta `coverage`).
**Corrección:** mover los archivos reales a `tests/fixtures` (o variable de entorno) y añadir `pytest-cov` con umbral para `stocky/` (empezando por `export.py` y `presets.py`).

### A-07 — Bajo — Dependencias sin escaneo automatizado
**Ubicación:** `requirements.txt`.
**Evidencia:** no hay `pip-audit`; las versiones están al día salvo Pillow (12.2.0 vs 13.0.0). Los CVEs de Pillow de 2026 ya están corregidos en 12.2.0 y el uso actual solo decodifica PNG generados internamente (no hay rutas EPS/PSD).
**Corrección:** añadir `pip-audit` al CI (no requiere cambios de versión hoy).

---

## 6. Plan de acción priorizado

### Victorias rápidas (< 1 h, alto impacto)
1. **P-03 / F-06** — Serializar los renders con un worker único y cancelación antes de exportar; con eso desaparecen el riesgo de borrar carpetas en uso y parte de los Excel huérfanos. (~60 min)
2. **F-03 / P-01** — Al cambiar de pestaña, repintar desde las imágenes/PDF ya generados en lugar de regenerar; ganancia inmediata de 3,6–10 s por pestaña. (~45 min)
3. **P-06** — No recorrer ni asignar bordes cuando ambos estilos son "ninguno"; recorta ~50 % del tiempo de armado del xlsx. (~20 min)
4. **F-05** — Borrar `temp_dir` en `_on_close` y limpiar `stocky_*` viejas al arrancar. (~20 min)
5. **F-01** — Usar `excel_available()` al abrir y mostrar un aviso claro si falta Excel. (~25 min)
6. **F-02 / F-04** — Flag ocupado para Imprimir y Generar todos, botón deshabilitado y confirmación con cantidad de páginas. (~40 min)
7. **P-04** — Reindexar la caché por `(área, hash formato, escala)` o eliminarla; evita el peor caso de ~500 MB. (~40 min)
8. **A-04** — README raíz + `pyinstaller`, `ruff` y `pytest-cov` en requirements de desarrollo. (~30 min)

### Mediano plazo
- **P-02 / A-02**: una sola instancia de Excel por lote y evaluar preview sin COM.
- **P-05**: parser por streaming con detección temprana de formato; objetivo < 1 s para 30.000 filas.
- **A-01**: extraer el controlador de preview y el servicio de generación; tests de flujo reales.
- **A-03**: cola de mensajes al hilo principal.
- **F-07, F-08, F-09, F-10**: mensajes de estado imposibles, gestión de presets, atajos y decisión de portabilidad de la config.

### Lo que NO está mal: no tocar
- **Parser y deduplicación**: muy bien cubiertos (ambos formatos, archivo real, PLU repetido, códigos alternativos, conflictos, líneas desconocidas).
- **Saneamiento de presets/JSON**: valores fuera de rango corregidos, JSON corrupto devuelve defaults y el guardado es atómico (`tmp.replace`).
- **Cierre normal de Excel**: `Close(False)`/`Quit()` en `finally` y `CoInitialize` correcto para hilos COM.
- **Lectura de archivos abiertos en Excel**: verificada, 5.000 filas en 0,21 s.
- **Arranque de la UI**: 0,13 s con 30.424 filas; DPI awareness y tamaños mínimos razonables.
- **Mensajes de error de CLI/parseo**: claros, con fallback a diálogo cuando corre sin consola.
- **Diseño del empaquetado**: script reproducible, icono generado, LEEME con requisito de Excel.

---

## 7. Anexo — comandos ejecutados y resultados clave

```
python -m pytest -q --tb=short --durations=10
→ 62 passed in 31.12s
→ más lentos: test_exporta_pdf_de_una_pagina 8.49s; setups de preview ~4s; reales 3.18s y 2.05s

python -m compileall -q stocky
→ OK

python -m ruff / pyflakes / coverage
→ No module named ruff / pyflakes / coverage (no medible)

python -m pip index versions openpyxl|pillow|pypdfium2|pywin32
→ openpyxl 3.1.5 (última); pillow 12.2.0 (hay 13.0.0); pypdfium2 5.14.0 (última); pywin32 312 (última)

Mediciones (scripts en %TEMP%\opencode, datos reales de Downloads):
→ read_report 30.424 filas: 1.47 / 2.09 / 2.25 s (mediana 2.09 s); pico 29.3 MB
→ sintético 5.000 filas: 0.22 s; con el archivo abierto en Excel: 0.21 s
→ build_workbook área 28 (3.685 filas): 1.17 s normal / 2.46 s con bordes; save 2.44 s
→ preview área 09: 0.05 + 3.61 + 0.20 = 3.85 s (3 páginas)
→ preview área 99: 0.06 + 3.39 + 0.11 = 3.56 s (2 páginas)
→ preview área 28: 1.64 + 4.50 + 3.87 = 10.01 s (89 páginas)
→ caché PNG área 28: 25.6 MB por entrada (294 KB/página); peor caso 20 entradas ≈ 511 MB
→ import: base 0.05 s; +parser 0.69 s; +ui 0.96 s
→ App.__init__ con 30.424 filas y 6 áreas: 0.13 s

Entorno:
→ %TEMP%: 23 carpetas stocky_* (hasta 2.6 MB)
→ EXCEL.EXE /automation -Embedding: 2 procesos vivos desde 22-10-2026
→ dist/Stocky.exe: 34.1 MB
```

---

## 8. Cierre post-rediseño (2026-10-25)

La rama `stocky-rapida-liviana` reemplazó el camino Excel/COM por uno nativo.
**Excel ya no es requisito** para abrir, previsualizar, generar PDF ni imprimir.

### Qué cambió frente a esta auditoría

| Hallazgo | Estado |
| --- | --- |
| F-05 / P-05 temporales y parser lento | Resuelto: parser por streaming y limpieza de `%TEMP%\stocky_*`. |
| F-03 / P-01 preview regenerada al cambiar de pestaña | Resuelto: un PDF por área y canvas que renderiza solo páginas visibles. |
| P-03 / F-06 trabajos concurrentes | Resuelto: un `JobRunner` cancelable con entrega en el hilo de Tk. |
| P-06 bordes del xlsx | Resuelto: con ambos estilos en «ninguno» solo se marca el encabezado. |
| F-01 dependencia de Excel | Eliminada: PDF con fpdf2, impresión con `PrintDlgW`, entrada `.xlsx`/`.csv`. |
| P-02 / F-02 lote e impresión | Lote de PDFs con progreso/cancelación; impresión del área activa con diálogo de Windows. |

### Métricas

| Medición | Antes | Ahora |
| --- | --- | --- |
| Tests | 62 | **128** (19,6 s) |
| `read_report` 30.424 filas (.xlsx) | 2,09 s (mediana) | **1,75 s** |
| `read_report` 32.501 filas (.csv) | — | **0,31 s** |
| `build_document` área 28 (3.685 filas) | — | **0,48 s** (10 pt) / 1,99 s (16 pt) |
| `build_workbook` área 28, sin bordes | 1,17 s | **0,42 s** |
| PDF área 28 (3.685 filas, 92 páginas) | 1,806 s | **1,038 s** |
| PDF área 09 | 0,181 s | **0,104 s** |
| `import stocky.app` | 0,96 s con UI | **0,032 s** (sin `openpyxl` ni Tk) |
| `%TEMP%\stocky_*` | 58 carpetas, 9,2 MB | **0** tras el cierre |
| `dist/Stocky.exe` | 34,1 MB | **38,9 MB** (onefile, sin Excel) |

El CSV real (`stock 23-10.csv`, CP1252, pipes, 8.096.400 bytes) se lee completo
con 32.501 filas, 66 áreas, 4.111 códigos alternativos y 0 líneas desconocidas.
La optimización de `pdfgen` mantuvo la salida pixel-idéntica (comparación con
pypdfium2 en las páginas 1, media y última de las áreas 09 y 28); los arreglos
posteriores de encabezados solo cambian la cabecera cuando el texto no entraba.

**Objetivo pendiente:** el primer render del área 28 tarda ~1,6 s (0,48 s de
layout + 1,15 s de PDF), todavía por encima de los 0,4 s del plan. Cambiar de
pestaña ya no regenera: el PDF queda cacheado por área y formato.

### Impresión nativa

`PrintDlgW` (`ctypes`) devuelve el HDC configurado por el usuario: impresora,
copias, rango y propiedades del papel. Cada página se rasteriza a 300 dpi y se
escala al área imprimible sin recortes. Se liberan `hDevMode`, `hDevNames` y el
DC. El smoke test con el `.exe` abrió el CSV real, mostró la ventana y cerró
limpio: el proceso hijo salió, no quedaron procesos ni temporales.

### Revisión de código con contexto fresco

La revisión del branch completo encontró un bug crítico y varios importantes;
se corrigieron antes de integrar:

- **Pestañas por identidad, no por índice**: al agregar o recrear un área, su
  pestaña podía quedar en otro orden y «Imprimir», «Guardar Excel» o «Abrir PDF»
  actuaban sobre el área equivocada. Ahora cada frame conoce su área y las nuevas
  pestañas se insertan en su posición. Test: sacar y volver a poner un área y
  recorrer todas las pestañas.
- **Acciones durante el lote/impresión**: se deshabilitan los botones que envían
  trabajos y se rechaza imprimir durante el lote (antes podía reemplazar el
  callback del lote y dejarlo colgado). La vista previa se reprograma al terminar.
- **Temporales de la vista previa**: cada generación escribe un archivo nuevo y
  cierra el PDFium anterior antes de borrar el viejo; un error de render ya no
  rompe el callback de Tk.
- **Cierre durante la impresión**: pide confirmación y no borra el PDF mientras
  el hilo de impresión sigue vivo.
- **Layout a 14–16 pt**: precios y códigos ya no se parten en dos líneas (se
  achica la fuente) y los encabezados se ajustan al ancho de su columna.
- **Rendimiento del layout**: `font_files` se cachea; el área 28 pasó de 2,04 s
  a 0,48 s a 10 pt.
- **Diálogo de impresión**: los errores de `CommDlgExtendedError` se traducen
  («No hay una impresora predeterminada configurada», etc.) y los handles
  `hDevMode`/`hDevNames` se liberan también en el camino de error.

Una segunda revisión, acotada a esos arreglos, encontró cuatro importantes:

- **Áreas durante un trabajo**: los checkboxes y «Todas»/«Las de siempre» se
  deshabilitan mientras se imprime o se genera el lote; si algo los toca, el
  estado se revierte y no se borra el PDF de una impresión encolada.
- **Mensajes finales**: el refresco pendiente se reprograma solo si hubo un
  cambio real (`_preview_pending`) y conserva el «Listo» o el «enviada a la
  impresora» al terminar, en vez de pisarlo a los 150 ms.
- **Generaciones huérfanas**: cada refresco descarta los `area-NN-*.pdf` viejos
  o de trabajos cancelados; el código alternativo tampoco se parte a 16 pt.
- **Cierre y pestañas**: la remoción de pestañas tolera errores de Tk y
  `JobRunner.is_alive` reemplaza el acceso al hilo privado al decidir si se
  puede borrar el temporal. Tests nuevos cubren lote real, cierre imprimiendo,
  limpieza de generaciones y bloqueo de áreas.

La revisión de seguimiento encontró dos regresiones reales del primer arreglo,
ya corregidas:

- **Preview suplantado por el lote**: si había un render en vuelo al iniciar
  «Generar todos», su callback se descartaba y la vista quedaba vieja o vacía.
  Ahora, al terminar, se regenera si no hay preview para el área activa o si su
  formato no coincide.
- **Mensaje de impresión**: un debounce armado antes de imprimir podía pisar
  «enviada a la impresora» o «Impresión cancelada»; ahora se reprograma y se
  conserva el mensaje, salvo que otro mensaje más nuevo lo reemplace.
- Además: cancelar el lote ya no abre el Explorador, los PDFs de un trabajo en
  vuelo no se borran antes de que su callback los abra, y un error de borrado
  no tapa el error original de `write_pdf`.

### Pendientes de verificación manual

- Imprimir en una **impresora real** (el diálogo y el DC están verificados; falta
  el papel).
- Comparar visualmente los PDF 9, 28 y 99 contra los que generaba la versión con
  Excel antes de retirar `stocky/pdf.py`.
- Bajar el primer render del área 28 de ~1,6 s a 0,4 s (layout + PDF).
