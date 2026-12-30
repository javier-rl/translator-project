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
  9. el catálogo del asistente preselecciona los pares previstos y bloquea los modelos sin licencia declarada
"""
from __future__ import annotations

import sys
import json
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


def prueba_paquete_modelo() -> None:
    print("3) estructura de paquetes Argos")
    import json
    import tempfile
    import zipfile

    with tempfile.TemporaryDirectory(prefix="translator-model-package-") as temporal:
        base = Path(temporal)
        archivo = base / "fixture.argosmodel"
        with zipfile.ZipFile(archivo, "w") as paquete:
            paquete.writestr("argos-release/package/metadata.json",
                             json.dumps({"from_code": "es", "to_code": "en"}))
            paquete.writestr("argos-release/package/model/model.bin", b"modelo")
            paquete.writestr("argos-release/package/sentencepiece.model", b"tokenizador")
        destino = base / "instalado" / "es_en"
        T.extraer_modelo_seguro(archivo, destino, "es", "en")
        comprueba((destino / "metadata.json").is_file() and (destino / "model" / "model.bin").is_file()
                  and (destino / "sentencepiece.model").is_file(),
                  "instala un paquete Argos aunque sus archivos tengan una carpeta adicional")

        incompleto = base / "incompleto.argosmodel"
        with zipfile.ZipFile(incompleto, "w") as paquete:
            paquete.writestr("translate-es_en-1_9/metadata.json",
                             json.dumps({"from_code": "es", "to_code": "en"}))
        try:
            T.extraer_modelo_seguro(incompleto, base / "incompleto" / "es_en", "es", "en")
        except ValueError as error:
            motivo = str(error)
        else:
            motivo = ""
        comprueba("model/" in motivo and "sentencepiece.model" in motivo,
                  "un paquete Argos incompleto se rechaza e identifica los componentes que faltan")


def prueba_bpe_y_regresiones() -> None:
    import json
    import tempfile
    import zipfile
    import contextlib
    import io
    from unittest.mock import patch
    import instalador as I
    from tokenizacion import BPE

    print("3b) BPE y protección de datos")
    with tempfile.TemporaryDirectory(prefix="translator-regresiones-") as temporal:
        base = Path(temporal)
        archivo = base / "bpe.argosmodel"
        with zipfile.ZipFile(archivo, "w") as paquete:
            paquete.writestr("p/metadata.json", json.dumps({"from_code": "es", "to_code": "en"}))
            paquete.writestr("p/model/model.bin", b"pesos")
            paquete.writestr("p/bpe.model", "#version: 0.2\nh o\nl a</w>\nho la</w>\n")
        destino = base / "es_en"
        T.extraer_modelo_seguro(archivo, destino, "es", "en")
        bpe = BPE(destino / "bpe.model")
        comprueba(T.modelo_completo(destino, "es", "en") and bpe.encode(["hola", "sol"]) == ["hola", "s@@", "o@@", "l"]
                  and bpe.decode(["he@@", "llo", "world"]) == ["hello", "world"],
                  "paquete Argos BPE válido: segmentación por prioridades y decodificación")
        (base / "v01").write_text("h o\nl a\nla </w>\nho la</w>\n", encoding="utf-8")
        comprueba(BPE(base / "v01").encode(["hola"]) == ["hola"], "BPE v0.1 conserva el fin de palabra")
        comprueba(json.loads(T.leer_documento('"Hello"', ".json").reconstruir(["Hola"])) == "Hola",
                  "JSON con string raíz se reconstruye correctamente")
        entrada = base / "origen.txt"
        entrada.write_bytes(b"Hello\r\nWorld\r\n")
        with patch.object(sys, "argv", ["translate", str(entrada), "--sin-traducir"]), \
                patch.object(T, "preparar_certificados", return_value=None), patch.object(T, "reejecutar_en_el_motor"):
            T.main()
        comprueba((base / "origen-traducido.txt").read_bytes() == entrada.read_bytes(),
                  "TXT por defecto usa otro archivo y conserva CRLF")
        salida = base / "origen-traducido.txt"
        with patch.object(sys, "argv", ["translate", "--carpeta", str(base), "--sin-traducir", "--forzar"]), \
                patch.object(T, "preparar_certificados", return_value=None), patch.object(T, "reejecutar_en_el_motor"):
            try:
                T.main()
            except SystemExit as error:
                rechazo = "coincide con una entrada" in str(error)
            else:
                rechazo = False
        comprueba(rechazo and salida.read_bytes() == entrada.read_bytes(), "un lote rechaza colisión con otra entrada incluso con --forzar")
        app = base / "app"
        binarios = base / "bin"
        binarios.mkdir()
        with patch.object(I, "_directorio_launcher", return_value=binarios):
            I._copia_aplicacion(app)
            I._instala_launcher("translate", app)
            I._guarda_configuracion(app, "translate", None)
            otra = base / "otra"
            I._copia_aplicacion(otra)
            try:
                I._instala_launcher("translate", otra)
            except FileExistsError:
                bloqueo = True
            else:
                bloqueo = False
            comprueba(bloqueo and (binarios / "translate").read_text() == I._contenido_launcher(app / "translate.py"),
                      "otro comando administrado no puede ser reasignado a otra copia")
            (binarios / "translate").unlink()
            comprueba(any(r == app.resolve() for r, _ in I._instalaciones_encontradas()),
                      "registro identifica instalación propia aunque falte lanzador")
            fuera = base / "fuera"
            fuera.write_text("preservar", encoding="utf-8")
            (app / "README.md").unlink()
            (app / "README.md").symlink_to(fuera)
            try:
                I._copia_aplicacion(app)
            except ValueError:
                bloqueo = True
            else:
                bloqueo = False
            comprueba(bloqueo and fuera.read_text() == "preservar", "actualización no sigue enlaces a archivos ajenos")
            perfil = base / "ajeno.txt"
            perfil.write_text(I.MARCADOR_PATH + '\nexport PATH="$HOME/.local/bin:$PATH"\n' + I.FIN_PATH + '\n')
            comprueba(not I._quita_bloque_path(perfil), "no modifica un perfil no autorizado aunque tenga un bloque coincidente")
        (base / "cache" / "motor-venv").mkdir(parents=True)
        comprueba(not I._cache_propio(base / "cache"), "un directorio motor-venv sin propiedad verificable nunca se borra")

    comprueba(T.salida_degenerada(["main@@", "st@@", "re@@"] * 15, 5, True)
              and not T.salida_degenerada(["The", "sun", "shines", "."], 5, True),
              "una salida BPE repetitiva se rechaza y una normal se conserva")
    class LocalParcial:
        def traduce_frases(self, frases):
            return ["Hola", ""]
    motor = T.Motor("local", "es-MX")
    motor.local = LocalParcial()
    bloques = [T.Bloque("Hello world. Another sentence.")]
    textos, sin = T.traduce(bloques, motor)
    comprueba(textos == [bloques[0].texto] and sin == [0], "una frase faltante conserva el bloque original completo")
    motor = T.Motor("local", "en", desde="es-MX")
    motor.traduce_varios = lambda _: ["The people of the world are in the house and they have a good time."]
    textos, sin = T.traduce([T.Bloque("La gente está en casa.")], motor)
    comprueba(not sin and textos[0].startswith("The people"), "el detector de inglés no penaliza el idioma inglés solicitado")


def prueba_catalogo_instalador() -> None:
    print("4) catálogo y selección de modelos")
    import contextlib
    import io
    import tempfile
    from types import SimpleNamespace
    from unittest.mock import patch
    import instalador

    datos = instalador.catalogo()
    pares = {(m["from"], m["to"]) for m in datos["models"]}
    comprueba(len(pares) == 8, "el catálogo conserva los ocho registros del espejo")
    disponibles = [m for m in datos["models"] if m.get("available", True)]
    predeterminados = {(m["from"], m["to"]) for m in disponibles if m.get("default", False)}
    es_en = next(m for m in disponibles if m["from"] == "es" and m["to"] == "en")
    comprueba(len(disponibles) == 8 and predeterminados == {("en", "es"), ("es", "en")}
              and not es_en.get("risk_note"),
              "es→en permanece seleccionable y predeterminado sin aviso obsoleto de calidad")
    comprueba(len(datos["license_unconfirmed"]) == 10, "el catálogo separa los diez modelos sin licencia declarada")
    comprueba(instalador.VERSIONES_MOTOR == T.VERSIONES_MOTOR,
              "el preflight valida las mismas versiones fijadas del motor que el instalador")
    comprueba(instalador._codigo_para_cli("es") == "es-MX"
              and instalador._codigo_para_cli("fr") == "fr-FR"
              and instalador._codigo_para_cli("en") == "en",
              "el instalador convierte idiomas base en códigos regionales aceptados por la CLI")
    salida_ui = io.StringIO()
    with contextlib.redirect_stdout(salida_ui), patch("builtins.input", return_value=""):
        seleccion = instalador._elige_modelos(datos)
    pares_seleccionados = {(m["from"], m["to"]) for m in seleccion}
    comprueba(pares_seleccionados == {("en", "es"), ("es", "en")},
              "inglés→español y español→inglés quedan preseleccionados como pares base")
    comprueba("ESTADO" in salida_ui.getvalue() and "Seleccionados (2 ·" in salida_ui.getvalue()
              and "MODELO CON AVISO" not in salida_ui.getvalue()
              and "LICENCIAS.md" in salida_ui.getvalue(),
              "el selector muestra selección, tamaño y licencias sin el aviso obsoleto")

    with tempfile.TemporaryDirectory(prefix="translator-risky-model-test-") as temporal:
        destino = Path(temporal) / "es_en"
        args = SimpleNamespace(desde="es-MX", idioma="en", modelo=str(destino), espejo="https://example.invalid")
        salida = io.StringIO()
        class DescargaFalsa:
            headers = {}
            def __init__(self): self.entregado = False
            def __enter__(self): return self
            def __exit__(self, *_): return False
            def read(self, _cantidad):
                if self.entregado:
                    return b""
                self.entregado = True
                return b"paquete de prueba"

        with patch.object(T, "dentro_del_venv", return_value=True), \
                patch.object(T, "tiene_librerias", return_value=True), \
                patch.object(T, "indice_argos", return_value=[]), \
                patch.object(T, "modelo_del_indice", return_value={"package_version": "1.9", "links": []}), \
                patch.object(T, "enlaces_del_modelo", return_value=["https://example.invalid/model.argosmodel"]), \
                patch.object(T.urllib.request, "urlopen", return_value=DescargaFalsa()), \
                patch.object(T, "extraer_modelo_seguro", side_effect=ValueError("fallo estructural simulado")) as extraer, \
                contextlib.redirect_stdout(salida):
            resultado = T.instalar(args)
        comprueba(resultado != 0 and "aviso sobre es → en" not in salida.getvalue()
                  and "no pasó la validación del modelo" in salida.getvalue() and extraer.called,
                  "la instalación de es→en no emite avisos obsoletos pero reporta un fallo estructural real")

    with tempfile.TemporaryDirectory(prefix="translator-preflight-test-") as temporal:
        base = Path(temporal)
        destino = base / "utilities" / "translator"
        launcher_dir = base / "bin"
        with patch.object(instalador, "_directorio_launcher", return_value=launcher_dir), \
                patch.object(instalador, "_perfil_shell", return_value=base / ".profile"), \
                patch.object(instalador, "_motor_listo", return_value=True), \
                patch.object(instalador, "_prepara_ca", return_value=(True, "CA de prueba")), \
                patch.object(instalador, "_sondea_https", return_value=(True, "HTTP 200")):
            correctos, errores = instalador.revisar_requisitos(destino, "translator-preflight", [datos["models"][0]])
        if (3, 11) <= sys.version_info[:2] <= (3, 13):
            comprueba(not errores and any("Fuente HTTPS" in nota for nota in correctos) and not destino.exists(),
                      "el preflight verifica requisitos y fuentes sin crear la instalación")
        else:
            comprueba(any("Python 3.11–3.13" in error for error in errores) and not destino.exists(),
                      "el preflight rechaza instalar el motor en un Python no soportado sin crear archivos")

        with patch.object(instalador, "_directorio_launcher", return_value=launcher_dir), \
                patch.object(instalador, "_perfil_shell", return_value=base / ".profile"), \
                patch.object(instalador, "_motor_listo", return_value=True), \
                patch.object(instalador, "_prepara_ca", return_value=(True, "CA de prueba")), \
                patch.object(instalador, "_sondea_https", return_value=(False, "DNS no disponible")):
            _, errores = instalador.revisar_requisitos(destino, "translator-preflight", [datos["models"][0]])
        comprueba(any("No se puede acceder por HTTPS" in error for error in errores) and not destino.exists(),
                  "el preflight bloquea antes de copiar archivos si no hay fuentes HTTPS")
    rechaza = T.instalar(SimpleNamespace(desde="de", idioma="en", modelo=None))
    comprueba(rechaza == 1, "un par sin licencia declarada se bloquea antes de instalar")

    compile(instalador._contenido_launcher(Path("/tmp/translator-test/translate.py")),
            "launcher-de-prueba", "exec")
    with tempfile.TemporaryDirectory(prefix="translator-install-test-") as temporal:
        base = Path(temporal)
        fuente = base / "fuente"
        fuente.mkdir()
        (fuente / "translate.py").write_text("print('app')", encoding="utf-8")
        (fuente / ".env").write_text("TOKEN=privado", encoding="utf-8")
        (fuente / "CONTINUIDAD_TECNICA.md").write_text("privado", encoding="utf-8")
        (fuente / "notas.txt").write_text("dato privado", encoding="utf-8")
        (fuente / ".git").mkdir()
        (fuente / ".git" / "config").write_text("remote privado", encoding="utf-8")
        (fuente / "modelo").mkdir()
        (fuente / "modelo" / "indice.json").write_text("[]", encoding="utf-8")
        (fuente / "modelo" / "catalogo.json").write_text("{}", encoding="utf-8")
        (fuente / "modelo" / "LICENCIAS.md").write_text("licencias", encoding="utf-8")
        (fuente / "modelo" / "en_es").mkdir()
        (fuente / "modelo" / "en_es" / "weights.bin").write_bytes(b"model")
        destino = base / "instalacion"
        with patch.object(instalador, "RAIZ", fuente):
            instalador._copia_aplicacion(destino)
        comprueba((destino / "translate.py").is_file() and (destino / "modelo" / "catalogo.json").is_file()
                  and (destino / "modelo" / "LICENCIAS.md").is_file(),
                  "la copia de instalación conserva código, catálogos y licencias")
        comprueba(not (destino / ".env").exists() and not (destino / "notas.txt").exists()
                  and not (destino / ".git").exists() and not (destino / "CONTINUIDAD_TECNICA.md").exists()
                  and not (destino / "modelo" / "en_es").exists(),
                  "la instalación excluye claves, datos locales, Git y modelos previos")
        (destino / "documento-personal.md").write_text("conservar", encoding="utf-8")
        (destino / "modelo" / "en_es" / "model").mkdir(parents=True)
        (destino / "modelo" / "en_es" / "sentencepiece.model").write_bytes(b"modelo instalado")
        (fuente / "translate.py").write_text("print('app actualizada')", encoding="utf-8")
        (fuente / "tokenizacion.py").write_text("# nuevo", encoding="utf-8")
        with patch.object(instalador, "RAIZ", fuente), contextlib.redirect_stdout(io.StringIO()):
            instalador._copia_aplicacion(destino)
        marca = json.loads((destino / ".translator-install.json").read_text(encoding="utf-8"))
        comprueba("app actualizada" in (destino / "translate.py").read_text(encoding="utf-8")
                  and (destino / "tokenizacion.py").is_file()
                  and (destino / "documento-personal.md").is_file()
                  and (destino / "modelo" / "en_es" / "sentencepiece.model").is_file()
                  and "tokenizacion.py" in marca["managed_files"],
                  "la actualización sincroniza código y conserva documentos/modelos instalados")

    with tempfile.TemporaryDirectory(prefix="translator-uninstall-test-") as temporal:
        base = Path(temporal)
        destino = base / "utilities" / "translator"
        destino.mkdir(parents=True)
        (destino / "translate.py").write_text("print('app')", encoding="utf-8")
        (destino / "documento-personal.md").write_text("preservar", encoding="utf-8")
        (destino / "__pycache__").mkdir()
        (destino / "__pycache__" / "translate.cpython-311.pyc").write_bytes(b"bytecode")
        (destino / "modelo" / "en_es" / "model").mkdir(parents=True)
        (destino / "modelo" / "en_es" / "sentencepiece.model").write_bytes(b"model")
        (destino / "modelo" / "en_es" / ".translator-model.json").write_text(json.dumps(["sentencepiece.model"]), encoding="utf-8")
        (destino / "modelo" / "en_es" / "model" / "model.bin").write_bytes(b"weights")
        (destino / "modelo" / "en_es" / ".translator-model.json").write_text(json.dumps(["sentencepiece.model", "model/model.bin"]), encoding="utf-8")
        perfil = base / ".zprofile"
        perfil.write_text("export PATH=/usr/bin:$PATH\n" + instalador.MARCADOR_PATH
                          + '\nexport PATH="$HOME/.local/bin:$PATH"\n' + instalador.FIN_PATH + "\n",
                          encoding="utf-8")
        launcher_dir = base / ".local" / "bin"
        launcher_dir.mkdir(parents=True)
        launcher = launcher_dir / "translate"
        launcher.write_text(instalador._contenido_launcher(destino / "translate.py"), encoding="utf-8")
        (destino / ".translator-install.json").write_text(json.dumps({
            "version": 1, "source": "translator-project", "command": "translate",
            "path_profile": str(perfil), "managed_files": ["translate.py"]
        }), encoding="utf-8")
        datos_instalacion = {"version": 1, "source": "translator-project", "command": "translate",
                             "path_profile": str(perfil), "managed_files": ["translate.py"]}
        with patch.object(Path, "home", return_value=base), \
                patch.object(instalador, "_terminal_interactiva", return_value=True), \
                patch.object(instalador, "_directorio_launcher", return_value=launcher_dir), \
                                patch.dict("os.environ", {"TRADUCOR_CACHE": str(base / "cache-vacía")}), \
                patch("builtins.input", side_effect=["1", "s"]), contextlib.redirect_stdout(io.StringIO()):
            codigo = instalador.desinstalar()
        comprueba(codigo == 0 and destino.is_dir() and not (destino / "translate.py").exists()
                  and (destino / "documento-personal.md").is_file()
                  and not (destino / "modelo" / "en_es").exists() and not launcher.exists()
                  and not (destino / "__pycache__").exists(),
                  "la desinstalación quita app/modelos/bytecode y conserva datos personales")
        comprueba(instalador.MARCADOR_PATH not in perfil.read_text(encoding="utf-8"),
                  "la desinstalación limpia el bloque PATH administrado")

    with tempfile.TemporaryDirectory(prefix="translator-uninstall-unsafe-") as temporal:
        base = Path(temporal)
        ajena = base / "carpeta-ajena"
        ajena.mkdir()
        (ajena / "datos.txt").write_text("preservar", encoding="utf-8")
        with patch.object(Path, "home", return_value=base), \
                patch.object(instalador, "_terminal_interactiva", return_value=True), \
                patch.object(instalador, "_instalaciones_encontradas", return_value=[]), \
                contextlib.redirect_stderr(io.StringIO()):
            codigo = instalador.desinstalar()
        comprueba(codigo == 0 and (ajena / "datos.txt").is_file(),
                  "la desinstalación sin copias detectadas termina sin tocar carpetas ajenas")

    with tempfile.TemporaryDirectory(prefix="translator-uninstall-symlink-") as temporal:
        base = Path(temporal)
        destino = base / "instalacion"
        destino.mkdir()
        fuera = base / "datos-fuera"
        fuera.mkdir()
        (fuera / "catalogo.json").write_text("preservar", encoding="utf-8")
        (destino / "modelo").symlink_to(fuera, target_is_directory=True)
        _, preservados = instalador._quita_archivos_gestionados(
            destino, {"managed_files": ["modelo/catalogo.json"]})
        comprueba(preservados > 0 and (fuera / "catalogo.json").is_file(),
                  "la desinstalación no sigue enlaces simbólicos fuera de la aplicación")


def prueba_reinstalacion() -> None:
    """Reproduce una desinstalación que conserva un modelo anterior y archivos no administrados."""
    print("Reinstalación segura sobre restos de una instalación anterior")
    import contextlib
    import io
    import tempfile
    from unittest.mock import patch
    import instalador as I

    with tempfile.TemporaryDirectory(prefix="translator-reinstall-") as temporal:
        base = Path(temporal)
        destino = base / "utilities" / "translator"
        binarios = base / ".local" / "bin"
        binarios.mkdir(parents=True)
        restos = {
            ".github/workflows/legacy.yml": b"legacy",
            ".gitignore": b"legacy",
            "CONTINUIDAD_TECNICA.md": b"privado",
            "docs/nota.txt": b"preservar",
            "pruebas/nota.txt": b"preservar",
            "modelo/en_es/sentencepiece.model": b"tokenizador",
            "modelo/en_es/model/model.bin": b"pesos",
            "modelo/en_es/metadata.json": b'{"from_code":"en","to_code":"es"}',
        }
        for nombre, contenido in restos.items():
            archivo = destino / nombre
            archivo.parent.mkdir(parents=True, exist_ok=True)
            archivo.write_bytes(contenido)
        modelos = [m for m in I.catalogo()["models"] if m.get("default")]

        with patch.object(Path, "home", return_value=base), \
                patch.object(I, "_motor_listo", return_value=True), \
                patch.object(I, "_prepara_ca", return_value=(True, "CA de prueba")), \
                patch.object(I, "_sondea_https", return_value=(True, "HTTP 200")):
            correctos, errores = I.revisar_requisitos(destino, "translate", modelos)
            if (3, 11) <= sys.version_info[:2] <= (3, 13):
                comprueba(not errores and I._requiere_reutilizacion(destino)
                          and not I._instalaciones_encontradas()
                          and not (destino / ".translator-install.json").exists()
                          and I._descarga_estimada(destino, modelos) == next(m["size_bytes"] for m in modelos if m["from"] == "es")
                          and not any("Fuente HTTPS para en→es" in nota for nota in correctos)
                          and any("Fuente HTTPS para es→en" in nota for nota in correctos),
                          "el preflight permite reutilizar restos sin registrar ni descargar el modelo existente")
            try:
                I._copia_aplicacion(destino)
            except ValueError:
                bloqueado = True
            else:
                bloqueado = False
            comprueba(bloqueado and not (destino / "translate.py").exists(),
                      "la copia no reutiliza una carpeta con datos previos sin autorización")

            for respuesta, esperado in (("", False), ("n", False), ("s", True)):
                salida = io.StringIO()
                with contextlib.redirect_stdout(salida), \
                        patch.object(sys.stdin, "isatty", return_value=True), \
                        patch.object(salida, "isatty", return_value=True), \
                        patch.dict("os.environ", {"TERM": "dumb"}), \
                        patch.object(I, "_elige_carpeta", return_value=destino), \
                        patch.object(I, "_elige_comando", return_value="translate"), \
                        patch.object(I, "_elige_modelos", return_value=modelos), \
                        patch.object(I, "revisar_requisitos", return_value=([], [])), \
                        patch.object(I, "_sesion_visual", side_effect=lambda _: contextlib.nullcontext()), \
                        patch.object(I, "_instala_configuracion", return_value=0) as instalar, \
                        patch("builtins.input", return_value=respuesta):
                    codigo = I.ejecutar()
                comprueba(codigo == 0 and instalar.called == esperado
                          and "REUTILIZAR CARPETA EXISTENTE" in salida.getvalue()
                          and (not esperado or instalar.call_args.kwargs["permitir_reutilizar"]),
                          f"modo texto: reutilización con respuesta {respuesta!r} respeta el consentimiento")

            with contextlib.redirect_stdout(io.StringIO()), \
                    patch.object(I, "_agrega_path", return_value=False), \
                    patch.object(I.subprocess, "run", return_value=__import__("types").SimpleNamespace(returncode=0)):
                codigo = I._instala_configuracion(destino, "translate", modelos, permitir_reutilizar=True)
            datos = I._valida_instalacion(destino)
            comprueba(codigo == 0 and datos is not None
                      and all((destino / nombre).read_bytes() == contenido for nombre, contenido in restos.items())
                      and not set(restos).intersection(datos["managed_files"])
                      and len(I._instalaciones_encontradas()) == 1,
                      "reinstala y registra solo los archivos nuevos, preservando byte a byte los restos")
            with patch.object(I, "_terminal_interactiva", return_value=True), \
                    patch.dict("os.environ", {"TERM": "dumb", "TRADUCOR_CACHE": str(base / "cache")}), \
                    patch("builtins.input", side_effect=["1", "s"]), contextlib.redirect_stdout(io.StringIO()):
                codigo = I.desinstalar()
            comprueba(codigo == 0 and I._requiere_reutilizacion(destino)
                      and not I._instalaciones_encontradas()
                      and all((destino / nombre).read_bytes() == contenido for nombre, contenido in restos.items()),
                      "una desinstalación posterior conserva todos los restos y permite volver a instalar")

            for nombre in ("translate.py", "modelo/catalogo.json", ".translator-install.json"):
                conflicto = destino / nombre
                conflicto.write_bytes(b"ajeno")
                try:
                    I._copia_aplicacion(destino, permitir_reutilizar=True)
                except ValueError:
                    bloqueado = True
                else:
                    bloqueado = False
                comprueba(bloqueado and conflicto.read_bytes() == b"ajeno",
                          f"ni el consentimiento permite sobrescribir {nombre} ajeno")
                conflicto.unlink()
            fuera = base / "fuera"
            fuera.write_bytes(b"ajeno")
            enlace = destino / "README.md"
            enlace.symlink_to(fuera)
            try:
                I._copia_aplicacion(destino, permitir_reutilizar=True)
            except ValueError:
                bloqueado = True
            else:
                bloqueado = False
            comprueba(bloqueado and enlace.is_symlink() and fuera.read_bytes() == b"ajeno",
                      "la reutilización no sigue enlaces de archivos del programa")


def prueba_certificados() -> None:
    print("5) certificados HTTPS")
    import os
    import tempfile
    from types import SimpleNamespace
    from unittest.mock import patch

    with tempfile.TemporaryDirectory(prefix="translator-ca-test-") as temporal:
        bundle = Path(temporal) / "cacert.pem"
        bundle.write_text("certificados de prueba", encoding="utf-8")
        certifi_falso = SimpleNamespace(where=lambda: str(bundle))
        sin_rutas = SimpleNamespace(cafile=None, openssl_cafile=None, capath=None, openssl_capath=None)
        with patch.dict(os.environ, {"SSL_CERT_FILE": "", "SSL_CERT_DIR": ""}), \
                patch.dict(sys.modules, {"certifi": certifi_falso}), \
                patch.object(T.ssl, "get_default_verify_paths", return_value=sin_rutas):
            elegido = T.preparar_certificados()
            comprueba(elegido == str(bundle) and os.environ["SSL_CERT_FILE"] == str(bundle),
                      "usa certifi como respaldo cuando Python carece de almacén de certificados")


def prueba_desinstalador() -> None:
    print("4) descubrimiento y desinstalación aislados")
    import contextlib
    import io
    import tempfile
    from unittest.mock import patch
    import instalador

    def prepara(base: Path, nombres: tuple[str, ...]) -> tuple[Path, dict[str, Path]]:
        binarios = base / ".local" / "bin"
        binarios.mkdir(parents=True)
        perfil = base / ".zprofile"
        perfil.write_text("export PATH=/usr/bin:$PATH\n" + instalador.MARCADOR_PATH
                          + '\nexport PATH="$HOME/.local/bin:$PATH"\n' + instalador.FIN_PATH
                          + "\nexport PATH=/otro/bin:$PATH\n", encoding="utf-8")
        cache = base / "cache"
        motor = cache / "motor-venv"
        motor.mkdir(parents=True)
        (motor / "pyvenv.cfg").write_text("test", encoding="utf-8")
        (motor / ".translator-engine").write_text("translator-project engine v1\n", encoding="utf-8")
        destinos = {}
        for nombre in nombres:
            destino = base / "instalaciones" / nombre
            destino.mkdir(parents=True)
            (destino / "translate.py").write_text("# programa", encoding="utf-8")
            (destino / "archivo-ajeno.txt").write_text("preservar", encoding="utf-8")
            (destino / "modelo" / "en_es" / "model").mkdir(parents=True)
            (destino / "modelo" / "en_es" / "sentencepiece.model").write_text("modelo", encoding="utf-8")
            datos = {"version": 1, "source": "translator-project", "command": nombre,
                     "path_profile": str(perfil), "managed_files": ["translate.py"]}
            (destino / ".translator-install.json").write_text(json.dumps(datos), encoding="utf-8")
            (binarios / nombre).write_text(instalador._contenido_launcher(destino / "translate.py"),
                                           encoding="utf-8")
            destinos[nombre] = destino
        (binarios / "translate-ajeno").write_text(
            "#!/usr/bin/env python3\n# Translator Project launcher\nprint('ajeno')\n", encoding="utf-8")
        (binarios / "comando-binario-ajeno").write_bytes(b"\x7fELF\x00\x01\x02")
        return binarios, destinos

    with tempfile.TemporaryDirectory(prefix="translator-discovery-") as temporal:
        base = Path(temporal)
        binarios, destinos = prepara(base, ("uno", "dos"))
        ambigua = base / "instalaciones" / "ambigua"
        ambigua.mkdir()
        (ambigua / "translate.py").write_text("# no administrada", encoding="utf-8")
        (ambigua / ".translator-install.json").write_text(
            json.dumps({"source": "translator-project", "version": 1, "managed_files": ["../afuera"]}),
            encoding="utf-8")
        with patch.object(instalador, "_directorio_launcher", return_value=binarios):
            halladas = instalador._instalaciones_encontradas()
        comprueba({ruta for ruta, _ in halladas} == {ruta.resolve() for ruta in destinos.values()},
                  "descubre una o varias copias solo con lanzador exacto, marcador e inventario seguro")
        comprueba(instalador._valida_instalacion(ambigua) is None,
                  "rechaza marcadores con rutas fuera de la instalación")
        comprueba(instalador._script_desde_launcher("\x7fELF\x00\x01\x02") is None,
                  "ignora archivos binarios ajenos durante el barrido de lanzadores")

    with tempfile.TemporaryDirectory(prefix="translator-uninstall-one-") as temporal:
        base = Path(temporal)
        binarios, destinos = prepara(base, ("uno",))
        with patch.object(Path, "home", return_value=base), \
                patch.object(instalador, "_terminal_interactiva", return_value=True), \
                patch.object(instalador, "_directorio_launcher", return_value=binarios), \
                patch.dict("os.environ", {"TRADUCOR_CACHE": str(base / "cache")}), \
                patch("builtins.input", side_effect=["1", "n", "s"]), \
                contextlib.redirect_stdout(io.StringIO()):
            codigo = instalador.desinstalar()
        perfil = base / ".zprofile"
        comprueba(codigo == 0 and not (destinos["uno"] / "translate.py").exists()
                  and (destinos["uno"] / "archivo-ajeno.txt").is_file()
                  and (base / "cache" / "motor-venv").is_dir(),
                  "la opción individual quita archivos propios, conserva archivos ajenos y permite conservar caché")
        comprueba("/usr/bin" in perfil.read_text() and "/otro/bin" in perfil.read_text()
                  and instalador.MARCADOR_PATH not in perfil.read_text(),
                  "al quitar la última copia limpia solo el bloque PATH identificado")

    with tempfile.TemporaryDirectory(prefix="translator-uninstall-all-") as temporal:
        base = Path(temporal)
        binarios, destinos = prepara(base, ("uno", "dos"))
        with patch.object(Path, "home", return_value=base), \
                patch.object(instalador, "_terminal_interactiva", return_value=True), \
                patch.object(instalador, "_directorio_launcher", return_value=binarios), \
                patch.dict("os.environ", {"TRADUCOR_CACHE": str(base / "cache")}), \
                patch("builtins.input", side_effect=["a", "s", "s"]), \
                contextlib.redirect_stdout(io.StringIO()):
            codigo = instalador.desinstalar()
        comprueba(codigo == 0 and all(not (destino / "translate.py").exists() for destino in destinos.values())
                  and not (base / "cache" / "motor-venv").exists()
                  and (base / "cache").is_dir(),
                  "‘todas’ confirma S/N, quita ambas copias y limita el borrado a motor-venv")

    with tempfile.TemporaryDirectory(prefix="translator-uninstall-remaining-") as temporal:
        base = Path(temporal)
        binarios, destinos = prepara(base, ("uno", "dos"))
        with patch.object(Path, "home", return_value=base), \
                patch.object(instalador, "_terminal_interactiva", return_value=True), \
                patch.object(instalador, "_directorio_launcher", return_value=binarios), \
                patch.dict("os.environ", {"TRADUCOR_CACHE": str(base / "cache")}), \
                patch("builtins.input", side_effect=["1", "s"]), \
                contextlib.redirect_stdout(io.StringIO()):
            codigo = instalador.desinstalar()
        restantes = sum((destino / "translate.py").is_file() for destino in destinos.values())
        comprueba(codigo == 0 and restantes == 1
                  and (base / "cache" / "motor-venv").is_dir(),
                  "con otra instalación activa no ofrece ni borra el entorno compartido")

    salida = io.StringIO()
    with patch.dict("os.environ", {"TERM": "dumb"}), contextlib.redirect_stdout(salida):
        instalador._titulo("Prueba", "sin color")
    comprueba("\033[" not in salida.getvalue() and "TRANSLATOR PROJECT" in salida.getvalue(),
              "la cabecera compartida conserva texto legible sin ANSI")

    for seleccion, respuesta, cache_presente, descripcion in (
            ("q", None, True, "cancelar en el selector no modifica nada"),
            ("1", "n", True, "la confirmación N cancela toda modificación")):
        with tempfile.TemporaryDirectory(prefix="translator-uninstall-cancel-") as temporal:
            base = Path(temporal)
            binarios, destinos = prepara(base, ("uno",))
            respuestas = [seleccion] if respuesta is None else [seleccion, "s", respuesta]
            with patch.object(Path, "home", return_value=base), \
                patch.object(instalador, "_terminal_interactiva", return_value=True), \
                    patch.object(instalador, "_directorio_launcher", return_value=binarios), \
                    patch.dict("os.environ", {"TRADUCOR_CACHE": str(base / "cache")}), \
                    patch("builtins.input", side_effect=respuestas), \
                    contextlib.redirect_stdout(io.StringIO()):
                codigo = instalador.desinstalar()
            comprueba(codigo == 0 and (destinos["uno"] / "translate.py").is_file()
                      and (base / "cache" / "motor-venv").exists() == cache_presente,
                      descripcion)


def prueba_cli_inicial() -> None:
    print("5) orientación inicial y ayuda")
    import contextlib
    import io
    from unittest.mock import patch

    salida = io.StringIO()
    with patch.object(sys, "argv", ["translate"]), patch.object(T, "preparar_certificados", return_value=None), \
            patch.object(T, "reejecutar_en_el_motor"), contextlib.redirect_stdout(salida):
        T.main()
    texto = salida.getvalue()
    comprueba("Uso: translate" in texto and "translate --help" in texto
              and "usage:" not in texto.lower() and "error:" not in texto.lower(),
              "translate sin argumentos imprime orientación breve sin error de argparse")
    salida = io.StringIO()
    with patch.object(sys, "argv", ["translate", "--help"]), \
            patch.object(T, "preparar_certificados", return_value=None), \
            patch.object(T, "reejecutar_en_el_motor"), contextlib.redirect_stdout(salida):
        try:
            T.main()
        except SystemExit as error:
            comprueba(error.code == 0, "translate --help termina correctamente")
    comprueba("no incluye ni opera un servidor" in salida.getvalue()
              and "URL" in salida.getvalue() and "--estado" in salida.getvalue(),
              "la ayuda explica la URL de una instancia LibreTranslate y cómo revisar su configuración")
    disponible, nota = T.Motor("libre", "es-MX", servidor=None).disponible()
    comprueba(not disponible and nota == "falta --servidor",
              "el estado del motor LibreTranslate identifica que falta --servidor")


def prueba_tui_curses() -> None:
    print("6) navegación de pantalla completa")
    import curses
    import instalador
    from unittest.mock import patch

    class TerminalFalso:
        def __init__(self):
            self.teclas = iter(["\n", "\n", curses.KEY_DOWN, " ", "\x1b", "\n", "\n",
                                "\x1b", "\n", "\n"])
            self.texto = []
            self.atributos = []
            self.fondo = None

        def keypad(self, _valor): pass
        def bkgd(self, caracter, atributo): self.fondo = (caracter, atributo)
        def clear(self): pass
        def erase(self): pass
        def refresh(self): pass
        def move(self, _fila, _columna): pass
        def getmaxyx(self): return 24, 90
        def addnstr(self, _fila, _columna, texto, _maximo, atributo):
            self.texto.append(texto)
            self.atributos.append(atributo)
        def get_wch(self): return next(self.teclas)

    datos = {"models": [
        {"from": "en", "to": "es", "license": "CC0/MIT", "size_bytes": 80, "default": True},
        {"from": "fr", "to": "en", "license": "CC0/MIT", "size_bytes": 60},
        {"from": "es", "to": "en", "license": "CC-BY-4.0", "size_bytes": 280,
         "version": "1.9", "default": True,
         "risk_note": "La validación estructural local no confirmó este paquete. Hay reportes públicos de traducciones defectuosas. Si lo instalas, verifica los resultados antes de usarlos."},
    ], "license_unconfirmed": []}
    pantalla = TerminalFalso()
    pares_color = []
    naranja_esperado = 208 if getattr(curses, "COLORS", 0) >= 256 else curses.COLOR_YELLOW
    with patch.object(curses, "curs_set", return_value=None), \
            patch.object(curses, "start_color", return_value=None), \
            patch.object(curses, "has_colors", return_value=True), \
            patch.object(curses, "init_pair", side_effect=lambda *args: pares_color.append(args)), \
            patch.object(curses, "color_pair", side_effect=lambda par: par << 8):
        destino, comando, modelos = instalador._asistente_curses(pantalla, datos)
    comprueba(comando == "translate" and [m["from"] for m in modelos] == ["en", "fr", "es"]
              and destino.name == "translator", "la TUI mantiene la selección al navegar hacia atrás")
    comprueba(any("⚠ MODELO CON AVISO: español → inglés (es→en), v1.9" in linea
                  for linea in pantalla.texto)
              and any("reportes públicos de" in linea for linea in pantalla.texto)
              and any("traducciones defectuosas" in linea for linea in pantalla.texto),
              "el aviso identifica el modelo y explica el riesgo en texto separado")
    comprueba(pantalla.fondo is not None and pantalla.fondo[0] == " "
              and any(par[0] == 4 and par[1] == naranja_esperado and par[2] == curses.COLOR_BLACK
                      for par in pares_color)
              and any(attr & (4 << 8) for attr in pantalla.atributos)
              and any("Aplicación:" in linea and not (attr & (4 << 8))
                      for linea, attr in zip(pantalla.texto, pantalla.atributos)),
              "solo el encabezado de riesgo usa naranja; el resumen normal conserva contraste")
    comprueba(sum(linea.startswith("⚠ MODELO CON AVISO") for linea in pantalla.texto) >= 3,
              "Esc en Modelos y Resumen vuelve a la pantalla anterior")
    comprueba(instalador._pasos_instalador(100) == [
        "1/5 UBICACIÓN", "2/5 COMANDO", "3/5 MODELOS", "4/5 RESUMEN", "5/5 VALIDACIÓN"
    ] and instalador._pasos_instalador(60) == [
        "1/5 UBIC.", "2/5 CMD.", "3/5 MOD.", "4/5 RES.", "5/5 REV."
    ], "la barra anuncia cinco pasos desde el inicio y se compacta en terminales estrechas")
    comprueba(any("1/5 UBICACIÓN" in linea for linea in pantalla.texto)
              and any("5/5 VALIDACIÓN" in linea for linea in pantalla.texto),
              "la barra superior del asistente muestra también la validación final")

    reconfiguracion = TerminalFalso()
    reconfiguracion.teclas = iter(["\n"])
    with patch.object(curses, "curs_set", return_value=None), \
            patch.object(curses, "start_color", return_value=None), \
            patch.object(curses, "has_colors", return_value=True), \
            patch.object(curses, "init_pair", return_value=None), \
            patch.object(curses, "color_pair", side_effect=lambda par: par << 8):
        destino_revisado, comando_revisado, modelos_revisados = instalador._asistente_curses(
            reconfiguracion, datos, (destino, comando, modelos))
    comprueba(destino_revisado == destino and comando_revisado == comando
              and [m["from"] for m in modelos_revisados] == [m["from"] for m in modelos],
              "al volver desde el paso 5, la configuración previa se conserva para editarse")

    revision = TerminalFalso()
    revision.teclas = iter(["\x1b"])
    with patch.object(curses, "curs_set", return_value=None), \
            patch.object(curses, "start_color", return_value=None), \
            patch.object(curses, "has_colors", return_value=True), \
            patch.object(curses, "init_pair", return_value=None), \
            patch.object(curses, "color_pair", side_effect=lambda par: par << 8):
        accion = instalador._pantalla_preinstalacion_curses(
            revision, destino, comando, modelos,
            ["Plataforma y permisos correctos", "Fuente HTTPS disponible"], [])
    comprueba(accion == "volver" and any("REVISIÓN FINAL" in linea for linea in revision.texto)
              and any("5/5 VALIDACIÓN" in linea for linea in revision.texto)
              and any("1/5 UBICACIÓN" in linea for linea in revision.texto)
              and any("4/5 RESUMEN" in linea for linea in revision.texto)
              and not any("6/6" in linea for linea in revision.texto),
              "la revisión final se muestra como paso 5 de 5; Esc regresa a la configuración")

    confirma = TerminalFalso()
    confirma.teclas = iter(["\n"])
    with patch.object(curses, "curs_set", return_value=None), \
            patch.object(curses, "start_color", return_value=None), \
            patch.object(curses, "has_colors", return_value=True), \
            patch.object(curses, "init_pair", return_value=None), \
            patch.object(curses, "color_pair", side_effect=lambda par: par << 8):
        accion = instalador._pantalla_preinstalacion_curses(
            confirma, destino, comando, modelos,
            ["Plataforma y permisos correctos", "Fuente HTTPS disponible"], [])
    comprueba(accion == "instalar", "Enter en la revisión final inicia la instalación sin una pantalla 6 redundante")

    terminal_angosta = TerminalFalso()
    terminal_angosta.getmaxyx = lambda: (18, 60)
    terminal_angosta.teclas = iter([curses.KEY_NPAGE, "\n"])
    with patch.object(curses, "curs_set", return_value=None), \
            patch.object(curses, "start_color", return_value=None), \
            patch.object(curses, "has_colors", return_value=False), \
            patch.object(curses, "init_pair", side_effect=AssertionError("no debe inicializar colores")), \
            patch.object(curses, "color_pair", side_effect=AssertionError("no debe pedir pares de color")):
        continua = instalador._pantalla_preinstalacion_curses(
            terminal_angosta, destino, comando, modelos,
            [f"Comprobación {indice}: correcta" for indice in range(1, 9)], [])
    comprueba(continua == "instalar" and any("Detalles" in linea for linea in terminal_angosta.texto)
              and terminal_angosta.fondo is None,
              "la TUI sin color permite revisar resúmenes largos en terminales pequeñas")


    for teclas, esperado in ((["\n"], "instalar"),
                              ([curses.KEY_DOWN, curses.KEY_DOWN, "\n"], "cancelar"),
                              ([curses.KEY_DOWN, "\n"], "volver"), (["\x1b"], "volver")):
        pantalla = TerminalFalso()
        pantalla.teclas = iter(teclas)
        with patch.object(curses, "curs_set"), patch.object(curses, "start_color"), \
                patch.object(curses, "has_colors", return_value=False):
            accion = instalador._pantalla_preinstalacion_curses(
                pantalla, destino, comando, modelos, ["Permisos correctos"], [], reutilizar=True)
        comprueba(accion == esperado and any("REUTILIZAR CARPETA EXISTENTE" in linea for linea in pantalla.texto)
                  and any("❯ Reutilizar carpeta e instalar" in linea for linea in pantalla.texto)
                  and any("Volver al resumen" in linea for linea in pantalla.texto)
                  and any("Cancelar instalación" in linea for linea in pantalla.texto),
                  f"reutilización TUI: {teclas!r} da la acción {esperado}")

    pantalla = TerminalFalso()
    # 4 pasos de configuración, regreso desde validación, resumen y confirmación explícita.
    pantalla.teclas = iter(["\n"] * 4 + ["\x1b", "\n", "\n"])
    with patch.object(curses, "curs_set"), patch.object(curses, "start_color"), \
            patch.object(curses, "has_colors", return_value=False), \
            patch.object(instalador, "revisar_requisitos", return_value=(["Permisos correctos"], [])) as revisar, \
            patch.object(instalador, "_requiere_reutilizacion", return_value=True), \
            patch.object(instalador, "_ruta_escribible", return_value=False):
        configuracion, codigo, reutilizar, agregar_path = instalador._flujo_curses(pantalla, instalador.catalogo())
    comprueba(codigo == 0 and reutilizar and revisar.call_count == 2
              and [(m["from"], m["to"]) for m in configuracion[2]] == [("en", "es"), ("es", "en")]
              and not any("MODELO CON AVISO" in linea for linea in pantalla.texto),
              "el flujo completo vuelve de validación sin perder los pares base ni mostrar advertencias obsoletas")


    bloque = TerminalFalso()
    bloque.teclas = iter(["\n"])
    with patch.object(curses, "curs_set"), patch.object(curses, "start_color"), \
            patch.object(curses, "has_colors", return_value=False):
        accion = instalador._pantalla_preinstalacion_curses(
            bloque, destino, comando, modelos, [], ["Colisión con un archivo ajeno"])
    comprueba(accion == "volver" and not any("❯ Instalar" in linea for linea in bloque.texto),
              "con requisitos pendientes el menú no ofrece instalar")

    # Selector de desinstalación completo, sin ejecutar ningún borrado.
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory(prefix="translator-menu-") as temporal:
        base = Path(temporal)
        halladas = [(base / "uno", {"command": "traducir"}), (base / "dos", {"command": "translate"})]
        for teclas, esperado, borrar in [
            (["\n", curses.KEY_UP, "\n"], [halladas[0]], False),
            ([curses.KEY_DOWN, curses.KEY_DOWN, "\n", "\n", curses.KEY_UP, "\n"], halladas, False),
            ([curses.KEY_DOWN, curses.KEY_DOWN, "\n", curses.KEY_DOWN, "\n", curses.KEY_UP, "\n"], halladas, True),
            (["\n", "\n"], None, False),
            ([curses.KEY_UP, "\n"], None, False),
            (["\n", "\x1b", curses.KEY_UP, "\n"], None, False),
        ]:
            terminal = TerminalFalso()
            terminal.teclas = iter(teclas)
            with patch.object(curses, "curs_set"), patch.object(curses, "start_color"), \
                    patch.object(curses, "has_colors", return_value=False), \
                    patch.object(instalador, "_candidatos_launcher", return_value=[]), \
                    patch.object(instalador, "_cache_propio", return_value=True), \
                    patch.object(instalador, "_lee_registro", return_value=[]), \
                    patch.dict("os.environ", {"TRADUCOR_CACHE": str(base / "cache")}):
                plan = instalador._seleccion_desinstalacion_curses(terminal, halladas)
            comprueba((plan is None if esperado is None else
                       plan is not None and plan[0] == esperado and plan[2] == borrar)
                      and any("❯ " in linea for linea in terminal.texto),
                      f"desinstalador vertical: {teclas!r} respeta elección y consentimiento")
        terminal = TerminalFalso()
        terminal.teclas = iter(["\n", "\n"])
        with patch.object(curses, "curs_set"), patch.object(curses, "start_color"), \
                patch.object(curses, "has_colors", return_value=False), \
                patch.object(instalador, "_candidatos_launcher", return_value=[]), \
                patch.object(instalador, "_cache_propio", return_value=False), \
                patch.object(instalador, "_lee_registro", return_value=[]):
            plan = instalador._seleccion_desinstalacion_curses(terminal, halladas[:1])
        comprueba(plan is None and not any("Todas las instalaciones" in linea for linea in terminal.texto)
                  and any("❯ No, cancelar" in linea for linea in terminal.texto),
                  "una sola instalación no duplica Todas; confirmar por defecto cancela")
        terminal = TerminalFalso()
        terminal.teclas = iter(["\n"]*5 + [curses.KEY_UP, "\n"])
        with patch.object(curses, "curs_set"), patch.object(curses, "start_color"), \
                patch.object(curses, "has_colors", return_value=False), \
                patch.object(instalador, "_directorio_launcher", return_value=base/"bin"), \
                patch.object(instalador, "_perfil_shell", return_value=base/".profile"), \
                patch.object(instalador, "_ruta_escribible", return_value=True), \
                patch.object(instalador, "revisar_requisitos", return_value=([], [])), \
                patch.object(instalador, "_requiere_reutilizacion", return_value=False):
            config, codigo, reutilizar, agregar_path = instalador._flujo_curses(terminal, instalador.catalogo())
        comprueba(codigo == 0 and agregar_path and any("❯ No, conservar" in linea for linea in terminal.texto)
                  and any("❯ Sí, añadir al PATH" in linea for linea in terminal.texto),
                  "el PATH se decide también con flechas, antes de modificar archivos")


def prueba_salida_visual() -> None:
    import contextlib
    import io
    import os
    import instalador as I
    from unittest.mock import patch
    print("Salida visual ajustada al ancho")
    ruta = "/Users/pruebas/" + "ruta-muy-larga/"*12 + "archivo"
    url = "https://github.com/modelos/releases/download/" + "modelo-en_es.argosmodel"*8
    for ancho in (40, 60, 100):
        salida = io.StringIO()
        with patch.object(I.shutil, "get_terminal_size", return_value=os.terminal_size((ancho, 24))), \
                patch.object(I, "_FONDO_VISUAL", True), contextlib.redirect_stdout(I._SalidaAjustada(salida)):
            print(ruta)
            codigo = I._ejecuta_modelo([sys.executable, "-c", f"print({url!r})"], os.environ.copy())
        lineas = salida.getvalue().splitlines()
        comprueba(codigo == 0 and all(len(linea) <= ancho-2 for linea in lineas)
                  and "".join(linea.strip() for linea in lineas) == ruta+url,
                  f"rutas y salida del subproceso caben en {ancho} columnas sin perder caracteres")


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
    prueba_paquete_modelo()
    prueba_bpe_y_regresiones()
    prueba_catalogo_instalador()
    prueba_reinstalacion()
    prueba_desinstalador()
    prueba_cli_inicial()
    prueba_tui_curses()
    prueba_salida_visual()
    prueba_certificados()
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
