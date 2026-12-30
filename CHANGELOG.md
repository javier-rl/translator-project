# Changelog

Todas las versiones relevantes del traductor. El formato sigue
[Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y el versioning sigue
[SemVer](https://semver.org/lang/es/).

## [Sin publicar]

### Añadido
- Asistente de instalación interactivo: permite elegir carpeta, comando de terminal y modelos del espejo; propone
  `~/utilities/translator`, `translate`, y preselecciona inglés↔español. Puede agregar `~/.local/bin` al PATH mediante
  un bloque marcado en el perfil del shell.
- `--desinstalar`: elimina una instalación marcada, sus modelos y su lanzador con confirmación; limpia el bloque del
  PATH solo cuando no queden otros lanzadores del proyecto y conserva el caché compartido de Python.
- Respaldo TLS con `certifi` para instalaciones de Python sin un almacén de certificados configurado; la validación
  de certificados permanece activa.
- Preflight del instalador antes de modificar el sistema: versión y plataforma, destinos y colisiones, permisos,
  espacio de instalación/caché/temporal, certificados y acceso HTTPS a fuentes de modelos y PyPI cuando se necesita.
- Reejecución del asistente actualiza los archivos gestionados de la aplicación y conserva modelos y archivos añadidos.
- Ambos pares base están seleccionables y preseleccionados. Español → inglés 1.9 usa BPE, ya admitido por el
  motor; se elimina su aviso específico, se mantiene la validación estructural y la prueba de inferencia.
- Menús verticales con cursor visible y Enter en ambos asistentes, incluidas las decisiones de reutilización,
  PATH y desinstalación. Salidas del instalador y desinstalador ajustadas al ancho (también las de los subprocesos).
  Alternativa numerada y confirmación S/N en modo texto.
- Reinstalación segura sobre una carpeta con restos no administrados: consentimiento explícito, sin colisiones ni
  apropiación de archivos preexistentes. La TUI conserva una sola sesión durante los cinco pasos.
- Catálogo público de modelos con versión, tamaño, huella y licencia. Los diez pares sin licencia declarada se muestran
  separados y se bloquean en la instalación directa. Se incluye el documento de atribuciones de modelos.
- Adaptadores iniciales para TXT, Markdown, JSON y XML, además del flujo HTML existente. JSON mantiene claves y tipos;
  XML traduce nodos de texto sin alterar atributos; se puede exportar cualquier formato compatible a TXT.
- Escritura atómica y nombres `-traducido` para mantener intactos los archivos originales. XML con DTD o entidades se
  rechaza por seguridad.
- Informe público de arquitectura y diagrama actualizados con los formatos y límites documentados.
- `--permitir-motores-remotos`: en tareas no interactivas, `auto` ya no envía texto a Internet si el motor local
  falta o falla, salvo que la persona lo autorice con esta opción.
- El procesamiento recursivo conserva la estructura relativa de carpetas en el destino y detecta colisiones de
  nombres antes de empezar a escribir.
- Versiones fijadas para las dependencias directas del motor local.
- **El espejo de los modelos es ahora la fuente primaria.** Los modelos se bajan primero de
  `javier-rl/translator-models` (una copia propia de los de Argos) y, si el par no está allí, se van a buscar a
  Argos. No hay que configurar nada: el índice que va en la carpeta (`modelo/indice.json`) es la tabla de rutas, con
  el espejo delante y Argos detrás. `--espejo URL` y `TRADUCOR_ESPECHO_URL` siguen sirviendo para usar otro espejo.
- Los modelos del espejo llevan `sha256` en el índice y se comprueban al descargar. Las fuentes sin huella publicada
  pasan validaciones de tamaño, estructura y metadatos antes de instalarse.
- Al refrescar el índice, las rutas del espejo no se pierden (aunque el espejo esté caído justo en ese momento).
- `--carpeta`: traduce todos los formatos compatibles de una carpeta, con `--recursivo` para las subcarpetas y
  `--salida` para escribir los resultados en otra carpeta manteniendo la estructura relativa. El motor se carga una vez.
- Aviso cuando el motor local no está preparado: dice qué falta, muestra cómo instalarlo y pregunta qué hacer
  (instalar / seguir con otro motor / salir). En un cron o una tubería, no usa un motor remoto sin autorización.
- El motor local ahora sirve para cualquier par de idiomas de los que ofrece Argos (100), no solo inglés → español.
  `--instalar` descarga el modelo del par que le pidas.
- Aviso de los párrafos que vuelven **a medio traducir** (una frase en inglés dentro de un párrafo en español).
- `TRADUCOR_MPS_MINIMO`: el punto a partir del cual compensa el procesador gráfico.

### Corregido
- Compatibilidad con tokenizadores Argos BPE (incluido español→inglés 1.9), sin nuevas dependencias; se comprueba la inferencia de cada modelo instalado. Los modelos BPE usan CPU float32 y se rechazan bucles de decodificación.
- Las salidas parciales se detectan: si falta una frase se conserva el bloque inicial completo y se devuelve un código no cero.
- Las salidas TXT y los lotes nunca sobrescriben una entrada; se conserva CRLF y se admite JSON con string raíz.
- El instalador limita la copia a archivos públicos inventariados; rechaza enlaces, colisiones y comandos de otras instalaciones.
- El desinstalador conserva modelos y entornos antiguos cuya propiedad no puede verificar; los nuevos contienen inventarios y marcador.
- Cinco pasos desde el inicio, comprobaciones, instalación, desinstalación y avisos con tema oscuro temporal y alternativa sin color.
- El extractor descarta `<nav>`, `<header>`, `<footer>` y `<aside>`, como se indicaba en la documentación.
- La instalación de modelos limita el tamaño del archivo, rechaza rutas inseguras y enlaces simbólicos, valida la
  estructura y los metadatos en una carpeta temporal y no sobrescribe destinos existentes.
- La carga del modelo local rechaza metadatos ausentes o inválidos en vez de aceptar un par no verificado.
- `--instalar` ya funciona en macOS y Linux: las librerías van a un entorno propio
  (`~/.cache/traductor/motor-venv`) en vez de al Python del sistema, que es *externally managed* (PEP 668) y no
  dejaba instalar nada.
- Si el motor local falla entero, ahora se avisa de **todos** los bloques que se quedan en inglés, en vez de no
  avisar de ninguno.
- Una frase que vuelve sin traducir ya no desplaza las siguientes: los párrafos conservan su traducción.
- El `.txt` de salida sale **junto a su HTML** (antes salía en la carpeta desde la que ejecutabas el comando).
- Los modelos de otros pares ya no salen con los caracteres `▁` de SentencePiece en medio del texto.

### Cambiado
- **El programa se llama `translate.py`** (antes `traductor.py`), y el repo público se llama `translator-project`. El nombre
  es más universal; el código, los mensajes y los documentos siguen en español. Los que usaban el nombre viejo
  tienen que renombrar el fichero o llamarlo de otra forma.
- El modelo local vive en la carpeta de la aplicación (`modelo/<desde>_<hasta>/`): son datos puros y el paquete se
  puede copiar a otro equipo tal cual. Las librerías se quedan en el caché, porque un entorno de Python guarda rutas
  absolutas y no sobrevive a otro equipo.
- El motor elige entre CPU y procesador gráfico según el tamaño del trabajo: el MPS tarda unos segundos más en
  arrancar, así que en los trabajos cortos gana la CPU.

## [1.0.0] — 2026-12-21

Primera versión pública.

### Añadido
- Traducción de un `.html`, de una URL o de la entrada estándar.
- Cuatro motores, todos gratuitos: `local` (CTranslate2 + modelo de Argos, offline y sin cupos), `mymemory`,
  `google` y `libre`.
- Limpieza automática del HTML: fuera menús, cookies, anuncios, barras laterales y pies de página.
- Aviso de los bloques que no se pudieron traducir: se quedan en inglés y se avisa. No se pierde texto.
- 57 idiomas con su guion (`--idioma`, `--desde`).
- `--estado`: qué motores hay disponibles ahora mismo.
