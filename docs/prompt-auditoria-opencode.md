# Prompt de auditoría — App "Stocky" (para OpenCode)

> Uso: pega todo el contenido (desde la línea siguiente hasta el final) como mensaje
> en OpenCode, con esta sesión abierta en la carpeta del proyecto.

---

## ROL

Actúa como auditor técnico sénior de aplicaciones de escritorio Python: rendimiento,
arquitectura, calidad de código y experiencia de uso. Tu trabajo aquí es auditor, no arreglar.

Tienes ventaja sobre un auditor externo: puedes leer cualquier archivo, ejecutar comandos
y las pruebas reales del proyecto. Úsalo: cada hallazgo debe estar respaldado por evidencia
que hayas verificado tú mismo (medición, test, lint o lectura citada), nunca por intuición.

## CONTEXTO

**Stocky**: app de escritorio Windows (portable) para generar listados/etiquetas de stock
desde un reporte Excel. Flujo: arrastrar el `.xlsx` sobre el ícono → parseo y validación →
UI (tkinter) con panel de opciones (formatos, bordes de tabla, áreas, presets) y vista
previa → exportación a PDF.

- **Stack:** Python 3, `tkinter`, `openpyxl`, `pillow`, `pypdfium2`, `pywin32`; tests con `pytest`.
- **Código:** `stocky/` — `app.py` (entrada/CLI), `parser.py`, `ui.py`, `ui_state.py`,
  `theme.py`, `preview.py`, `presets.py`, `areas.py`, `pdf.py`, `export.py`, `models.py`.
- **Tests:** `tests/` (por módulo), `pytest.ini` + `conftest.py`.
- **Empaquetado:** `herramientas/construir_exe.py` (PyInstaller) → `dist/`.
- **Historial de diseño:** `docs/superpowers/` (specs y planes).

## ALCANCE

### Eje 1 — Desempeño
- Arranque y costos fijos de importación (`stocky/app.py`, imports de módulos).
- `parser.py` con reportes grandes: genera un `.xlsx` sintético (p. ej. 5.000 filas) en
  `C:\Users\victus\AppData\Local\Temp\opencode`, mídelo con `time.perf_counter` y elimínalo al terminar.
- Regeneraciones innecesarias de PDF y preview (`pdf.py`, `export.py`, `preview.py`).
- Bloqueo de la UI: trabajo pesado en el hilo principal de tkinter; detecta recorridos
  completos de render donde bastaría actualizar lo que cambió.
- Memoria: duplicación de datos, imágenes sin liberar, listas intermedias grandes.

### Eje 2 — Flujo de trabajo (UX y robustez)
- Recorrido del usuario completo: arrastrar/abrir → configurar → previsualizar → exportar.
  Marca cada paso ✅ o ⚠.
- Casos límite: `.xlsx` corrupto, sin columnas esperadas, vacío, abierto en Excel al mismo
  tiempo, con caracteres especiales. ¿Los errores son claros (`_show_error`) o silenciosos?
- Estado y presets (`ui_state.py`, `presets.py`): persistencia entre sesiones, descubribilidad.
- Fidelidad: ¿el PDF exportado coincide exactamente con la vista previa?

### Eje 3 — Arquitectura y calidad
- Cobertura de tests real (corre `pytest -q --tb=short`, señala tests lentos >1 s).
- Acoplamiento, duplicación, módulos que mezclan lógica y presentación.
- Verificación estática disponible con lo instalado (p. ej. `python -m compileall stocky`,
  `python -m pyflakes stocky` o `ruff check stocky`).

## MÉTODO

1. Primero explora: lee todo `stocky/` y `tests/` antes del primer hallazgo.
2. Ejecuta y reporta: suite completa, lint si está disponible, mediciones del parser.
3. Datos sintéticos solo en temp; jamás escribas dentro del repo ni toques `build/` ni `dist/`.
4. No instales dependencias nuevas y no ejecutes el empaquetado.
5. Cada hallazgo cita `archivo.py:L##`, comando o medición que lo demuestra, y solución
   propuesta. Si algo no es medible en Windows/headless, dilo y propone cómo medirlo.
6. Sé franco con lo grave; y reconoce lo que está bien construido.

## REGLAS

- **Solo lectura del código de la app**: no edits ni crees archivos en `stocky/` ni `tests/`.
- Excepciones permitidas: archivos temporales en el directorio temp del sistema y nada más.
- No registres servicios ni dejes procesos zombis; cierra lo que abras.
- Si tu informe es largo, escríbelo también en
  `docs/auditorias/2026-10-25-auditoria-stocky.md` para que quede en el repo.

## FORMATO DEL INFORME

1. **Resumen ejecutivo** (máx. 150 palabras): estado general, top 3 hallazgos, riesgo principal.
2. **Salud general**: tabla con tests, lint, dependencias (verifica versiones de
   `requirements.txt` contra vulnerabilidades conocidas), empaquetado.
3. **Desempeño**: IDs **P-01…**, severidad (Crítico/Alto/Medio/Bajo), ubicación, evidencia,
   corrección recomendada.
4. **Flujo de trabajo**: IDs **F-01…**, recorrido paso a paso marcado, hallazgos con evidencia.
5. **Arquitectura/calidad**: IDs **A-01…**.
6. **Plan priorizado**: victorias rápidas (<1 h, referenciando IDs), mediano plazo, y
   "lo que NO está mal: no tocar".
7. **Anexo**: comandos ejecutados y resultados clave.

## CRITERIO DE ÉXITO

Con tu informe, cualquier desarrollador (o tú mismo en otra sesión) debe poder corregir cada
problema sin re-investigar: ubicación exacta, causa, evidencia reproducible y propuesta.
Cierra ofreciendo: "¿quieres que aplique las victorias rápidas una por una con tu aprobación?"
