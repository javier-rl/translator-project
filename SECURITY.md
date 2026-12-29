# Política de seguridad

## Versiones con soporte

| Versión | Recibe actualizaciones |
|---|---|
| 1.x | ✅ |

## Qué reportar

Si encuentras un fallo de seguridad, **no abras un issue público**. Escríbelo por privado a quien mantiene el
repositorio (los datos de contacto están en el perfil del autor) y describe:

- qué hace el programa,
- cómo se reproduce el fallo,
- qué se vería al atacarlo.

## Qué consideramos un fallo de seguridad

- Que un modo automático o una tarea no interactiva envíe texto a Internet sin autorización explícita.
- Que una descarga de modelo permita escribir fuera de su área temporal, instalar archivos inesperados o ejecutar
  contenido del paquete.
- Que se lea o se muestre una clave que el usuario puso en su `.env`.
- Que el programa ejecute algo que venga de dentro de la página que se traduce.
- Que un archivo de entrada pueda sobrescribir una salida distinta o provocar escritura fuera del destino solicitado.

## Qué no consideramos un fallo de seguridad

- Que la traducción automática tenga errores o que un texto quede en inglés: es lo que hace el programa, y lo avisa.
- Que un motor de internet (MyMemory, Google, LibreTranslate) falle, esté bloqueado o tenga un tope de peticiones.
- Que la traducción automática tenga diferencias de calidad entre modelos o idiomas.

## Privacidad de los motores

El motor `local` procesa el texto en el equipo. `mymemory`, `google` y `libre` envían el texto al servicio remoto
seleccionado. En modo no interactivo, `auto` requiere `--permitir-motores-remotos` antes de usar uno de esos
servicios. Si se elige explícitamente un motor remoto con `--motor`, esa selección autoriza el envío.

Antes de publicar informes o registros de una ejecución local, revisa que no contengan rutas del equipo, credenciales,
contenido de usuarios ni detalles del entorno. La documentación técnica de `docs/` se mantiene con información pública
y ejemplos sintéticos.
