# Translator Project

Traduce contenido de archivos HTML, TXT, Markdown, JSON y XML, además de páginas web. Mantiene la estructura de JSON y
XML, conserva el formato de texto y Markdown, y permite guardar cualquier entrada como TXT.

Por defecto va de inglés a español, pero no es el único idioma: con `--desde` y `--idioma` se traduce entre los 57
idiomas de la tabla, y con los motores de internet, entre muchos más.

- **Gratis de principio a fin.** Sin cuentas, sin tarjetas, sin suscripciones, sin ningún modelo de pago.
- **Autónomo.** No depende de ningún otro proyecto: se copia la carpeta a donde quieras y funciona.
- **Traducción local disponible.** Con el motor `local`, el texto se procesa en tu equipo, sin internet ni cupos.
  Los motores remotos envían el texto al servicio que elijas; en tareas no interactivas, el modo automático no los
  usará sin `--permitir-motores-remotos`.

```
  translator-project/
  translate.py      el programa
  motor_local.py    el trabajador del motor local (lo ejecuta el Python del entorno propio del motor)
  idiomas.py        la tabla de 57 idiomas y el guion con el que se pide cada uno
  claves.py         de dónde sale cada clave (el `.env` de aquí)
  modelo/
    indice.json     catálogo y rutas de descarga de los modelos Argos
    catalogo.json   modelos del espejo y estado de licencias
    LICENCIAS.md    atribuciones y licencias de los modelos
  pruebas/
    pagina.html     una página de ejemplo
    probar.py       las pruebas
  docs/
    analisis-arquitectura.html análisis técnico público
    arquitectura.html           el diagrama de la arquitectura, interactivo
  README.md         este fichero
  ARQUITECTURA.md   cómo funciona por dentro
```

---

## Empezar

### Instalar

No hay nada que instalar para empezar a usarlo: el programa solo usa la biblioteca estándar de Python.

```bash
git clone https://github.com/javier-rl/translator-project.git
cd translator-project
```

Para dejar listo el **motor local** y el comando de terminal, ejecuta el asistente:

```bash
python translate.py --instalar
```

En una terminal interactiva te pregunta dónde copiar la aplicación y qué comando instalar (`translate` o `traducir`).
De forma predeterminada propone `~/utilities/translator` y `translate`. Instala el lanzador en `~/.local/bin`; si esa
carpeta no está en tu `PATH`, te pregunta si quieres añadir un bloque identificado al perfil del shell. No crea un alias.
Los asistentes de instalación y desinstalación usan menús verticales: ↑/↓ mueve la opción resaltada con ❯,
Enter confirma esa opción, Esc regresa o cancela, y Espacio marca o desmarca modelos. La barra superior
solo indica el avance. Si los detalles superan el espacio disponible, PgUp/PgDn permite recorrerlos.
No hay dependencias nuevas: usa `curses` de la biblioteca estándar cuando la terminal lo admite, con fondo oscuro.
Las rutas largas, resultados y mensajes de los subprocesos se ajustan al ancho con márgenes.
Al salir, se restaura la terminal. Conserva un modo de texto numerado para `TERM=dumb` o terminales incompatibles.

Antes de copiar archivos o instalar dependencias, verifica plataforma y Python (3.9 o posterior), permisos y
colisiones de rutas, espacio en disco, certificados HTTPS, acceso a las fuentes de los modelos seleccionados y, si
hacen falta, acceso a PyPI. Si una comprobación falla, muestra la causa y se detiene antes de iniciar la instalación.
El asistente requiere macOS o Linux, una terminal interactiva y Python 3.11–3.13 para instalar el motor local. Calcula
el espacio con el tamaño de los paquetes, hasta 1 GiB descomprimido por modelo, 512 MiB para un entorno nuevo y el
paquete temporal más grande.
Al volver a ejecutar el asistente, actualiza los archivos propios de la aplicación y conserva modelos y archivos que
hayas añadido a la carpeta instalada. Si una desinstalación dejó archivos o modelos anteriores sin marcador,
el asistente permite reutilizar esa carpeta eligiendo «Reutilizar carpeta e instalar» y pulsando Enter
(S/N en modo texto), siempre que no haya colisiones.
No reclama como propios ni sobrescribe los archivos anteriores.
Si falla un modelo, lo indica como instalación parcial y muestra el comando para reintentar solo ese par; no presenta
el resultado como instalación completa.

El selector ofrece los modelos del espejo con licencia identificada y deja seleccionados los dos pares base: inglés →
español y español → inglés. Ambos están disponibles; tú decides cuáles instalar. La versión 1.9 de español → inglés
utiliza BPE en lugar de SentencePiece. El motor admite ambos tokenizadores, comprueba el archivo y ejecuta una
inferencia de prueba antes de informar que el modelo está listo. También muestra, aparte, los diez pares
de Argos que no declaran licencia; no se ofrecen ni se descargan desde este proyecto.

Las tres librerías (`ctranslate2`, `sentencepiece` y `sacremoses`) quedan en un entorno separado de Python, normalmente
`~/.cache/traductor/motor-venv`. El modelo de cada par queda dentro de `modelo/<origen>_<destino>/` en la carpeta
instalada. En macOS y Linux, el Python general del sistema no se modifica. El asistente que configura el comando en
el `PATH` está disponible actualmente en macOS y Linux; Windows aún requiere iniciar el script con Python.

Si quieres instalar un solo par desde una tarea sin asistente, indícalo explícitamente:

```bash
python translate.py --instalar --desde en --idioma es-MX
```

Para quitar una instalación creada por el asistente, ejecuta:

```bash
translate --desinstalar
```

El desinstalador enumera las copias con marcador válido y lanzador administrado coincidente, o registradas por el
instalador. Usa las flechas para elegir una instalación, todas (si hay varias) o Cancelar. Después muestra qué
aplicaciones y comandos quitará. Elige «Sí, desinstalar» explícitamente: la confirmación deja «No, cancelar»
preseleccionada por seguridad. En modo texto se elige por número y se confirma S/N. Conserva archivos añadidos por ti y cualquier lanzador o línea ajena del PATH. Si elegiste todas las
copias, pregunta por separado si quieres quitar `motor-venv`, que contiene las dependencias del motor local. Esa opción
solo aparece cuando no queda otra instalación administrada, y borra únicamente ese directorio dentro de la ruta
configurada por `TRADUCOR_CACHE` (o `~/.cache/traductor`), y únicamente si posee un marcador de propiedad.
Las instalaciones anteriores sin inventario de modelos o marcador de entorno conservan esos recursos por seguridad;
se informa de ello. No se retiran archivos no inventariados, aunque estén dentro de la aplicación.

BPE se implementa con la biblioteca estándar y utiliza Sacremoses para normalizar/tokenizar; no agrega paquetes de terceros.
Los modelos BPE usan CPU en precisión completa para evitar los bucles detectados con cuantización int8. Si una inferencia
se repite de forma anómala o se trunca, se conserva el bloque original y se informa del fallo.
Las versiones de `ctranslate2`, `sentencepiece` y `sacremoses` quedan fijadas para que las instalaciones nuevas usen
el mismo conjunto de dependencias directas. Los modelos no se incluyen en el repositorio de código: el asistente los
descarga del espejo. Para una instalación directa de un solo par se usan `--instalar --desde` y `--idioma`.

> Si el modelo no está en la carpeta, ejecuta `python translate.py --instalar` en una terminal interactiva para abrir
> el selector. Las descargas se limitan a los pares con licencia identificada en el catálogo del proyecto.

### Los dos comandos

```bash
python translate.py pagina.html              # escribe pagina.txt
python translate.py --url https://ejemplo.com # escribe la pagina.txt
```

Eso es todo: sin registrarse en nada, sin tarjetas. Usa el primer motor gratis que encuentre.

El `.txt` sale **junto a tu HTML**. Si la entrada es una URL o la entrada estándar, sale en la carpeta desde la que
ejecutas el comando. Con `--salida` lo pones donde quieras.

### Formatos actuales

| Entrada | Salida predeterminada | Qué se conserva |
|---|---|---|
| HTML / URL | TXT | Texto principal, títulos, párrafos y listas; se filtran menús y elementos de interfaz |
| TXT | TXT | Líneas vacías y finales de línea |
| Markdown | Markdown | Líneas, bloques cercados de código y estructura textual básica |
| JSON | JSON | Claves, tipos, listas y objetos; se traducen valores de texto no vacíos |
| XML | XML | Elementos y atributos; se traducen nodos de texto y colas, no nombres ni atributos |

Con `--formato-salida txt` se puede aplanar cualquier entrada a texto plano. JSON se vuelve a serializar con sangría
de dos espacios. XML se vuelve a serializar con `ElementTree`; conserva su árbol, pero puede normalizar espacios y
prefijos de namespace. El original se conserva: las salidas TXT y estructuradas usan el sufijo `-traducido` antes de la
extensión. Los archivos se escriben de forma atómica para no dejar una salida truncada.

Ejemplos:

```bash
python translate.py mensajes.json --desde en --idioma es-MX
python translate.py datos.xml --desde en --idioma es-MX --salida datos-es.xml
python translate.py notas.md --formato-salida txt
cat paquete.json | python translate.py - --formato-entrada json --desde en --idioma es-MX
```

DOCX, PDF, EPUB y SRT/VTT siguen en la hoja de ruta; ahí se explican los requisitos para conservar estructura y
metadatos antes de declararlos compatibles.

---

## Cómo se usa

### Recetas

```bash
# un artículo suelto
python translate.py articulo.html

# una página de internet (y el .txt se llama como la URL)
python translate.py --url "https://en.wikipedia.org/wiki/Sourdough"

# todo lo compatible que haya en una carpeta
python translate.py --carpeta articulos/

# una carpeta y sus subcarpetas (conserva la estructura en la salida)
python translate.py --carpeta articulos/ --recursivo

# resultados en otra carpeta (HTML a .txt; demás formatos se conservan)
python translate.py --carpeta articulos/ --salida textos/

# otro español
python translate.py articulo.html --idioma es-ES

# otro idioma de origen
python translate.py articulo.html --desde en --idioma fr-FR

# leer JSON desde una tubería
cat paquete.json | python translate.py - --formato-entrada json --desde en --idioma es-MX

# una página HTML por la entrada estándar
curl -s https://ejemplo.com | python translate.py -

# si el .txt ya existe y quieres rehacerlo
python translate.py articulo.html --forzar

# forzar un motor concreto
python translate.py articulo.html --motor local
python translate.py articulo.html --motor mymemory --email tu@correo.com
python translate.py articulo.html --motor libre --servidor https://translate.ejemplo.com

# en una tubería, permitir explícitamente que `auto` use un servicio de Internet si falta el motor local
curl -s https://ejemplo.com | python translate.py - --permitir-motores-remotos

# qué motores hay disponibles ahora mismo
python translate.py --estado
```

### Una carpeta entera

```bash
python translate.py --carpeta articulos/
```

Aquí el motor se carga **una vez** y se usa para todos los ficheros, que es lo que hace esto rápido: con un bucle de
shell, cada fichero paga su propia carga del modelo (medido aquí: 6 ficheros, 14 s con `--carpeta` y 22 s con el bucle).

Un fichero que falla no para a los demás: se avisa y se sigue. Al final sale un resumen de los traducidos y de los que se
quedaron sin traducir.

### El .txt de salida

- Los títulos (`<h1>`…`<h6>`) salen con una línea en blanco alrededor.
- Cada párrafo va con su línea en blanco.
- Las listas van apretadas, una línea por elemento.
- Si un párrafo **no** se pudo traducir (el servicio falló, se cortó, se acabó el cupo), **se queda en inglés y el
  script lo avisa al final**. No se pierde texto ni se disimula que quedó sin traducir.
- Si un párrafo volvió **a medio traducir** (una frase en inglés dentro de un párrafo en español), el script lo avisa
  también, y avisa de cuáles son. El texto se deja tal cual: no se inventa ni se rellena.

---

## Los motores (todos gratis)

| Motor | Qué es | Cuentas | Límite | Internet |
|---|---|---|---|---|
| `local` | un modelo en tu ordenador (ya va en la carpeta; las librerías se instalan una vez) | ninguna | ninguno | no hace falta |
| `mymemory` | un servicio público de traducción | ninguna | 5 000 caracteres al día (50 000 con `--email`, también gratis) | sí |
| `google` | la interfaz web no documentada de Google Translate | ninguna | puede cambiar o bloquearse sin aviso | sí |
| `libre` | una instancia de LibreTranslate | ninguna | los de la instancia | sí |

Para usar `--motor libre`, configura `--servidor` con la URL base de una instancia de LibreTranslate que tú elijas o
administres. Translator Project es el cliente: no incluye, aloja ni administra un servidor LibreTranslate. Sin esa URL,
el motor informa que falta `--servidor`; `translate --estado` también muestra ese requisito.

```bash
translate articulo.html --motor libre --servidor https://tu-instancia.example
```

`auto` (el de por defecto) prueba **local → mymemory → google → libre**. En una terminal, si falta el motor local,
pregunta antes de usar uno remoto. En una tubería, cron u otro proceso sin terminal, no manda texto a Internet sin
`--permitir-motores-remotos`. Si seleccionas explícitamente `--motor mymemory`, `--motor google` o `--motor libre`,
el envío queda autorizado por esa selección. El proyecto no integra motores de pago.

### La calidad de cada uno

Los cuatro son traducción automática, no una persona: el texto sale bien, pero es traducción de máquina y se le nota
en los detalles (una palabra suelta que se queda en inglés, una frase que queda un poco rara). Para texto que va a
publicarse tal cual, conviene revisar el `.txt`.

- `local` trabaja con un modelo instalado en tu equipo, sin cupos ni conexión. La interfaz web de Google puede dar
  resultados distintos y no tiene garantía de compatibilidad con este proyecto.
- `mymemory` aprovecha un archivo de traducciones que otros ya hicieron, así que en frases corrientes suele sonar
  mejor; en texto nuevo suena más plano.

> Si algún día quieres calidad de publicación (que nadie note que es traducción), eso ya es un modelo de lenguaje, y
> eso sí es de pago. Este paquete no lo trae a propósito: es gratis de principio a fin. Se podría enchufar como un
> motor más (una función que devuelva el texto traducido) sin tocar nada del resto.

El motor `google` usa una interfaz web no documentada; puede dejar de funcionar o cambiar sus límites. No es la API
oficial Cloud Translation. La API oficial de Google requiere autenticación y puede generar cargos; este proyecto no
la configura ni la usa.

### Si el motor local no está: te avisa y pregunta

Si falta, el programa **no pasa al siguiente motor por su cuenta**. Te dice qué falta y te pregunta:

```
aviso: el motor local no está preparado:
  - faltan las librerías del motor local

  1) Instalar el motor local ahora (descarga sus dependencias fijadas y el modelo si no lo tienes)
  2) Seguir con otro motor:  mymemory, google
  3) Salir sin traducir nada

¿Qué hago? (1, 2 o 3):
```

En una tubería o un cron **no hay quien conteste**. Por eso el programa se detiene sin enviar texto a Internet.
Puedes autorizar ese envío con `--permitir-motores-remotos` o indicar explícitamente un motor remoto con `--motor`.
Para trabajar sin red, instala el local con `--instalar`.

### Otros pares de idiomas

El motor local usa los modelos de [Argos Translate](https://github.com/argosopentech/argos-translate), cuyo tamaño
varía por par. Para dejar listo otro par:

```bash
python translate.py --instalar --desde en --idioma fr-FR     # el modelo de inglés a francés
python translate.py --instalar --desde es --idioma en-GB     # el de español a inglés
```

Ojo con lo que hay: de los 100 pares, **98 pasan por el inglés** (49 X→inglés y 49 inglés→X). Con el español solo
hay seis: en↔es, en↔pt y es↔pt. Así que `fr→es` **no** existe como modelo: el programa te lo dice y te lista los
pares que sí hay. Los que no tienen modelo local se traducen con los motores de internet.

### De dónde sale el modelo: primero el espejo

Los modelos del motor local se bajan de **dos sitios**, y se busca en el primero antes que en el segundo:

1. **[el espejo](https://github.com/javier-rl/translator-models)**: una copia de los modelos de Argos en
   `javier-rl/translator-models`, que es de este mismo proyecto. Ahora mismo tiene los ocho pares principales
   (inglés↔español, inglés↔francés, inglés↔italiano, inglés↔portugués).
2. **el servidor de Argos**, para todo lo demás.

Si el modelo que quieres no está en el espejo, el programa va a Argos sin quejarse. Si el espejo está caído, pasa a
Argos también. Nunca hay un punto único de fallo.

El orden completo, desde el principio, es: la carpeta `modelo/<par>/` de la aplicación → el caché local → **el
espejo** → el servidor de Argos → `data.argosopentech.com`.

El índice que va en la carpeta (`modelo/indice.json`) es **la tabla de rutas**: cada par apunta al espejo si el
espejo lo tiene y, detrás, a los sitios de Argos. Por eso el espejo no hay que configurarlo: ya está escrito ahí. Al
refrescar el índice se pregunta primero al espejo y después a Argos, y las rutas del espejo no se pierden.

El índice del espejo publica `sha256` para sus modelos. Si el fichero no coincide, se descarta y se intenta la fuente
siguiente. Para modelos que solo ofrece Argos y que no incluyen un `sha256` en el índice, el programa comprueba la
estructura del archivo, su tamaño y los metadatos del par antes de instalarlo; esa comprobación no sustituye una
huella criptográfica publicada por la fuente.

Para usar **otro** espejo (por ejemplo, el de otra persona), se cambia la URL:

```bash
python translate.py --instalar --espejo https://github.com/OTRO/translate-models/releases/download/models-2026-12
```

O sin tocar la línea de comandos:

```bash
export TRADUCOR_ESPECHO_URL=https://github.com/OTRO/translate-models/releases/download/models-2026-12
```

Los modelos tienen licencias distintas según de dónde salieron: los de Argos usan CC0/MIT y los de Opus-MT, CC-BY
4.0. Las atribuciones publicadas están en las
[notas de la release del espejo](https://github.com/javier-rl/translator-models/releases/tag/models-2026-12).

### El procesador gráfico (MPS)

En un Mac con Apple Silicon el motor puede usar el procesador gráfico (MPS), un backend experimental de CTranslate2,
que va bastante más rápido que la CPU
en los trabajos largos. Pero el MPS tarda unos segundos más en arrancar, así que en un trabajo corto la CPU gana: el
motor lo decide solo según el tamaño del texto. Medido en esta máquina con el modelo de Argos:

| Trabajo | CPU | MPS |
|---|---|---|
| 201 palabras | 3,9 s | 9,8 s |
| 7 243 palabras | 173,8 s | 117,6 s |

Si el MPS no está o falla, se cae solo a la CPU sin que se note. Para forzarlo siempre a CPU, o para cambiar el
punto a partir del cual compensa:

```bash
TRADUCOR_SIN_MPS=1 python translate.py pagina.html --motor local
TRADUCOR_MPS_MINIMO=50 python translate.py pagina.html --motor local
```

---

## Órdenes

```
python translate.py <archivo.html|txt|md|json|xml> [--salida RUTA]
python translate.py --url <https://...>
python translate.py --carpeta <carpeta/>     # todos los formatos compatibles
python translate.py - --formato-entrada json # JSON por la entrada estándar

  --salida RUTA     archivo de salida o carpeta destino para lotes
  --formato-salida original|txt  conservar el formato o aplanar a texto
  --formato-entrada html|txt|markdown|json|xml  formato de stdin
  --carpeta RUTA    carpeta de formatos compatibles (con --recursivo, entra en subcarpetas)
  --idioma es-MX      el idioma de destino (es-MX por defecto; los 57, con `python idiomas.py`)
  --desde en          el idioma de partida
  --motor auto        quién traduce: auto, local, mymemory, google, libre
  --permitir-motores-remotos  en modo no interactivo, permite el envío a un motor de Internet
  --servidor URL      la instancia de LibreTranslate
  --email CORREO      sube el tope diario de MyMemory (gratis)
  --modelo RUTA       ruta de un modelo local alternativo
  --espejo URL        otro sitio del que bajar los modelos, si el de Argos no está
  --lote N            caracteres por llamada (0 = los que pida el motor)
  --sin-traducir     reconstruye la entrada sin traducir
  --sin-limpiar       no quita menús, pies ni anuncios del HTML
  --forzar            escribe el .txt aunque ya exista
  --recursivo         con --carpeta, entra también en las subcarpetas
  --instalar          abre el asistente; con --desde/--idioma instala directamente ese par
  --desinstalar       elimina una instalación administrada, con confirmación
  --estado            qué motores hay disponibles ahora
```

Variables de entorno:

| Variable | Para qué |
|---|---|
| `TRADUCOR_CACHE` | dónde guardar el entorno de Python y los modelos del caché |
| `TRADUCOR_CLAVES` | un fichero de claves aparte del `.env` de la carpeta |
| `TRADUCOR_EMAIL` | el correo de MyMemory (same efecto que `--email`) |
| `TRADUCOR_SIN_MPS` | con cualquier valor, el motor local no usa el procesador gráfico |
| `TRADUCOR_MPS_MINIMO` | a partir de cuántas frases compensa el procesador gráfico (120 por defecto) |
| `TRADUCOR_ESPECHO_URL` | otro sitio del que bajar los modelos (lo mismo que `--espejo`) |

---

## Si algo falla

| Lo que ves | Qué pasa | Qué hacer |
|---|---|---|
| «el motor local no está preparado» | faltan las librerías o el modelo | `python translate.py --instalar` (o elige la opción 2 del aviso) |
| «no hay modelo de X a Y» | ese par de idiomas no existe en Argos | ver [Otros pares de idiomas](#otros-pares-de-idiomas); con los motores de internet sí se puede |
| «ya existe articulo.txt» | el programa no pisa tu trabajo anterior | `--forzar` si de verdad quieres rehacerlo |
| «en el HTML no hay texto que traducir» | la página no tenía texto, o era todo menú y publicidad | prueba `--sin-limpiar` para ver qué tenía |
| «Google está bloqueando las peticiones desde esta red» | Google no deja traducir desde tu conexión | usa `--motor local` (o `mymemory`); el local no necesita internet |
| «MyMemory: …» / se queda sin cuota | MyMemory tiene un tope de 5 000 caracteres al día | `--email tu@correo.com` lo sube a 50 000 (también gratis), o usa `--motor local` |
| «N bloques sin traducir» | algunos párrafos no se pudieron traducir | se quedan en inglés a propósito y se avisa; revísalos |
| «N bloques volvieron a medio traducir» | el modelo tradujo una parte y dejó otra en inglés | se avisa de cuáles; el texto se deja tal cual, sin inventar nada |
| El programa no arranca y dice que falta `ctranslate2` | el motor local necesita sus librerías | `python translate.py --instalar` |
| «no se pudo bajar el modelo» | el servidor de Argos no está, o también falló el espejo | prueba con `--espejo URL` (ver [Si Argos no está](#si-argos-no-está-el-espejo)); mientras tanto, usa los motores de internet |

---

## Cómo funciona por dentro

El flujo corto: **cada formato extrae sus bloques, el motor los traduce y el adaptador reconstruye la estructura o
genera TXT.**

Todo el detalle —el diagrama del proceso, cómo se decide qué es menú y qué es artículo, por qué el motor local
necesita un proceso aparte, cómo se elige entre CPU y MPS— está en **[ARQUITECTURA.md](ARQUITECTURA.md)**.

Si lo prefieres en un pantallazo, el diagrama interactivo está en **[docs/arquitectura.html](docs/arquitectura.html)**.
El plan de formatos y mejoras está en [ROADMAP.md](ROADMAP.md).

---

## Dónde guarda las cosas

| Qué | Dónde |
|---|---|
| los modelos locales | `modelo/<desde>_<hasta>/`, en la carpeta de la instalación |
| el entorno de Python del motor local | `~/.cache/traductor/motor-venv` (o `TRADUCOR_CACHE=...`) |
| el comando de terminal | `~/.local/bin/translate` o `~/.local/bin/traducir`; el asistente ofrece agregar esa carpeta al PATH |
| tus claves | el entorno, o un `.env` junto al programa |

---

## Usarlo desde otro programa

El paquete no importa nada de fuera: se llama desde fuera. Dos formas:

**Desde Python:**

```python
import subprocess
subprocess.run(["python", "/ruta/al/traductor/translate.py", "pagina.html",
                "--salida", "traduccion.txt", "--forzar"], check=True)
```

**Como módulo** (si lo copias dentro de tu proyecto):

```python
import translate

bloques = translate.extrae(html)                      # el texto del HTML, en bloques
textos, sin_traducir = translate.traduce(bloques, translate.Motor("local", "es-MX"))
txt = translate.a_txt(bloques, textos)                # el .txt final
```

Esto funciona aunque el Python que lo llama **no** tenga las librerías del motor local: si no las ve, el motor
funciona en un proceso aparte (el del entorno propio) y el texto se le pasa por la entrada estándar. El modelo se
carga una vez y el proceso se queda abierto mientras dure el trabajo.

---

## Las pruebas

```bash
python pruebas/probar.py                # todo (la traducción necesita internet o el motor local)
python pruebas/probar.py --solo-texto   # solo la limpieza del HTML, sin nada más
```

Comprueban que del HTML sale el artículo y **no** salen el menú, las cookies, la barra lateral, el pie ni los
anuncios; que el título no sale repetido; que la traducción devuelve el mismo número de bloques sin perder texto; que
si el motor falla **se avisa** de todos los bloques en vez de disimularlo; que los párrafos no se desalinean cuando
una frase viene sin traducir; que el motor local, si está instalado, traduce sin internet y sin dejar nada a medias en
inglés; que el modo carpeta ve los `.html` y deja los demás fuera; y que los modelos y el índice están donde deben.

---

## Licencia

MIT. Ver [LICENSE](LICENSE).

Los modelos de traducción se descargan aparte y conservan sus licencias y atribuciones individuales. Consulta las
[notas de la release del espejo](https://github.com/javier-rl/translator-models/releases/tag/models-2026-12) antes de
redistribuirlos. El código del proyecto está bajo MIT.

La CI de publicación ejecuta las pruebas de texto en Python 3.9–3.13 (Ubuntu 24.04) y verifica ambos pares base
con inferencias reales en Python 3.11–3.13. El job macOS se puede iniciar manualmente desde Actions.
