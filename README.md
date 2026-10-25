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
- **Abrir PDF**: abre el PDF temporal del área activa.
- **Guardar Excel**: guarda el `.xlsx` del área activa junto al reporte.
- **Imprimir**: abre el diálogo de Windows (impresora, copias, rango de páginas,
  propiedades de papel/orientación/calidad) e imprime el área activa.
- **Generar todos**: crea un PDF por área marcada en `Stock AAAA-MM-DD`, con
  progreso y cancelación. No genera Excel.

Los PDFs y Excel se guardan en la carpeta `Stock AAAA-MM-DD` junto al reporte.
La configuración y los presets viven en `%APPDATA%\Stocky\config.json`.

## Requisitos

- Windows 10/11 de 64 bits.
- Para el `.exe`: nada más. Para desarrollo: Python 3.12 o superior (probado en
  3.14) y las dependencias de `requirements.txt`.

## Desarrollo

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

```powershell
python herramientas/construir_acceso.py   # ícono + Stocky.lnk
python herramientas/construir_exe.py      # dist/Stocky.exe + LEEME
```

`dist/Stocky.exe` es portable de un solo archivo. Windows puede mostrar
SmartScreen por no estar firmado; se abre con «Más información → Ejecutar de
todas formas».

## Notas

- Los temporales de vista previa se crean en `%TEMP%\stocky_*` y se borran al
  cerrar; al arrancar también se limpian los que quedaron de sesiones de más de
  24 horas.
- La impresión rasteriza a 300 dpi y ajusta cada página al área imprimible sin
  recortarla. Si una impresora falla, el PDF del área queda disponible en
  «Abrir PDF».
