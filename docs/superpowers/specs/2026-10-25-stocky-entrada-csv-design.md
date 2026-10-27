# Entrada `.csv` — diseño corto

## Intención

El listado de existencias del SAI a veces llega como texto `.csv` en vez de
`.xlsx`. La app debe abrirlo igual, sin Excel y sin pedir conversión.

## Formato real

`stock 23-10.csv`: 8.096.400 bytes, CP1252, CRLF, campos separados por `|`,
32.501 filas, 66 áreas, 0 líneas desconocidas, 0 conflictos, 4.111 códigos
alternativos. Es el mismo formato histórico que ya lee `parse_rows`; no es un
CSV con comas.

## Enfoque

- `read_report` despacha por extensión: `.csv` → texto; resto → Excel.
- Decodificación: `utf-8-sig`, luego `cp1252`, luego `latin-1` (nunca falla).
- `splitlines()` + `parse_rows`; si no hay ningún `|`, error controlado
  «Formato no soportado».
- No se toca layout, preview, PDF ni impresión: el `StockReport` es el mismo.

## No objetivos

- CSV genérico separado por comas: no es el formato del SAI.
- Detección por contenido cuando la extensión no es `.csv`.

## Pruebas

CP1252 con tilde en «Área», UTF-8 con BOM, archivo sin pipes y el CSV real
completo (filas, áreas, unidades y metadatos).
