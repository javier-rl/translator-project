# Arquitectura

Cómo funciona el traductor por dentro. Este documento es para quien quiera **tocar el código** (o entenderlo); para
usarlo, mira el [README](README.md).

Todo lo que sigue describe el código de este repositorio. El informe técnico público y el diagrama interactivo están
en [`docs/`](docs/).

---

## 1. La idea

El programa recibe HTML, TXT, Markdown, JSON y XML. Según el formato, extrae texto de una página, conserva el
contenedor estructurado o escribe el resultado como TXT.

El principio que manda sobre todo lo demás: **nada se pierde y nada se inventa**. Si un párrafo no se puede traducir,
se queda en inglés y se avisa. Si un párrafo vuelve a medio traducir, también se avisa. Nunca se rellena un hueco con
texto inventado.

Y el otro: **todo gratis**. Ninguna cuenta, ninguna tarjeta, ningún modelo de pago. Los cuatro motores son gratuitos, y
el primero de la lista —el local— además no necesita internet.

---

## 2. El proceso, paso a paso

```mermaid
flowchart TD
    A["Entrada<br/>HTML · TXT · Markdown · JSON · XML"] --> B["Adaptador del formato"]
    B --> C["Bloques<br/>texto y contexto"]
    C --> D{"Hay motor local<br/>preparado?"}
    D -- "sí" --> E["Motor local<br/>CTranslate2 + modelo de Argos"]
    D -- "no" --> F["Aviso y pregunta al operador"]
    F -->|"1) instalar"| E
    F -->|"2) otro motor"| G["mymemory · google · libre"]
    F -->|"3) salir"| H["No se traduce nada"]
    E --> I["Texto traducido"]
    G --> I
    I --> J["Reconstrucción del formato<br/>o salida TXT"]
    J --> K["Escritura atómica"]
    E -.->|"si algo no se pudo traducir"| L["Aviso: bloques sin traducir<br/>o a medias"]
    G -.-> L
```

El flujo principal:

1. **Leer y validar** el formato. HTML se limpia para extraer el contenido principal.
2. **Partir** el texto en bloques sin incluir claves JSON, nombres de elemento XML ni atributos XML.
3. **Traducir** cada bloque.
4. **Reconstruir** JSON/XML/Markdown/TXT o escribir HTML como texto plano.

En modo carpeta, los pasos 3 y 4 se repiten por fichero, pero **el motor se carga una vez**: ese es el motivo de que
`--carpeta` sea mucho más rápido que un bucle de shell.

---

## 3. Los módulos

Los módulos principales:

```mermaid
graph LR
    pruebas["pruebas/<br/>probar.py"] --> translate["translate.py"]
    motor_local["motor_local.py"] --> translate
    translate --> idiomas["idiomas.py"]
    translate --> claves["claves.py"]
```

| Módulo | De qué se ocupa |
|---|---|
| `translate.py` | todo el programa: limpieza, motores, instalación y el `main` |
| `instalador.py` | asistente interactivo para ubicación, comando, modelos y PATH en macOS/Linux |
| `modelo/catalogo.json` | modelos publicados, tamaños y licencias identificadas; pares excluidos por licencia sin declarar |
| `leer_documento()` | adaptadores iniciales de HTML, TXT, Markdown, JSON y XML; reconstrucción del documento |
| `idiomas.py` | la tabla de 57 idiomas, el guion de cada uno y la ruta del caché |
| `claves.py` | de dónde sale cada clave (entorno, `.env`, `TRADUCOR_CLAVES`), sin enseñarla nunca |
| `motor_local.py` | el **trabajador**: el motor local en un proceso aparte (ver §6) |
| `pruebas/probar.py` | comprobaciones manuales organizadas en 8 secciones |

`motor_local.py` importa `translate.py` y no al revés: el trabajador necesita la lógica del motor local (el modelo, el
detokenizador, el reparto entre CPU y MPS) y el programa principal necesita poder lanzarlo.

---

## 4. Los adaptadores de formato

`leer_documento()` valida y separa el contenido traducible de su estructura. JSON conserva claves, listas y tipos, y
traduce valores de texto no vacíos. XML traduce el texto de elementos y colas; mantiene nombres y atributos. TXT y
Markdown conservan finales de línea; Markdown omite bloques de código cercados. HTML aplica el extractor descrito
abajo y produce TXT. `--formato-salida txt` permite aplanar las entradas estructuradas.

La serialización de JSON usa sangría de dos espacios. `ElementTree` puede normalizar espacios de XML y prefijos de
namespace. Markdown aún requiere proteger de manera más completa enlaces, código en línea y front matter. Cada nuevo
adaptador debe validar salida, reportar pérdida de estructura y escribir de forma atómica.

## 5. La limpieza del HTML

El extractor (`_Extractor`, en `translate.py`) es un `html.parser.HTMLParser` de la biblioteca estándar. Recorre el
HTML con una **pila** y va decidiendo, etiqueta a etiqueta, qué entra y qué no.

### Qué se va siempre

Los `<script>`, `<style>`, `<noscript>`, `<svg>`, `<canvas>`, `<iframe>`, `<form>`, `<select>`, `<option>`,
`<textarea>`, `<nav>`, `<header>`, `<footer>` y `<aside>`, además de todo lo que cuelgue de ahí.

### Qué se va por su nombre o su clase

Un bloque se descarta si su `class`, su `id` o su `data-testid` huelen a adorno. Las palabras que delatan uno son
`cookie`, `consent`, `newsletter`, `subscribe`, `sidebar`, `widget`, `comment`, `disqus`, `promo`, `advert`, `banner`,
`popup`, `modal`, `menu`, `breadcrumb`, `pagination`, `toolbar`, `byline`, `copyright`, `nav`, `navbar`, `footer`,
`header`, `share`, `social`, `related`, `tag`, `toc`, `meta`, `jump`, `skip`… y una lista de compuestos (`cookiebanner`,
`mwnav`, `printfooter`…).

Se buscan **por trozos** («site-header» → «site», «header»), no como texto suelto, para no confundir «advertorial» o
«headers» dentro de una clase de contenido.

### La excepción importante

`html`, `body`, `main` y `article` **nunca** se descartan, aunque su clase huela a ruido. A Wikipedia, por ejemplo, le
pasa: su `<body>` tiene una clase con la palabra «header», y saltárselo sería perder la página entera.

### Cómo se decide

```mermaid
flowchart LR
    ET["etiqueta"] --> N{"¿es de las que<br/>siempre se van?"}
    N -- sí --> FUERA["fuera"]
    N -- no --> R{"¿su class/id<br/>huele a adorno?"}
    R -- sí --> FUERA
    R -- no --> DENTRO["dentro"]
    DENTRO --> P{"¿es un título,<br/>párrafo o lista?"}
    P -- sí --> BLOQUE["sale un bloque"]
```

Un bloque es un párrafo (`<p>`), un título (`<h1>`…`<h6>`) o un elemento de lista (`<li>`, `<dt>`, `<dd>`, `<td>`,
`<th>`). Los títulos llevan una marca para que al reensamblar se les ponga una línea en blanco alrededor.

---

## 5. Los motores

Todos implementan la misma interfaz de dos formas (`Motor.traduce` y `Motor.traduce_varios`):

| Motor | Dónde traduce | Cómo |
|---|---|---|
| `local` | en tu ordenador | CTranslate2 con un modelo de Argos, sin internet |
| `mymemory` | en internet | la API pública de MyMemory, sin cuenta |
| `google` | en internet | el traductor público de Google, sin cuenta |
| `libre` | en internet | una instancia de LibreTranslate que tú señalas |

`auto` los prueba en ese orden y se queda con el primero disponible. **Nunca usa nada de pago.**

Los tres de internet se llaman por HTTP con `urllib` (de la biblioteca estándar): una petición por trozo, con el límite
de caracteres que admita cada uno (450 para MyMemory, 2 000 para LibreTranslate, 4 000 para Google).

---

## 6. El motor local, en profundidad

Es el motor bueno: gratis, sin límites, sin internet y sin que el texto salga de casa. Tiene tres partes delicadas.

### 6.1 Las librerías van en su propio Python

El motor necesita `ctranslate2`, `sentencepiece` y `sacremoses`. Instalarlas en el Python del sistema no funciona en
macOS ni en Linux con Homebrew: ese Python es *externally managed* (PEP 668) y el `pip` se niega.

Así que el motor vive en su propio entorno, en `~/.cache/traductor/motor-venv`. `--instalar` lo crea y lo deja listo.

### 6.2 El programa se re-ejecuta dentro de ese entorno

Cuando el programa arranca y ve que las librerías no están en su Python pero sí en el entorno del motor, **se vuelve a
ejecutar a sí mismo con el Python de ese entorno** (`os.execv`). A partir de ahí, `import ctranslate2` funciona y todo
lo demás sigue igual.

La clave `TRADUCOR_EN_MOTOR` evita que el re-ejecutado entre en bucle.

### 6.3 Y si el que llama es otro programa?

Importar el paquete como módulo no pasa por `main`, así que no hay re-ejecutado. En ese caso el motor **funciona en un
proceso aparte**: `motor_local.py` es el trabajador, y habla con el programa principal por la entrada y la salida
estándar, en JSON, una línea por mensaje:

```mermaid
sequenceDiagram
    participant P as Programa principal
    participant W as motor_local.py<br/>(worker)
    P->>W: {"frases": ["uno", "dos"]}
    W->>W: carga el modelo (una vez)
    W-->>P: {"traducciones": ["uno", "dos"], "dispositivo": "mps"}
    P->>W: {"frases": ["tres"]}
    W-->>P: {"traducciones": ["tres"], "dispositivo": "mps"}
```

El modelo se carga una vez y se queda cargado mientras dure el trabajo. Las frases se mandan **todas juntas**, en un
solo lote: por eso una página entera se traduce de una vez.

---

## 7. El modelo y el índice

Los modelos son de [Argos Translate](https://github.com/argosopentech/argos-translate): 100 pares de idiomas, entre 60 y
270 MB cada uno. El que se reparte es el de inglés a español.

Cada modelo va en `modelo/<desde>_<hasta>/`, dentro de la carpeta de la aplicación: son datos puros, así que el paquete
se puede copiar a otro equipo tal cual. El programa busca el modelo en este orden:

1. lo que le digas con `--modelo`,
2. la carpeta de la aplicación,
3. el caché (`~/.cache/traductor/argos/`), de donde puede venir de una instalación anterior.

`modelo/indice.json` es el catálogo de los 100 pares (34 KB), con el nombre exacto del fichero de cada uno. Va en la
carpeta para poder saber qué hay disponible **sin internet**; `--instalar` lo refresca cuando hay red.

El asistente usa además `modelo/catalogo.json`, que limita sus opciones a los ocho paquetes publicados en el espejo
con licencia identificada. Preselecciona los dos pares base `en→es` y `es→en` y deja que la persona decida.
El paquete `es→en` 1.9 usa BPE, un tokenizador admitido por el motor. El instalador conserva la validación
estructural y reporta si el paquete no se puede cargar. También muestra aparte los diez pares sin licencia declarada; esos diez se bloquean en la instalación
directa. Los créditos y condiciones están en
[`modelo/LICENCIAS.md`](modelo/LICENCIAS.md).

El motor admite `sentencepiece.model` o `bpe.model` (reglas 0.1/0.2). BPE usa Sacremoses y un segmentador de la
biblioteca estándar; no requiere una dependencia adicional. Después de instalar cada modelo se ejecuta una inferencia
de prueba real. Al cargar un modelo se comprueban sus `metadata.json`: cada modelo es de un par y solo del suyo. Si alguien pide
`fr→es` y lo que hay es el de `en→es`, el motor lo dice en vez de traducir con el modelo equivocado.

### 7.1 De dónde se baja un modelo

Cuando el modelo no está en ninguno de los tres sitios de arriba, `--instalar` lo baja. Y lo baja **por orden**, de
forma que un sitio caído no pare el proceso:

1. **el espejo**: `https://github.com/javier-rl/translator-models/releases/download/models-2026-12`, la copia de los
   modelos de este mismo proyecto. Se puede cambiar con `--espejo URL` o `TRADUCOR_ESPECHO_URL`,
2. las URLs que trae el índice (el servidor de Argos, y a veces una de IPFS),
3. `data.argosopentech.com`, que es el respaldo de Argos.

Los dos últimos están siempre. El espejo es la fuente **primaria**, pero nunca un punto único de fallo: si no lo hay o
está caído, se sigue con Argos sin decir nada.

El índice del espejo trae el `sha256` de cada modelo. Al terminar la descarga se comprueba: si no coincide, el fichero
se descarta y se pasa al siguiente sitio. Para modelos que no tienen una huella publicada, el instalador limita el
tamaño, descomprime en una carpeta temporal y valida la estructura y el par de idiomas antes de mover el modelo.

### 7.2 El índice es la tabla de rutas

Aquí está la pieza que hace que todo esto funcione sin configurar nada.

`modelo/indice.json` (30 KB, va en la carpeta de la aplicación) **no** es solo el catálogo de Argos: es la tabla de
rutas. Cada par lleva sus URLs en orden:

```json
"links": [
  "https://github.com/javier-rl/translator-models/releases/download/models-2026-12/translate-en_es-1_0.argosmodel",
  "https://argos-net.com/v1/translate-en_es-1_0.argosmodel",
  "ipfs://QmTej992FdB95GyaYjmcZPoxyEqctCvc7mizUeLgyT6dcb"
]
```

El primero es el espejo; los otros dos, de Argos. Los pares que el espejo no tiene (los de la comunidad, los de
idiomas poco comunes) llevan directamente las URLs de Argos.

De ahí sale el orden de búsqueda sin tocar una línea de configuración: el programa recorre `links` y se queda con el
primero que funciona. Y al refrescar el índice (`--instalar`), se pregunta **primero al espejo** y después a Argos.

Un detalle que costó un fallo: al refrescar, la respuesta de Argos **no** trae las rutas del espejo, así que si se
guardara tal cual, el índice local perdería el espejo y el programa volvería a Argos para siempre. Por eso
`fusionar_indices()` conserva las entradas del espejo que ya estaban en el índice local. Así, aunque el espejo esté
caído justo cuando se refresca, las rutas se quedan.

### 7.3 Por qué hay un espejo

Porque el proyecto no debe depender de que un servidor siga en pie. Los modelos son datos que casi no cambian: el de
inglés a español es la versión 1.0 desde 2020. Copiarlos a un repo propio (que es
[translator-models](https://github.com/javier-rl/translator-models)) cuesta un día y quita un punto único de fallo.

La licencia de los modelos es cosa de cada uno: los de Argos usan CC0/MIT y los de Opus-MT, CC-BY 4.0. Los modelos
de la comunidad sin licencia declarada no se redistribuyen desde el espejo. Las atribuciones publicadas están en las
[notas de la release del espejo](https://github.com/javier-rl/translator-models/releases/tag/models-2026-12).

### 7.4 El asistente de primera instalación

`python translate.py --instalar` abre el asistente cuando se ejecuta desde una terminal interactiva sin especificar un
par. Permite elegir carpeta, nombre de comando y modelos. La carpeta sugerida es `~/utilities/translator`; el comando
predeterminado es `translate`. Copia el código sin `.git`, cachés ni modelos descargados, y escribe un lanzador en
`~/.local/bin`. Si esa ruta no está en `PATH`, pregunta antes de agregar un bloque marcado al perfil del shell. En
tareas sin terminal, o al indicar `--desde` y `--idioma`, se conserva la instalación directa de modelos. Al repetir el
asistente, sincroniza archivos administrados del código y conserva los modelos y archivos añadidos a la carpeta.

Antes de tocar la carpeta de destino, el asistente verifica sistema operativo, versión de Python, colisiones,
permisos, espacio en el volumen de instalación, caché y temporal, certificados TLS, disponibilidad HTTPS de cada
modelo pendiente y acceso a PyPI si faltan dependencias. Si no puede satisfacer un requisito, termina con el motivo y
una acción concreta; no empieza a copiar ni instalar parcialmente.

El asistente no pisa carpetas ni comandos ajenos. Si la aplicación ya está instalada por el asistente, la reutiliza;
si encuentra un nombre de comando ocupado por otro archivo, se detiene y lo conserva.

`--desinstalar` descubre instalaciones solo cuando coinciden un lanzador generado exactamente por el asistente, un
marcador válido y un inventario seguro que incluye `translate.py`. Permite elegir una instalación, todas o cancelar;
antes de borrar, presenta el resumen y solicita confirmación S/N. Elimina archivos inventariados y modelos Argos
completos, y conserva archivos añadidos por la persona y entradas ajenas del PATH. El bloque PATH marcado se retira
solo cuando ya no quedan lanzadores administrados válidos. La opción de borrar `motor-venv` se pregunta por separado,
solo al quitar la última instalación, y queda limitada a ese directorio dentro de la ruta de caché configurada.

La interfaz interactiva del instalador usa pantalla completa con `curses` de la biblioteca estándar: fondo oscuro
temporal cuando hay soporte de color, avisos extensos envueltos al ancho de la terminal y resumen ajustado al espacio
vertical. `curses` restaura la terminal al salir. Usa flechas para
navegar, espacio para alternar modelos y Enter para avanzar por ubicación, comando, modelos y resumen. Comparte el
lenguaje visual de paneles con el desinstalador. Si `curses` no está disponible o la terminal no lo admite, usa el
modo de texto con controles legibles; no añade dependencias externas. Tras los cuatro pasos del asistente, un único
paso 5 reúne validación y confirmación; Esc regresa a la configuración. Si un modelo falla, el instalador reporta el
estado parcial y ofrece un comando para reintentar únicamente ese par.

---

## 8. La CPU o el procesador gráfico

En Apple Silicon, CTranslate2 puede usar el MPS (Metal), un backend experimental. Es más rápido en los trabajos largos, pero tarda unos
segundos más en arrancar porque compila los shaders. Medido en esta máquina:

| Trabajo | CPU | MPS |
|---|---|---|
| 201 palabras | 3,9 s | 9,8 s |
| 7 243 palabras | 173,8 s | 117,6 s |

Así que el motor **elige según el tamaño del lote**: por debajo de 120 frases (configurable con
`TRADUCOR_MPS_MINIMO`) usa la CPU; por encima, el MPS. Si el MPS no está, o falla a mitad del trabajo, se cae al CPU
sin perder nada. `TRADUCOR_SIN_MPS=1` lo fuerza siempre a CPU.

---

## 9. Nada se pierde

El programa tiene una regla que no se negocia: **si algo no se puede traducir, se queda en inglés y se avisa**.

Hay tres formas de que un texto no acabe en español, y las tres se avisan:

| Situación | Qué hace el programa |
|---|---|
| el motor falla entero | el texto original se queda tal cual y se avisa de **todos** los bloques |
| un bloque sale vacío | ese bloque se queda en inglés y se cuenta en el resumen |
| un bloque sale a medias (una frase en inglés dentro de un párrafo en español) | se detecta comparando palabras funcionales de los dos idiomas, y se avisa de cuáles son |

La detección de «a medias» es una heurística: se parte el texto en frases (quitando las notas al pie, que en Wikipedia
se pegan a la frase y estorban), y una frase está en inglés si le ganan las palabras funcionales inglesas a las
españolas por un margen claro. Es conservadora a propósito: es mejor callar que acusar de más.

---

## 10. Decisiones de diseño

| Decisión | Por qué |
|---|---|
| Solo biblioteca estándar | Que el paquete se pueda copiar y usar sin preparar nada. Las únicas excepciones son las tres librerías del motor local, y se instalan con `--instalar` |
| El motor local en un entorno aparte | El Python del sistema no deja instalar nada (PEP 668), y un entorno con rutas absolutas tampoco se puede mover a otro equipo |
| El modelo en la carpeta, las librerías en el caché | El modelo son datos puros y se copian a cualquier parte; el entorno de Python es de la máquina y no sirve de nada en otra |
| Consentimiento remoto | En modo interactivo se pregunta antes de usar un servicio remoto; en modo no interactivo se exige `--permitir-motores-remotos` o una selección explícita de `--motor` |
| Todo el texto en un solo lote | El motor local es muchísimo más rápido en lote que bloque a bloque |
| Dependencias fijadas | Las versiones directas del motor local se fijan para que una instalación nueva no cambie silenciosamente |
| Selector acotado a licencias identificadas | Los ocho modelos con licencia clara son las opciones del asistente; diez pares sin licencia declarada se muestran y se rechazan antes de instalar |
| Salidas de carpeta sin colisiones | Se conserva la estructura relativa de directorios y se rechazan nombres de salida duplicados antes de escribir |
| Una frase vacía conserva su sitio | Si no, los párrafos de después se corrían de sitio y cada bloque se quedaba con la traducción del vecino |
| Las claves, en un `.env` opcional | El paquete funciona sin ninguna clave; la única que se admite es el correo de MyMemory, que sube el tope diario y también es gratis |
| El espejo es opcional y va el primero | Que un servidor caído no pare la instalación. Los sitios oficiales están siempre detrás, así que el espejo nunca es un punto único de fallo |

---

## 11. Cómo extenderlo

- **Un motor nuevo**: implementa una clase con `traduce(texto)` y `traduce_varios(textos)`, y añádela a la lista de
  `candidatos` en `elegir_motor()`. La interfaz es pequeña a propósito.
- **Un par de idiomas nuevo**: si Argos lo tiene, `python translate.py --instalar --desde X --idioma Y` lo deja listo.
- **Una regla de limpieza nueva**: las palabras que delatan un adorno están en `RUIDO_TOKENS` y `RUIDO_COMPUESTOS`.
  Ojo: lo que se añada ahí se aplica a todo, así que conviene probarlo con `pruebas/probar.py`.

---

## 12. Límites conocidos

`translate.py` concentra la mayor parte del flujo en un único módulo. Es una elección que mantiene pequeño el paquete,
pero hace más costoso extenderlo. La evolución prevista separa primero los adaptadores de formato, el pipeline de
traducción y los motores, conservando una interfaz sencilla para la línea de comandos.

Otras cosas que se sabían y se aceptan:

- La traducción automática se nota en los detalles. Para texto que va a publicarse tal cual, conviene revisarlo.
- De los 100 pares de Argos, 98 pasan por el inglés: no hay traducción directa entre, por ejemplo, francés y
  español. El programa lo avisa en vez de hacerlo a medias.
- Los motores de internet tienen cupos y pueden estar bloqueados desde una red concreta. El local no.
- La detección de «traducido a medias» es heurística y puede tener falsos negativos: un párrafo en inglés del todo
  puede colarse si usa pocas palabras funcionales.

---

## El diagrama, en el repo

Hay dos documentos interactivos en [`docs/`](docs/):

| Documento | Qué es | Cómo se genera |
|---|---|---|
| [`docs/arquitectura.html`](docs/arquitectura.html) | El diagrama de la arquitectura, con las fronteras y los flujos, en un solo pantallazo. | `archify render architecture docs/arquitectura.architecture.json docs/arquitectura.html` |

El primero se escribe a mano en [`docs/arquitectura.architecture.json`](docs/arquitectura.architecture.json): sus
etiquetas son datos, así que van en español aunque la herramienta no tenga ese idioma. El estilo visual es el **clásico**
(`"visual_preset": "classic"`), no el de Cuaderno.

El análisis técnico público está en [`docs/analisis-arquitectura.html`](docs/analisis-arquitectura.html).

### El tema del diagrama va fijo en oscuro

Al renderizar, la herramienta deja que el tema siga al del sistema (`prefers-color-scheme`), así que el mismo fichero se
ve claro en un portátil en modo claro y oscuro en otro. Aquí se quiere **siempre oscuro**, así que después de renderizar
hay que tocar una línea del HTML generado:

```bash
python3 - <<'PY'
import pathlib
p = pathlib.Path("docs/arquitectura.html")
t = p.read_text(encoding="utf-8")
t = t.replace("theme=window.matchMedia('(prefers-color-scheme: light)').matches?'light':'dark';",
              "theme='dark';")
p.write_text(t, encoding="utf-8")
PY
```

Ese cambio **se pierde en cada renderizado**, así que hay que repetirlo. También se puede forzar solo para una
apertura, sin tocar el fichero, con `?theme=dark` al final de la URL.
