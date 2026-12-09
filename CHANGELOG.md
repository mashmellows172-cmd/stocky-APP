# Cambios de Stocky

## v2026.12.08

- Indicador unificado de acciones y progreso (`StatusFeedback`): insignia
  semántica (`•` listo, `◐` procesando animado, `✓` positivo, `⚠` aviso, `✕`
  error), barra de progreso determinada/indeterminada con porcentaje e
  historial de «Actividad» consultable en la barra inferior y en impresión por
  lote.
- Splash de arranque estilizado y cursor ocupado durante tareas largas; las
  vistas previas por lote ahora muestran progreso por área y conservan los
  avisos de impresión junto al resultado del envío CSV.
- Envío de CSV por correo mejorado: respaldo SMTP (Gmail / servidor propio)
  cuando Outlook clásico no está disponible en modo automático, pasos en vivo,
  detección de envíos previos sin confirmar y validación completa del diálogo
  de configuración.
- Integración completa del diálogo «Actualizaciones» (`UpdateDialog`) con
  GitHub para ejecutables portables y código fuente, incluyendo progreso por
  bytes y reinicio automático opcional.
- Exportación normalizada para bases de datos externas (`stock_actual.csv` de
  13 columnas UTF-8-SIG/CRLF y `stock_actual.json` versionado) y
  sincronización automática sin privilegios de administrador (`sync_csv.py`,
  `sync_ui.py`) hacia carpeta local/nube con escritura atómica, Telegram Bot,
  GitHub Contents API y Webhook HTTPS, con deduplicación SHA-256, validación
  estricta de URLs/rutas y vigilancia pasiva de carpeta (`FolderWatcher`).
- Soporte de reportes `.txt` separados por `|` en `parser.py` (con
  deduplicación de códigos de barras en líneas de continuación) y caché por
  página al imprimir múltiples copias en `printing.py`.
- Correcciones en `jobs.py`, `printing.py`, `preview.py`, `updater.py`,
  `theme.py` y suite de pruebas / CI (`tests/test_sync_csv.py`,
  `tests/test_sync_ui.py`, `tests/test_printing.py`, `tests/test_parser.py`).

## v2026.12.01

- El portable busca versiones estables en GitHub y ofrece «Actualizar al cerrar».
  Verifica el SHA-256 y conserva una copia del ejecutable anterior.
- GitHub Actions compila y publica el ejecutable Windows x64 al subir una
  etiqueta que coincida con la versión del código en main.
- El selector de fuentes muestra las familias que usa el PDF. La vista previa,
  el relleno «Sin color», la densidad y el contorno punteado reflejan los ajustes.
- El lote puede adjuntar el CSV original con Outlook clásico. La cuenta emisora
  y el contacto se configuran localmente. El envío se activa por lote.
- Validación local: PDFs de ejemplo, simulación de Outlook, descarga desde
  GitHub, reemplazo tras el cierre y compilación portable. El reemplazo se
  comprobó con archivos de prueba. Sigue pendiente el envío con la cuenta real
  y la comprobación en el equipo de trabajo.
