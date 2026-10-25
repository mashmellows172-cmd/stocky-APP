# Stocky rápida y liviana — Diseño

**Fecha:** 2026-10-25
**Estado:** propuesto, pendiente de aprobación del usuario.
**Origen:** auditoría `docs/auditorias/2026-10-25-auditoria-stocky.md`.

## Intención

Convertir Stocky en una herramienta de uso diario que se sienta instantánea y que no dependa de
Microsoft Excel para previsualizar, exportar ni imprimir. La app seguirá haciendo lo mismo —
leer el listado del SAI, armar tablas de stock por área y entregarlas impresas o en PDF — pero
el trabajo pesado deja de delegarse a Excel.

El usuario confirmó dos cosas que habilitan el rediseño:

1. Las PC de uso **siempre tienen Excel**, así que no hace falta conservar compatibilidad de
   dependencia por miedo a romper una máquina sin Office.
2. El PDF **puede verse distinto** al actual siempre que sea una mejora estética y **no se
   pierda información**.

## Objetivos

- Vista previa perceptualmente instantánea: **≤ 400 ms** por cambio de formato, en cualquier área
  (hoy: 3,6–10 s).
- Generar el PDF de un área de 3.700 ítems en **≤ 1,5 s** (hoy: 4,5 s solo Excel + 1,6 s de xlsx).
- Eliminar Excel/COM del camino caliente: la app debe abrir, previsualizar, exportar e imprimir
  sin tener Office instalado.
- Mantener **toda** la información impresa: PLU, código principal y alternativos, rubro (si se
  muestra), descripción completa, disponible, precio, totales, fecha/hora/dependencia.
- Memoria acotada: **< 150 MB** de pico en el caso más grande (hoy la caché puede llegar a ~500 MB).
- Arranque de la UI ≤ 1 s en código y sin extraer 34 MB de Excel en cada preview.
- Estética mejorada: encabezado de página claro, tabla legible, cabecera de tabla repetida en
  cada página, numeración "Página X de Y", cortes de página limpios.

## No objetivos

- No cambian las reglas de parseo ni los dos formatos de entrada aceptados.
- No cambian los presets, sus nombres ni sus campos (misma persistencia y saneamiento).
- No se agregan funciones de negocio (stock mínimo editable, edición de datos, base de datos).
- No hay instalador, firma digital, versión web ni sincronización.
- No se toca el flujo de arrastrar el `.xlsx` sobre el ícono/acceso.

## Anti-objetivos (fracaso aunque "funcione")

- Que la vista previa difiera del PDF exportado.
- Que una descripción larga se corte o que falte una fila/código en el PDF.
- Que la app tarde más en abrir o en el primer preview que hoy.
- Que imprimir deje de funcionar en alguna impresora común.

## Restricciones

- Windows 10/11 de 64 bits, Python 3.14, Tkinter, papel Carta, UI en español.
- Un solo `.exe` portable sigue siendo el formato de entrega (no cambia el empaquetado en esta
  etapa; el arranque se mejora con imports diferidos).
- Sin dependencias con binarios nativos nuevos: se acepta **fpdf2** (+ fonttools, defusedxml),
  que es Python puro y LGPL-3, y se mantiene pywin32 para imprimir.
- Los archivos reales de prueba están en `tests/` o se referencian por variable de entorno.

## Enfoques considerados

1. **Optimizar lo actual conservando Excel.** Worker único, caché por formato, repintado
   incremental y bordes bajo demanda. Reduciría las repeticiones a ~0 s, pero **cada formato
   nuevo sigue costando 3,5–4,5 s** porque Excel es el cuello de botella. Descartado como
   solución final; sus piezas útiles (concurrencia, limpieza, xlsx) se conservan.

2. **Híbrido: preview nativa y PDF por Excel.** Preview rápida dibujada en Python y exportación
   todavía por COM. Rápido de construir, pero implica **dos motores de layout** que se
   desincronizan: la preview dejaría de ser fiel al PDF, justo el anti-objetivo. Descartado.

3. **Motor de layout propio: un solo modelo, dos salidas (elegido).** Se calcula el documento
   una vez y de ese modelo salen el PDF (fpdf2) y la preview (el mismo PDF renderizado con
   pypdfium2, ya presente). La preview es, literalmente, el PDF final. Elimina Excel del
   camino, unifica la verdad y permite mejorar el diseño de página sin duplicar lógica.

## Arquitectura propuesta

```
StockReport ──► layout.py ──► documento (páginas, filas, anchos)
                   │                    │
                   │                    ├──► pdfgen.py (fpdf2) ──► PDF bytes
                   │                    │                            │
                   │                    │                            ├──► guardar PDF
                   │                    │                            ├──► preview.py (pypdfium2, página visible)
                   │                    │                            └──► printing.py (600 dpi + win32print)
                   │
                   └──► export.py (xlsx opcional, sin cambios de semántica)
```

### Módulos

- **`stocky/layout.py`** (nuevo): modelo de documento independiente de la librería de PDF.
  Calcula páginas, filas por página, anchos de columna por contenido, ajuste de descripción
  (achicar fuente y, si hace falta, envolver a dos líneas), alturas y saltos. Expone
  `build_document(report, area, fmt) -> Document`.
- **`stocky/pdfgen.py`** (nuevo): escribe el `Document` con fpdf2. Embebe Segoe UI (normal y
  negrita) desde `C:\Windows\Fonts`, define encabezado de página con banda de color, metadatos,
  cabecera de tabla repetida, pie con totales y "Página X de Y", orientación y márgenes del
  `Formato`. Devuelve bytes o escribe el archivo.
- **`stocky/preview.py`** (reescrito): recibe el PDF ya generado y renderiza **solo las páginas
  visibles**, con caché LRU de páginas (no del documento entero). Canvas único por área con
  scroll; al desplazarse pide páginas faltantes. Sin PNG de todo el documento.
- **`stocky/printing.py`** (nuevo): rasteriza a 600 dpi con pypdfium2 y envía a la impresora con
  `win32print`/`win32ui` + `PIL.ImageWin`. Sin Excel.
- **`stocky/export.py`**: conserva el xlsx (funcionalidad existente) y se optimiza para no aplicar
  bordes cuando no corresponde. Agrega `write_area_pdf`.
- **`stocky/ui.py`**: un solo worker con cola y token de cancelación; debounce 150 ms; repintado
  inmediato al cambiar de pestaña; estado con progreso por área; limpieza de temporales; botón
  "Imprimir" con confirmación de páginas; botones deshabilitados mientras hay trabajo.
- **`stocky/app.py`**: imports diferidos de UI y parser (el mensaje de uso no paga openpyxl).
- **`stocky/pdf.py`**: se retira el COM de Excel; queda reemplazado por `pdfgen` + `printing`.

### Flujo de una vista previa

1. Cambia una variable del formato (debounce 150 ms, se descarta el trabajo anterior).
2. El worker construye `Document` (en memoria, ~30–80 ms para 3.700 filas).
3. `pdfgen` escribe el PDF en un archivo temporal de sesión (~100–250 ms).
4. La pestaña activa muestra la página 1; las demás páginas se renderizan al hacer scroll.
5. Cambiar de pestaña repinta desde el PDF ya generado si el `Formato` no cambió (0 ms).
6. "Generar todos" recorre las áreas con una sola cola, informa "Área i de N" y permite cancelar.

## Especificación de página (mejora estética)

- Carta vertical u horizontal según `orientation`; márgenes configurables (0,8–2,0 cm).
- **Banda de título**: "ÁREA 09 · TELEFONIA" a la izquierda y, si existe, el encabezado extra a
  la derecha, sobre fondo suave con línea de acento.
- **Línea de metadatos**: dependencia · fecha · hora · cantidad de ítems · unidades, en gris.
- **Tabla**: cabecera repetida por página; columnas PLU, Código, [Rubro], Descripción,
  Disponible, Precio; números alineados a la derecha con separador de miles opcional; filas
  alternadas opcionales; bordes de celda y contorno de tabla según el preset.
- **Descripción**: ancho según `wide_desc`; si el texto no entra, primero reduce el cuerpo hasta
  el mínimo y luego envuelve a una segunda línea; nunca se recorta.
- **Códigos alternativos**: cada uno en su propia fila bajo el ítem, en cuerpo menor.
- **Pie**: "N ítems · U unidades" a la izquierda y "Página X de Y" a la derecha.
- Fuente: Segoe UI embebida (subset); si el preset pide otra familia instalada, se usa su TTF;
  si no existe, Segoe UI.

## Compatibilidad

- `Formato` conserva todos sus campos y significados. `min_stock` sigue filtrando ítems.
- Presets guardados siguen siendo válidos (mismo JSON).
- El xlsx generado conserva su estructura actual para quien lo use como planilla.
- La app deja de requerir Excel; `excel_available` y las pruebas COM se eliminan.
- Se mantiene pywin32 solo para imprimir (y para la herramienta de acceso directo).

## Objetivos de desempeño y cómo se verifican

| Métrica | Hoy | Objetivo | Verificación |
|---|---|---|---|
| Preview por cambio | 3,6–10 s | ≤ 0,4 s | `time.perf_counter` en `_render_worker` con áreas 9, 28 y 99 |
| PDF área 3.685 ítems | 4,5 s (Excel) | ≤ 1,5 s | benchmark `build_document` + `write_pdf` |
| Cambio de pestaña | 3,6–10 s | ≤ 0,05 s | repintado desde PDF existente |
| Pico de memoria del preview | hasta ~500 MB | < 150 MB | `tracemalloc` + páginas cacheadas acotadas |
| Arranque sin archivo | ~1,0 s + extracción | ≤ 0,5 s | `python -c "import stocky.app"` |
| Dependencia de Excel | obligatoria | ninguna | prueba en entorno sin `win32com` |

## Plan de pruebas

- **Layout**: paginación con 0, 1, 40 y 3.685 filas; anchos y ajuste de descripción; cambio de
  orientación y márgenes; `show_rubro`, `wide_desc`, `min_stock`.
- **PDF**: tamaño de página, orientación, cantidad de páginas; **extracción de texto con
  pypdfium2** y verificación de que aparecen todos los PLU, códigos (incluidos alternativos),
  descripciones, totales y "Página X de Y"; no pérdida de filas.
- **Preview**: render de la página visible; caché LRU acotada; invalidación al cambiar formato.
- **Impresión**: prueba con DC falso (sin impresora física) que verifica cantidad de páginas y
  llamadas de inicio/fin; prueba manual documentada en la PC del usuario.
- **UI**: selección de áreas, repintado sin regenerar, botones deshabilitados durante el lote,
  cancelación, cierre sin temporales.
- **Regresión**: los 62 tests actuales siguen pasando salvo los de COM, que se retiran junto con
  la dependencia; los tests de parser/presets/export no cambian de expectativa.
- **Comparación visual**: generar PDF viejo (Excel) y nuevo para las áreas 9, 28 y 99, revisar
  lado a lado y confirmar que el nuevo no pierde información.

## Etapas de implementación

1. **Núcleo nativo** (`layout.py`, `pdfgen.py`, preview con pypdfium2, `write_area_pdf`, botón
   "Abrir PDF"). Al terminar, la app ya no usa Excel para previsualizar ni exportar; imprimir
   sigue por Excel temporalmente.
2. **Impresión nativa** (`printing.py`) y retiro de `pdf.py`/win32com de la app; actualización de
   requirements y pruebas.
3. **Pulido de desempeño**: worker único y cancelación, repintado por pestaña, imports diferidos,
   parser por streaming, bordes bajo demanda, limpieza de temporales.
4. **Empaquetado y verificación final**: build `onedir` opcional para medir arranque (se conserva
   onefile como entrega), prueba en la PC del usuario con impresora real, README.

Cada etapa deja la app funcionando y con tests verdes; se puede parar en cualquier punto sin
dejar funcionalidad a medias.

## Riesgos y mitigaciones

- **fpdf2 LGPL-3**: uso interno sin modificaciones; se distribuye como dependencia, no se
  incorpora código al proyecto. Aceptable.
- **Métricas de fuente**: la paginación y el ajuste usan las métricas de fpdf2; la preview es el
  PDF renderizado, así que no puede desincronizarse.
- **Impresión raster**: 600 dpi es calidad de oficina; si una impresora falla, se conserva el PDF
  para imprimir desde el visor. Se valida con la impresora real del usuario.
- **Páginas distintas al PDF actual**: es un objetivo aceptado; se revisa visualmente antes de
  dar por cerrada la etapa.
- **Fuente pedida por el preset inexistente**: cae a Segoe UI sin romper.

## Decisiones de producto tomadas en el diseño

- **"Abrir PDF"** abre el PDF del área de la pestaña activa, tal como hoy, desde el temporal de
  la sesión. El lote ("Generar todos") guarda los PDFs en `Stock YYYY-MM-DD` junto al reporte.
  Para conservar el PDF de un área sola alcanza con generar el lote con esa única área marcada.
- **"Imprimir"** imprime **solo el área de la pestaña activa** y abre el diálogo de impresión de
  Windows para elegir impresora, copias, rango de páginas y propiedades (papel, orientación,
  calidad). El diálogo reemplaza la confirmación previa; si se cancela no se envía nada. Ver
  `2026-10-25-stocky-dialogo-impresion-design.md` (reemplaza la decisión anterior de imprimir
  directo a la predeterminada sin selector).
- **xlsx**: se mantiene la posibilidad de guardarlo, pero se desacopla del PDF (ver pregunta
  abierta al final). El lote rápido debe producir PDFs, no xlsx, para no arrastrar los ~3,6 s por
  área que cuesta openpyxl.

## Pregunta abierta para el usuario

¿"Generar todos" debe seguir escribiendo también el `.xlsx` de cada área, o basta con los PDFs?
Recomendación: **solo PDFs** en el lote y un botón aparte "Guardar Excel" para el área activa,
porque el xlsx era un paso intermedio para llegar al PDF y hoy es lo que más encarece el lote.

## Decisiones que quedan para el constructor

- Constantes exactas de anchos mínimos/máximos y umbral de reducción de fuente.
- DPI de impresión (600 por defecto) y manejo de impresoras sin soporte de tamaño Carta.
- Forma de cachear páginas (LRU por `(área, hash_formato, página)`).
- Diseño exacto del botón "Guardar Excel" si el usuario lo quiere.
