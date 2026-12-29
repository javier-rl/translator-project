#!/usr/bin/env python3
"""Pruebas de extracción, preservación de formatos y traducción.

    python pruebas/probar.py           todo (la parte de traducir necesita internet o el motor local)
    python pruebas/probar.py --solo-texto   solo la limpieza del HTML (no necesita nada más)

Lo que se comprueba:
  1. del HTML sale el artículo y NO salen el menú, las cookies, la barra lateral, el pie ni los anuncios
  2. el título va el primero y los párrafos van separados
  3. la traducción sale en español, con el mismo número de bloques y sin texto perdido
  4. si el motor falla, se avisa de todos los bloques y el texto se conserva entero
  5. los párrafos no se desalinean cuando una frase viene sin traducir
  6. el motor local, si está instalado, traduce todo sin internet y sin dejar nada a medias en inglés
  7. el espejo de los modelos: se lee su índice, el espejo va el primero y el sha256 se comprueba
  8. TXT, Markdown, JSON y XML conservan la estructura esperada
"""
from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import translate as T  # noqa: E402

PAGINA = Path(__file__).resolve().parent / "pagina.html"
FALLOS: list[str] = []


def comprueba(ok: bool, que: str) -> None:
    print(("  ok   " if ok else "  FALLA ") + que)
    if not ok:
        FALLOS.append(que)


def prueba_texto() -> list[T.Bloque]:
    print("1) la limpieza del HTML")
    html = PAGINA.read_text(encoding="utf-8")
    bloques = T.extrae(html)
    texto = "\n".join(b.texto for b in bloques)

    comprueba(any("bakery" in b.texto for b in bloques), "sale el artículo")
    comprueba(sum(1 for b in bloques if b.texto.startswith("Why Bakers")) == 1,
               "el título no sale repetido (ni el <title> ni el <h1>)")
    for porquido in ("Home", "News", "cookies", "Subscribe to our weekly", "All rights reserved",
                     "The price of sourdough", "window.dataLayer", "font-family"):
        comprueba(porquido not in texto, f"no sale «{porquido}»")
    comprueba(bloques[0].titulo and "Night Shift" in bloques[0].texto, "el título va el primero")
    comprueba(sum(1 for b in bloques if b.item) >= 3, "los tres elementos de lista se marcan como lista")
    return bloques


def prueba_formatos() -> None:
    print("2) formatos estructurados")
    import json
    import xml.etree.ElementTree as ET

    fuente_json = '{"title":"Hello","nested":["World",7,true],"empty":""}'
    doc = T.leer_documento(fuente_json, ".json")
    salida_json = json.loads(doc.reconstruir(["Hola", "Mundo"]))
    comprueba(salida_json == {"title": "Hola", "nested": ["Mundo", 7, True], "empty": ""},
              "JSON traduce strings y conserva claves, listas, tipos y strings vacíos")

    fuente_xml = '<root lang="en"><item>Hello <b>world</b>!</item></root>'
    doc_xml = T.leer_documento(fuente_xml, ".xml")
    salida_xml = ET.fromstring(doc_xml.reconstruir(["Hola ", "mundo", "!"]))
    comprueba(salida_xml.attrib == {"lang": "en"} and salida_xml.find("item/b").text == "mundo",
              "XML conserva atributos y estructura, y permite traducir nodos de texto y colas")
    try:
        T.leer_documento('<!DOCTYPE root [<!ENTITY x "unsafe">]><root>&x;</root>', ".xml")
        dtd_rechazado = False
    except ValueError:
        dtd_rechazado = True
    comprueba(dtd_rechazado, "XML con DTD o entidades se rechaza")

    fuente_md = "# Hello\n\nText with `code`\n```py\nprint('hello')\n```\n"
    doc_md = T.leer_documento(fuente_md, ".md")
    salida_md = doc_md.reconstruir(["# Hola", "Texto con `código`"])
    comprueba("```py\nprint('hello')\n```" in salida_md and salida_md.endswith("\n"),
              "Markdown conserva bloques cercados y finales de línea")

    doc_txt = T.leer_documento("Hello\r\n\r\nWorld", ".txt")
    comprueba(doc_txt.reconstruir(["Hola", "Mundo"]) == "Hola\r\n\r\nMundo",
              "TXT conserva líneas vacías y finales CRLF")


def prueba_traducir(bloques: list[T.Bloque]) -> None:
    print("2) la traducción")
    motor = T.Motor("local", "es", None, None)
    ok, nota = motor.disponible()
    if ok:
        print(f"  (motor local: {nota})")
    else:
        class MotorDeterminista:
            """Respuesta local estable para no depender de servicios externos."""
            nombre = "mymemory"

            def traduce_trozos(self, texto: str) -> str:
                return "La panadería de prueba tradujo correctamente este bloque."

        motor = MotorDeterminista()
        print("  (motor simulado: traducción de prueba, sin red)")
    textos, sin = T.traduce(bloques, motor)
    salida = T.a_txt(bloques, textos)
    comprueba(len(textos) == len(bloques), "mismo número de bloques")
    comprueba(not sin, f"traducidos todos los bloques (sin traducir: {len(sin)})")
    comprueba("panaderos" in salida or "panadería" in salida, "el artículo sale en español")
    comprueba(len(salida) > 200, "el texto no viene vacío")
    comprueba("\n\n" in salida, "los párrafos van separados")


def prueba_nada_se_pierde(bloques: list[T.Bloque]) -> None:
    print("3) nada se pierde")
    class MotorRoto(T.Motor):
        """Un motor que siempre falla, para ver qué pasa con el texto."""
        def __init__(self):
            super().__init__("local", "es")

        def disponible(self):
            return True, "de mentira"

        def traduce_varios(self, textos):
            raise T.FalloMotor("fallo de mentira")

    textos, sin = T.traduce(bloques, MotorRoto())
    comprueba(len(sin) == len(bloques), "si el motor falla, se avisa de TODOS los bloques (no se disimula)")
    comprueba(textos == [b.texto for b in bloques], "los bloques sin traducir se quedan en inglés, enteros")


def prueba_alineacion() -> None:
    print("4) los párrafos no se desalinean")

    class LocalDeMentira:
        """Un motor local que pierde la segunda frase de cada bloque."""
        dispositivo = "cpu"

        def __init__(self):
            self.frases = ["x"]

        def traduce_frases(self, frases):
            return [("TRAD-" + str(i)) if i != 1 else "" for i in range(len(frases))]

        def traduce(self, texto):
            return " ".join(p for p in self.traduce_frases(self.frases[:1]) if p.strip())

    motor = T.Motor("local", "es")
    motor.local = LocalDeMentira()
    bloques = [T.Bloque("Hello world."), T.Bloque("Second sentence."), T.Bloque("Third sentence here.")]
    salida = motor.traduce_varios([b.texto for b in bloques])
    comprueba(len(salida) == 3, "mismo número de bloques")
    comprueba(salida[0].startswith("TRAD-0"), "el primer bloque conserva su traducción")
    comprueba(salida[2].startswith("TRAD-2"), "el último bloque conserva la suya (no se corrió de sitio)")


def prueba_motor_local() -> None:
    print("5) el motor local (el que funciona sin internet)")
    m = T.Motor("local", "es")
    ok, nota = m.disponible()
    if not ok:
        print(f"  se salta: el motor local no está preparado ({nota})")
        return
    print(f"  (motor local: {nota})")
    bloques = T.extrae(PAGINA.read_text(encoding="utf-8"))
    textos, sin = T.traduce(bloques, m)
    comprueba(not sin, f"traduce todos los bloques sin internet (sin traducir: {len(sin)})")
    compueba_ingles = [i for i, t in enumerate(textos) if T._parece_ingles(t)]
    comprueba(not compueba_ingles, f"ningún bloque se queda a medias en inglés ({len(compueba_ingles)})")


def prueba_modelos() -> None:
    print("7) los modelos del motor local")
    import json

    carpeta = T.carpeta_modelo("en", "es")
    comprueba((carpeta / "model").is_dir() and (carpeta / "sentencepiece.model").is_file(),
               "el modelo de en→es está en la carpeta de la aplicación")
    comprueba(T.modelo_local(None, "en", "es") == carpeta, "la búsqueda da con el de la aplicación")

    meta = carpeta / "metadata.json"
    if meta.is_file():
        datos = json.loads(meta.read_text(encoding="utf-8"))
        comprueba(datos.get("from_code") == "en" and datos.get("to_code") == "es",
                  "los metadatos del modelo son de en→es")

    indice = T.indice_argos()
    comprueba(len(indice) > 50, f"el índice de Argos está disponible ({len(indice)} pares)")
    comprueba(T.modelo_del_indice(indice, "en", "es") is not None, "el índice tiene el par en→es")
    comprueba(T.modelo_del_indice(indice, "fr", "es") is None, "el índice no tiene fr→es (ese par no existe)")


def prueba_carpeta() -> None:
    print("6) una carpeta entera")
    import shutil
    import tempfile

    temporal = Path(tempfile.mkdtemp(prefix="traductor-prueba-"))
    try:
        html = PAGINA.read_text(encoding="utf-8")
        (temporal / "uno.html").write_text(html, encoding="utf-8")
        (temporal / "dos.htm").write_text(html, encoding="utf-8")
        (temporal / "notas.txt").write_text("esto no es una página", encoding="utf-8")
        (temporal / "notas.md").write_text("# notas", encoding="utf-8")
        (temporal / "data.json").write_text('{"text":"hello"}', encoding="utf-8")
        (temporal / "data.xml").write_text('<root>hello</root>', encoding="utf-8")
        sub = temporal / "sub"
        sub.mkdir()
        (sub / "tres.html").write_text(html, encoding="utf-8")

        encontrados = T.ficheros_html(temporal, recursivo=False)
        comprueba(len(encontrados) == 6, "ve HTML, TXT, Markdown, JSON y XML en la carpeta")
        encontrados = T.ficheros_html(temporal, recursivo=True)
        comprueba(len(encontrados) == 7, "con --recursivo ve también los formatos compatibles de subcarpetas")
    finally:
        shutil.rmtree(temporal, ignore_errors=True)


def prueba_espejo() -> None:
    print("8) el espejo de los modelos")
    import hashlib
    import json
    import shutil
    import tempfile

    temporal = Path(tempfile.mkdtemp(prefix="traductor-espejo-"))
    try:
        # un índice de mentira, con la misma forma que el del espejo
        indice = [{
            "package_version": "1.0",
            "from_code": "en",
            "to_code": "es",
            "code": "translate-en_es",
            "links": ["file://" + str(temporal / "translate-en_es-1_0.argosmodel")],
            "sha256": "0" * 64,
        }]
        (temporal / "indice.json").write_text(json.dumps(indice), encoding="utf-8")
        espejo = "file://" + str(temporal)

        leido = T.indice_del_espejo(espejo)
        comprueba(len(leido) == 1, "el índice del espejo se lee")
        paquete = T.modelo_del_indice(leido, "en", "es")
        comprueba(paquete is not None, "el espejo trae el par en→es")
        comprueba(bool(paquete) and paquete.get("sha256") == "0" * 64,
                  "el índice del espejo trae el sha256 del modelo")

        enlaces = T.enlaces_del_modelo(paquete or {}, "translate-en_es-1_0.argosmodel", espejo)
        comprueba(enlaces[0].endswith("/translate-en_es-1_0.argosmodel") and espejo in enlaces[0],
                  "el espejo es el primer sitio donde se busca")
        comprueba(len(enlaces) == len(set(enlaces)), "no se prueba el mismo sitio dos veces")
        comprueba(any("argos" in e for e in enlaces[1:]),
                  "detrás del espejo siguen los sitios oficiales")

        (temporal / "algo.txt").write_text("hola", encoding="utf-8")
        comprueba(T.sha256_de(temporal / "algo.txt") == hashlib.sha256(b"hola").hexdigest(),
                  "el sha256 se calcula bien")

        comprueba(T.indice_del_espejo("file://" + str(temporal / "no-existe")) == [],
                  "un espejo que no está no rompe nada")
    finally:
        shutil.rmtree(temporal, ignore_errors=True)

    # el espejo de serie y el índice que va en la carpeta de la aplicación
    print("   (el espejo de serie)")
    comprueba("javier-rl/translator-models" in T.ESPEJO,
              "el espejo de serie es el repo de los modelos")
    indice = T.indice_argos()
    paquete = T.modelo_del_indice(indice, "en", "es")
    enlaces = (paquete or {}).get("links") or []
    comprueba(bool(enlaces) and T.ESPEJO in enlaces[0],
              "el índice de la aplicación apunta al espejo primero")
    comprueba(bool((paquete or {}).get("sha256")),
              "el índice de la aplicación trae el sha256 del modelo")
    de_en = T.modelo_del_indice(indice, "de", "en")
    enlaces_de = (de_en or {}).get("links") or []
    comprueba(bool(enlaces_de) and T.ESPEJO not in enlaces_de[0],
              "un par que no está en el espejo va directo a Argos")


if __name__ == "__main__":
    solo_texto = "--solo-texto" in sys.argv
    print("pruebas del traductor\n")
    bloques = prueba_texto()
    prueba_formatos()
    if not solo_texto:
        prueba_traducir(bloques)
        prueba_nada_se_pierde(bloques)
        prueba_alineacion()
        prueba_motor_local()
    prueba_carpeta()
    if not solo_texto:
        prueba_modelos()
        prueba_espejo()
    print()
    if FALLOS:
        print(f"{len(FALLOS)} pruebas fallaron:")
        for f in FALLOS:
            print("  -", f)
        raise SystemExit(1)
    print("todas las pruebas pasan")
