# Stocky: inspector avanzado iOS — Diseño

**Fecha:** 2026-11-23  
**Estado:** implementado; validación visual y manual parcial, con límites abajo.

**Dirección elegida:** opción 3, navegación lateral con inspector contextual y barra rápida.

## Intención

Elevar la interfaz de Stocky con una interpretación sobria de iOS para escritorio y
convertir el panel izquierdo en un inspector contextual: una navegación estrecha define
la tarea, un segundo panel muestra sólo los controles relevantes y una barra rápida sobre
la vista previa mantiene visibles los estados de uso frecuente.

Stocky sigue siendo una aplicación Windows de trabajo: la inspiración iOS se expresa en
la jerarquía, las superficies agrupadas, el color semántico y la claridad de los estados;
no se intenta imitar una ventana de macOS ni ocultar las convenciones útiles de Windows.

## Trabajo y audiencia

- **Modo:** Operate. La prioridad es preparar, revisar, imprimir y exportar reportes con
  pocos errores y pocos desplazamientos.
- **Usuario principal:** la persona que abre reportes diarios del SAI, ajusta su formato,
  selecciona áreas habituales y verifica la vista previa antes de imprimir o generar.
- **Problema actual:** el lateral de 264 px mezcla diez campos de formato, cuatro checks,
  decenas de áreas y presets en una sola columna desplazable. Las opciones de uso diario
  quedan fuera del primer viewport y no existe una separación mental entre “cómo se ve”
  y “qué áreas se procesan”.
- **Resultado esperado:** cada tarea se resuelve dentro de un inspector corto y
  reconocible, que puede plegarse cuando el usuario necesita maximizar la vista previa.

## Resultado y prueba

El rediseño se considera logrado cuando:

- `Formato`, `Áreas` y `Presets` se cambian desde una barra de navegación lateral visible,
  sin perder valores ni selección.
- El inspector muestra sólo el contexto activo y sus grupos, sin mezclar en una misma
  columna formato, selección de áreas y presets.
- El inspector puede plegarse y volver a abrirse sin alterar estado ni dimensiones de la
  ventana.
- Una barra rápida sobre la vista previa permite leer y cambiar densidad, orientación y
  selección de áreas sin recorrer el inspector.
- La vista `Áreas` permite encontrar una de hasta 66 áreas, ver cuántas están seleccionadas
  y aplicar “Todas” o “Las de siempre” sin llegar al final de una lista larga.
- Presets y restablecimiento están disponibles desde una zona estable, no enterrados
  debajo de las áreas.
- Cada cambio mantiene el refresco diferido actual de la vista previa y las acciones de
  impresión, exportación y lote siguen funcionando igual.

## Enfoques considerados

1. **Pulido del formulario actual.** Agrupar los controles y ensanchar el lateral sin
   cambiar su estructura. Es el camino de menor riesgo, pero conserva la competencia
   vertical entre formato, áreas y presets.
2. **Panel `Formato | Áreas`.** Separa las dos tareas principales y reduce el scroll con
   un selector segmentado. Es equilibrado, pero los presets siguen siendo una acción
   secundaria y no ofrece acceso rápido sobre la vista previa.
3. **Inspector contextual plegable (elegido).** Añade navegación `Formato / Áreas /
   Presets`, un panel de detalle y una barra rápida. Tiene mayor alcance, pero es la
   alternativa que el usuario eligió después de comparar los tres mockups.

Se elige el enfoque 3 por su jerarquía más clara, acceso permanente a las tres tareas y
capacidad de liberar espacio para la vista previa. Los cambios siguen concentrados en
`stocky/ui.py` y `stocky/theme.py`.

## Dirección visual

- Fondo general gris frío (`systemGroupedBackground`) y superficies blancas para cabecera,
  panel, grupos y barra de acciones.
- Azul de Stocky/iOS como único acento primario; rojo sólo para error o acción destructiva.
- Tipografía `Segoe UI Variable`/`Segoe UI` como equivalente disponible en Windows. No se
  introduce una fuente externa ni se asume que SF Pro está instalada.
- Contraste y jerarquía mediante peso, espacio y tono. No se depende sólo del color para
  comunicar selección o estado.
- Grupos inspirados en “inset grouped”: título pequeño, bloque compacto, divisores suaves
  entre filas y separación mayor entre grupos.
- Controles con altura cómoda y foco de teclado visible. La apariencia iOS no debe borrar
  affordances de escritorio ni reducir la legibilidad.
- Bordes y radios se aproximan con los recursos de `ttk` y contenedores existentes. No se
  crea un motor gráfico ni widgets Canvas complejos sólo para simular píxeles de iOS.

## Arquitectura lateral

Con escala de Windows al 100 %, el lateral abierto ocupa aproximadamente 350 px
y se divide en dos columnas estables. Los anchos crecen cuando la fuente de Tk
necesita más espacio.

1. **Rail de navegación, 92 px como mínimo**
   - Tres destinos con icono simple y texto: `Formato`, `Áreas` y `Presets`.
   - La selección se comunica con fondo azul suave, icono azul y texto; nunca sólo por
     color.
   - El rail permanece visible cuando el inspector se pliega, de modo que la navegación
     nunca desaparece.

2. **Inspector contextual, 264 px como mínimo**
   - Cabecera con título del destino activo, resumen breve y botón de plegado.
   - Contenido intercambiable con scroll propio sólo cuando sea necesario.
   - Cambiar de destino sustituye el contenido, no abre ventanas ni altera la vista
     previa.

La aplicación abre en `Formato`, con el grupo `Tabla` expandido porque contiene los
ajustes de uso visual más frecuente. La última sección activa se conserva sólo durante la
sesión; no se amplía `config.json` para estado puramente visual.

Al plegar el inspector, el rail permanece y la vista previa gana el ancho liberado. Al
desplegarlo, vuelve al destino y grupo anteriores. No se añade un cuarto botón exclusivo
para expandir: con el inspector plegado, pulsar cualquier destino del rail lo abre y activa
ese destino; pulsar el destino que ya estaba activo simplemente vuelve a abrirlo. El mismo
comportamiento debe estar disponible por teclado.

## Barra rápida

Una barra compacta vive encima de las pestañas de área y debajo de la cabecera del archivo:

- selector de densidad, por ejemplo `Compacta`;
- selector de orientación, por ejemplo `Vertical`;
- botón/resumen de áreas, por ejemplo `4 áreas`, que activa el destino `Áreas` del
  inspector en vez de abrir una segunda lista flotante;
- los tres valores usan las mismas variables existentes que el inspector;
- un cambio en la barra se refleja inmediatamente en el inspector y viceversa;
- no duplica presets, tipografía ni opciones avanzadas.

La barra rápida no desplaza las acciones de archivo ni sustituye las pestañas por área.

## Inspector Formato

Los controles actuales se conservan dentro de tres grupos plegables que funcionan como un
acordeón estricto: exactamente uno permanece abierto. Pulsar otro grupo lo abre y cierra el
anterior; pulsar el grupo activo no lo deja vacío. Cambiar de grupo no modifica valores.

### Tipografía

- Fuente.
- Tamaño del cuerpo.
- Tamaño del título.
- Encabezado extra.

### Tabla

- Densidad.
- Color del encabezado.
- Líneas de celdas.
- Contorno de la tabla.
- Filas alternadas.
- Descripción ancha.
- Mostrar rubro.
- Separador de miles.

### Página

- Orientación.
- Márgenes.

Los valores con pocas alternativas pueden usar botones segmentados o filas de selección;
los catálogos amplios, como fuentes, conservan `Combobox`. Los booleanos se muestran como
filas claras con un check/switch alineado al extremo derecho, pero conservan foco, teclado
y semántica de `ttk.Checkbutton`.

Los cambios siguen escribiendo las mismas variables y llamando `_schedule`; el rediseño
no duplica fuentes de verdad ni modifica `Formato`.

## Inspector Áreas

- Cabecera de contexto: `Áreas` y contador dinámico `4 de 66 seleccionadas`.
- Campo de búsqueda local con placeholder conceptual `Buscar número o nombre`.
- Acciones rápidas visibles arriba de la lista: `Todas` y `Las de siempre`.
- Lista desplazable con una fila por área:
  - número de dos dígitos;
  - nombre completo disponible, truncado visualmente sólo si es imprescindible;
  - cantidad de ítems alineada a la derecha;
  - check con estado inequívoco.
- La búsqueda filtra sólo la presentación. No desmarca áreas ocultas ni cambia el orden
  original.
- Coincidencia sin distinguir mayúsculas/minúsculas, por número o texto del nombre.
- El contador y el resumen superior se actualizan inmediatamente con cada selección.
- Si la búsqueda no devuelve resultados, se muestra un estado vacío breve y se ofrece
  limpiar el texto, sin alterar la selección.

## Inspector Presets y restablecimiento

- `Presets` se convierte en destino propio del rail y conserva guardar/aplicar presets.
- La vista muestra la lista de presets guardados con una acción primaria `Aplicar` y una
  acción clara `Guardar configuración actual`.
- `Restablecer formato` vive en esta vista, separado visualmente de presets y con copy que
  evita interpretarlo como “desmarcar áreas”.
- No se cambia el esquema persistido ni la compatibilidad con configuraciones existentes.

## Distribución general

- La cabecera superior mantiene nombre del archivo, resumen y `Abrir carpeta`.
- La barra rápida aparece entre la cabecera y las pestañas; la vista previa y sus pestañas
  por área conservan el comportamiento actual.
- La barra inferior mantiene `Abrir PDF`, `Guardar Excel`, `Imprimir`, `Imprimir
  seleccionadas` y `Generar todos` con la misma semántica.
- El rail reserva el ancho necesario para la etiqueta activa en negrita. El inspector
  reserva el ancho que solicitan las acciones de Áreas y Presets. La vista previa usa
  el espacio restante.
- En ventanas estrechas no se pliega automáticamente el inspector: el usuario controla
  explícitamente ese estado y se respeta el tamaño mínimo de la aplicación.

## Estados y comportamiento

- **Normal:** la barra rápida refleja orientación, densidad y cantidad de áreas.
- **Actualizando vista previa:** indicador textual discreto; los controles mantienen el
  comportamiento actual salvo cuando una acción ya los deshabilita.
- **Sin áreas seleccionadas:** contador `0 de N`; las acciones dependientes de áreas se
  deshabilitan como actualmente.
- **Búsqueda sin resultados:** estado vacío local; la selección global se conserva.
- **Lista extensa:** scroll sólo dentro de la lista de áreas; cabecera, búsqueda y acciones
  rápidas permanecen visibles.
- **Inspector plegado:** el rail y la barra rápida permanecen operables; el documento usa
  el ancho liberado.
- **Sin presets guardados:** estado vacío con acción `Guardar configuración actual`.
- **Teclado:** orden de tabulación lógico, rail operable y foco visible.
- **Escalado de Windows:** textos y controles no deben quedar cortados con el DPI que ya
  configura la aplicación.

## Alcance técnico

- Reestructurar `_build_sidebar` en constructores pequeños para rail, inspector Formato,
  inspector Áreas, inspector Presets y control de plegado.
- Añadir una construcción específica de barra rápida entre cabecera y notebook.
- Añadir estilos en `stocky/theme.py` para rail activo/inactivo, grupos plegables, filas,
  barra rápida, búsqueda, contador y acciones del inspector.
- Reutilizar las variables, callbacks y widgets funcionales actuales; separar estructura
  visual de lógica de formato y selección.
- Mantener `tkinter`/`ttk`; no agregar dependencias.
- Mantener dentro de `App` el estado efímero del destino activo, grupo expandido, filtro y
  plegado del inspector.
- Preservar las modificaciones locales existentes en `stocky/ui.py` y `stocky/theme.py`;
  no sobrescribir trabajo ajeno ni reconstruir ambos archivos desde cero.

## Fuera de alcance

- Rediseñar la vista previa del PDF o el contenido del documento generado.
- Cambiar parser, layout, exportación, impresión o código de barras.
- Crear tema oscuro.
- Imitar la barra de título, botones de ventana o gestos de macOS/iPhone.
- Agregar animaciones ornamentales, dependencias visuales o un framework distinto.
- Hacer que el inspector se pliegue automáticamente por tamaño o cambie el tamaño de la
  ventana del usuario.
- Cambiar el formato de presets o datos de usuario.

## Entrega portable

- La aplicación final se distribuye como `dist/Stocky.exe` de un solo archivo para
  Windows x64.
- El equipo destino no requiere Python, `pip`, Microsoft Excel, permisos de administrador
  ni instalación de paquetes; las dependencias de ejecución quedan incluidas por
  PyInstaller.
- Las herramientas de construcción y sus dependencias se usan únicamente en el equipo de
  desarrollo y no forman parte de los requisitos del equipo destino.
- Stocky conserva la configuración del usuario en `%APPDATA%\Stocky\config.json` y no
  escribe en ubicaciones que requieran elevación.
- Tamaño, hash SHA-256 y fecha del ejecutable sólo se documentan después de una compilación
  nueva y una apertura verificada del artefacto.

## Antiobjetivos

- Que “parezca iOS” pero necesite más clics para seleccionar áreas o modificar el formato.
- Ocultar acciones críticas tras iconos sin texto.
- Convertir el panel en una colección de tarjetas flotantes con poco contenido y demasiado
  espacio desperdiciado.
- Saturar la barra rápida con todos los ajustes del inspector.
- Usar iconos sin texto en el rail o depender sólo del color para indicar el destino activo.
- Perder selección al buscar, cambiar de pestaña o aplicar un preset.
- Recortar nombres de áreas de forma que dos filas parezcan iguales.
- Romper navegación por teclado, foco o escalado por perseguir una copia visual literal.
- Ejecutar o añadir suites automáticas sin una petición nueva y explícita del usuario.

## Validación prevista

Respetando las instrucciones del proyecto, la entrega se validará mediante:

- compilación/importación de los módulos modificados;
- lint disponible sobre los archivos tocados;
- revisión de source de variables, callbacks y estados;
- inspección visual de la aplicación real con el reporte local, al tamaño inicial y con
  una ventana más amplia;
- comprobación manual de navegación `Formato / Áreas / Presets`, grupos plegables, barra
  rápida, plegado del inspector, búsqueda, selección, presets, restablecimiento y
  actualización de la vista previa.

No se ejecutarán ni ampliarán suites automáticas salvo autorización explícita posterior.

### Evidencia de implementación — 2026-11-23

- Aplicación ejecutada con el reporte local indicado y `APPDATA` temporal aislado. La
  ventana inicial quedó limitada por la pantalla disponible aproximadamente al mínimo;
  no se verificó el tamaño amplio de 1180 × 760 ni se midió el cliente con precisión.
- Se observaron Formato, Áreas y Presets, foco visible, cambio de grupo y permanencia
  del grupo activo, plegado desde Presets y reapertura en Formato. Buscar `audio`
  filtró la lista y desmarcar el resultado actualizó el contador y la vista previa.
- La densidad cambiada en la barra rápida se reflejó en el inspector. Se guardó y aplicó
  un preset temporal en el `APPDATA` aislado; el estado vacío y el botón completo se
  observaron antes de guardarlo.
- `python -m py_compile stocky/ui.py stocky/theme.py` terminó sin errores. Ruff no
  estaba instalado (`No module named ruff`). El detector Impeccable devolvió `[]`.
- En una segunda pasada se observaron capturas de ventana restaurada de 946 × 639 px y
  maximizada de 1536 × 816 px (incluyen decoración); no son medidas del área cliente.
  La API de Computer Use disponible no ofrece redimensionamiento numérico y rechazó
  un arrastre que salía de los límites de la ventana. No se comprobaron exactamente
  940 × 600 ni 1180 × 760 de área cliente.
- Se plegó y reabrió el mismo destino en Formato, Áreas y Presets. Buscar `09`, buscar
  un texto sin coincidencias y limpiar el filtro conservó las cinco áreas seleccionadas;
  el scroll movió la lista con barra superior fija. La densidad y orientación se
  reflejaron entre barra e inspector en ambos sentidos. Restablecer formato en el
  perfil aislado volvió la densidad a Normal sin cambiar la selección.
- El foco de teclado alcanzaba un grupo parcialmente oculto; se añadió desplazamiento
  al enfocar y se observó `Página` completamente visible al avanzar con Tab.
- Al cierre de esta primera revisión quedaban pendientes las medidas exactas de
  cliente, otras escalas, el recorrido completo por teclado y los estados deshabilitados.

### Escala y búsqueda con teclado — 2026-11-24

Se abrió Stocky desde el código con el reporte real, un perfil temporal por escala
y `tk scaling` fijado antes de construir la interfaz. Se midieron áreas cliente
de 940 × 600 y 1180 × 760 px. Los anchos de los controles coincidieron en ambos tamaños.

| Escala de Tk | Navegación | Inspector | Formato activo | Todas | Las de siempre |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100 % (96 ppp) | 92 px | 264 px | 84 px | 90 px | 146 px |
| 200 % (192 ppp) | 136 px | 353 px | 128 px | 106 px | 219 px |

Al 200 %, Tk solicitó 128, 103 y 216 px, respectivamente, para las tres etiquetas
con sus bordes y relleno. Las capturas muestran las acciones de Áreas completas
y contiguas. En el cliente mínimo, el acceso rápido y las dos últimas acciones
del pie usaron una segunda fila. En la ventana amplia conservaron una fila.

Con el foco en `6 áreas`, Espacio abrió el inspector plegado y permitió escribir
`09` directamente. Quedó visible el área 09. Intro desde Presets también enfocó
la búsqueda. Un clic abrió Áreas y conservó el foco en el botón. La simulación se
limitó a los procesos de Tk. Quedan pendientes otros monitores físicos, el recorrido
completo de tabulación y la apariencia de los controles deshabilitados.

`py_compile` sobre los módulos de UI, tema y construcción, y `git diff --check`
terminaron con código 0. El intento de lint terminó con código 1 por falta de Ruff
en el entorno temporal.

### Verificación del ejecutable — 2026-11-24

- El archivo verificado `dist/Stocky.exe` pesa 32.836.391 bytes. Su SHA-256 es
  `f91d79f6ed614ce927069eb22267a2b0044a5e8a04e884a42fa4737d5b73acae`.
- Se compiló en Windows 11 x64 con Python 3.14.5 y PyInstaller 6.22.3 en un
  entorno virtual temporal. El PE gráfico es x64 (`0x8664`), con manifiesto
  `asInvoker`. El proceso cargó Python, Tcl/Tk, PDFium, MFC y las dos bibliotecas
  VCRUNTIME desde el paquete extraído en la carpeta temporal.
- Se abrió `stock 24-10.xlsx` directamente con el ejecutable, desde una carpeta
  de trabajo temporal y con un proceso sin elevación. Sólo los directorios de
  Windows estaban en `PATH`. `APPDATA`, `TEMP` y `TMP` apuntaron a carpetas de prueba.
- La ventana mostró 32.399 ítems, seis áreas seleccionadas, el inspector Formato y la vista
  previa del área 08 con tabla y códigos de barras. El pie indicó tres páginas. El cierre de la ventana
  devolvió código 0. La configuración quedó en `%APPDATA%\Stocky\config.json`
  y la carpeta temporal de ejecución quedó vacía.
- La comprobación se realizó en el equipo de desarrollo. Quedan sin comprobar
  otro PC físico, las políticas corporativas del destino, impresión y exportación.

## Decisiones del constructor que no cambian el diseño

- Nombres exactos de helpers privados dentro de `App`.
- Espaciados y tonos finales dentro de la paleta definida.
- Si el rail se implementa con radiobuttons estilizados o botones de estado, siempre que
  conserve teclado, selección y contraste.
- Símbolos exactos de los iconos del rail, siempre que sean simples, coherentes y estén
  acompañados por texto.

