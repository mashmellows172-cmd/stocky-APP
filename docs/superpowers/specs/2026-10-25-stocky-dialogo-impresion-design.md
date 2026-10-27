# Diálogo de impresión nativo — diseño corto

## Intención

Al pulsar **Imprimir**, abrir el diálogo de impresión de Windows para ajustar
impresora, copias, rango de páginas y propiedades (papel, orientación, calidad)
sin depender de Excel. Reemplaza la confirmación `askyesno` y la impresión
directa a la impresora predeterminada.

## Objetivos

- Un solo diálogo del sistema, cancelable; si se cancela no se envía nada.
- Respetar impresora, copias, rango y DEVMODE elegidos.
- Ajustar cada página al área imprimible sin recortarla (centrada, proporcional).
- Costo mínimo: sin dependencias nuevas, sin COM, sin procesos externos.

## No objetivos

- No se agrega vista previa dentro del diálogo ni selección de páginas en la UI.
- No se rota automáticamente el contenido si cambia la orientación del papel.

## Enfoque elegido

`comdlg32!PrintDlgW` mediante `ctypes`, con `PD_RETURNDC` (devuelve un HDC ya
configurado), `PD_NOSELECTION` y `PD_NOCURRENTPAGE`. Se liberan `hDevMode` y
`hDevNames` al volver; el HDC se conserva para el trabajo de impresión y se
libera al terminar. Cada página se rasteriza a 300 dpi y se escala con PIL/GDI
al área imprimible del DC (`HORZRES`/`VERTRES`), centrada.

Alternativas descartadas:

- `win32ui.CreatePrintDialog`: falla en un proceso Python puro (`FindResourceEx`
  / recursos MFC), verificado en esta máquina.
- Diálogo Tk propio + `DocumentProperties`: más código, sin botón Propiedades.
- `ShellExecute("print")`: depende del visor PDF asociado y de Edge; más lento.

## Piezas

- `printing.PrintSettings`: HDC, primera/última página, copias; `release()`.
- `printing.ask_print_settings(page_count, owner)`: abre el diálogo y normaliza
  el rango; devuelve `None` si se cancela.
- `printing.print_pdf(pdf, dpi=300, settings=None)`: imprime solo el rango y
  libera el DC. Sin `settings` conserva el camino de impresora predeterminada.
- `ui._print`: valida el preview, abre el diálogo en el hilo de Tk y envía la
  impresión al `JobRunner`.

## Pruebas

Unitarias con dobles del diálogo y del DC: cancelación, rango total/parcial,
recorte de rango inválido, ajuste centrado al papel, liberación del DC con
éxito y con error. La apertura real del diálogo se verifica a mano.
