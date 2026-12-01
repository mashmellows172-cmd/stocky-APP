# Ajustes PDF y correo CSV — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox syntax.

**Goal:** Aplicar el formato efectivo al PDF y ofrecer el CSV al terminar un lote correcto.

**Architecture:** El catálogo PDF y la revisión de la vista previa se resuelven en el código existente. El lote captura su selección de correo al confirmar y entrega el CSV mediante Outlook clásico en el mismo trabajador de fondo.

**Tech Stack:** Python, Tkinter, fpdf2, pywin32 incluido en la compilación.

**Spec:** `docs/superpowers/specs/2026-11-30-ajustes-pdf-y-envio-csv-design.md`.

## Global Constraints

Configuración local para direcciones. Outlook clásico y cuenta exacta, envío apagado por lote. Verificación dirigida con archivos sintéticos, sin enviar correo real ni ejecutar suites. Aplicar ponytail y dxe-ui-motion-polish: estados inmediatos sin animación añadida.

## Review Focus

- Fuente de un preset antiguo, relleno «Sin color» y contorno punteado.
- Cambios rápidos de formato o de pestaña antes de abrir un PDF.
- XLSX, lote cancelado o parcial, o CSV modificado durante la impresión.
- Outlook ausente, cuenta distinta y resultado del envío incierto.
- Duplicados entre sesiones y destinatario cambiado explícitamente.

## Task 1: PDF

- [x] Exponer `available_pdf_fonts()` en `stocky/fonts.py` y usarla en `stocky/ui.py`. Indicar la sustitución de fuente en el selector.
- [x] Corregir relleno y contorno en `stocky/pdfgen.py`. Comprobar visualmente PDF generado y los efectos de los ajustes con datos de ejemplo.
- [x] Vincular «Abrir PDF» con el área y la revisión actuales y descartar vista previa obsoleta.

## Task 2: CSV

- [x] Añadir configuración de direcciones en `stocky/presets.py` y controles en `stocky/print_batch.py`.
- [x] Añadir entrega Outlook clásico y registro diario local en `stocky/outlook_csv.py`. Seleccionar explícitamente la cuenta y conservar el registro ante un resultado incierto.
- [x] Validar con adaptador falso y CSV sintético. Añadir pautas de configuración en README y comprobar la compilación portable.
