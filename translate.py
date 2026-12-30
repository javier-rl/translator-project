#!/usr/bin/env python3
"""Traduce el texto de una página al idioma que quieras y lo deja en un .txt limpio.

    python translate.py pagina.html                       -> escribe pagina.txt
    python translate.py --url https://ejemplo.com/noticia -> escribe la pagina.txt
    python translate.py --carpeta articulos/              -> traduce todos los formatos compatibles de la carpeta
    python translate.py pagina.html --idioma es-ES        -> español de España (por defecto, es-MX)
    python translate.py pagina.html --sin-traducir        -> solo saca el texto del HTML
    python translate.py --instalar                        -> asistente de primera instalación en terminal
    python translate.py --instalar --desde en --idioma fr-FR -> instala ese par en la carpeta actual
    translate --desinstalar                               -> elimina la instalación administrada
    python translate.py --estado                          -> qué motores hay disponibles ahora

**Qué es esto.** Un paquete independiente: no necesita nada de ningún otro proyecto. Se copia la carpeta a donde
quieras y funciona. Solo usa la biblioteca estándar de Python; el motor local es opcional.

**Lo que trae dentro** (todo aquí dentro, para que el paquete no dependa de nada de fuera):

    translate.py      el programa
    motor_local.py    el trabajador del motor local (lo ejecuta el Python del entorno propio del motor)
    idiomas.py        la tabla de 57 idiomas y el guion con el que se pide cada uno
    claves.py         de dónde sale cada clave (el `.env` de aquí)
    modelo/           el índice de pares; los modelos se descargan al instalarlos y no se versionan aquí

**Los motores, todos gratis** (el que se usa sin decir nada es `auto`):

    local     la traducción se hace EN TU ORDENADOR, con un modelo que se descarga una vez (`--instalar`).
              Sin cuenta, sin cupos, sin internet y sin que el texto salga de tu casa. El modelo se instala en la
              carpeta de la aplicación (`modelo/<desde>_<hasta>/`) y se excluye del repositorio de código.
              Hay un modelo por cada par de idiomas que ofrece Argos (100); el que se reparte es inglés → español.
    mymemory  un servicio público gratis en internet, sin cuenta. Tope de 5 000 caracteres al día
              (50 000 si le das un correo con `--email`, que también es gratis)
    google    una interfaz web no documentada de Google Translate, sin cuenta; puede cambiar o bloquearse
    libre     una instancia de LibreTranslate, sin cuenta (`--servidor https://...`)

`auto` prioriza el motor local. Si hace falta un motor remoto, el programa pide elección en la terminal; sin terminal,
se requiere `--permitir-motores-remotos`. **Nunca usa nada de pago.**

**El HTML se limpia solo**: se van `<script>`, `<style>`, `<nav>`, `<header>`, `<footer>`, `<aside>`, `<form>` y los
bloques cuyo `class` o su `id` huelen a cookie, anuncio, comentario, newsletter o barra lateral (con `--sin-limpiar`
no se va nada). Los títulos salen con una línea en blanco alrededor y cada párrafo con la suya.

**Si un párrafo no se traduce** (el servicio falla, se corta a medias, se acaba el cupo), **se queda en inglés y el
script lo avisa al final**: no se pierde texto ni se disimula que quedó sin traducir.
"""
from __future__ import annotations

import argparse
import atexit
import hashlib
import html as htmllib
import importlib.util
import json
import os
import platform
import re
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))

import idiomas  # noqa: E402
from claves import clave  # noqa: E402
from tokenizacion import BPE, archivo_tokenizador  # noqa: E402

# ---------------------------------------------------------------------------------------------- ajustes

RAIZ = Path(__file__).resolve().parent
CACHE = idiomas.CACHE
# El modelo del motor local vive en la carpeta de la aplicación (`modelo/<desde>_<hasta>/`), fuera del control de
# versiones por su tamaño y licencia. Si no está ahí, se mira el caché, de donde puede venir de antes.
DIR_MODELO = "modelo"
INDICE_URL = "https://raw.githubusercontent.com/argosopentech/argospm-index/main/index.json"
# El espejo: una copia de los modelos de Argos en `javier-rl/translator-models`. Es la fuente
# primaria: si el modelo está ahí, se baja de ahí; si no, se baja de Argos. Se puede cambiar con
# `--espejo` o con `TRADUCOR_ESPECHO_URL`.
ESPEJO = "https://github.com/javier-rl/translator-models/releases/download/models-2026-12"
LIBRERIAS = ["ctranslate2", "sentencepiece", "sacremoses"]
# Las versiones directas del motor se fijan para que una instalación nueva no cambie de comportamiento por sorpresa.
VERSIONES_MOTOR = {"ctranslate2": "4.9.5", "sentencepiece": "0.2.3", "sacremoses": "0.2.0"}
MAX_MODELO_DESCOMPRIMIDO = 1024 * 1024 * 1024
MAX_ARCHIVO_MODELO = 512 * 1024 * 1024
MAX_ENTRADAS_MODELO = 20000
# El motor local vive en su propio entorno de Python, no en el del sistema: en macOS y Linux el Python de
# Homebrew es «externally managed» (PEP 668) y no deja instalar nada con pip. Este entorno sí lo deja.
DIR_VENV = "motor-venv"

# Cuántos caracteres manda de una vez a cada motor (su propio límite).
LIMITE = {"local": 4000, "mymemory": 450, "google": 4000, "libre": 2000}
CUOTAS = {"mymemory": 5000, "mymemory_correo": 50000}


class FalloMotor(RuntimeError):
    """El motor no pudo traducir: no está, se cay�� o le acabó el cupo."""


# ------------------------------------------------------------------------------------- las claves y el caché

def modelo_completo(carpeta: Path, desde: str, hasta: str) -> bool:
    """Comprueba estructura mínima y metadatos; la prueba del motor valida la carga real."""
    try:
        meta = carpeta / "metadata.json"
        pesos = carpeta / "model" / "model.bin"
        if (carpeta.is_symlink() or (carpeta / "model").is_symlink() or meta.is_symlink()
                or pesos.is_symlink() or not pesos.is_file() or not pesos.stat().st_size
                or not archivo_tokenizador(carpeta)):
            return False
        datos = json.loads(meta.read_text(encoding="utf-8"))
        return datos.get("from_code") == desde and datos.get("to_code") == hasta
    except (OSError, ValueError, AttributeError):
        return False


def modelo_local(ruta: Path | None = None, desde: str = "en", hasta: str = "es") -> Path:
    """Dónde está (o dónde va) el modelo local de un par de idiomas.

    Se busca, por este orden: el que le indiquen con `--modelo`; el de la carpeta de la aplicación (para que el
    paquete sea portable); y el del caché, de donde puede venir de una instalación anterior.
    """
    if ruta:
        return ruta
    for carpeta in (carpeta_modelo(desde, hasta), carpeta_modelo(desde, hasta, en_cache=True)):
        if modelo_completo(carpeta, desde, hasta):
            return carpeta
    return carpeta_modelo(desde, hasta)


def carpeta_modelo(desde: str, hasta: str, en_cache: bool = False) -> Path:
    """La carpeta donde vive (o vive) el modelo de un par de idiomas."""
    if en_cache:
        return CACHE / "argos" / f"{desde}_{hasta}"
    return RAIZ / DIR_MODELO / f"{desde}_{hasta}"


def enlaces_del_modelo(paquete: dict, nombre: str, espejo: str | None = None) -> list[str]:
    """De dónde se puede bajar un modelo, en orden: el espejo, los sitios de Argos, el respaldo.

    El espejo va el primero porque es el que se ha configurado; detrás quedan los sitios
    oficiales, para que si el espejo falla o no está, se siga con ellos. Si el índice ya trae
    la URL del espejo, no se repite.
    """
    enlaces: list[str] = []
    if espejo:
        enlaces.append(f"{espejo.rstrip('/')}/{nombre}")
    enlaces += [e for e in (paquete.get("links") or []) if e not in enlaces]
    enlaces.append(f"https://data.argosopentech.com/argospm/v1/{nombre}")
    return enlaces


def sha256_de(fichero: Path) -> str:
    """La huella de un fichero, para comprobar que es el que se esperaba."""
    h = hashlib.sha256()
    with open(fichero, "rb") as f:
        for trozo in iter(lambda: f.read(1024 * 1024), b""):
            h.update(trozo)
    return h.hexdigest()


def indice_del_espejo(espejo: str) -> list[dict]:
    """El índice del espejo, si hay uno configurado.

    El espejo es un sitio donde alguien ha copiado los modelos de Argos. Su índice trae las
    URLs del espejo y el `sha256` de cada modelo, para poder comprobar que lo que se baja es
    lo que se esperaba.
    """
    url = espejo.rstrip("/") + "/indice.json"
    try:
        peticion = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (traductor)"})
        with urllib.request.urlopen(peticion, timeout=60) as r:
            datos = json.loads(r.read().decode("utf-8"))
    except Exception:
        return []
    return datos if isinstance(datos, list) else []


def indice_argos(actualizar: bool = False, espejo: str | None = None) -> list[dict]:
    """Los pares de idiomas que ofrece Argos, con el nombre exacto del fichero de cada modelo.

    El índice se guarda en la carpeta de la aplicación (son 34 KB) para poder saber qué hay
    disponible sin internet. Ese índice es **la tabla de rutas**: cada par apunta al espejo si el
    espejo lo tiene, y detrás a los sitios de Argos.

    Al refrescarlo se pregunta primero al espejo y después a Argos, así que los pares que el
    espejo tiene vienen con su `sha256` y los que no, con las URLs de siempre.
    """
    indice = RAIZ / DIR_MODELO / "indice.json"
    if actualizar:
        remoto = indice_del_espejo(espejo if espejo else ESPEJO)
        if remoto:
            return remoto
    if indice.is_file() and not actualizar:
        try:
            return json.loads(indice.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    try:
        peticion = urllib.request.Request(INDICE_URL, headers={"User-Agent": "Mozilla/5.0 (traductor)"})
        with urllib.request.urlopen(peticion, timeout=60) as r:
            datos = json.loads(r.read().decode("utf-8"))
    except Exception:
        if indice.is_file():
            try:
                return json.loads(indice.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                pass
        return []
    try:
        indice.parent.mkdir(parents=True, exist_ok=True)
        local = []
        if indice.is_file():
            try:
                local = json.loads(indice.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                local = []
        datos = fusionar_indices(datos, local, espejo if espejo else ESPEJO)
        indice.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError:
        pass
    return datos


def fusionar_indices(nuevo: list[dict], local: list[dict], espejo: str) -> list[dict]:
    """Une el índice recién bajado con el que había, sin perder las rutas del espejo.

    El índice de la carpeta es el del espejo: cada par apunta al espejo si el espejo lo tiene, y
    detrás a los sitios de Argos. Si al refrescar se pregunta a Argos (porque el espejo no está
    o no se ha podido leer), sus URLs no traen el espejo, así que para los pares que sí estaban
    en el espejo se conserva la entrada local, con su `sha256` y todo.
    """
    base = espejo.rstrip("/")
    del_espejo = {}
    for paquete in local:
        enlaces = paquete.get("links") or []
        if enlaces and str(enlaces[0]).startswith(base):
            del_espejo[(paquete.get("from_code"), paquete.get("to_code"))] = paquete
    salida = []
    for paquete in nuevo:
        clave = (paquete.get("from_code"), paquete.get("to_code"))
        anterior = del_espejo.get(clave)
        enlaces = paquete.get("links") or []
        viene_del_espejo = bool(enlaces) and str(enlaces[0]).startswith(base)
        if anterior and not viene_del_espejo:
            salida.append(anterior)
        else:
            salida.append(paquete)
    return salida


def modelo_del_indice(indice: list[dict], desde: str, hasta: str) -> dict | None:
    """El paquete de Argos de ese par de idiomas, si existe."""
    for paquete in indice:
        if paquete.get("from_code") == desde and paquete.get("to_code") == hasta:
            return paquete
    return None


# -------------------------------------------------- el entorno propio del motor local (Python aparte)

def dir_venv() -> Path:
    """Dónde vive el entorno de Python del motor local."""
    return CACHE / DIR_VENV


def python_del_venv(destino: Path | None = None) -> Path | None:
    """El intérprete de ese entorno, si ya está creado."""
    destino = destino or dir_venv()
    if os.name == "nt":
        p = destino / "Scripts" / "python.exe"
        return p if p.exists() else None
    for nombre in ("python3", "python"):
        p = destino / "bin" / nombre
        if p.exists():
            return p
    return None


def dentro_del_venv(destino: Path | None = None) -> bool:
    """Si este Python ya es el del entorno del motor local."""
    destino = destino or dir_venv()
    try:
        return Path(sys.prefix).resolve() == destino.resolve()
    except OSError:
        return False


def tiene_librerias(python: Path) -> bool:
    """Si ese Python ve las versiones fijadas de las tres librerías del motor local."""
    try:
        comprobacion = (
            "from importlib.metadata import version; "
            "esperadas = " + repr(VERSIONES_MOTOR) + "; "
            "raise SystemExit(0 if all(version(nombre) == valor for nombre, valor in esperadas.items()) else 1)"
        )
        r = subprocess.run([str(python), "-c", comprobacion],
                           capture_output=True, timeout=180)
        return r.returncode == 0
    except Exception:
        return False


def crear_venv(destino: Path | None = None) -> Path | None:
    """Crea el entorno del motor local (o repara el que quedó a medias). Devuelve su Python."""
    destino = destino or dir_venv()
    if destino.is_symlink() or destino.parent.is_symlink():
        print(f"   no se sigue un enlace para el entorno propio: {destino}")
        return None
    marca = destino / ".translator-engine"
    if destino.exists() and not (destino / "pyvenv.cfg").is_file():
        print(f"   el destino del entorno está incompleto; se conserva sin modificar: {destino}")
        return None
    if not destino.exists():
        print(f"   creando el entorno propio en {destino}")
        destino.mkdir(parents=True)
        marca.write_text("translator-project engine v1\n", encoding="utf-8")
        if subprocess.run([sys.executable, "-m", "venv", str(destino)]).returncode != 0:
            return None
    python_venv = python_del_venv(destino)
    if python_venv is None:
        return None
    # algunos sistemas vienen sin pip en el entorno nuevo
    if subprocess.run([str(python_venv), "-m", "pip", "--version"], capture_output=True).returncode != 0:
        subprocess.run([str(python_venv), "-m", "ensurepip", "--upgrade", "--default-pip"], capture_output=True)
    return python_venv


def reejecutar_en_el_motor() -> None:
    """Si el motor local vive en su propio entorno y este Python no lo ve, se vuelve a ejecutar allí.

    Así `import ctranslate2` funciona de verdad y el motor local queda como estaba: un modelo en tu ordenador,
    sin internet y sin cupos. Si no hay entorno, no se hace nada y el resto de los motores siguen igual.
    """
    if os.environ.get("TRADUCOR_EN_MOTOR") or dentro_del_venv():
        return
    try:
        if importlib.util.find_spec("ctranslate2") is not None:
            return                      # este Python ya tiene las librerías: no hay nada que cambiar
    except (ImportError, ValueError):
        pass
    python_venv = python_del_venv()
    if python_venv is None or not tiene_librerias(python_venv):
        return
    sys.stdout.flush()
    sys.stderr.flush()
    os.environ["TRADUCOR_EN_MOTOR"] = "1"
    os.execv(str(python_venv), [str(python_venv), str(Path(__file__).resolve()), *sys.argv[1:]])


def preparar_certificados() -> str | None:
    """Usa certifi solo si Python no tiene un almacén de certificados configurado."""
    if os.environ.get("SSL_CERT_FILE") or os.environ.get("SSL_CERT_DIR"):
        return None
    rutas = ssl.get_default_verify_paths()
    archivo = rutas.cafile or rutas.openssl_cafile
    if archivo and Path(archivo).is_file() and Path(archivo).stat().st_size:
        return None
    directorio = rutas.capath or rutas.openssl_capath
    if directorio and Path(directorio).is_dir() and any(Path(directorio).iterdir()):
        return None
    try:
        import certifi
    except ImportError:
        return None
    bundle = Path(certifi.where())
    if not bundle.is_file() or not bundle.stat().st_size:
        return None
    os.environ["SSL_CERT_FILE"] = str(bundle)
    return str(bundle)


# ---------------------------------------------------------------------------------------------- el HTML

@dataclass
class Bloque:
    """Un trozo de texto del HTML: lo que se traduce y lo que se escribe."""

    texto: str
    titulo: bool = False       # viene de un <h1>…<h6>
    item: bool = False         # viene de un <li>, <dt>, <dd> o <td>


VACIOS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
SIN_TEXTO = {"script", "style", "noscript", "svg", "canvas", "iframe", "form", "button", "select", "option",
             "textarea", "template", "object", "embed", "audio", "video", "map", "area", "link", "meta", "base",
             "nav", "header", "footer", "aside"}
TITULOS = {"h1", "h2", "h3", "h4", "h5", "h6"}
CIERRA = {"p", "div", "section", "article", "blockquote", "pre", "figcaption", "li", "dt", "dd", "td", "th"}
ITEMS = {"li", "dt", "dd", "td", "th"}
# La raíz del documento y sus contenedores de contenido nunca se saltan: si el <html> trae una clase con una de
# estas palabras (a Wikipedia le pasa: «language-in-header-enabled»), saltárselo sería perder la página entera.
NUNCA_RUIDO = {"html", "body", "main", "article"}
# Las palabras que delatan un bloque de adorno. Se buscan por trozos («site-header» -> «site», «header»), no como
# texto suelto, para no carried con «advertorial» o «headers» dentro de una clase de contenido.
RUIDO_TOKENS = {"cookie", "cookies", "consent", "newsletter", "subscribe", "subscription", "subscriptions", "sidebar",
                "widget", "comment", "comments", "disqus", "promo", "advert", "advertisement", "ad", "ads", "banner",
                "popup", "modal", "menu", "breadcrumbs", "breadcrumb", "pagination", "toolbar", "byline", "copyright",
                "nav", "navbar", "navigation", "footer", "header", "share", "shared", "social", "socials", "related",
                "tag", "tags", "skiplink", "skiptocontent", "toc", "toclist", "tocheading", "meta", "metadata",
                "leftnav", "rightnav", "sidenav", "sidebox", "breadcrumb", "jump", "skip"}
RUIDO_COMPUESTOS = {"navbar", "navbox", "printfooter", "footercontainer", "headercontainer", "cookieconsent",
                     "cookiebanner", "consentbanner", "sharebar", "socialshare", "newsletterform", "catlinks",
                     "mweditsection", "mwfooter", "mwheader", "mwnav", "printfooter", "mwjumplink", "jumplink",
                     "skiptocontent", "mwnavbar", "vectorheader", "vectorfooter", "vectornav"}


class _Extractor:
    """Saca el texto del HTML, sin menús ni pies, y lo parte en bloques."""

    def __init__(self, limpiar: bool = True):
        self.limpiar = limpiar
        self.bloques: list[Bloque] = []
        self.buf: list[str] = []
        self.pila: list[tuple[str, bool]] = []   # (etiqueta, ¿se salta lo que lleva dentro?)
        self.prof = 0                             # cuántos de esos hay abiertos
        self.titulo = False
        self.en_titulo = False
        self.titulo_pagina: list[str] = []

    def _ruido(self, tag: str, attrs: list[tuple[str, str | None]]) -> bool:
        """Si este bloque es adorno (menú, cookies, anuncio, pie…) y se puede saltar."""
        if not self.limpiar or tag in NUNCA_RUIDO:
            return False
        d = {k: (v or "") for k, v in attrs}
        texto = " ".join([d.get("class", ""), d.get("id", ""), d.get("data-testid", "")]).lower()
        if not texto.strip():
            return False
        for trozo in re.split(r"[\s\-_.]+", texto):
            if trozo in RUIDO_TOKENS:
                return True
        for trozo in re.split(r"[\s_.]+", texto):        # los compuestos, sin partir por guiones
            if trozo in RUIDO_COMPUESTOS:
                return True
        return False

    def abrir(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in VACIOS:
            if tag == "br":
                self.vaciar()
            return
        if tag == "title":
            self.en_titulo = True
            return
        saltar = tag in SIN_TEXTO or self._ruido(tag, attrs)
        self.pila.append((tag, saltar))
        if saltar:
            self.prof += 1
            return
        if tag in CIERRA or tag in TITULOS:
            self.vaciar()
        if tag in TITULOS:
            self.titulo = True

    def cerrar(self, tag: str) -> None:
        if tag == "title":
            self.en_titulo = False
            return
        if tag in VACIOS:
            return
        idx = None
        for i in range(len(self.pila) - 1, -1, -1):
            if self.pila[i][0] == tag:
                idx = i
                break
        if idx is None:
            return
        while len(self.pila) > idx:
            _, saltar = self.pila.pop()
            if saltar:
                self.prof = max(0, self.prof - 1)
        if tag in CIERRA:
            self.vaciar()
            if tag in ITEMS:
                self.item()
        elif tag in TITULOS:
            self.vaciar()
            self.titulo = False

    def texto(self, dato: str) -> None:
        if self.en_titulo:
            self.titulo_pagina.append(dato)
            return
        if self.prof:
            return
        if dato.strip():
            self.buf.append(dato)

    def vaciar(self) -> None:
        if self.prof or not self.buf:      # dentro de algo saltado no se suelta texto
            return
        crudo = "".join(self.buf)
        self.buf = []
        txt = re.sub(r"\s+", " ", htmllib.unescape(crudo)).strip()
        if not txt:
            return
        if self.bloques and self.bloques[-1].texto == txt:
            return
        self.bloques.append(Bloque(txt, self.titulo, False))

    def item(self) -> None:
        if self.bloques:
            self.bloques[-1].item = True


def extrae(html: str, limpiar: bool = True) -> list[Bloque]:
    """El texto del HTML, en bloques (párrafos, títulos y elementos de lista)."""
    from html.parser import HTMLParser

    ext = _Extractor(limpiar)

    class _P(HTMLParser):
        def handle_starttag(self, tag, attrs):
            ext.abrir(tag, attrs)

        def handle_startendtag(self, tag, attrs):
            ext.abrir(tag, attrs)
            if tag not in VACIOS:
                ext.cerrar(tag)

        def handle_endtag(self, tag):
            ext.cerrar(tag)

        def handle_data(self, dato):
            ext.texto(dato)

    p = _P(convert_charrefs=True)
    p.feed(html)
    p.close()
    ext.vaciar()

    titulo = re.sub(r"\s+", " ", htmllib.unescape(" ".join(ext.titulo_pagina))).strip()
    if titulo:
        # si el primer bloque es el mismo título (el <h1> de la página), no se repite
        primero = ext.bloques[0].texto.strip().lower() if ext.bloques else ""
        if not (ext.bloques and ext.bloques[0].titulo and primero == titulo.strip().lower()):
            ext.bloques.insert(0, Bloque(titulo, True, False))
    return ext.bloques


# ------------------------------------------------------------------------------------------- los motores

def _frases(texto: str) -> list[str]:
    """El texto cortado en frases (para traducir por partes, sin partir una frase por la mitad)."""
    partes = re.split(r"(?<=[.!?…])\s+(?=[«\"'¡A-ZÁÉÍÓÚÑÜ0-9])", texto)
    return [p.strip() for p in partes if p.strip()]


def _trocea(texto: str, max_chars: int) -> list[str]:
    """El texto en trozos de como mucho `max_chars`, cortando en frase y, si hace falta, en palabra."""
    trozos: list[str] = []
    actual = ""
    for frase in _frases(texto):
        while len(frase) > max_chars:
            corte = frase.rfind(" ", 0, max_chars)
            if corte <= 0:
                corte = max_chars
            trozos.append(frase[:corte].strip())
            frase = frase[corte:].strip()
        if not actual:
            actual = frase
        elif len(actual) + 1 + len(frase) <= max_chars:
            actual += " " + frase
        else:
            trozos.append(actual)
            actual = frase
    if actual:
        trozos.append(actual)
    return trozos


def _acomoda(texto: str) -> str:
    """Los remates que dejan los traductores: el espacio antes del signo y el 'sólo' de la RAE."""
    texto = re.sub(r"\s+([.,;:!?…])", r"\1", texto)
    texto = re.sub(r"([¿¡(\[\"«])\s+", r"\1", texto)
    texto = re.sub(r"\s+([)\]\"»])", r"\1", texto)
    texto = re.sub(r"\b([Ss])ólo\b", lambda m: ("Solo" if m.group(1) == "S" else "solo"), texto)
    texto = re.sub(r"\b(\d)\s*%", r"\1 %", texto)
    return texto.strip()


# Palabras que delatan que un texto sigue en inglés. Se comparan con las del español: si gana el inglés, el
# párrafo volvió a medio traducir (el modelo tradujo una parte y dejó otra en inglés).
INGLES = {"the", "and", "of", "to", "in", "is", "that", "for", "with", "as", "are", "was", "were", "has", "have",
          "been", "this", "these", "those", "from", "its", "they", "them", "their", "there", "which", "when",
          "while", "will", "would", "can", "could", "should", "may", "also", "not", "into", "than", "then", "more",
          "most", "other", "such", "some", "any", "all", "each", "both", "after", "before", "because", "during",
          "only", "same", "too", "very", "just", "about", "above", "below", "out", "off", "once", "here", "how",
          "what", "where", "why", "he", "she", "his", "her", "we", "our", "you", "your", "by", "at", "be", "do",
          "does", "did", "had", "one", "who", "whose", "over", "under", "between", "through", "against", "among",
          "often", "highlight", "highlights", "include", "includes", "included", "known", "called", "used", "found",
          "based", "given", "due", "able", "per", "via", "however", "therefore", "thus", "mainly", "usually",
          "typically", "sometimes", "especially", "particularly", "currently", "recently", "previously", "along",
          "across", "though", "although", "unless", "until", "within", "without", "toward", "towards", "despite",
          "unlike", "whether", "either", "neither", "another", "several", "various", "many", "few", "first",
          "second", "different", "similar", "important", "possible", "available", "required", "shown", "considered",
          "developed", "produced", "created", "including", "according", "example", "examples", "study", "studies",
          "research", "paper", "results", "method", "methods", "show", "shows", "shown", "suggest", "suggests",
          "proposed", "described", "reported", "known", "unknown", "different", "similar", "original", "recent",
          "early", "late", "first", "second", "third", "large", "small", "long", "short", "high", "low", "good",
          "new", "old", "same", "own", "very", "much", "well", "even", "still", "always", "never", "often"}
ESPANOL = {"el", "la", "los", "las", "un", "una", "de", "del", "en", "que", "se", "su", "sus", "con", "sin", "para",
           "por", "como", "es", "son", "era", "eran", "ser", "está", "están", "este", "esta", "estos", "estas",
           "ese", "esa", "eso", "lo", "le", "les", "más", "pero", "ya", "muy", "todo", "todos", "toda", "todas",
           "otro", "otra", "cuando", "donde", "mientras", "porque", "aunque", "desde", "hasta", "entre", "sobre",
           "bajo", "según", "así", "tan", "cada", "cualquier", "algo", "alguien", "nadie", "mucho", "poco", "bien",
           "aquí", "allí", "ahora", "siempre", "nunca", "también", "solo", "sólo", "únicamente", "mediante",
           "hacia", "luego", "después", "antes", "sea", "sido", "había", "han", "hay", "puede", "pueden", "tiene",
           "tienen", "fue", "fueron", "será", "hace", "durante", "entre", "según", "mientras"}


def _frases_limpias(texto: str) -> list[str]:
    """El texto en frases, sin las notas al pie ([12], [ver nota]) que en Wikipedia se pegan a la frase y estorban
    para saber dónde acaba una y empieza la otra."""
    limpio = re.sub(r"\[[^\]]{0,20}\]", " ", texto)
    return [f.strip() for f in re.split(r"(?<=[.!?…])\s+", limpio) if f.strip()]


def _frase_en_ingles(frase: str) -> bool:
    """Si esa frase sigue en inglés (con margen claro: si no, no se avisa, que es mejor callar que acusar de más)."""
    palabras = re.findall(r"[a-zA-ZáéíóúüñÁÉÍÓÚÜÑ]+", frase.lower())
    if len(palabras) < 6:
        return False
    ingles = sum(1 for p in palabras if p in INGLES)
    espanol = sum(1 for p in palabras if p in ESPANOL)
    return ingles >= 3 and ingles >= espanol + 2


def _parece_ingles(texto: str) -> bool:
    """Si un texto que se supone traducido sigue en inglés: entero, o con alguna frase sin traducir."""
    if _frase_en_ingles(texto):
        return True
    return any(_frase_en_ingles(f) for f in _frases_limpias(texto))


# Por debajo de este número de frases, la CPU es más rápida que el MPS: el MPS tarda unos segundos más en
# arrancar y en un trabajo corto no compensa. Medido en esta máquina con el modelo de Argos:
# 201 palabras -> CPU 3,9 s y MPS 9,8 s;  7 243 palabras -> MPS 117,6 s y CPU 173,8 s.
UMBRAL_MPS = 120


def _umbral_mps() -> int:
    """A partir de cuántas frases compensa el procesador gráfico."""
    try:
        return int(os.environ.get("TRADUCOR_MPS_MINIMO", UMBRAL_MPS))
    except ValueError:
        return UMBRAL_MPS


def _mps_disponible() -> bool:
    """MPS solo se ofrece en Apple Silicon; el backend de CTranslate2 sigue siendo experimental."""
    return sys.platform == "darwin" and platform.machine().lower() in ("arm64", "aarch64")


def salida_degenerada(tokens: list[str], longitud_entrada: int, bpe: bool = False) -> bool:
    """No acepta bucles de decodificación ni secuencias BPE claramente truncadas."""
    if not tokens:
        return True
    if bpe and (tokens[-1].endswith("@@") or len(tokens) >= max(32, min(1024, 5 * longitud_entrada + 24))):
        return True
    # Una misma secuencia de hasta cuatro tokens repetida seis veces consecutivas es anómala
    # para una frase corta; no se intenta inventar una traducción alternativa.
    if len(tokens) > max(16, longitud_entrada * 2):
        for n in range(1, 5):
            for i in range(len(tokens) - n * 6 + 1):
                if tokens[i:i + n] * 6 == tokens[i:i + n * 6]:
                    return True
    return False


class _Local:
    """El motor local: CTranslate2 con el modelo de Argos (offline, sin cupos y sin cuentas)."""

    def __init__(self, ruta: Path | None = None, desde: str = "en", hasta: str = "es"):
        try:
            import ctranslate2
            import sacremoses
            import sentencepiece as spm
        except ImportError as e:
            raise FalloMotor(f"faltan las librerías del motor local ({e}); instálalas con `python translate.py --instalar`")
        self.ct2 = ctranslate2
        carpeta = modelo_local(ruta, desde, hasta)
        if not modelo_completo(carpeta, desde, hasta):
            raise FalloMotor(f"el modelo de {desde} a {hasta} no está descargado (falta {carpeta}); "
                             f"instálalo con `python translate.py --instalar`")
        self._comprueba_el_par(carpeta, desde, hasta)
        self.sacremoses = sacremoses
        tokenizador = archivo_tokenizador(carpeta)
        try:
            self.bpe = BPE(tokenizador) if tokenizador.name == "bpe.model" else None
            self.sp = None if self.bpe else spm.SentencePieceProcessor(model_file=str(tokenizador))
            if self.bpe:
                self.normalizador = sacremoses.MosesPunctNormalizer(desde)
                self.tokenizador = sacremoses.MosesTokenizer(desde)
        except Exception as e:
            raise FalloMotor(f"no se pudo abrir el tokenizador de {carpeta}: {e}") from e
        self.det = self._detokenizador(hasta)
        self.carpeta = carpeta
        self.tr = None
        self.dispositivo = ""            # se decide cuando se sabe cuánto trabajo hay
        self.compute_type = "int8"

    def _detokenizador(self, hasta: str):
        """El detokenizador, en el idioma de destino (cada idioma tiene sus reglas de comillas y paréntesis)."""
        try:
            return self.sacremoses.MosesDetokenizer(hasta)
        except Exception:
            return self.sacremoses.MosesDetokenizer("en")

    @staticmethod
    def _comprueba_el_par(carpeta: Path, desde: str, hasta: str) -> None:
        """Que el modelo sea del par pedido: cada modelo de Argos es de un par y solo del suyo."""
        meta = carpeta / "metadata.json"
        if not meta.is_file():
            raise FalloMotor(f"el modelo de {carpeta} no tiene metadata.json")
        try:
            datos = json.loads(meta.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as e:
            raise FalloMotor(f"los metadatos del modelo de {carpeta} no se pueden leer: {e}")
        if datos.get("from_code") != desde or datos.get("to_code") != hasta:
            raise FalloMotor(f"el modelo de {carpeta} es de {datos.get('from_code', '?')} a "
                             f"{datos.get('to_code', '?')}, no de {desde} a {hasta}")

    @property
    def dispositivo_preferido(self) -> str:
        """El dispositivo que se usaría en un trabajo grande."""
        if self.bpe or os.environ.get("TRADUCOR_SIN_MPS") or not _mps_disponible():
            return "cpu"
        return "mps"

    def _candidatas(self, n_frases: int) -> list[tuple[str, str]]:
        """Los dispositivos a probar, del que mejor conviene al más seguro.

        En Apple Silicon el MPS va mucho más rápido en los trabajos grandes, pero es experimental y tarda unos
        segundos más en arrancar: en un trabajo corto, la CPU gana. El primero que funcione se queda; si el MPS
        falla en mitad del trabajo, se cae al CPU.
        """
        if self.bpe:
            # Los paquetes Opus antiguos presentan bucles de decodificación con int8 en algunas CPU.
            # Se prioriza la inferencia de precisión completa; no se sustituyen los modelos.
            return [("cpu", "float32")]
        if os.environ.get("TRADUCOR_SIN_MPS") or not _mps_disponible():
            return [("cpu", "int8")]
        if n_frases < _umbral_mps():
            return [("cpu", "int8"), ("mps", "float16")]
        return [("mps", "float16"), ("cpu", "int8")]

    def _abrir(self, candidatas: list[tuple[str, str]]) -> None:
        """Abre el modelo con el primer dispositivo que funcione."""
        errores = []
        for device, compute_type in candidatas:
            try:
                self.tr = self.ct2.Translator(str(self.carpeta / "model"), device=device, compute_type=compute_type)
                self.dispositivo = device
                self.compute_type = compute_type
                return
            except Exception as e:
                errores.append(f"{device}: {str(e)[:80]}")
        raise FalloMotor("no se pudo abrir el modelo local (" + "; ".join(errores) + ")")

    def traduce_batch(self, codigo: list[str]) -> list:
        """Traduce un lote de frases ya codificadas. Si el MPS falla, se sigue con el CPU."""
        if self.tr is None:
            self._abrir(self._candidatas(len(codigo)))
        elif not self.bpe and self.dispositivo == "cpu" and len(codigo) >= _umbral_mps():
            # ha llegado un trabajo grande y el MPS va más rápido: se cambia. El modelo se carga una sola vez, así
            # que esto no se nota (y en una carpeta con ficheros pequeños y uno grande, el pequeño va rápido y el
            # grande se pone en el MPS).
            self._abrir(self._candidatas(len(codigo)))
        opciones = {"beam_size": 4, "max_batch_size": 64}
        if self.bpe:
            opciones["max_decoding_length"] = max(32, min(1024, 5 * max(map(len, codigo)) + 24))
        try:
            return self.tr.translate_batch(codigo, **opciones)
        except Exception as e:
            if self.dispositivo != "cpu":
                print(f"  aviso: el {self.dispositivo.upper()} falló ({e}); se sigue con el CPU", file=sys.stderr)
                self._abrir([("cpu", "int8")])
                try:
                    return self.tr.translate_batch(codigo, **opciones)
                except Exception as e2:
                    raise FalloMotor(f"el motor local falló: {e2}")
            raise FalloMotor(f"el motor local falló: {e}")

    def traduce_frases(self, frases: list[str]) -> list[str]:
        """Traduce una lista de frases. Cada frase traducida ocupa su sitio, aunque venga vacía: así los párrafos
        de después no se corren de sitio."""
        if not frases:
            return []
        codigo = ([self.bpe.encode(self.tokenizador.tokenize(self.normalizador.normalize(f))) for f in frases]
                  if self.bpe else self.sp.encode(frases, out_type=str))
        salida = self.traduce_batch(codigo)
        partes = []
        for entrada, r in zip(codigo, salida):
            if r.hypotheses and not salida_degenerada(r.hypotheses[0], len(entrada), bool(self.bpe)):
                # el modelo de en→es sale sin marcas de SentencePiece, pero los de otros pares sí: «▁» es la
                # marca de separación de palabra, y se cambia por un espacio
                if self.bpe:
                    tokens = self.bpe.decode(r.hypotheses[0])
                else:
                    tokens = self.sp.decode(r.hypotheses[0]).replace("▁", " ").split()
                partes.append(self.det.detokenize(tokens))
            else:
                partes.append("")
        while len(partes) < len(frases):
            partes.append("")
        return partes

    def traduce(self, texto: str) -> str:
        frases = _frases(texto) or [texto]
        return _une_completo(self.traduce_frases(frases), len(frases))


class _LocalRemoto:
    """El motor local en un proceso aparte, para cuando este Python no tiene las librerías.

    El Python del programa principal puede no tener CTranslate2 (el del sistema no lo tiene), pero el entorno propio
    del motor sí. Entonces el trabajo se hace en un proceso de al lado —el del entorno— y aquí solo se le pasa el
    texto y se leen las traducciones. El modelo se carga una vez y se queda cargado.
    """

    def __init__(self, ruta: Path | None = None, desde: str = "en", hasta: str = "es"):
        python_venv = python_del_venv()
        if python_venv is None or not tiene_librerias(python_venv):
            raise FalloMotor("el motor local no está preparado; instálalo con `python translate.py --instalar`")
        self.carpeta = modelo_local(ruta, desde, hasta)
        if not modelo_completo(self.carpeta, desde, hasta):
            raise FalloMotor(f"el modelo de {desde} a {hasta} no está descargado (falta {self.carpeta}); "
                             f"instálalo con `python translate.py --instalar`")
        self.trabajador = RAIZ / "motor_local.py"
        if not self.trabajador.is_file():
            raise FalloMotor(f"falta el trabajador del motor local ({self.trabajador})")
        self.proceso = subprocess.Popen(
            [str(python_venv), str(self.trabajador), str(self.carpeta), desde, hasta],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=None, text=True, encoding="utf-8", bufsize=1)
        self.dispositivo = ""
        atexit.register(self.cerrar)
        self._leer_inicio()

    def _leer_linea(self) -> dict:
        """Una línea de respuesta del trabajador."""
        if self.proceso.poll() is not None:
            raise FalloMotor(f"el trabajador del motor local se paró (código {self.proceso.returncode})")
        linea = self.proceso.stdout.readline()
        if not linea:
            raise FalloMotor("el trabajador del motor local no contestó")
        try:
            return json.loads(linea)
        except json.JSONDecodeError as e:
            raise FalloMotor(f"el trabajador del motor local contestó algo raro: {e}")

    def _leer_inicio(self) -> None:
        """La primera línea del trabajador dice qué dispositivo se usaría."""
        try:
            linea = self._leer_linea()
        except FalloMotor:
            self.cerrar()
            raise
        self.dispositivo = linea.get("dispositivo", "")

    @property
    def dispositivo_preferido(self) -> str:
        """El dispositivo que se usaría en un trabajo grande."""
        if os.environ.get("TRADUCOR_SIN_MPS") or not _mps_disponible():
            return "cpu"
        return "mps"

    def traduce_frases(self, frases: list[str]) -> list[str]:
        if not frases:
            return []
        try:
            self.proceso.stdin.write(json.dumps({"frases": frases}, ensure_ascii=False) + "\n")
            self.proceso.stdin.flush()
        except (BrokenPipeError, ValueError) as e:
            raise FalloMotor(f"el trabajador del motor local no acepta más texto: {e}")
        respuesta = self._leer_linea()
        if "error" in respuesta:
            raise FalloMotor(f"el motor local falló: {respuesta['error']}")
        self.dispositivo = respuesta.get("dispositivo", self.dispositivo)
        traducidas = list(respuesta.get("traducciones") or [])
        while len(traducidas) < len(frases):
            traducidas.append("")
        return traducidas

    def traduce(self, texto: str) -> str:
        frases = _frases(texto) or [texto]
        return _une_completo(self.traduce_frases(frases), len(frases))

    def cerrar(self) -> None:
        """Cierra el trabajador."""
        proceso = getattr(self, "proceso", None)
        if proceso is None or proceso.poll() is not None:
            return
        for cerrar in (lambda: proceso.stdin.close(), proceso.terminate):
            try:
                cerrar()
            except Exception:
                pass


def _hay_librerias_aca() -> bool:
    """Si este Python ve las versiones fijadas de las librerías del motor local."""
    try:
        from importlib.metadata import version
        return all(version(nombre) == esperada for nombre, esperada in VERSIONES_MOTOR.items())
    except Exception:
        return False


def abrir_motor_local(ruta: Path | None = None, desde: str = "en", hasta: str = "es") -> "_Local | _LocalRemoto":
    """El motor local, como se pueda en este proceso: aquí si hay librerías, o en un proceso aparte si no.

    El proceso principal puede no tener CTranslate2 (el Python del sistema no lo tiene), pero el entorno propio del
    motor sí. En ese caso el trabajo se hace en el proceso de al lado y aquí solo se le pasa el texto.
    """
    if _hay_librerias_aca():
        return _Local(ruta, desde, hasta)
    return _LocalRemoto(ruta, desde, hasta)


def _mymemory(texto: str, idioma: str, correo: str | None, desde: str = "en") -> str:
    """El servicio público de MyMemory (gratis, sin cuenta)."""
    par = urllib.parse.urlencode({"q": texto, "langpair": f"{desde.split('-')[0]}|{idioma}"})
    if correo:
        par += f"&de={urllib.parse.quote(correo)}"
    url = "https://api.mymemory.translated.net/get?" + par
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            datos = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        raise FalloMotor(f"MyMemory no respondió: {e}")
    if datos.get("responseStatus") != 200:
        detalle = str(datos.get("responseDetails") or datos.get("quotaFinished"))[:120]
        raise FalloMotor(f"MyMemory: {detalle}")
    salida = (datos.get("responseData") or {}).get("translatedText") or ""
    if not salida.strip():
        raise FalloMotor("MyMemory: respuesta vacía")
    return salida


def _google(texto: str, idioma: str, desde: str = "en") -> str:
    """La interfaz web no documentada de Google Translate, que puede cambiar o bloquearse sin aviso."""
    q = urllib.parse.urlencode({"client": "gtx", "sl": desde, "tl": idioma, "dt": "t", "q": texto})
    peticion = urllib.request.Request("https://translate.googleapis.com/translate_a/single?" + q, headers={
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/124.0 Safari/537.36"})
    try:
        with urllib.request.urlopen(peticion, timeout=60) as r:
            crudo = r.read().decode("utf-8", "replace")
    except Exception as e:
        raise FalloMotor(f"Google no respondió: {e}")
    if crudo.lstrip().startswith("<"):
        raise FalloMotor("Google está bloqueando las peticiones desde esta red")
    try:
        datos = json.loads(crudo)
    except json.JSONDecodeError:
        raise FalloMotor("Google devolvió algo que no es una traducción")
    partes = datos[0] if isinstance(datos, list) and datos else []
    salida = "".join(p[0] for p in partes if isinstance(p, list) and p and p[0])
    if not salida.strip():
        raise FalloMotor("Google: respuesta vacía")
    return salida


def _libre(texto: str, idioma: str, servidor: str | None, desde: str = "en") -> str:
    """Una instancia de LibreTranslate (gratis)."""
    if not servidor:
        raise FalloMotor("el motor libre necesita `--servidor https://...`")
    cuerpo = json.dumps({"q": texto, "source": desde.split("-")[0], "target": idioma,
                         "format": "text"}).encode("utf-8")
    peticion = urllib.request.Request(servidor.rstrip("/") + "/translate", data=cuerpo,
                                      headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(peticion, timeout=60) as r:
            datos = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        raise FalloMotor(f"LibreTranslate no respondió: {e}")
    salida = datos.get("translatedText") or ""
    if not salida.strip():
        raise FalloMotor("LibreTranslate: respuesta vacía")
    return salida


def _une_completo(partes: list[str], esperadas: int | None = None) -> str:
    if (esperadas is not None and len(partes) != esperadas) or not all(p.strip() for p in partes):
        return ""
    return " ".join(partes)


class Motor:
    """Un motor de traducción, con su límite de caracteres y su forma de traducir."""

    def __init__(self, nombre: str, idioma: str, correo: str | None = None, servidor: str | None = None,
                 modelo: Path | None = None, desde: str = "en"):
        self.nombre = nombre
        self.idioma = idioma                 # el destino, tal cual (es-MX, fr-FR…)
        self.base = idioma.split("-")[0]
        self.desde = desde
        self.base_desde = desde.split("-")[0]
        self.correo = correo
        self.servidor = servidor
        self.modelo = modelo
        self.local: _Local | None = None

    def _destino(self) -> str:
        """El código que entiende cada motor: MyMemory admite acentos, Google y Libre solo el idioma base."""
        if self.nombre == "mymemory":
            return self.idioma
        if self.nombre == "google":
            return self.idioma if self.idioma in ("es", "es-ES") else self.base
        return self.base

    def disponible(self) -> tuple[bool, str]:
        """Si este motor está a mano ahora, y por qué no si no lo está."""
        if self.nombre == "local":
            try:
                self.local = abrir_motor_local(self.modelo, self.base_desde, self.base)
                if self.local.dispositivo_preferido == "mps":
                    return True, "listo (offline; usa el procesador gráfico en los trabajos grandes)"
                return True, "listo (offline)"
            except FalloMotor as e:
                return False, str(e)
        if self.nombre == "mymemory":
            return True, f"listo (tope {CUOTAS['mymemory_correo'] if self.correo else CUOTAS['mymemory']} car./día)"
        if self.nombre == "google":
            return True, "listo (interfaz web no documentada; puede cambiar o bloquearse)"
        if self.nombre == "libre":
            return (True, "listo") if self.servidor else (False, "falta --servidor")
        return False, "motor desconocido"

    def traduce(self, texto: str) -> str:
        """Traduce un texto (por dentro, en trozos que el motor aguanta)."""
        if self.nombre == "local":
            if self.local is None:
                self.local = abrir_motor_local(self.modelo, self.base_desde, self.base)
            return self.local.traduce(texto)
        if self.nombre == "mymemory":
            try:
                return _mymemory(texto, self._destino(), self.correo, self.desde)
            except FalloMotor:
                if self._destino() == self.base:
                    raise
                return _mymemory(texto, self.base, self.correo, self.desde)   # ese acento no lo tiene: al base
        if self.nombre == "google":
            return _google(texto, self._destino(), self.desde.split("-")[0])
        if self.nombre == "libre":
            return _libre(texto, self._destino(), self.servidor, self.desde.split("-")[0])
        raise FalloMotor(f"motor desconocido: {self.nombre}")

    def traduce_trozos(self, texto: str) -> str:
        partes = []
        for trozo in _trocea(texto, LIMITE.get(self.nombre, 4000)):
            partes.append(self.traduce(trozo))
        return _une_completo(partes)

    def traduce_varios(self, textos: list[str]) -> list[str]:
        """Traduce varios textos de una vez. El motor local los manda todos en un solo lote: es mucho más rápido
        que ir uno por uno (una página entera de golpe, en vez de un bloque cada vez)."""
        if self.nombre != "local":
            return [self.traduce_trozos(t) for t in textos]
        if self.local is None:
            self.local = abrir_motor_local(self.modelo, self.base_desde, self.base)
        por_texto = [_frases(t) or [t] for t in textos]
        todas = [f for fs in por_texto for f in fs]
        if not todas:
            return list(textos)
        # el motor ya devuelve cada frase en su sitio (aunque venga vacía): los párrafos no se desalinean
        traducidas = self.local.traduce_frases(todas)
        res, i = [], 0
        for fs in por_texto:
            partes = traducidas[i:i + len(fs)]
            i += len(fs)
            res.append(_une_completo(partes, len(fs)))
        return res


# ----------------------------------------------------------------------------------------- la traducción

def traduce(bloques: list[Bloque], motor: Motor) -> tuple[list[str], list[int]]:
    """Traduce los bloques. Devuelve (textos, índices de los que se quedaron en inglés)."""
    textos: list[str | None] = [None] * len(bloques)

    if motor.nombre == "local":
        # el local va en un solo lote (una página entera de golpe)
        try:
            resultados = motor.traduce_varios([b.texto for b in bloques])
        except FalloMotor as e:
            print(f"  aviso: el motor local falló ({e}); se queda todo en inglés", file=sys.stderr)
            resultados = []
        for i, salida in enumerate(resultados[:len(bloques)]):
            salida = _acomoda(salida)
            if salida.strip():
                textos[i] = salida
    else:
        for i, b in enumerate(bloques):
            try:
                salida = _acomoda(motor.traduce_trozos(b.texto))
            except FalloMotor as e:
                print(f"  aviso: el bloque {i + 1} se quedó sin traducir ({e})", file=sys.stderr)
                continue
            if salida.strip():
                textos[i] = salida

    # lo que no se pudo traducir se queda en inglés y se cuenta: no se pierde texto ni se disimula
    sin_traducir = [i for i, t in enumerate(textos) if t is None]
    a_medias = [i for i, t in enumerate(textos) if t is not None and getattr(motor, "base_desde", None) == "en"
                and getattr(motor, "base", None) == "es" and _parece_ingles(t)]
    if a_medias:
        print(f"  aviso: {len(a_medias)} bloques volvieron a medio traducir (en parte, en inglés)", file=sys.stderr)
        print("  a medias: " + ", ".join(f"«{textos[i][:60]}»" for i in a_medias[:5]), file=sys.stderr)
    return ([t if t is not None else b.texto for b, t in zip(bloques, textos)], sorted(set(sin_traducir + a_medias)))


# ----------------------------------------------------------------------------------------- la salida

def a_txt(bloques: list[Bloque], textos: list[str]) -> str:
    """El .txt final: títulos con línea en blanco alrededor, párrafos con la suya, listas apretadas."""
    lineas: list[str] = []
    previo = ""
    for b, t in zip(bloques, textos):
        if b.titulo:
            if lineas and lineas[-1] != "":
                lineas.append("")
            lineas.append(t)
            lineas.append("")
        elif b.item:
            if previo in ("parrafo", "titulo"):
                lineas.append("")           # la lista se separa del texto de antes, pero ella va apretada
            lineas.append(t)
        else:
            if lineas and lineas[-1] != "":
                lineas.append("")
            lineas.append(t)
        previo = "titulo" if b.titulo else ("item" if b.item else "parrafo")
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lineas)).strip() + "\n"


FORMATOS_ENTRADA = {".html", ".htm", ".txt", ".md", ".markdown", ".json", ".xml"}


@dataclass
class Documento:
    """Texto traducible y reconstrucción del contenedor original."""

    formato: str
    bloques: list[Bloque]
    reconstruir: object


def leer_documento(contenido: str, formato: str, limpiar: bool = True) -> Documento:
    """Lee formatos de texto y conserva sus estructuras al sustituir los valores traducidos."""
    formato = formato.lower()
    if formato in (".html", ".htm"):
        bloques = extrae(contenido, limpiar=limpiar)
        return Documento("html", bloques, lambda textos: a_txt(bloques, textos))

    if formato == ".json":
        try:
            raiz = json.loads(contenido)
        except json.JSONDecodeError as error:
            raise ValueError(f"JSON inválido: {error}") from error
        rutas: list[tuple[object, ...]] = []

        def recorrer(valor, ruta=()):
            if isinstance(valor, dict):
                for clave_json, hijo in valor.items():
                    recorrer(hijo, ruta + (clave_json,))
            elif isinstance(valor, list):
                for indice, hijo in enumerate(valor):
                    recorrer(hijo, ruta + (indice,))
            elif isinstance(valor, str) and valor.strip():
                rutas.append(ruta)
                bloques.append(Bloque(valor))

        bloques: list[Bloque] = []
        recorrer(raiz)

        def reconstruir_json(textos):
            resultado = json.loads(json.dumps(raiz))
            for ruta, texto in zip(rutas, textos):
                if not ruta:
                    resultado = texto
                    continue
                actual = resultado
                for parte in ruta[:-1]:
                    actual = actual[parte]
                actual[ruta[-1]] = texto
            return json.dumps(resultado, ensure_ascii=False, indent=2) + "\n"

        return Documento("json", bloques, reconstruir_json)

    if formato == ".xml":
        if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", contenido, flags=re.IGNORECASE):
            raise ValueError("XML con DTD o entidades no admitido por seguridad")
        try:
            raiz = ET.fromstring(contenido)
        except ET.ParseError as error:
            raise ValueError(f"XML inválido: {error}") from error
        nodos: list[tuple[ET.Element, str]] = []
        bloques = []
        for nodo in raiz.iter():
            for campo in ("text", "tail"):
                valor = getattr(nodo, campo)
                if valor and valor.strip():
                    nodos.append((nodo, campo))
                    bloques.append(Bloque(valor))

        def reconstruir_xml(textos):
            for (nodo, campo), texto in zip(nodos, textos):
                setattr(nodo, campo, texto)
            return ET.tostring(raiz, encoding="unicode", xml_declaration=False) + "\n"

        return Documento("xml", bloques, reconstruir_xml)

    if formato in (".txt", ".md", ".markdown"):
        lineas = contenido.splitlines(keepends=True)
        traducibles: list[int] = []
        bloques = []
        en_codigo = False
        for i, linea in enumerate(lineas):
            cuerpo = linea.rstrip("\r\n")
            if formato in (".md", ".markdown") and re.match(r"^\s*(```|~~~)", cuerpo):
                en_codigo = not en_codigo
                continue
            if cuerpo.strip() and not en_codigo:
                traducibles.append(i)
                bloques.append(Bloque(cuerpo))

        def reconstruir_texto(textos):
            resultado = list(lineas)
            for indice, texto in zip(traducibles, textos):
                original = lineas[indice]
                final = "\r\n" if original.endswith("\r\n") else ("\n" if original.endswith("\n") else "")
                resultado[indice] = texto + final
            return "".join(resultado)

        return Documento("markdown" if formato != ".txt" else "txt", bloques, reconstruir_texto)

    raise ValueError(f"formato no compatible: {formato}")


def lee_texto(ruta: Path) -> str:
    with ruta.open(encoding="utf-8", newline="") as archivo:
        return archivo.read()


def misma_entrada(a: Path, b: Path) -> bool:
    if os.path.normcase(str(a.resolve())).casefold() == os.path.normcase(str(b.resolve())).casefold():
        return True
    try:
        return a.samefile(b)
    except OSError:
        return False


def escribe_atomico(destino: Path, contenido: str) -> None:
    """Escribe el resultado completo antes de reemplazar el destino."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    fd, temporal = tempfile.mkstemp(prefix=f".{destino.name}.", suffix=".part", dir=destino.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as archivo:
            archivo.write(contenido)
        os.replace(temporal, destino)
    except Exception:
        Path(temporal).unlink(missing_ok=True)
        raise


def _descarga(url: str) -> str:
    peticion = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/124.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml"})
    with urllib.request.urlopen(peticion, timeout=60) as r:
        return r.read().decode(r.headers.get_content_charset() or "utf-8", "replace")


def extraer_modelo_seguro(archivo: Path, destino: Path, desde: str, hasta: str) -> None:
    """Valida y extrae un paquete Argos en un directorio temporal antes de instalarlo."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.exists():
        raise FileExistsError(f"el destino ya existe; no se sobrescribe: {destino}")

    with tempfile.TemporaryDirectory(prefix=".traductor-modelo-", dir=destino.parent) as temporal:
        raiz_temporal = Path(temporal).resolve()
        with zipfile.ZipFile(archivo) as paquete:
            entradas = paquete.infolist()
            if not entradas or len(entradas) > MAX_ENTRADAS_MODELO:
                raise ValueError("el paquete tiene un número de entradas inválido")

            raices: set[str] = set()
            nombres: set[tuple[str, ...]] = set()
            total = 0
            for entrada in entradas:
                nombre = entrada.filename
                ruta = PurePosixPath(nombre)
                partes = ruta.parts
                if (not nombre or "\\" in nombre or "\x00" in nombre or ruta.is_absolute()
                        or not partes or any(parte in (".", "..") for parte in partes)
                        or any(":" in parte for parte in partes)):
                    raise ValueError("el paquete contiene una ruta inválida")
                if partes in nombres:
                    raise ValueError("el paquete contiene rutas duplicadas")
                nombres.add(partes)
                modo = entrada.external_attr >> 16
                if stat.S_ISLNK(modo):
                    raise ValueError("el paquete contiene enlaces simbólicos")
                total += entrada.file_size
                if entrada.file_size > MAX_ARCHIVO_MODELO or total > MAX_MODELO_DESCOMPRIMIDO:
                    raise ValueError("el paquete excede el tamaño permitido")
                raices.add(partes[0])

            if len(raices) != 1:
                raise ValueError("el paquete no tiene una sola carpeta raíz")

            for entrada in entradas:
                partes = PurePosixPath(entrada.filename).parts
                destino_entrada = raiz_temporal.joinpath(*partes)
                try:
                    destino_entrada.resolve(strict=False).relative_to(raiz_temporal)
                except ValueError:
                    raise ValueError("el paquete intenta salir de la carpeta temporal")
                if entrada.is_dir():
                    destino_entrada.mkdir(parents=True, exist_ok=True)
                    continue
                destino_entrada.parent.mkdir(parents=True, exist_ok=True)
                with paquete.open(entrada, "r") as origen, destino_entrada.open("xb") as salida:
                    shutil.copyfileobj(origen, salida, length=1024 * 1024)

        extraido = raiz_temporal / next(iter(raices))
        candidatos = []
        metadatos_encontrados = list(extraido.rglob("metadata.json"))
        for metadata in metadatos_encontrados:
            carpeta_paquete = metadata.parent
            if ((carpeta_paquete / "model").is_dir()
                    and archivo_tokenizador(carpeta_paquete)):
                candidatos.append((carpeta_paquete, metadata))
        if len(candidatos) != 1:
            vistos = [str(p.relative_to(raiz_temporal)) for p in metadatos_encontrados]
            if len(candidatos) > 1:
                raise ValueError("el paquete contiene más de una carpeta de modelo válida "
                                 f"(metadata encontrados: {', '.join(vistos[:5])})")
            faltantes = set()
            for metadata in metadatos_encontrados:
                carpeta_paquete = metadata.parent
                if not (carpeta_paquete / "model").is_dir():
                    faltantes.add("model/")
                if not archivo_tokenizador(carpeta_paquete):
                    faltantes.add("sentencepiece.model o bpe.model")
            detalle = ", ".join(vistos[:5]) if vistos else "ninguno"
            componentes = ", ".join(sorted(faltantes)) if faltantes else "metadata.json"
            raise ValueError(f"el paquete no tiene los componentes requeridos: {componentes} "
                             f"(metadata encontrados: {detalle})")
        carpeta_paquete, metadata = candidatos[0]
        try:
            datos = json.loads(metadata.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise ValueError("el paquete no contiene metadatos válidos") from error
        if datos.get("from_code") != desde or datos.get("to_code") != hasta:
            raise ValueError("los metadatos no corresponden al par de idiomas solicitado")
        if not modelo_completo(carpeta_paquete, desde, hasta):
            raise ValueError("faltan los pesos o los metadatos del modelo")
        tokenizador = archivo_tokenizador(carpeta_paquete)
        if tokenizador.name == "bpe.model":
            BPE(tokenizador)
        inventario = sorted(str(p.relative_to(carpeta_paquete)) for p in carpeta_paquete.rglob("*") if p.is_file())
        (carpeta_paquete / ".translator-model.json").write_text(json.dumps(inventario), encoding="utf-8")
        carpeta_paquete.rename(destino)


# ------------------------------------------------------------------------------------------- la instalación

def comprobar_motor(python: Path, destino: Path, desde: str, hasta: str) -> bool:
    """Carga el modelo y ejecuta una inferencia real en el entorno aislado."""
    prueba = {"en": "The sun is shining.", "es": "El sol brilla.", "fr": "Le soleil brille.",
              "it": "Il sole splende.", "pt": "O sol brilha."}.get(desde, "123")
    palabra = {"en": "sun", "es": "sol", "fr": "soleil", "it": "sole", "pt": "sol"}.get(hasta, "")
    if prueba == "123":
        palabra = ""
    codigo = ("import sys; sys.path.insert(0, sys.argv[1]); import translate as T; "
              "from pathlib import Path; m=T._Local(Path(sys.argv[2]), sys.argv[3], sys.argv[4]); "
              "r=m.traduce_frases([sys.argv[5]]); "
              "assert len(r)==1 and r[0].strip(), 'inferencia vacía o defectuosa'; "
              "assert not sys.argv[6] or (sys.argv[6] in r[0].casefold()), 'la inferencia no contiene el concepto de prueba'; print(r[0])")
    try:
        r = subprocess.run([str(python), "-c", codigo, str(RAIZ), str(destino), desde, hasta, prueba, palabra],
                           capture_output=True, text=True, timeout=180)
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"   no se pudo verificar la inferencia: {error}")
        return False
    if r.returncode:
        print(f"   el modelo no pudo traducir una frase de prueba: {r.stderr.strip()[-700:]}")
        return False
    print(f"   inferencia de prueba: {r.stdout.strip()}")
    return True


def instalar(args) -> int:
    """Deja el motor local listo: las librerías (en su propio entorno) y el modelo del par de idiomas."""
    desde = args.desde.split("-")[0]
    hasta = args.idioma.split("-")[0]
    destino = Path(args.modelo) if args.modelo else carpeta_modelo(desde, hasta)

    catalogo = RAIZ / DIR_MODELO / "catalogo.json"
    try:
        datos_catalogo = json.loads(catalogo.read_text(encoding="utf-8"))
        pares_sin_licencia = {
            (p["from"], p["to"])
            for p in datos_catalogo.get("license_unconfirmed", [])
        }
        modelo_catalogo = next((p for p in datos_catalogo.get("models", [])
                                if p.get("from") == desde and p.get("to") == hasta), {})
        motivo_no_disponible = (modelo_catalogo.get("unavailable_reason")
                                if not modelo_catalogo.get("available", True) else None)
        aviso_modelo = modelo_catalogo.get("risk_note")
    except (OSError, json.JSONDecodeError, KeyError, TypeError):
        pares_sin_licencia = set()
        motivo_no_disponible = None
        aviso_modelo = None
        modelo_catalogo = {}
    modelo_ya_presente = modelo_completo(destino, desde, hasta)
    if motivo_no_disponible and not modelo_ya_presente:
        print(f"   no se instala {desde} → {hasta}: el catálogo lo marca como no disponible.")
        print(f"   motivo: {motivo_no_disponible}")
        return 1
    if (desde, hasta) in pares_sin_licencia and not modelo_ya_presente:
        print(f"   no se instala {desde} → {hasta}: el catálogo de Argos no declara una licencia para ese par.")
        print("   consulta modelo/LICENCIAS.md; el proyecto no descarga ni redistribuye este modelo.")
        return 1
    if aviso_modelo and not modelo_ya_presente:
        print(f"   aviso sobre {desde} → {hasta}: {aviso_modelo}")

    print("1) las librerías del motor local")
    if dentro_del_venv():
        python_entorno = Path(sys.executable)
        print(f"   (ya estás dentro del entorno del motor: {python_entorno})")
    else:
        python_entorno = crear_venv()
        if python_entorno is None:
            print("   no se pudo preparar el entorno del motor local")
            return 1
        print(f"   el motor local vive en su propio entorno: {python_entorno}")

    if tiene_librerias(python_entorno):
        print("   ya estaban:", ", ".join(LIBRERIAS))
    else:
        cmd = [str(python_entorno), "-m", "pip", "install", "--upgrade",
               *(f"{nombre}=={version}" for nombre, version in VERSIONES_MOTOR.items())]
        print("   instalando:", " ".join(cmd))
        if subprocess.run(cmd).returncode != 0:
            print("   no se pudieron instalar. Ejecuta tú: " + " ".join(cmd))
            return 1

    print(f"2) el modelo de {desde} a {hasta} en {destino}")
    if modelo_completo(destino, desde, hasta):
        print("   ya estaba")
    else:
        if destino.exists():
            print(f"   el destino existe pero no parece un modelo completo; no lo modifico: {destino}")
            return 1
        del_cache = carpeta_modelo(desde, hasta, en_cache=True)
        if destino != del_cache and modelo_completo(del_cache, desde, hasta):
            # si ya estaba en el caché, se copia: no hace falta bajarlo otra vez
            print("   copiando del caché:", del_cache)
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(del_cache, destino)
            print("   copiado")
            return 0 if comprobar_motor(python_entorno, destino, desde, hasta) else 1
        indice = indice_argos(actualizar=True, espejo=getattr(args, "espejo", ""))
        paquete = modelo_del_indice(indice, desde, hasta)
        if paquete is None:
            print(f"   no hay modelo de {desde} a {hasta}: Argos no tiene ese par directo.")
            print("   los pares que sí hay:")
            for p in sorted(indice, key=lambda x: (x.get("from_code", ""), x.get("to_code", ""))):
                print(f"      {p.get('from_code', '?'):6} → {p.get('to_code', '?'):6} (v{p.get('package_version', '?')})")
            return 1

        version = str(paquete.get("package_version", "1_0")).replace(".", "_")
        nombre = f"translate-{desde}_{hasta}-{version}.argosmodel"
        enlaces = enlaces_del_modelo(paquete, nombre, getattr(args, "espejo", "") or ESPEJO)
        esperado = paquete.get("sha256")
        if modelo_catalogo and not getattr(args, "espejo", ""):
            if nombre != modelo_catalogo.get("file"):
                print("   el índice no coincide con la versión del catálogo; se cancela la instalación")
                return 1
            esperado = modelo_catalogo.get("sha256") or esperado
        if esperado and not re.fullmatch(r"[0-9a-fA-F]{64}", str(esperado)):
            print("   el índice contiene un sha256 inválido; se cancela la instalación")
            return 1
        if esperado:
            esperado = str(esperado).lower()
        if not esperado:
            print("   aviso: la fuente no publica un sha256; se validarán estructura, tamaño y metadatos")
        destino.parent.mkdir(parents=True, exist_ok=True)
        fd, nombre_temporal = tempfile.mkstemp(prefix=".traductor-descarga-", suffix=".argosmodel",
                                               dir=destino.parent)
        os.close(fd)
        bruto = Path(nombre_temporal)
        for url in enlaces:
            try:
                print("   bajando de", url)
                peticion = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (traductor)"})
                with urllib.request.urlopen(peticion, timeout=600) as r, open(bruto, "wb") as f:
                    largo = r.headers.get("Content-Length")
                    if largo and int(largo) > MAX_ARCHIVO_MODELO:
                        raise ValueError("el archivo comprimido excede el tamaño permitido")
                    total = 0
                    while True:
                        bloque = r.read(1024 * 1024)
                        if not bloque:
                            break
                        total += len(bloque)
                        if total > MAX_ARCHIVO_MODELO:
                            raise ValueError("el archivo comprimido excede el tamaño permitido")
                        f.write(bloque)
                if esperado and sha256_de(bruto) != esperado:
                    print("   el fichero no es el esperado (sha256 distinto); se descarta")
                    bruto.write_bytes(b"")
                    continue
                try:
                    extraer_modelo_seguro(bruto, destino, desde, hasta)
                except Exception as e:
                    print(f"   el fichero bajado no pasó la validación del modelo: {e}")
                    continue
                break
            except Exception as e:
                print(f"   falló ({e})")
                bruto.write_bytes(b"")
                continue
        else:
            print("   no se pudo bajar el modelo")
            bruto.unlink(missing_ok=True)
            return 1

        bruto.unlink(missing_ok=True)
        print("   descargado")

    if not comprobar_motor(python_entorno, destino, desde, hasta):
        return 1
    print("\nlisto. Modelo cargado y comprobado.")
    return 0


def estado(idioma: str, correo: str | None, servidor: str | None, desde: str = "en",
           espejo: str = "") -> int:
    """Qué motores hay ahora mismo y cuál usaría el automático."""
    print("motores:\n")
    automatico = None
    for nombre in ("local", "mymemory", "google", "libre"):
        m = Motor(nombre, idioma, correo, servidor, None, desde)
        ok, nota = m.disponible()
        print(f"  {nombre:10} {'sí ' if ok else 'no '} {nota}")
        if ok and automatico is None:
            automatico = nombre
    print(f"\nel automático usaría: {automatico or 'ninguno (no hay ninguno disponible)'}")
    if espejo:
        print(f"espejo de los modelos: {espejo}")
    return 0


# ---------------------------------------------------------------------------------------------- el main

def motivos_instalables(modelo: Path | None = None, desde: str = "en", hasta: str = "es") -> list[str]:
    """Lo que falta para que el motor local esté listo, si es que se arregla con `--instalar`.

    Si la lista sale vacía, el motor local falla por otra cosa (por ejemplo, que el modelo que hay es de otro
    par), y no tiene sentido andar instalando nada.
    """
    motivos = []
    carpeta = modelo_local(modelo, desde, hasta)
    if not modelo_completo(carpeta, desde, hasta):
        motivos.append(f"no está el modelo de {desde} a {hasta} (faltaría {carpeta})")
    if not _hay_librerias_aca():
        python_venv = python_del_venv()
        if not (python_venv and tiene_librerias(python_venv)):
            motivos.append("faltan las librerías del motor local")
    return motivos


def preguntar_por_motor(motivos: list[str], args, evalua):
    """Avisa de que el motor local no está y le pregunta al operador qué quiere hacer.

    No se pasa al siguiente motor por su cuenta: si el operador dice que no, no se traduce nada.
    Devuelve ("instalar", None), ("motor", motor) o ("salir", None).
    """
    print("", file=sys.stderr)
    print("aviso: el motor local no está preparado:", file=sys.stderr)
    for motivo in motivos:
        print(f"  - {motivo}", file=sys.stderr)
    print("", file=sys.stderr)

    otros = []
    for nombre in ("mymemory", "google", "libre"):
        motor, ok, nota = evalua(nombre)
        if ok:
            otros.append((nombre, motor, nota))

    if not sys.stdin.isatty():
        # En una tarea no interactiva no se envía texto a un tercero sin una opción explícita.
        if otros:
            if not args.permitir_motores_remotos:
                print("No hay terminal para preguntar y no se enviará el texto a un motor de Internet.",
                      file=sys.stderr)
                print("Para autorizarlo, usa --permitir-motores-remotos o indica un motor remoto con --motor.",
                      file=sys.stderr)
                return "salir", None
            nombre, motor, nota = otros[0]
            print(f"Autorizaste motores remotos; sigo con {nombre} ({nota}).", file=sys.stderr)
            print(f"Para usar el local: python {Path(__file__).name} --instalar", file=sys.stderr)
            return "motor", motor
        print("No hay terminal para preguntar, y no hay ningún otro motor disponible.", file=sys.stderr)
        return "salir", None

    print("  1) Instalar el motor local ahora (descarga sus dependencias y el modelo si no lo tienes)",
          file=sys.stderr)
    if otros:
        print("  2) Seguir con otro motor:  " + ", ".join(n for n, _, _ in otros), file=sys.stderr)
    else:
        print("  2) (no hay ningún otro motor disponible ahora mismo)", file=sys.stderr)
    print("  3) Salir sin traducir nada", file=sys.stderr)
    print("", file=sys.stderr)

    for _ in range(5):
        try:
            respuesta = input("¿Qué hago? (1, 2 o 3): ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("", file=sys.stderr)
            return "salir", None
        if respuesta in ("1", "instalar", "i"):
            return "instalar", None
        if respuesta in ("3", "salir", "n", "no"):
            return "salir", None
        if respuesta in ("2", "otro", "o"):
            if not otros:
                print("  no hay ningún otro motor disponible.", file=sys.stderr)
                continue
            for _ in range(5):
                try:
                    elegido = input("  ¿Con cuál? (" + ", ".join(n for n, _, _ in otros) + ", o «n» para salir): "
                                     ).strip().lower()
                except (EOFError, KeyboardInterrupt):
                    print("", file=sys.stderr)
                    return "salir", None
                if not elegido or elegido in ("n", "no", "salir"):
                    return "salir", None
                for nombre, motor, nota in otros:
                    if elegido == nombre:
                        return "motor", motor
                print(f"  «{elegido}» no es ninguno de esos motores.", file=sys.stderr)
            return "salir", None
        if respuesta in ("", "n", "no"):
            return "salir", None
        print("  escribe 1, 2 o 3.", file=sys.stderr)
    return "salir", None


def elegir_motor(args) -> Motor:
    """El motor que va a traducir: el primero que esté disponible, o el que se le pida.

    El motor local va el primero. Antes de usar un motor remoto se informa al operador o se requiere autorización
    explícita si el proceso no tiene terminal interactiva.
    """
    correo = args.email or clave("TRADUCOR_EMAIL")
    modelo = Path(args.modelo) if args.modelo else None
    desde = args.desde.split("-")[0]
    hasta = args.idioma.split("-")[0]
    candidatos = (["local", "mymemory", "google", "libre"] if args.motor == "auto" else [args.motor])
    evaluados: dict[str, tuple[Motor, bool, str]] = {}

    def evalua(nombre_motor: str) -> tuple[Motor, bool, str]:
        if nombre_motor not in evaluados:
            m = Motor(nombre_motor, args.idioma, correo, args.servidor, modelo, args.desde)
            ok, nota = m.disponible()
            evaluados[nombre_motor] = (m, ok, nota)
        return evaluados[nombre_motor]

    for nombre_motor in candidatos:
        m, ok, nota = evalua(nombre_motor)
        if ok:
            if (nombre_motor != "local" and args.motor == "auto" and not sys.stdin.isatty()
                    and not args.permitir_motores_remotos):
                print("No hay terminal para confirmar el envío; no se usará un motor de Internet.",
                      file=sys.stderr)
                print("Autorízalo con --permitir-motores-remotos o indica un motor con --motor.",
                      file=sys.stderr)
                raise SystemExit("no se ha traducido nada")
            print(f"motor: {nombre_motor} ({nota})", file=sys.stderr)
            return _con_lote(m, args)

        if nombre_motor == "local":
            motivos = motivos_instalables(modelo, desde, hasta)
            if not motivos:
                motivos = [f"el motor local no se pudo abrir: {nota}"]
            que_hacer, elegido = preguntar_por_motor(motivos, args, evalua)
            if que_hacer == "salir":
                raise SystemExit(f"no se ha traducido nada. Puedes dejarlo listo con "
                                 f"`python {Path(__file__).name} --instalar` o elegir otro motor con `--motor`")
            if que_hacer == "instalar":
                if instalar(args) != 0:
                    raise SystemExit("no se ha traducido nada: la instalación no ha salido bien")
                evaluados.pop("local", None)        # ahora puede que sí esté: hay que mirarlo otra vez
                m2, ok2, nota2 = evalua("local")
                if ok2:
                    print(f"motor: local ({nota2})", file=sys.stderr)
                    return _con_lote(m2, args)
                raise SystemExit(f"no se ha traducido nada: el motor local sigue sin estar listo ({nota2}). "
                                 "Vuelve a ejecutar y elige un motor remoto si quieres enviar el texto.")
            if que_hacer == "motor":
                print(f"motor: {elegido.nombre} ({elegido.idioma})", file=sys.stderr)
                return _con_lote(elegido, args)

        print(f"  el motor {nombre_motor} no sirve aquí: {nota}", file=sys.stderr)

    raise SystemExit("no hay ningún motor disponible; prueba `python translate.py --instalar` "
                     "(el local, gratis y sin límites) o `--motor mymemory`")


def _con_lote(motor: Motor, args) -> Motor:
    """El motor, con el tamaño de lote que se le haya pedido."""
    if args.lote > 0:
        LIMITE[motor.nombre] = args.lote
    return motor


def ficheros_html(carpeta: Path, recursivo: bool) -> list[Path]:
    """Los formatos de texto admitidos en una carpeta, en orden."""
    patron = "**/*" if recursivo else "*"
    return sorted(p for p in carpeta.glob(patron)
                  if p.is_file() and p.suffix.lower() in FORMATOS_ENTRADA)


def traducir_carpeta(carpeta: Path, args) -> int:
    """Traduce todos los HTML de una carpeta, con un solo motor: el modelo se carga una vez y se queda.

    Un fichero que falla no para a los demás: se avisa y se sigue.
    """
    if not carpeta.is_dir():
        raise SystemExit(f"no encuentro la carpeta: {carpeta}")
    ficheros = ficheros_html(carpeta, args.recursivo)
    if not ficheros:
        raise SystemExit(f"en {carpeta} no hay archivos compatibles ({', '.join(sorted(FORMATOS_ENTRADA))})")

    destino_carpeta = Path(args.salida) if args.salida else None
    if destino_carpeta is not None:
        if destino_carpeta.exists() and not destino_carpeta.is_dir():
            raise SystemExit(f"con --carpeta, --salida es la carpeta donde se escriben los .txt "
                             f"(pero {destino_carpeta} es un fichero)")

    destinos: dict[Path, Path] = {}
    vistos: dict[str, Path] = {}
    for fichero in ficheros:
        if destino_carpeta:
            relativo = fichero.relative_to(carpeta)
            if args.formato_salida == "txt" or fichero.suffix.lower() in (".html", ".htm"):
                relativo = relativo.with_suffix(".txt")
            destino = destino_carpeta / relativo
            if misma_entrada(destino, fichero):
                destino = destino.with_name(f"{destino.stem}-traducido{destino.suffix}")
        else:
            destino = (fichero.with_suffix(".txt") if (args.formato_salida == "txt"
                                                        or fichero.suffix.lower() in (".html", ".htm"))
                       else fichero.with_name(f"{fichero.stem}-traducido{fichero.suffix}"))
            if misma_entrada(destino, fichero):
                destino = destino.with_name(f"{destino.stem}-traducido{destino.suffix}")
        if any(misma_entrada(destino, entrada) for entrada in ficheros):
            raise SystemExit(f"la salida coincide con una entrada: {destino}; elige otra carpeta")
        clave_destino = os.path.normcase(str(destino.resolve(strict=False))).casefold()
        anterior = vistos.get(clave_destino)
        if anterior is not None:
            raise SystemExit(f"dos entradas producirían el mismo archivo de salida: {anterior} y {fichero} "
                             f"→ {destino}. Cambia sus nombres o la carpeta de destino.")
        vistos[clave_destino] = fichero
        destinos[fichero] = destino

    if destino_carpeta is not None:
        destino_carpeta.mkdir(parents=True, exist_ok=True)

    motor = None if args.sin_traducir else elegir_motor(args)
    hechos: list[tuple[Path, Path, int, int]] = []
    saltados: list[tuple[Path, str]] = []

    for i, f in enumerate(ficheros, 1):
        print(f"[{i}/{len(ficheros)}] {f.name}", file=sys.stderr)
        destino = destinos[f]
        destino.parent.mkdir(parents=True, exist_ok=True)
        if destino.exists() and not args.forzar:
            print(f"   ya existe {destino.name}; se salta (usa --forzar)", file=sys.stderr)
            saltados.append((f, f"ya existe {destino.name}"))
            continue
        try:
            contenido = lee_texto(f)
            documento = leer_documento(contenido, f.suffix, limpiar=not args.sin_limpiar)
            bloques = documento.bloques
        except Exception as e:
            print(f"   no se pudo leer ({e})", file=sys.stderr)
            saltados.append((f, str(e)))
            continue
        if not bloques:
            print("   no hay texto que traducir", file=sys.stderr)
            saltados.append((f, "no hay texto que traducir"))
            continue
        if args.sin_traducir:
            textos = [b.texto for b in bloques]
            sin: list[int] = []
        else:
            textos, sin = traduce(bloques, motor)
        try:
            salida = (a_txt(bloques, textos) if args.formato_salida == "txt"
                      or documento.formato == "html" else documento.reconstruir(textos))
            escribe_atomico(destino, salida)
        except Exception as e:
            print(f"   no se pudo escribir ({e})", file=sys.stderr)
            saltados.append((f, str(e)))
            continue
        palabras = sum(len(b.texto.split()) for b in bloques)
        hechos.append((f, destino, palabras, len(sin)))
        print(f"   escrito {destino.name} ({palabras} palabras"
              + (f", {len(sin)} bloques sin traducir" if sin else "") + ")", file=sys.stderr)

    print(f"\n{len(hechos)} de {len(ficheros)} ficheros traducidos", file=sys.stderr)
    if saltados:
        print(f"{len(saltados)} sin traducir:", file=sys.stderr)
        for f, motivo in saltados:
            print(f"  - {f.name}: {motivo}", file=sys.stderr)
    return 0 if hechos and not saltados and not any(h[3] for h in hechos) else 1


def main() -> None:
    bundle = preparar_certificados()
    if bundle:
        print(f"usando el almacén de certificados de certifi: {bundle}", file=sys.stderr)
    # si el motor local vive en su propio entorno y este Python no lo ve, se sigue allí
    reejecutar_en_el_motor()
    ap = argparse.ArgumentParser(
        description="Traduce texto en HTML, TXT, Markdown, JSON y XML.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Los motores son gratis: `auto` prueba el local, MyMemory, Google y LibreTranslate, y se queda con el "
               "primero que funciona. LibreTranslate necesita --servidor con la URL de una instancia que tú elijas o "
               "administres; Translator Project no incluye ni opera un servidor. Usa `translate --estado` para ver "
               "si falta configurar esa URL.")
    ap.add_argument("entrada", nargs="?", help="archivo HTML, TXT, Markdown, JSON o XML (o «-» para stdin)")
    ap.add_argument("--url", help="una página web, en vez de un fichero")
    ap.add_argument("--carpeta", help="una carpeta de formatos compatibles (el motor se carga una vez)")
    ap.add_argument("--salida", help="archivo o carpeta de salida (por defecto, junto al archivo de entrada)")
    ap.add_argument("--formato-salida", choices=["original", "txt"], default="original",
                    help="conservar el formato de origen o generar texto plano (por defecto: original)")
    ap.add_argument("--formato-entrada", choices=["html", "txt", "markdown", "json", "xml"],
                    help="formato de la entrada estándar (por defecto: html)")
    ap.add_argument("--idioma", default="es-MX",
                    help="el idioma de destino (es-MX por defecto; los 57 de la casa, con `python idiomas.py`)")
    ap.add_argument("--desde", default="en", help="el idioma de partida (en por defecto)")
    ap.add_argument("--motor", default="auto", choices=["auto", "local", "mymemory", "google", "libre"],
                    help="quién traduce (auto por defecto)")
    ap.add_argument("--servidor", metavar="URL", help="URL de tu instancia elegida o administrada de LibreTranslate; "
                    "Translator Project no incluye un servidor (requerida con --motor libre)")
    ap.add_argument("--permitir-motores-remotos", action="store_true",
                    help="en modo no interactivo, permite que auto envíe texto a un motor de Internet")
    ap.add_argument("--email", help="tu correo para MyMemory (gratis: sube el tope diario a 50 000 caracteres)")
    ap.add_argument("--modelo", help="el modelo local, si no está en su sitio (por defecto, en el caché)")
    ap.add_argument("--espejo", help="otro sitio del que bajar los modelos, si el de Argos no está "
                                     "(o la variable TRADUCOR_ESPECHO_URL)")
    ap.add_argument("--lote", type=int, default=0, help="caracteres por llamada (0 = el que pida el motor)")
    ap.add_argument("--sin-traducir", action="store_true", help="solo sacar el texto del HTML, sin traducir")
    ap.add_argument("--sin-limpiar", action="store_true", help="no quitar menús, pies ni anuncios del HTML")
    ap.add_argument("--forzar", action="store_true", help="escribir el .txt aunque ya exista")
    ap.add_argument("--recursivo", action="store_true", help="con --carpeta, entrar también en las subcarpetas")
    ap.add_argument("--instalar", action="store_true",
                    help="abre el asistente en terminal; con --desde/--idioma instala directamente un solo par")
    ap.add_argument("--desinstalar", action="store_true",
                    help="elimina una instalación administrada y su lanzador, con confirmación")
    ap.add_argument("--estado", action="store_true", help="qué motores hay disponibles ahora")
    args = ap.parse_args()

    if len(sys.argv) == 1:
        print("Translator Project: traduce archivos HTML, TXT, Markdown, JSON o XML.\n")
        print("Uso: translate <archivo>   |   translate --carpeta <carpeta>   |   translate --url <URL>")
        print("Ayuda completa: translate --help")
        return

    # el espejo se puede poner en la línea de comandos o en el entorno
    args.espejo = (args.espejo or os.environ.get("TRADUCOR_ESPECHO_URL") or "").strip()
    if args.espejo:
        args.espejo = args.espejo.rstrip("/")

    if args.desinstalar:
        import instalador
        raise SystemExit(instalador.desinstalar())

    for atributo in ("idioma", "desde"):
        codigo = getattr(args, atributo)
        if codigo not in idiomas.IDIOMAS and "-" not in codigo:
            setattr(args, atributo, next((i for i in idiomas.IDIOMAS if i.split("-")[0] == codigo), codigo))
    if args.idioma not in idiomas.IDIOMAS:
        raise SystemExit(f"no sé el idioma «{args.idioma}»; los que hay: {', '.join(list(idiomas.IDIOMAS)[:12])}… "
                         f"(la lista entera, con `python idiomas.py`)")
    if args.desde not in idiomas.IDIOMAS:
        raise SystemExit(f"no sé el idioma de partida «{args.desde}»; mira la lista con `python idiomas.py`")

    if args.instalar:
        opciones_modelo = {"--desde", "--idioma", "--modelo", "--espejo"}
        usa_asistente = (sys.stdin.isatty() and sys.stdout.isatty()
                         and not any(argumento.split("=", 1)[0] in opciones_modelo
                                     for argumento in sys.argv[1:]))
        if usa_asistente:
            import instalador
            raise SystemExit(instalador.ejecutar())
        raise SystemExit(instalar(args))
    if args.estado:
        raise SystemExit(estado(args.idioma, args.email or clave("TRADUCOR_EMAIL"), args.servidor,
                                args.desde, args.espejo))

    if args.carpeta and (args.entrada or args.url):
        ap.error("usa --carpeta sola, o un fichero o --url, pero no las tres cosas")
    if not args.entrada and not args.url and not args.carpeta:
        ap.print_help()
        print("\nIndica un archivo compatible, --url o --carpeta.")
        return
    if args.carpeta:
        raise SystemExit(traducir_carpeta(Path(args.carpeta), args))

    if args.url:
        html = _descarga(args.url)
        nombre = re.sub(r"[^a-zA-Z0-9_-]+", "-", (args.url.rstrip("/").split("/")[-1] or "pagina"))[:60] or "pagina"
        base = Path.cwd()                    # una URL no tiene carpeta: el .txt va donde estés
        formato = ".html"
    elif args.entrada == "-":
        html = sys.stdin.read()
        nombre = "traduccion"
        base = Path.cwd()
        formato = {"html": ".html", "txt": ".txt", "markdown": ".md", "json": ".json", "xml": ".xml"}[
            args.formato_entrada or "html"]
    else:
        p = Path(args.entrada)
        if not p.is_file():
            raise SystemExit(f"no encuentro el fichero: {p}")
        html = lee_texto(p)
        nombre = p.stem
        base = p.parent if str(p.parent) else Path.cwd()    # el .txt va junto a su HTML
        formato = p.suffix.lower()

    try:
        documento = leer_documento(html, formato, limpiar=not args.sin_limpiar)
    except (ValueError, ET.ParseError) as error:
        raise SystemExit(f"no se pudo procesar la entrada: {error}") from error
    bloques = documento.bloques
    if not bloques:
        raise SystemExit(f"en la entrada {formato} no hay texto que traducir")
    palabras = sum(len(b.texto.split()) for b in bloques)
    print(f"{len(bloques)} bloques de texto ({palabras} palabras)", file=sys.stderr)

    if args.sin_traducir:
        textos = [b.texto for b in bloques]
        sin = []
    else:
        motor = elegir_motor(args)
        textos, sin = traduce(bloques, motor)

    extension_salida = ".txt" if (args.formato_salida == "txt" or documento.formato == "html") else Path(
        args.entrada if args.entrada and args.entrada != "-" else f"x{formato}").suffix
    destino = Path(args.salida) if args.salida else (
        base / (f"{nombre}.txt" if extension_salida == ".txt" and formato != ".txt" else f"{nombre}-traducido{extension_salida}"))
    if args.entrada and args.entrada != "-" and not args.url:
        try:
            if misma_entrada(destino, Path(args.entrada)):
                raise SystemExit("la salida coincide con la entrada; elige otro destino para conservar el original")
        except FileNotFoundError:
            pass
    if destino.exists() and not args.forzar:
        raise SystemExit(f"ya existe {destino} (con --forzar lo escribo igualmente)")
    salida = (a_txt(bloques, textos) if args.formato_salida == "txt" or documento.formato == "html"
              else documento.reconstruir(textos))
    escribe_atomico(destino, salida)

    print(f"escrito {destino} ({args.idioma}" + (f", {len(sin)} bloques sin traducir" if sin else "") + ")",
          file=sys.stderr)
    if sin:
        print("  bloques sin traducir o incompletos: " + ", ".join(f"«{bloques[i].texto[:60]}»" for i in sin[:5]), file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
