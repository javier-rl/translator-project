# Roadmap

Este documento separa el alcance actual de las mejoras que podrían hacer Translator Project útil para más personas.
Las prioridades son propuestas; no son promesas de fecha ni sustituyen la revisión de cada etapa.

## Alcance actual

- Entrada: HTML, TXT, Markdown, JSON y XML; URL con respuesta HTML; entrada estándar con formato indicado.
- Salida: TXT para HTML y URL; el mismo formato para TXT, Markdown, JSON y XML. `--formato-salida txt` aplana el
  contenido a texto plano.
- Ejecución: línea de comandos de Python; traducción local o mediante servicios remotos seleccionados.
- Procesamiento por lotes: archivos compatibles en una carpeta; mantiene la estructura relativa al usar `--recursivo`
  y una carpeta de salida.

## Dirección propuesta

### 1. Base extensible y experiencia confiable

- Separar lectura de archivos, extracción de contenido, traducción y escritura en adaptadores con contratos comunes.
- Procesar una traducción como bloques con tipo, orden, formato original y metadatos; los motores no deben conocer
  detalles de DOCX, PDF, EPUB o subtítulos.
- Escritura atómica, reanudación de lotes, progreso claro y un reporte por archivo que distinga traducido, parcial,
  omitido y fallido.
- Controles de privacidad visibles: local, servicio remoto elegido y una vista previa de qué datos se enviarían.
- Instalador de modelos con inventario, espacio requerido, licencias, integridad y opción de quitar modelos.

### 2. Más formatos de documentos

Orden inicial recomendado:

| Formato | Entrada | Salida | Consideraciones |
|---|---:|---:|---|
| TXT | Sí | Sí | Codificación, saltos, párrafos y archivos grandes |
| Markdown | Sí | Sí | Mejorar el resguardo de enlaces, código, tablas y front matter |
| JSON | Sí | Sí | Valores de texto; conservar claves, tipos y forma del documento |
| XML | Sí | Sí | Nodos de texto; conservar elementos y atributos |
| DOCX | Sí | Sí | Conservar estilos, tablas, encabezados, pies y orden de lectura |
| EPUB | Sí | Sí | Mantener capítulos, metadatos, navegación e imágenes |
| PDF | Sí | TXT / DOCX | Extraer texto primero; avisar cuando el PDF sea escaneado o el orden sea incierto |
| SRT / VTT | Sí | Sí | Conservar tiempos, índices, etiquetas y segmentación por hablante |

La compatibilidad debe ser explícita por formato. Una salida no debe anunciarse como soportada si el adaptador no puede
preservar la estructura relevante o comunicar con claridad qué se perdió.

### 3. Funciones que amplían el público

- Detección automática del idioma de origen, con confirmación antes de traducir.
- Glosarios por proyecto para nombres, términos técnicos y preferencias regionales.
- Vista lado a lado de original y traducción, con edición y búsqueda de bloques incompletos.
- Interfaz de escritorio con arrastrar y soltar, vista previa, selección de idioma y modo de privacidad.
- Instaladores para Windows, macOS y Linux que no exijan conocer Python.
- Cola de trabajos, procesamiento por lotes, cancelación y recuperación tras interrupciones.
- Idiomas y modelos mostrados con tamaño, fuente, licencia, calidad conocida y disponibilidad local.

## Criterios para aceptar un formato

1. La detección usa contenido y extensión, y valida el formato antes de traducir.
2. Se preservan orden, contenido y metadatos pertinentes o se informa qué no se conserva.
3. La salida se escribe en un archivo temporal y reemplaza el destino solo cuando termina correctamente.
4. Se prueban archivos vacíos, extensos, mal formados, con Unicode y con contenido mixto.
5. La traducción remota requiere una selección consciente, y el uso local funciona sin red una vez instalado el modelo.
6. El usuario puede conservar el original y volver a ejecutar el trabajo sin sobrescribirlo por accidente.
