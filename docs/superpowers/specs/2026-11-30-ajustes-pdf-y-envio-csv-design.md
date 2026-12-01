# Stocky: ajustes fiables del PDF y envío opcional del CSV

Estado: implementado localmente. Alcance elegido: ajustes del PDF y correo, sin un nuevo tema de impresión.

## PDF

- Ofrecer únicamente familias instaladas que el motor pueda medir e incrustar. Mostrar
  explícitamente la fuente resuelta al cargar un preset antiguo cuya fuente no esté disponible.
- Cada ajuste debe producir el efecto anunciado cuando los datos permitan observarlo.
  Separar «Sin color» de «Gris» y comprobar el trazo punteado del contorno exterior.
- Vincular la vista previa y «Abrir PDF» con la revisión vigente del formato. Si aún
  se está generando, indicar el estado y esperar el resultado vigente. Descartar
  resultados obsoletos. Conservar el formato capturado al confirmar una impresión o lote.
- Verificar de forma dirigida los cambios de fuente real, tamaños, relleno, líneas,
  contorno, márgenes, orientación, densidad, encabezado, alternancia, columnas y
  separadores. Usar datos de ejemplo que permitan observar cada cambio y revisar
  visualmente PDFs renderizados. Conservar los códigos EAN-13 y los presets.

## Correo

- En la ventana «Imprimir seleccionadas», ofrecer la casilla «Enviar CSV al terminar»,
  apagada al abrir cada lote. El botón «Enviar a Bryan J.» elige el contacto guardado
  y el campo editable «Para» permite elegir otro destinatario. Mostrar la dirección
  efectiva y el nombre del adjunto antes de confirmar la impresión.
- Guardar el contacto habitual y la cuenta emisora en la configuración local.
  Las direcciones concretas quedan fuera del código y de la documentación pública.
- Con Outlook clásico, utilizar la cuenta ya configurada y seleccionarla de forma
  explícita. Si Outlook o la cuenta no están disponibles, avisar y permitir que la
  impresión siga. Outlook nuevo requiere una vía de integración diferente.
- Adjuntar el CSV original tras un lote que envíe páginas a la impresora sin
  cancelación ni errores. Si el archivo de entrada es XLSX, la opción queda
  deshabilitada. No se convierte el archivo sin acordar un esquema para la app receptora.
- Capturar el destinatario al confirmar el lote. Evitar duplicados diarios por CSV
  y destinatario. Indicar «Entregado a Outlook», fallo o estado incierto sin afirmar
  entrega al destinatario. Un resultado incierto requiere revisión antes de reenviar.
- Mantener el ejecutable portable, sin credenciales propias ni cambios de seguridad
  de Outlook. Verificar el flujo con archivos y destinos de prueba. El envío real
  requiere la cuenta configurada y permiso de la organización para compartir el CSV.

## Alternativas de entrega

- Outlook clásico con envío al terminar es la propuesta principal, condicionada a
  que esté instalado y permita automatizar la cuenta.
- Un borrador o adjunto preparado para revisión es una alternativa si el envío
  automático está bloqueado, con un paso manual adicional.
- Una integración con Microsoft Graph puede contemplarse si solo existe Outlook
  nuevo, previa confirmación de los permisos y el consentimiento del entorno corporativo.

## Verificación del 30 de noviembre de 2026

- Se renderizaron PDFs de ejemplo con 14 ajustes cambiados individualmente y se
  comprobó también el efecto de activar las barras. La comparación detectó que
  el mínimo de altura de la fila ocultaba el efecto de densidad. Se ajustó el
  espacio vertical sin cambiar las dimensiones del código.
- Se revisaron visualmente dos variantes. En una sesión Tk aislada, «Abrir PDF»
  esperó la revisión actual y el lote capturó el destinatario alternativo. La
  impresora y la entrega del CSV se simularon.
- El adaptador de correo se comprobó con un CSV sintético y Outlook simulado:
  cuenta exacta, bytes del adjunto, duplicados, fallo incierto y CSV modificado.
- Se compiló el portable local de 33.399.249 bytes. SHA-256:
  `fbee3620516f309f578da8a532101f19de60eaceea17d298550e717769e28e22`.
  Queda pendiente el envío con la cuenta real en el equipo destino.
