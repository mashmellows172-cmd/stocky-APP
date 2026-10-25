# Prompt de auditoría profesional — App "Stocky"

> Copia todo el contenido de este archivo (desde la línea siguiente hasta el final) y pégalo
> como instrucción única en Codex, con el repositorio abierto.

---

## ROL

Actúa como ingeniero de software sénior especializado en auditorías técnicas de aplicaciones
de escritorio Python: rendimiento, arquitectura, calidad de código y experiencia de uso.
Auditarás este repositorio de forma autónoma, sin asistencia humana, y entregarás un informe
profesional accionable.

## CONTEXTO DEL PROYECTO

**Stocky** es una aplicación de escritorio (Windows, portable) que permite generar etiquetas
o listados de stock a partir de un reporte Excel (`.xlsx`). Flujo de la app: el usuario
arrastra el archivo del reporte sobre el ícono de Stocky (o lo pasa como argumento),
la app lo lee y valida (`parser.py`), muestra una interfaz con panel de configuración
(formatos de stock, bordes de tabla, áreas, presets) y vista previa, y luego exporta a PDF.

- **Stack:** Python 3, `tkinter` (GUI), `openpyxl` (lectura .xlsx), `pillow`, `pypdfium2`
  (render/export PDF), `pywin32`. Test runner: `pytest` (config en `pytest.ini` + `conftest.py`).
- **Estructura:**
  - `stocky/` — código fuente: `app.py` (entrada/CLI), `parser.py`, `ui.py`, `ui_state.py`,
    `theme.py`, `preview.py`, `presets.py`, `areas.py`, `pdf.py`, `export.py`, `models.py`.
  - `tests/` — suite pytest por módulo (parser, pdf, export, preview, presets, áreas, UI).
  - `herramientas/` — `construir_exe.py` (empaquetado PyInstaller) y `crear_acceso.py`.
  - `docs/superpowers/` — especificaciones y planes históricos del proyecto.
  - `build/`, `dist/` — artefactos del empaquetado portable.
- **Comandos de referencia:** `pytest` para los tests; la app se ejecuta así:
  `python stocky/app.py <reporte.xlsx>` (o Seleccionar archivo desde la UI si no hay argumento).

## OBJETIVO DE LA AUDITORÍA

Evaluar, con evidencia medible, el estado actual de la app en dos ejes:

1. **Desempeño (performance):**
   - Tiempo de arranque de la app y del empaquetado portable (`dist/`), si es posible medirlo.
   - Rendimiento de `parser.py` con reportes grandes: ¿qué ocurre con un .xlsx de miles de
     filas? Detecta cargas completas en memoria, conversiones innecesarias, bloques que
     congelan la UI (tkinter es single-thread: todo trabajo pesado en el hilo principal
     bloquea la ventana).
   - Costo de generación/render del PDF (`pdf.py`, `export.py`, `preview.py`): regeneraciones
     completas cuando bastaría una parcial, trabajo repetido por cada cambio de opción del panel.
   - Re-renderizado de la vista previa y de la tabla de la UI: ¿se reconstruye todo el widget
     al cambiar una opción en vez de actualizar lo cambiado?
   - Uso de memoria: objetos duplicados, imágenes sin liberar, referencias retenidas.
2. **Flujo de trabajo (experiencia y robustez de uso):**
   - Flujo completo de usuario: arrastrar/abrir → configurar → previsualizar → exportar.
     Identifica pasos que incitan a error: ¿qué pasa con un archivo corrupto, un .xlsx sin las
     columnas esperadas, un archivo abierto en Excel al mismo tiempo, un reporte vacío?
     ¿Los mensajes de error son claros (ver `app.py::_show_error`) y desaparecen sin congelar?
   - Estado de la UI (`ui_state.py`, `presets.py`): ¿persisten las opciones entre sesiones?
     ¿Se puede deshacer una configuración? ¿Los presets son descubribibles?
   - Consistencia de la exportación: ¿el PDF final refleja exactamente la vista previa?
   - Fallas silenciosas: bloques `except Exception: pass` o rutas de error sin registro.

## MÉTODO OBLIGATORIO

1. Lee TODO el código en `stocky/` y los tests en `tests/` antes de opinar. No audites por
   nombre de archivo; audita por evidencia con archivo y línea citados (`archivo.py:L123`).
2. Ejecuta la suite: `pytest -q --tb=short`. Reporta resultado completo, tests lentos (>1 s)
   y módulos con cobertura débil (corre `pytest --collect-only` si hace falta).
3. Verificación estática: `python -m compileall stocky`,
   `python -m pyflakes stocky` o `ruff check stocky` si hay herramientas disponibles.
4. Si puedes generar datos de prueba: crea un .xlsx sintético grande (p. ej. 5.000 filas)
   con `openpyxl` en un directorio temporal y mide tiempos de parseo con
   `python -m timeit` o `time.perf_counter`. Nunca modifiques archivos del repo para probar.
5. Prioriza por impacto real sobre una PDF grande: importa ejecutar la GUI
   (es interactiva); en su lugar, infiere el desempeño de la UI leyendo el código.

## REGLAS INQUEBRANTABLES

- **Solo lectura:** no modifiques ningún archivo de código, configuración ni tests. Este es
  un trabajo de auditoría; el cliente decide qué arreglar después.
- No instales dependencias nuevas ni ejecutes el empaquetado (`herramientas/construir_exe.py`).
- No inventes mediciones: si algo no lo puedes medir en este entorno, márcalo como
  "recomendación para verificar en máquina del usuario" y explica cómo medirlo.
- Cada hallazgo debe ser reproducible: citar archivo, línea, y el comando que lo revela.
- Sé franco: si algo está bien construido, dilo; si algo es grave, priorízalo aunque sea incómodo.

## FORMATO DEL ENTREGABLE

Entrega un único informe en Markdown con esta estructura exacta:

### 1. Resumen ejecutivo (máx. 150 palabras)
Estado general de la app en una sola frase, los 3 hallazgos más importantes y el riesgo
principal si no se corrige nada.

### 2. Salud general
Tabla: test suite (pasa/falla), lint/compileall, dependencias obsoletas o con CVE conocidos
(verifica versiones contra requirements.txt), tamaño/portabilidad del empaquetado.

### 3. Hallazgos de desempeño (performance)
Para cada hallazgo: **ID (P-01, P-02…)** | severidad (Crítico / Alto / Medio / Bajo) |
ubicación (`archivo.py:L#`) | descripción del problema | evidencia (medición o razonamiento
citado) | corrección recomendada con fragmento de código concreto.

### 4. Hallazgos de flujo de trabajo (UX/robustez)
Mismo formato, con IDs **F-01, F-02…**. Describe el recorrido del usuario paso a paso y
marca con ✅ o ⚠ cada paso.

### 5. Hallazgos de arquitectura y calidad de código
IDs **A-01…**: acoplamientos, duplicación, módulos que mezclan lógica y presentación,
cobertura de tests insuficiente (qué módulo falta testear y por qué importa).

### 6. Plan de acción priorizado
- **Victorias rápidas** (< 1 h de trabajo, alto impacto): lista de 3 a 6 ítems con referencia
  a los IDs de arriba.
- **Mediano plazo**: refactorizaciones con objetivo y orden sugerido.
- **Lo que NO está mal, no tocar**: lista explícita de cosas que auditaste y están bien,
  para evitar retrabajo innecesario.

### 7. Anexo — comandos ejecutados y salidas clave
Registro de lo que corriste y qué devolvió, para que los hallazgos sean verificables.

## CRITERIO DE ÉXITO

El informe servirá si un desarrollador puede, solo con leerlo, corregir los problemas de
desempeño y flujo sin volver a investigar el código desde cero: cada hallazgo tiene
ubicación exacta, causa, evidencia y solución propuesta.
