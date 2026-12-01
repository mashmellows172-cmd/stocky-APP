# Actualización del portable Stocky

Dirección aprobada: detectar la versión estable y aplicar al cerrar tras una acción del usuario.

- GitHub Actions construye y publica el portable Windows x64 desde una etiqueta de versión. Una compilación fallida no publica.
- Stocky compara su versión con la Release estable. La consulta y la descarga ocurren fuera del hilo de la interfaz.
- «Actualizar al cerrar» prepara el archivo con verificación de origen, tamaño y SHA-256. Al cerrar, un proceso local espera la salida y reemplaza el archivo con copia de respaldo. Impresión, correo y generación pendientes impiden aplicar el cambio.
- El equipo de destino necesita acceso a GitHub, permiso de escritura en la carpeta y una política que permita la ejecución. Se conserva configuración y se requiere copiar una vez la versión inicial con esta función.
- La publicación por etiqueta evita distribuir automáticamente cada cambio de main. Aplicar al cerrar permite elegir el momento y evita forzar un reinicio.

El 1 de diciembre se verificaron la consulta de una publicación real, la descarga
de su portable y su hash, el rechazo de origen y hash inválidos y el reemplazo de
archivos de prueba con respaldo después de salir el proceso propietario. El
portable local incluye la versión 2026.12.01 y el actualizador.
