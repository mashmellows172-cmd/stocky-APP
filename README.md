# Stocky

Panel de escritorio para convertir el **Listado de Existencias** del SAI en PDFs
por área, listos para imprimir o guardar como Excel. Ya no necesita Microsoft
Excel: lee `.xlsx` y `.csv`, arma la vista previa, el PDF y la impresión de forma
nativa.

## Qué hace

- Abre el reporte arrastrándolo sobre `Stocky.exe` (o el acceso directo) o
  pasándolo como argumento: `Stocky.exe "stock 23-10.csv"`.
- Entiende el formato histórico separado por `|` (CSV en CP1252 o UTF-8) y el
  reporte en columnas dentro de Excel.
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
- **Generar todos**: crea un PDF por área marcada en `Stock AAAA-MM-DD`, con
  progreso y cancelación. No genera Excel.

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

El ejecutable del **24 de noviembre de 2026** pesa **32.836.391 bytes**. Su SHA-256 es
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

## Notas

- Los temporales de vista previa se crean en `%TEMP%\stocky_*` y se borran al
  cerrar; al arrancar también se limpian los que quedaron de sesiones de más de
  24 horas.
- La impresión rasteriza a 300 dpi y ajusta cada página al área imprimible sin
  recortarla. Si una impresora falla, el PDF del área queda disponible en
  «Abrir PDF».
