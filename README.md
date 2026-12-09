# Stocky

Panel de escritorio para convertir el **Listado de Existencias** del SAI en PDFs
por área, listos para imprimir o guardar como Excel. Ya no necesita Microsoft
Excel: lee `.xlsx` y `.csv`, arma la vista previa, el PDF y la impresión de forma
nativa.

## Qué hace

- Abre el reporte arrastrándolo sobre `Stocky.exe` (o el acceso directo) o
  pasándolo como argumento: `Stocky.exe "stock 23-10.csv"`.
- Entiende el formato histórico separado por `|` (CSV o `.txt` en CP1252 o
  UTF-8) y el reporte en columnas dentro de Excel.
- Muestra **una pestaña por área** con vista previa paginada; solo renderiza las
  páginas visibles.
- Ajusta fuente, tamaño, densidad, colores, bordes, márgenes, orientación,
  columnas y encabezado extra, con presets guardables.
- Inspector plegable con accesos a **Formato**, **Áreas** y **Presets**,
  búsqueda de áreas y controles rápidos de densidad y orientación.
- Códigos de barras **EAN-13** escaneables en la vista previa, los PDF y la
  impresión cuando el código del artículo es válido. Se pueden desactivar por área.
- **Abrir PDF**: abre el PDF temporal del área activa.
- **Guardar Excel**: guarda el `.xlsx` del área activa junto al reporte.
- **Imprimir**: abre el diálogo de Windows (impresora, copias, rango de páginas,
  propiedades de papel/orientación/calidad) e imprime el área activa.
- **Imprimir seleccionadas**: en un reporte CSV, «Configurar correo» permite
  guardar localmente la cuenta emisora de Outlook clásico y el contacto de
  «Enviar a Bryan J.». El campo «Para» admite otro destinatario. Si activás
  «Enviar CSV al terminar», Stocky adjunta el CSV original tras un lote exitoso
  y evita duplicar el envío al mismo destinatario ese día.
- **Generar todos**: crea un PDF por área marcada en `Stock AAAA-MM-DD`, con
  progreso y cancelación. No genera Excel.
- **Sincronizar** (`Ctrl+Shift+S`) y **Nube / Sync**: exporta una base
  normalizada (`stock_actual.csv` y `stock_actual.json`) y la sincroniza sin
  permisos de administrador hacia una carpeta local/OneDrive/Drive/Dropbox,
  Telegram Bot, GitHub o Webhook HTTPS, con opción de disparo automático al
  abrir reportes o al detectar archivos nuevos en una carpeta vigilada.

Los PDFs y Excel se guardan en la carpeta `Stock AAAA-MM-DD` junto al reporte.
La configuración y los presets viven en `%APPDATA%\Stocky\config.json`.

## Usar Stocky en otra PC

Copiá **sólo `dist/Stocky.exe`** a una carpeta de usuario en Windows 10/11
x64. Abrilo con doble clic para elegir un reporte, o arrastrá el archivo
`.xlsx` o `.csv` sobre el ejecutable. Funciona con una cuenta estándar, sin
instalar Python, pip, Excel ni paquetes adicionales.

Stocky incluye el intérprete y las bibliotecas de la aplicación. Al abrirlo usa
la carpeta temporal del usuario. Para guardar un PDF o Excel se necesita permiso
de escritura junto al reporte. El ejecutable carece de firma digital y la
política de un equipo administrado puede limitar su ejecución.

El ejecutable publicado como **v2026.11.24** pesa **32.836.391 bytes**. Su SHA-256 es
`f91d79f6ed614ce927069eb22267a2b0044a5e8a04e884a42fa4737d5b73acae`.
En la PC de desarrollo con Windows 11 x64 abrió el reporte, mostró el inspector y
la vista previa, y cerró sin elevación. [Alcance de la verificación](docs/superpowers/specs/2026-11-23-panel-ajustes-ios-design.md#verificación-del-ejecutable--2026-11-24).

## Desarrollo

Para trabajar con el código se necesita Python 3.12 o superior (probado en 3.14).

```powershell
python -m pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -q
python -m pytest -q -m slow      # usa los reportes reales de Downloads
```

Sin interfaz gráfica, la app muestra el uso y devuelve código 2:

```powershell
python stocky/app.py
```

### Estructura

| Archivo | Rol |
| --- | --- |
| `stocky/app.py` | Entrada: valida argumentos y abre la UI con imports diferidos. |
| `stocky/parser.py` | Lee `.xlsx`/`.csv` y produce `StockReport`. |
| `stocky/layout.py` | Motor único: columnas, cortes de texto y páginas. |
| `stocky/pdfgen.py` | Escribe el PDF con fpdf2. |
| `stocky/preview.py` | Canvas que renderiza solo páginas visibles (pypdfium2). |
| `stocky/printing.py` | Diálogo `PrintDlgW` e impresión raster con pywin32. |
| `stocky/ui.py` | Panel, pestañas, presets, lote y acciones. |
| `stocky/export.py` | Exportación `.xlsx` del área activa. |
| `stocky/jobs.py` | Un hilo de trabajo cancelable que entrega en el hilo de Tk. |
| `stocky/sync_csv.py` | Normalización (`stock_actual.csv`/`.json`), sync carpeta/Telegram/GitHub/Webhook y `FolderWatcher`. |
| `stocky/sync_ui.py` | Diálogo modal «Sincronización y Nube» (`SyncConfigDialog`). |

## Exportación normalizada y sincronización en la nube

Stocky puede alimentar bases de datos externas, planillas o bots manteniendo
**cero privilegios de administrador**: no escribe en `HKLM`, no instala
servicios de Windows, no solicita elevación UAC, no abre puertos en escucha y
usa únicamente la biblioteca estándar de Python.

### Archivos generados

- **`stock_actual.csv`**: CSV RFC-4180 (UTF-8 con BOM y fin de línea `CRLF`)
  con 13 columnas normalizadas (`area`, `area_nombre`, `rubro`, `plu`,
  `codigo_barras`, `codigos_alternativos`, `descripcion`, `un_emp`,
  `un_despa`, `existencia`, `disponible`, `precio`, `costo`).
- **`stock_actual.json`**: JSON UTF-8 con `schema_version: 1`, metadatos del
  reporte (`generated_at`, `source_file`, `dependencia`, `fecha`, `hora`,
  `item_count`) e `items`.
- **Copia del CSV original** (opcional): nombre sanitizado sin caracteres de
  control ni nombres reservados de Windows.

### Canales y seguridad

- **Carpeta local / nube (OneDrive, Google Drive, Dropbox)**: escribe archivos
  temporales en la misma carpeta, ejecuta `fsync` y reemplaza atómicamente con
  `os.replace`, evitando lecturas parciales.
- **Telegram Bot**: envía `stock_actual.csv` (y opcionalmente
  `stock_actual.json`) mediante `sendDocument` sobre HTTPS. Incluye prueba de
  conexión (`getMe`/`getChat`) y redacción automática del token en mensajes de
  error.
- **GitHub (Contents API)**: crea o actualiza (`GET` + `PUT` con `sha`) los
  archivos normalizados en el repositorio/rama/carpeta indicados, validando
  estrictamente propietario, repositorio, rama y ruta remota.
- **Webhook HTTPS**: envía JSON + CSV (`POST` o `PUT`) con cabecera
  `X-Stocky-SHA256`. Rechaza URLs no HTTPS (salvo `localhost`, `127.0.0.1` o
  `[::1]`), rechaza credenciales embebidas (`user:pass@`) y elimina cabeceras
  sensibles (`Authorization`, `Cookie` o cabecera personalizada) ante
  redirecciones entre orígenes distintos.
- **Deduplicación y automatización**: registra el SHA-256 por canal y destino en
  `%APPDATA%\Stocky\sync\state.json` para omitir envíos repetidos (la acción
  manual «Sincronizar» fuerza el reenvío). La vigilancia pasiva de carpeta
  (`FolderWatcher`) sondea `.csv`, `.txt` y `.xlsx` ignorando
  `stock_actual.csv`, `stock_actual.json` y archivos temporales.

## Construir el ejecutable

La PC de desarrollo necesita Python para Windows x64 (`win-amd64`) y el runtime de Visual C++ x64
con `mfc140u.dll`, que el script incluye en el ejecutable para que pywin32
funcione también en el destino. Desde la raíz del proyecto:

```powershell
$entorno = Join-Path $env:TEMP ("stocky-build-" + [guid]::NewGuid())
python -m venv $entorno
$pythonStocky = Join-Path $entorno "Scripts\python.exe"
$pyinstaller = Get-Content requirements-dev.txt | Where-Object { $_ -match '^pyinstaller==' }
& $pythonStocky -m pip install -r requirements.txt $pyinstaller
& $pythonStocky herramientas/construir_exe.py
```

El script genera `dist/Stocky.exe` y `dist/LEEME Stocky.txt`. Podés entregar
el LEEME como guía. El acceso directo de desarrollo es opcional.

## Actualizar el portable

La primera versión que incluye el actualizador debe copiarse una vez. Guardá
el ejecutable en una carpeta donde tu cuenta tenga permiso de escritura.
Stocky busca publicaciones estables al abrir un reporte. Cuando hay una nueva,
elegí **Actualizar al cerrar**. La descarga se verifica con SHA-256 y se aplica
al cerrar Stocky después de terminar los trabajos activos. La versión anterior
queda junto al ejecutable con el sufijo `.previous.exe`.

Si Windows, la red o una carpeta bloquean el reemplazo, la versión anterior
sigue disponible. Un fallo al reemplazar se registra como
`Stocky.exe.update-error.txt` junto al ejecutable, si la carpeta admite escritura.

Para publicar una versión, actualizá `stocky/version.py` en `main` y subí la
etiqueta correspondiente, por ejemplo `v2026.12.01`. El flujo de GitHub Actions
compila en Windows, genera el SHA-256 y adjunta ambos archivos a la publicación.

## Notas

- Los temporales de vista previa se crean en `%TEMP%\stocky_*` y se borran al
  cerrar; al arrancar también se limpian los que quedaron de sesiones de más de
  24 horas.
- La impresión rasteriza a 300 dpi y ajusta cada página al área imprimible sin
  recortarla. Si una impresora falla, el PDF del área queda disponible en
  «Abrir PDF».
