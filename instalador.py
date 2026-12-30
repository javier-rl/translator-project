"""Asistente de primera instalación de Translator Project (macOS y Linux)."""
from __future__ import annotations

import ast
from contextlib import contextmanager, redirect_stdout, redirect_stderr
import json
import os
import re
import shlex
import shutil
import ssl
import subprocess
import sys
import tempfile
import textwrap
import urllib.error
import urllib.request
from pathlib import Path

# Lista cerrada: nunca se distribuyen notas locales, secretos ni archivos no inventariados.
ARCHIVOS_APP = frozenset({"translate.py", "instalador.py", "motor_local.py", "tokenizacion.py",
                          "idiomas.py", "claves.py", "README.md", "LICENSE", "CHANGELOG.md",
                          "ARQUITECTURA.md", "CONTRIBUTING.md", "ROADMAP.md", "SECURITY.md",
                          "CODE_OF_CONDUCT.md", "modelo/indice.json", "modelo/catalogo.json",
                          "modelo/LICENCIAS.md"})

RAIZ = Path(__file__).resolve().parent
MARCADOR = "# Translator Project launcher"
_FONDO_VISUAL = False
MARCADOR_PATH = "# >>> translator-project PATH >>>"
FIN_PATH = "# <<< translator-project PATH <<<"
IDIOMAS_PREFERIDOS = {"es": "es-MX", "fr": "fr-FR", "it": "it-IT", "pt": "pt-BR"}
MAX_MODELO_DESCOMPRIMIDO = 1024 * 1024 * 1024
MI_B = 1024 * 1024
VERSIONES_MOTOR = {"ctranslate2": "4.9.5", "sentencepiece": "0.2.3", "sacremoses": "0.2.0"}


def catalogo() -> dict:
    return json.loads((RAIZ / "modelo" / "catalogo.json").read_text(encoding="utf-8"))


def _codigo_para_cli(codigo: str) -> str:
    """Convierte un código base del catálogo al código regional que acepta la CLI."""
    import idiomas
    preferido = IDIOMAS_PREFERIDOS.get(codigo, codigo)
    if preferido in idiomas.IDIOMAS:
        return preferido
    return next((regional for regional in idiomas.IDIOMAS if regional.split("-")[0] == codigo), codigo)


def _bytes_legibles(cantidad: int) -> str:
    return f"{cantidad / (1024 * 1024):.0f} MiB"


def _etiqueta_modelo(modelo: dict) -> str:
    nombres = {"es": "español", "en": "inglés", "fr": "francés", "it": "italiano", "pt": "portugués"}
    origen, destino = modelo["from"], modelo["to"]
    version = f", v{modelo['version']}" if modelo.get("version") else ""
    return f"{nombres.get(origen, origen)} → {nombres.get(destino, destino)} ({origen}→{destino}){version}"


def _ancestro_existente(ruta: Path) -> Path:
    actual = ruta
    while not actual.exists() and not actual.is_symlink():
        actual = actual.parent
    return actual


def _ruta_escribible(ruta: Path) -> bool:
    actual = _ancestro_existente(ruta)
    return actual.is_dir() and os.access(actual, os.W_OK | os.X_OK)


def _modelo_instalado(destino: Path, modelo: dict) -> bool:
    ruta = destino / "modelo" / f"{modelo['from']}_{modelo['to']}"
    from translate import modelo_completo
    return modelo_completo(ruta, modelo["from"], modelo["to"])


def _descarga_estimada(destino: Path, modelos: list[dict]) -> int:
    """No cuenta los modelos ya presentes en la carpeta seleccionada."""
    return sum(m["size_bytes"] for m in modelos if not _modelo_instalado(destino, m))


def _motor_listo(cache: Path) -> bool:
    carpeta = cache / "motor-venv"
    python = carpeta / "bin" / "python3"
    if not python.is_file():
        python = carpeta / "bin" / "python"
    if not python.is_file():
        return False
    try:
        resultado = subprocess.run(
            [str(python), "-c", "from importlib.metadata import version; "
             f"esperadas = {VERSIONES_MOTOR!r}; "
             "raise SystemExit(0 if all(version(n) == v for n, v in esperadas.items()) else 1)"],
            capture_output=True, text=True, timeout=15
        )
        return resultado.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _prepara_ca() -> tuple[bool, str]:
    """Confirma un almacén CA válido y elige certifi solo si Python carece de uno."""
    archivo_env = os.environ.get("SSL_CERT_FILE")
    directorio_env = os.environ.get("SSL_CERT_DIR")
    if archivo_env:
        if Path(archivo_env).is_file() and Path(archivo_env).stat().st_size:
            return True, f"SSL_CERT_FILE ({archivo_env})"
        return False, f"SSL_CERT_FILE apunta a un archivo que no existe o está vacío: {archivo_env}"
    if directorio_env:
        ruta = Path(directorio_env)
        if ruta.is_dir() and any(ruta.iterdir()):
            return True, f"SSL_CERT_DIR ({directorio_env})"
        return False, f"SSL_CERT_DIR apunta a una carpeta que no contiene certificados: {directorio_env}"

    rutas = ssl.get_default_verify_paths()
    archivo = rutas.cafile or rutas.openssl_cafile
    if archivo and Path(archivo).is_file() and Path(archivo).stat().st_size:
        return True, f"almacén de Python ({archivo})"
    directorio = rutas.capath or rutas.openssl_capath
    if directorio and Path(directorio).is_dir() and any(Path(directorio).iterdir()):
        return True, f"carpeta de certificados de Python ({directorio})"
    try:
        import certifi
        bundle = Path(certifi.where())
    except ImportError:
        return False, ("Python no encuentra certificados raíz. Instala los certificados de tu distribución de Python "
                       "o configura SSL_CERT_FILE con un bundle CA válido; no desactives la validación TLS.")
    if not bundle.is_file() or not bundle.stat().st_size:
        return False, f"certifi está instalado, pero su bundle CA no es válido: {bundle}"
    os.environ["SSL_CERT_FILE"] = str(bundle)
    return True, f"certifi ({bundle}); validación TLS activa"


def _urls_modelo(modelo: dict) -> list[str]:
    try:
        indice = json.loads((RAIZ / "modelo" / "indice.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    paquete = next((p for p in indice if p.get("from_code") == modelo["from"]
                    and p.get("to_code") == modelo["to"]), None)
    return [u for u in (paquete or {}).get("links", []) if u.startswith("https://")]


def _sondea_https(url: str, timeout: float = 5) -> tuple[bool, str]:
    try:
        solicitud = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "TranslatorProject-preflight"})
        with urllib.request.urlopen(solicitud, timeout=timeout) as respuesta:
            return 200 <= respuesta.status < 400, f"HTTP {respuesta.status}"
    except urllib.error.HTTPError as error:
        if error.code in (405, 501):
            try:
                solicitud = urllib.request.Request(url, headers={"Range": "bytes=0-0",
                                                                  "User-Agent": "TranslatorProject-preflight"})
                with urllib.request.urlopen(solicitud, timeout=timeout) as respuesta:
                    respuesta.read(1)
                    return 200 <= respuesta.status < 400, f"HTTP {respuesta.status}"
            except Exception as alterno:
                return False, str(alterno)
        return False, f"HTTP {error.code}"
    except Exception as error:
        return False, f"{type(error).__name__}: {error}"


def revisar_requisitos(destino: Path, comando: str, modelos: list[dict]) -> tuple[list[str], list[str]]:
    """Revisa requisitos y accesos antes de crear la instalación, el lanzador o el venv."""
    errores: list[str] = []
    correctos: list[str] = []
    if sys.platform != "darwin" and not sys.platform.startswith("linux"):
        errores.append("El asistente con comando de terminal requiere macOS o Linux; Windows aún no está soportado.")
    elif sys.version_info < (3, 9):
        errores.append(f"Se requiere Python 3.9 o posterior; se encontró {sys.version.split()[0]}.")
    elif modelos and not (3, 11) <= sys.version_info[:2] <= (3, 13):
        errores.append(f"Para instalar el motor local se requiere Python 3.11–3.13, las versiones verificadas; "
                       f"se encontró {sys.version.split()[0]}.")
    else:
        correctos.append(f"Plataforma {sys.platform}; Python {sys.version.split()[0]} ({sys.executable})")

    try:
        _verifica_destino(destino, permitir_reutilizar=True)
        if destino.exists() and _valida_instalacion(destino):
            correctos.append(f"La carpeta ya contiene una instalación administrada: {destino}")
    except (OSError, ValueError) as error:
        errores.append(str(error))
    if not _ruta_escribible(destino):
        errores.append(f"No hay permisos de escritura para {destino}")
    else:
        correctos.append(f"Permisos de escritura para {destino}")
    launcher_dir = _directorio_launcher()
    launcher = launcher_dir / comando
    try:
        _verifica_launcher_disponible(comando, destino)
        if not _ruta_escribible(launcher_dir):
            raise ValueError(f"No hay permisos para crear el comando en {launcher_dir}")
        correctos.append(f"Comando disponible: {launcher}")
    except (OSError, ValueError) as error:
        errores.append(str(error))
    if str(launcher_dir) not in os.environ.get("PATH", "").split(os.pathsep):
        perfil = _perfil_shell()
        if not _ruta_escribible(perfil) or (perfil.exists() and not os.access(perfil, os.R_OK)):
            correctos.append(f"El perfil {perfil} no puede actualizarse; usa la ruta completa del comando.")
        else:
            correctos.append(f"Permisos para ofrecer la actualización de PATH en {perfil}")

    cache = Path(os.environ.get("TRADUCOR_CACHE") or Path.home() / ".cache" / "traductor")
    motor_listo = _motor_listo(cache)
    if not motor_listo and not _ruta_escribible(cache):
        errores.append(f"El motor local necesita crear {cache / 'motor-venv'}, pero no hay permisos de escritura.")
    elif motor_listo:
        correctos.append("Las dependencias del motor local ya están instaladas")
    elif shutil.disk_usage(_ancestro_existente(cache)).free < 512 * MI_B:
        errores.append(f"El entorno del motor necesita al menos 512 MiB libres en {_ancestro_existente(cache)}.")
    else:
        correctos.append("Espacio disponible para el entorno aislado del motor local")

    pendientes = [m for m in modelos if not _modelo_instalado(destino, m)]
    for modelo in modelos:
        ruta_modelo = destino / "modelo" / f"{modelo['from']}_{modelo['to']}"
        if ruta_modelo.is_symlink() or (modelo in pendientes and ruta_modelo.exists()):
            errores.append(f"El destino del modelo {modelo['from']}→{modelo['to']} contiene datos "
                           f"que no se pueden reemplazar de forma segura: {ruta_modelo}")
    total_descarga = sum(m["size_bytes"] for m in pendientes)
    destino_existente = destino if destino.is_dir() else _ancestro_existente(destino)
    libre_destino = shutil.disk_usage(destino_existente).free
    espacio_modelos = total_descarga + len(pendientes) * MAX_MODELO_DESCOMPRIMIDO
    if pendientes and libre_destino < espacio_modelos:
        errores.append(f"Espacio insuficiente en {destino_existente}: hay {_bytes_legibles(libre_destino)}; "
                       f"el límite seguro para modelos seleccionados es {_bytes_legibles(espacio_modelos)} "
                       "(paquetes y hasta 1 GiB descomprimido por modelo).")
    elif pendientes:
        correctos.append(f"Espacio para modelos: {_bytes_legibles(libre_destino)} disponibles; "
                         f"hasta {_bytes_legibles(espacio_modelos)} requeridos")

    temporal = Path(tempfile.gettempdir())
    libre_temporal = shutil.disk_usage(temporal).free
    max_paquete = max((m["size_bytes"] for m in pendientes), default=0)
    if libre_temporal < max_paquete:
        errores.append(f"Espacio temporal insuficiente en {temporal}: se necesita al menos "
                       f"{_bytes_legibles(max_paquete)} para el paquete más grande.")

    ca_ok, ca_nota = _prepara_ca()
    if ca_ok:
        correctos.append(f"Certificados HTTPS: {ca_nota}")
    else:
        errores.append(ca_nota)

    fuentes = []
    for modelo in pendientes:
        fuentes.append((f"{modelo['from']}→{modelo['to']}", _urls_modelo(modelo)))
    for par, urls in fuentes:
        if not urls:
            errores.append(f"No hay una fuente HTTPS en el índice para {par}; actualiza modelo/indice.json.")
            continue
        causas = []
        disponible = False
        for url in urls:
            ok, detalle = _sondea_https(url)
            if ok:
                correctos.append(f"Fuente HTTPS para {par}: {url.split('/')[2]} ({detalle})")
                disponible = True
                break
            causas.append(f"{url.split('/')[2]}: {detalle}")
        if not disponible:
            errores.append(f"No se puede acceder por HTTPS a ninguna fuente de {par}: {'; '.join(causas)}. "
                           "Revisa conexión, VPN/proxy y certificados; el instalador no desactiva TLS.")

    if not motor_listo:
        ok, detalle = _sondea_https("https://pypi.org/simple/ctranslate2/")
        if ok:
            correctos.append(f"PyPI accesible para instalar dependencias ({detalle})")
        else:
            errores.append(f"No se puede acceder a PyPI para instalar el motor local ({detalle}). "
                           "Revisa conexión, VPN/proxy y certificados.")
    return correctos, errores


def _elige_carpeta() -> Path:
    sugerida = Path.home() / "utilities" / "translator"
    _panel("DESTINO", [f"Sugerido: {sugerida}", "Usa una carpeta nueva, una instalación administrada o una carpeta reutilizable sin colisiones."])
    respuesta = input("  Ruta [Enter = sugerida]: ").strip()
    ruta = Path(respuesta).expanduser() if respuesta else sugerida
    return ruta.absolute()


def _elige_comando() -> str:
    while True:
        _panel("COMANDO DE TERMINAL", ["[1] translate  · recomendado", "[2] traducir", "[3] escribir otro nombre"])
        respuesta = input("  Elige 1, 2 o 3 [Enter = 1]: ").strip().lower()
        if respuesta in ("", "1", "translate"):
            return "translate"
        if respuesta in ("2", "traducir"):
            return "traducir"
        if respuesta in ("3", "otro"):
            nombre = input("  Nombre (letras, números, guion o guion bajo): ").strip()
            if re.fullmatch(r"[A-Za-z0-9_-]+", nombre):
                return nombre
            print("  ! El nombre no es válido.")
        else:
            print("  ! Elige 1, 2 o 3.")


def _elige_modelos(datos: dict) -> list[dict]:
    modelos = [m for m in datos["models"] if m.get("available", True)]
    no_disponibles = [m for m in datos["models"] if not m.get("available", True)]
    modelos_con_aviso = [m for m in modelos if m.get("risk_note")]
    seleccionados = {i for i, m in enumerate(modelos) if m.get("default", False)}
    while True:
        _limpia_pantalla()
        _titulo("Paso 3 de 5 · Modelos", "Marca los modelos que quieres instalar")
        print("  ESTADO     #  PAR             LICENCIA       DESCARGA")
        print("  ─────────  ──  ──────────────  ─────────────  ────────")
        for i, modelo in enumerate(modelos, 1):
            marca = "x" if i - 1 in seleccionados else " "
            par = f"{modelo['from']} → {modelo['to']}"
            estado = "✓ INSTALAR" if marca == "x" else "○ opcional"
            print(f"  {estado:<9} {i:>2}. {par:<13} {modelo['license']:<13} "
                  f"{_bytes_legibles(modelo['size_bytes']):>8}")
        seleccion_texto = ", ".join(f"{m['from']}→{m['to']}" for i, m in enumerate(modelos)
                                     if i in seleccionados) or "ninguno"
        total_seleccionado = sum(m["size_bytes"] for i, m in enumerate(modelos) if i in seleccionados)
        print(f"\n  Seleccionados ({len(seleccionados)} · {_bytes_legibles(total_seleccionado)}): "
              f"{seleccion_texto}")
        print("  Escribe uno o varios números separados por comas para alternar la selección.")
        if no_disponibles:
            print("\n  NO DISPONIBLE (validación local pendiente):")
            for modelo in no_disponibles:
                print(f"    {modelo['from']}→{modelo['to']} v{modelo['version']}: "
                      f"{modelo.get('unavailable_reason', 'validación pendiente')}")
        for modelo in modelos_con_aviso:
            print(f"\n  ⚠ MODELO CON AVISO: {_etiqueta_modelo(modelo)}")
            print(f"    {modelo['risk_note']}")
        no_licencia = datos.get("license_unconfirmed", [])
        if no_licencia:
            print(f"\n  {len(no_licencia)} pares adicionales no declaran licencia; no se ofrecen para descarga.")
            print("  Consulta modelo/LICENCIAS.md para ver el detalle.")
        print("\n  [Enter] Continuar")
        print("  Escribe cancelar para salir")
        orden = input("  Selección: ").strip().lower()
        if not orden:
            if seleccionados:
                return [modelos[i] for i in sorted(seleccionados)]
            print("  ! Selecciona al menos un modelo para dejar el motor local listo.")
            continue
        if orden in ("q", "salir", "cancelar"):
            raise KeyboardInterrupt
        try:
            indices = [int(x.strip()) - 1 for x in orden.split(",")]
        except ValueError:
            print("  ! Usa números separados por comas, por ejemplo: 3,4")
            continue
        if any(i < 0 or i >= len(modelos) for i in indices):
            print("  ! Hay un número fuera de la lista.")
            continue
        for i in indices:
            if i in seleccionados:
                seleccionados.remove(i)
            else:
                seleccionados.add(i)
        print()


def _directorio_launcher() -> Path:
    if os.name == "nt":
        raise RuntimeError("el asistente de instalación con comando PATH aún está disponible en macOS y Linux")
    return Path.home() / ".local" / "bin"


def _terminal_interactiva() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def _lineas_salida(texto: str, columnas: int) -> list[str]:
    """Ajusta incluso rutas/URLs largas, con margen en ambos lados sin perder texto."""
    ancho = max(1, min(columnas - 4, 86))
    # La salida del proceso se trata como texto, no como órdenes para la terminal.
    texto = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", texto).expandtabs(4)
    return ["  " + linea for linea in (textwrap.wrap(texto, width=ancho,
            break_long_words=True, break_on_hyphens=False, replace_whitespace=False) or [""])]


class _SalidaAjustada:
    def __init__(self, destino):
        self.destino = destino
        self.pendiente = ""

    def __getattr__(self, nombre):
        return getattr(self.destino, nombre)

    def _linea(self, texto, fin="\n"):
        try:
            columnas = os.get_terminal_size(self.destino.fileno()).columns
        except (OSError, ValueError):
            columnas = shutil.get_terminal_size((80, 24)).columns
        self.destino.write("\n".join(_lineas_salida(texto, columnas)) + fin)

    def write(self, texto):
        self.pendiente += texto.replace("\r\n", "\n").replace("\r", "\n")
        while "\n" in self.pendiente:
            linea, self.pendiente = self.pendiente.split("\n", 1)
            self._linea(linea)
        self.destino.flush()
        return len(texto)

    def flush(self):
        if self.pendiente:
            self._linea(self.pendiente, "")
            self.pendiente = ""
        self.destino.flush()


@contextmanager
def _sesion_visual(titulo: str):
    """Salida de operaciones con fondo oscuro y ajuste de línea, también para subprocesos."""
    global _FONDO_VISUAL
    visual = sys.stdin.isatty() and sys.stdout.isatty() and os.environ.get("TERM", "dumb") != "dumb"
    if not visual:
        yield
        return
    _FONDO_VISUAL = True
    print("\033[?1049h\033[40;37m\033[2J\033[H", end="", flush=True)
    try:
        _titulo(titulo)
        salida = _SalidaAjustada(sys.stdout)
        errores = _SalidaAjustada(sys.stderr)
        with redirect_stdout(salida), redirect_stderr(errores):
            try:
                yield
            finally:
                salida.flush()
                errores.flush()
        input("\n  Enter para cerrar el asistente…")
    finally:
        _FONDO_VISUAL = False
        print("\033[0m\033[?1049l", end="", flush=True)


def _ejecuta_modelo(cmd: list[str], env: dict) -> int:
    if not _FONDO_VISUAL:
        return subprocess.run(cmd, env=env).returncode
    # No delegar el ajuste de líneas al terminal: la salida del hijo puede exceder el ancho.
    with subprocess.Popen(cmd, env={**env, "PIP_PROGRESS_BAR": "off"}, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, errors="replace", bufsize=1) as proceso:
        assert proceso.stdout is not None
        for linea in proceso.stdout:
            sys.stdout.write(linea)
        sys.stdout.flush()
        return proceso.wait()


def _titulo(pantalla: str, subtitulo: str = "") -> None:
    """Cabecera común de la TUI; ANSI solo en terminal interactiva compatible."""
    ancho = max(8, min(shutil.get_terminal_size((72, 20)).columns - 4, 88))
    color, reset = ("\033[1;36m", "\033[0m") if sys.stdout.isatty() and os.environ.get("TERM") != "dumb" else ("", "")
    if _FONDO_VISUAL:
        reset = "\033[0;40;37m"
    borde = "━" * ancho
    print(f"\n{color}{borde}{reset}")
    print(f"{color}  TRANSLATOR PROJECT  /  {pantalla}{reset}")
    if subtitulo:
        print(f"  {subtitulo}")
    print(f"{color}{borde}{reset}")


def _seccion(numero: str, titulo: str, detalle: str = "") -> None:
    print(f"\n  {numero}  {titulo.upper()}")
    if detalle:
        print(f"      {detalle}")


def _estado(texto: str, correcto: bool = True) -> None:
    color, reset = (("\033[32m" if correcto else "\033[31m"), "\033[0m")
    if not sys.stdout.isatty() or os.environ.get("TERM") == "dumb":
        color = reset = ""
    if _FONDO_VISUAL:
        reset = "\033[0;40;37m"
    print(f"  {color}{'✓' if correcto else '!'}{reset} {texto}")


def _panel(titulo: str, lineas: list[str]) -> None:
    """Bloque de resumen compartido por las pantallas del instalador y desinstalador."""
    print(f"\n  ┌─ {titulo}")
    ancho = max(10, shutil.get_terminal_size((80, 24)).columns - 9)
    for linea in lineas:
        for trozo in textwrap.wrap(linea, width=ancho, break_long_words=True, break_on_hyphens=False) or [""]:
            print(f"  │  {trozo}")
    print("  └")


def _limpia_pantalla() -> None:
    """Redibuja selectores compatibles y usa separación textual en terminales simples."""
    if sys.stdout.isatty() and os.environ.get("TERM") != "dumb":
        print("\033[2J\033[H", end="")
    else:
        print("\n")


def _pasos_instalador(ancho: int) -> list[str]:
    """Muestra desde el inicio las cinco pantallas reales del flujo."""
    completos = ["1/5 UBICACIÓN", "2/5 COMANDO", "3/5 MODELOS", "4/5 RESUMEN", "5/5 VALIDACIÓN"]
    compactos = ["1/5 UBIC.", "2/5 CMD.", "3/5 MOD.", "4/5 RES.", "5/5 REV."]
    if sum(map(len, completos)) + 2 * (len(completos) - 1) <= ancho - 4:
        return completos
    return compactos


def _mueve_menu(tecla, cursor: int, cantidad: int) -> int:
    import curses
    if tecla in (curses.KEY_UP, "k", ord("k")):
        return (cursor - 1) % cantidad
    if tecla in (curses.KEY_DOWN, "j", ord("j")):
        return (cursor + 1) % cantidad
    return cursor


def _fila_menu(pinta, fila: int, columna: int, texto: str, seleccionada: bool) -> None:
    """Un cursor explícito y contraste; no depende del color para indicar la selección."""
    import curses
    pinta(fila, columna, ("❯ " if seleccionada else "  ") + texto,
          curses.A_REVERSE | curses.A_BOLD if seleccionada else 0)


def _menu_curses(stdscr, titulo: str, pregunta: str, opciones: list[str],
                 detalles=None, inicial=0, pasos=None) -> int | None:
    """Selector vertical común. Las decisiones nunca se ejecutan al mover el cursor."""
    import curses
    color = False
    curses.curs_set(0)
    stdscr.keypad(True)
    try:
        curses.start_color()
        if curses.has_colors():
            curses.init_pair(1, curses.COLOR_CYAN, curses.COLOR_BLACK)
            curses.init_pair(3, curses.COLOR_WHITE, curses.COLOR_BLACK)
            stdscr.bkgd(" ", curses.color_pair(3))
            color = True
    except curses.error:
        pass
    cursor, scroll = inicial, 0
    stdscr.clear()
    while True:
        alto, ancho = stdscr.getmaxyx()
        stdscr.erase()
        if alto < 14 or ancho < 40:
            raise curses.error("terminal demasiado pequeña para el menú")
        def pinta(y, x, texto, estilo=0):
            if 0 <= y < alto - 1 and 0 <= x < ancho - 1:
                if color and not estilo & curses.A_COLOR:
                    estilo |= curses.color_pair(3)
                try:
                    stdscr.addnstr(y, x, texto, ancho-x-1, estilo)
                except curses.error:
                    pass
        cabecera = curses.A_BOLD | (curses.color_pair(1) if color else 0)
        pinta(0, 0, "═" * (ancho-1), cabecera)
        pinta(1, 2, f"TRANSLATOR PROJECT / {titulo}", cabecera)
        pinta(2, 2, pregunta, curses.A_BOLD)
        pinta(3, 0, "─" * (ancho-1), cabecera)
        fila = 5
        if pasos:
            pinta(4, 2, pasos, curses.A_DIM)
        visibles = min(len(opciones), max(1, (alto-8)//2))
        inicio = max(0, min(cursor-visibles+1, len(opciones)-visibles))
        for i in range(inicio, inicio+visibles):
            _fila_menu(pinta, fila+i-inicio, 3, opciones[i], i == cursor)
        fila += visibles
        if visibles < len(opciones):
            pinta(fila, 3, f"{inicio+1}–{inicio+visibles} de {len(opciones)} opciones", curses.A_DIM)
            fila += 1
        texto = detalles(cursor) if callable(detalles) else detalles or []
        lineas = [trozo for linea in texto for trozo in
                  (textwrap.wrap(linea, width=max(1, ancho-8), break_long_words=True) or [""])]
        capacidad = max(0, alto-fila-4)
        scroll = min(scroll, max(0, len(lineas)-capacidad))
        for i, linea in enumerate(lineas[scroll:scroll+capacidad]):
            pinta(fila+1+i, 3, linea)
        if len(lineas) > capacidad and capacidad:
            pinta(alto-3, 2, f"Detalles {scroll+1}–{min(scroll+capacidad, len(lineas))}/{len(lineas)} · PgUp/PgDn", curses.A_DIM)
        pinta(alto-2, 2, "↑/↓ elegir · Enter confirmar · Esc volver", curses.A_DIM)
        stdscr.refresh()
        tecla = stdscr.get_wch()
        if tecla in (10, 13, curses.KEY_ENTER, "\n", "\r"):
            return cursor
        if tecla in (27, "\x1b", "q", "Q"):
            return None
        if tecla == curses.KEY_NPAGE:
            scroll += max(1, capacidad)
        elif tecla == curses.KEY_PPAGE:
            scroll = max(0, scroll-max(1, capacidad))
        else:
            nuevo = _mueve_menu(tecla, cursor, len(opciones))
            if nuevo != cursor:
                scroll = 0
                cursor = nuevo


def _asistente_curses(stdscr, datos: dict, inicial=None):
    """Wizard de pantalla completa con navegación por teclado; solo usa curses de la stdlib."""
    import curses

    modelos = [m for m in datos["models"] if m.get("available", True)]
    no_disponibles = [m for m in datos["models"] if not m.get("available", True)]
    if inicial:
        destino_inicial, comando, modelos_iniciales = inicial
        pares_iniciales = {(modelo["from"], modelo["to"]) for modelo in modelos_iniciales}
        elegidos = {i for i, modelo in enumerate(modelos)
                    if (modelo["from"], modelo["to"]) in pares_iniciales}
        destino = str(destino_inicial)
        paso = 3
    else:
        elegidos = {i for i, modelo in enumerate(modelos) if modelo.get("default", False)}
        destino = str(Path.home() / "utilities" / "translator")
        comando = "translate"
        paso = 0
    cursor = 0
    cursor_resumen = 0
    scroll_resumen = 0
    modo_otro = False
    enter = (10, 13, curses.KEY_ENTER, "\n", "\r")
    esc = (27, "\x1b")
    curses.curs_set(0)
    stdscr.keypad(True)
    fondo_oscuro = False
    try:
        curses.start_color()
        if curses.has_colors():
            curses.init_pair(1, curses.COLOR_CYAN, curses.COLOR_BLACK)
            curses.init_pair(2, curses.COLOR_GREEN, curses.COLOR_BLACK)
            curses.init_pair(3, curses.COLOR_WHITE, curses.COLOR_BLACK)
            # Usa naranja xterm cuando exista; amarillo intenso es el fallback ANSI básico.
            naranja = 208 if getattr(curses, "COLORS", 0) >= 256 else curses.COLOR_YELLOW
            curses.init_pair(4, naranja, curses.COLOR_BLACK)
            stdscr.bkgd(" ", curses.color_pair(3))
            fondo_oscuro = True
    except curses.error:
        pass

    def pinta(y: int, x: int, texto: str, atributo: int = 0) -> None:
        alto, ancho = stdscr.getmaxyx()
        if 0 <= y < alto - 1 and 0 <= x < ancho:
            try:
                if fondo_oscuro and not (atributo & curses.A_COLOR):
                    atributo |= curses.color_pair(3)
                stdscr.addnstr(y, x, texto, max(0, ancho - x - 1), atributo)
            except curses.error:
                pass

    def pinta_envuelta(y: int, x: int, texto: str, atributo: int = 0,
                       max_filas: int | None = None) -> int:
        """Dibuja mensajes largos en varias filas sin cortar palabras al borde."""
        _, ancho = stdscr.getmaxyx()
        capacidad = max(1, ancho - x - 2)
        filas = textwrap.wrap(texto, width=capacidad, break_long_words=True,
                              break_on_hyphens=False) or [""]
        if max_filas is not None and len(filas) > max_filas:
            filas = filas[:max_filas]
            ultima = filas[-1]
            filas[-1] = (ultima[:max(0, capacidad - 1)].rstrip() + "…")
        for desplazamiento, fila in enumerate(filas):
            pinta(y + desplazamiento, x, fila, atributo)
        return len(filas)

    paso_anterior = None

    def marco(titulo: str, detalle: str, actual: int) -> None:
        nonlocal paso_anterior
        alto, ancho = stdscr.getmaxyx()
        if alto < 16 or ancho < 40:
            raise curses.error("terminal demasiado pequeña para revisar todos los datos")
        if paso_anterior != actual:
            stdscr.clear()
            paso_anterior = actual
        else:
            stdscr.erase()
        color = (curses.color_pair(1) if fondo_oscuro else 0) | curses.A_BOLD
        pinta(0, 0, "═" * max(0, ancho - 1), color)
        pinta(1, 2, f"TRANSLATOR PROJECT   /   {titulo}", color)
        pinta(2, 2, detalle)
        pinta(3, 0, "─" * max(0, ancho - 1), color)
        pasos = _pasos_instalador(ancho)
        x = 2
        for indice, etiqueta in enumerate(pasos):
            attr = color if indice == actual else curses.A_DIM
            pinta(4, x, etiqueta, attr)
            x += len(etiqueta) + 2
        pinta(alto - 2, 2, "↑/↓ elegir · Enter confirmar · Esc volver", curses.A_DIM)

    while True:
        if paso == 0:
            marco("ASISTENTE DE INSTALACIÓN", "Elige la carpeta donde se copiará la aplicación", paso)
            pinta(7, 3, "Carpeta de instalación", curses.A_BOLD)
            pinta(9, 3, "Ruta:")
            ancho = stdscr.getmaxyx()[1]
            visible = max(1, ancho - 12)
            ruta_visible = destino[-visible:]
            pinta(9, 9, ruta_visible, curses.A_REVERSE)
            pinta(11, 3, "Escribe o edita la ruta. Ctrl+U limpia el campo; Enter continúa.")
            curses.curs_set(1)
            stdscr.move(9, min(9 + len(ruta_visible), max(10, ancho - 2)))
            stdscr.refresh()
            tecla = stdscr.get_wch()
            if tecla in enter:
                if destino.strip():
                    paso = 1
                    curses.curs_set(0)
            elif tecla in (21, "\x15"):
                destino = ""
            elif tecla in (curses.KEY_BACKSPACE, 8, 127, "\x08", "\x7f"):
                destino = destino[:-1]
            elif tecla in esc:
                raise KeyboardInterrupt
            elif isinstance(tecla, str) and tecla.isprintable():
                destino += tecla
            continue

        if paso == 1:
            marco("ASISTENTE DE INSTALACIÓN", "Selecciona el comando que escribirás en la terminal", paso)
            opciones = ["translate  · recomendado", "traducir", "Otro nombre…"]
            for indice, etiqueta in enumerate(opciones):
                _fila_menu(pinta, 7 + indice * 2, 4, etiqueta, indice == cursor)
            if modo_otro:
                pinta(14, 4, f"Nombre: {comando}_", curses.A_REVERSE)
            stdscr.refresh()
            tecla = stdscr.get_wch()
            if modo_otro:
                if tecla in enter:
                    if re.fullmatch(r"[A-Za-z0-9_-]+", comando):
                        paso = 2
                        modo_otro = False
                        curses.curs_set(0)
                    continue
                if tecla in (curses.KEY_BACKSPACE, 8, 127, "\x08", "\x7f"):
                    comando = comando[:-1]
                elif tecla in esc:
                    modo_otro = False
                    comando = "translate"
                    curses.curs_set(0)
                elif isinstance(tecla, str) and tecla.isprintable() and re.fullmatch(r"[A-Za-z0-9_-]+", tecla):
                    comando = "" if comando == "translate" else comando
                    comando += tecla
                continue
            if tecla in (curses.KEY_UP, ord("k"), "k"):
                cursor = (cursor - 1) % len(opciones)
            elif tecla in (curses.KEY_DOWN, ord("j"), "j"):
                cursor = (cursor + 1) % len(opciones)
            elif tecla in (ord("1"), "1"):
                cursor = 0
            elif tecla in (ord("2"), "2"):
                cursor = 1
            elif tecla in (ord("3"), "3"):
                cursor = 2
            elif tecla in enter:
                if cursor == 0:
                    comando, paso = "translate", 2
                elif cursor == 1:
                    comando, paso = "traducir", 2
                else:
                    modo_otro, comando = True, ""
                    curses.curs_set(1)
            elif tecla in esc:
                paso = 0
            elif tecla in (ord("q"), "q", ord("Q"), "Q"):
                raise KeyboardInterrupt
            continue

        if paso == 2:
            marco("ASISTENTE DE INSTALACIÓN", "Espacio marca o desmarca un modelo; Enter confirma la selección", paso)
            alto, _ = stdscr.getmaxyx()
            visibles = max(1, alto - 15)
            inicio = max(0, min(cursor - visibles + 1, len(modelos) - visibles))
            for indice in range(inicio, min(len(modelos), inicio + visibles)):
                modelo = modelos[indice]
                check = "[x]" if indice in elegidos else "[ ]"
                par = f"{modelo['from']} → {modelo['to']}"
                fila = (f"{check}  {par:<14}  {modelo['license']:<13}  "
                        f"{_bytes_legibles(modelo['size_bytes']):>8}")
                attr = curses.A_REVERSE if indice == cursor else 0
                if indice in elegidos and fondo_oscuro:
                    attr |= curses.color_pair(2)
                pinta(7 + indice - inicio, 3, ("❯ " if indice == cursor else "  ") + fila, attr)
            if no_disponibles:
                fila_bloqueada = 7 + min(len(modelos), visibles) + 1
                if fila_bloqueada < alto - 6:
                    modelo = no_disponibles[0]
                    pinta(fila_bloqueada, 3,
                          f"[!] {modelo['from']} → {modelo['to']} v{modelo['version']} · NO DISPONIBLE",
                          curses.A_DIM | curses.A_BOLD)
                    pinta(fila_bloqueada + 1, 6, modelo.get("unavailable_reason", "Validación pendiente"),
                          curses.A_DIM)
            avisos = [modelos[i] for i in sorted(elegidos) if modelos[i].get("risk_note")]
            if avisos:
                modelo_aviso = avisos[0]
                estilo_aviso = ((curses.color_pair(4) | curses.A_BOLD) if fondo_oscuro
                                else (curses.A_REVERSE | curses.A_BOLD))
                pinta_envuelta(alto - 8, 3,
                               f"⚠ MODELO CON AVISO: {_etiqueta_modelo(modelo_aviso)}",
                               estilo_aviso, 1)
                pinta_envuelta(alto - 7, 3, modelo_aviso["risk_note"], max_filas=2)
            total = _descarga_estimada(Path(destino).expanduser(), [modelos[i] for i in elegidos])
            pinta(alto - 4, 3, f"Seleccionados: {len(elegidos)}   Descarga estimada: {_bytes_legibles(total)}",
                  curses.A_BOLD)
            if datos.get("license_unconfirmed"):
                pinta(alto - 3, 3, f"{len(datos['license_unconfirmed'])} pares sin licencia no se ofrecen.", curses.A_DIM)
            stdscr.refresh()
            tecla = stdscr.get_wch()
            if tecla in (curses.KEY_UP, ord("k"), "k"):
                cursor = (cursor - 1) % len(modelos)
            elif tecla in (curses.KEY_DOWN, ord("j"), "j"):
                cursor = (cursor + 1) % len(modelos)
            elif tecla in (ord(" "), " "):
                if cursor in elegidos:
                    elegidos.remove(cursor)
                else:
                    elegidos.add(cursor)
            elif tecla in enter:
                if elegidos:
                    paso = 3
            elif tecla in esc:
                paso = 1
                cursor = 0 if comando == "translate" else 1 if comando == "traducir" else 2
            elif tecla in (ord("q"), "q", ord("Q"), "Q"):
                raise KeyboardInterrupt
            continue

        marco("ASISTENTE DE INSTALACIÓN", "Revisa la configuración y elige qué hacer", paso)
        elegidos_orden = [modelos[i] for i in sorted(elegidos)]
        opciones = ["Continuar a validación", "Volver a modelos", "Cancelar instalación"]
        for indice, etiqueta in enumerate(opciones):
            _fila_menu(pinta, 6+indice, 3, etiqueta, indice == cursor_resumen)
        lineas = [(f"Aplicación: {Path(destino).expanduser()}", False), (f"Comando: {comando}", False),
                  ("Modelos: " + ", ".join(f"{m['from']}→{m['to']}" for m in elegidos_orden), False),
                  (f"Descarga estimada: {_bytes_legibles(_descarga_estimada(Path(destino).expanduser(), elegidos_orden))}", False)]
        for modelo in elegidos_orden:
            if modelo.get("risk_note"):
                lineas.append((f"⚠ MODELO CON AVISO: {_etiqueta_modelo(modelo)}", True))
                lineas.append((f"Riesgo: {modelo['risk_note']}", False))
        alto, ancho = stdscr.getmaxyx()
        filas = [(trozo, aviso) for linea, aviso in lineas for trozo in
                 (textwrap.wrap(linea, width=max(1, ancho-8)) or [""])]
        visible = max(0, alto-14)
        scroll_resumen = min(scroll_resumen, max(0, len(filas)-visible))
        for indice, (linea, es_aviso) in enumerate(filas[scroll_resumen:scroll_resumen+visible]):
            estilo = ((curses.color_pair(4) | curses.A_BOLD)
                      if es_aviso and fondo_oscuro else
                      ((curses.A_REVERSE | curses.A_BOLD) if es_aviso else 0))
            pinta(10+indice, 3, linea, estilo)
        if len(filas) > visible:
            pinta(alto-3, 3, f"Detalles {scroll_resumen+1}–{min(scroll_resumen+visible, len(filas))}/{len(filas)} · PgUp/PgDn",
                  curses.A_DIM)
        stdscr.refresh()
        tecla = stdscr.get_wch()
        if tecla in enter:
            if cursor_resumen == 0:
                curses.curs_set(0)
                return Path(destino).expanduser().absolute(), comando, elegidos_orden
            if cursor_resumen == 2:
                raise KeyboardInterrupt
            paso = 2
            cursor_resumen = 0
        elif tecla in esc:
            paso = 2
            cursor_resumen = 0
        elif tecla in (ord("q"), "q", ord("Q"), "Q"):
            raise KeyboardInterrupt
        elif tecla == curses.KEY_NPAGE:
            scroll_resumen += max(1, visible)
        elif tecla == curses.KEY_PPAGE:
            scroll_resumen = max(0, scroll_resumen-max(1, visible))
        else:
            cursor_resumen = _mueve_menu(tecla, cursor_resumen, len(opciones))


def _pantalla_preinstalacion_curses(stdscr, destino: Path, comando: str, modelos: list[dict],
                                    correctos: list[str], errores: list[str], reutilizar: bool = False) -> str:
    """Muestra una sola revisión final: instalar, volver a configuración o cancelar."""
    import curses

    tiene_color = False
    try:
        curses.start_color()
        if curses.has_colors():
            naranja = 208 if getattr(curses, "COLORS", 0) >= 256 else curses.COLOR_YELLOW
            curses.init_pair(1, curses.COLOR_CYAN, curses.COLOR_BLACK)
            curses.init_pair(2, curses.COLOR_GREEN, curses.COLOR_BLACK)
            curses.init_pair(3, curses.COLOR_WHITE, curses.COLOR_BLACK)
            curses.init_pair(4, naranja, curses.COLOR_BLACK)
            curses.init_pair(5, curses.COLOR_RED, curses.COLOR_BLACK)
            stdscr.bkgd(" ", curses.color_pair(3))
            tiene_color = True
    except curses.error:
        pass
    curses.curs_set(0)
    stdscr.keypad(True)
    enter = (10, 13, curses.KEY_ENTER, "\n", "\r")
    esc = (27, "\x1b")
    desplazamiento = 0
    opciones = ([("volver", "Volver al resumen"), ("cancelar", "Cancelar instalación")] if errores
                else [("instalar", "Reutilizar carpeta e instalar" if reutilizar else "Instalar"),
                      ("volver", "Volver al resumen"), ("cancelar", "Cancelar instalación")])
    cursor = 0
    stdscr.clear()

    def pinta(y: int, x: int, texto: str, atributo: int = 0) -> None:
        alto, ancho = stdscr.getmaxyx()
        if 0 <= y < alto - 1 and 0 <= x < ancho:
            try:
                if tiene_color and not (atributo & curses.A_COLOR):
                    atributo |= curses.color_pair(3)
                stdscr.addnstr(y, x, texto, max(0, ancho - x - 1), atributo)
            except curses.error:
                pass

    while True:
        alto, ancho = stdscr.getmaxyx()
        stdscr.erase()
        if alto < 14 or ancho < 40:
            raise curses.error("terminal demasiado pequeña para revisar todos los datos")
        titulo = "REVISIÓN FINAL"
        subtitulo = ("Hay requisitos pendientes; corrígelos antes de instalar" if errores
                     else "La carpeta tiene datos previos; se conservarán" if reutilizar
                     else "Verifica los requisitos y elige qué hacer")
        cabecera = (curses.color_pair(1) if tiene_color else 0) | curses.A_BOLD
        pinta(0, 0, "═" * max(0, ancho - 1), cabecera)
        pinta(1, 2, f"TRANSLATOR PROJECT   /   {titulo}", cabecera)
        pinta(2, 2, subtitulo)
        pinta(3, 0, "─" * max(0, ancho - 1), cabecera)
        x = 2
        for indice, etiqueta in enumerate(_pasos_instalador(ancho)):
            pinta(4, x, etiqueta, cabecera if indice == 4 else curses.A_DIM)
            x += len(etiqueta) + 2

        for indice, (_, etiqueta) in enumerate(opciones):
            _fila_menu(pinta, 6+indice, 3, etiqueta, indice == cursor)
        inicio_detalles = 7+len(opciones)
        filas = []

        def agrega(texto: str, estilo: int = 0) -> None:
            filas.extend((trozo, estilo) for trozo in
                         (textwrap.wrap(texto, width=max(1, ancho - 8), break_long_words=True) or [""]))

        if reutilizar:
            agrega("⚠ REUTILIZAR CARPETA EXISTENTE",
                   (curses.color_pair(4) if tiene_color else curses.A_REVERSE) | curses.A_BOLD)
            agrega("Se conservarán los archivos y modelos previos. Solo se agregarán los archivos "
                   "propios del programa y los modelos nuevos seleccionados, sin sobrescribir datos ajenos.")
        agrega(f"Destino: {destino}", curses.A_BOLD)
        agrega(f"Comando: {comando}   Modelos: " + ", ".join(f"{m['from']}→{m['to']}" for m in modelos))
        agrega(f"Descarga estimada: {_bytes_legibles(_descarga_estimada(destino, modelos))}")
        agrega("COMPROBACIONES", cabecera)
        for error in errores:
            agrega(f"! {error}", (curses.color_pair(5) if tiene_color else 0) | curses.A_BOLD)
        for correcto in correctos:
            agrega(f"✓ {correcto}")
        visible = max(0, alto - inicio_detalles - 3)
        desplazamiento = min(desplazamiento, max(0, len(filas) - visible))
        for indice, (texto, estilo) in enumerate(filas[desplazamiento:desplazamiento + visible]):
            if texto.startswith("✓ "):
                pinta(inicio_detalles + indice, 3, "✓", (curses.color_pair(2) if tiene_color else 0) | curses.A_BOLD)
                pinta(inicio_detalles + indice, 5, texto[2:], estilo)
            else:
                pinta(inicio_detalles + indice, 3, texto, estilo)
        if len(filas) > visible and visible:
            pinta(alto - 3, 3,
                  f"Detalles {desplazamiento + 1}–{min(len(filas), desplazamiento + visible)}/{len(filas)} · PgUp/PgDn",
                  curses.A_DIM)
        pinta(alto - 2, 2, "↑/↓ elegir · Enter confirmar · Esc volver", curses.A_DIM)
        stdscr.refresh()
        tecla = stdscr.get_wch()
        if tecla in enter:
            return opciones[cursor][0]
        if tecla in esc:
            return "volver"
        if tecla in (ord("q"), "q", ord("Q"), "Q", "n", "N"):
            return "cancelar"
        if reutilizar and not errores and tecla in ("s", "S", ord("s"), ord("S")):
            return "instalar"
        if tecla == curses.KEY_NPAGE:
            desplazamiento += max(1, visible)
        elif tecla == curses.KEY_PPAGE:
            desplazamiento = max(0, desplazamiento-max(1, visible))
        else:
            cursor = _mueve_menu(tecla, cursor, len(opciones))


def _revision_con_comprobaciones(stdscr, destino, comando, modelos):
    """Mantiene la pantalla oscura mientras se ejecutan las comprobaciones de red y sistema."""
    import curses
    try:
        curses.start_color()
        color = curses.has_colors()
        if color:
            curses.init_pair(1, curses.COLOR_CYAN, curses.COLOR_BLACK)
            curses.init_pair(3, curses.COLOR_WHITE, curses.COLOR_BLACK)
            stdscr.bkgd(" ", curses.color_pair(3))
        curses.curs_set(0)
        stdscr.clear()
        alto, ancho = stdscr.getmaxyx()
        cabecera = (curses.color_pair(1) if color else 0) | curses.A_BOLD
        def pinta(fila, columna, texto, estilo=0):
            if fila < alto - 1 and columna < ancho - 1:
                stdscr.addnstr(fila, columna, texto, ancho - columna - 1, estilo)
        pinta(0, 0, "═" * max(0, ancho - 1), cabecera)
        pinta(1, 2, "TRANSLATOR PROJECT   /   REVISIÓN FINAL", cabecera)
        pinta(2, 2, "Comprobando permisos, espacio y fuentes HTTPS…")
        pinta(3, 0, "─" * max(0, ancho - 1), cabecera)
        x = 2
        for indice, etiqueta in enumerate(_pasos_instalador(ancho)):
            pinta(4, x, etiqueta, cabecera if indice == 4 else curses.A_DIM)
            x += len(etiqueta) + 2
        pinta(7, 3, "Todavía no se ha modificado ningún archivo.")
        stdscr.refresh()
    except curses.error:
        pass
    correctos, errores = revisar_requisitos(destino, comando, modelos)
    reutilizar = not errores and _requiere_reutilizacion(destino)
    accion = _pantalla_preinstalacion_curses(stdscr, destino, comando, modelos, correctos, errores, reutilizar)
    return accion, errores, reutilizar


def _flujo_curses(stdscr, datos: dict):
    """Conserva una sola sesión curses entre las cinco pantallas y al volver desde validación."""
    import curses
    alto, ancho = stdscr.getmaxyx()
    if alto < 16 or ancho < 40:
        raise curses.error("terminal demasiado pequeña para revisar todos los datos")
    configuracion = None
    while True:
        configuracion = _asistente_curses(stdscr, datos, configuracion)
        accion, errores, reutilizar = _revision_con_comprobaciones(stdscr, *configuracion)
        if accion == "volver":
            continue
        if accion != "instalar" or errores:
            return None, 1 if errores else 0, False, None
        directorio = _directorio_launcher()
        agregar_path = False
        if str(directorio) not in os.environ.get("PATH", "").split(os.pathsep):
            perfil = _perfil_shell()
            if not perfil.is_symlink() and (not perfil.exists() or perfil.is_file()) and _ruta_escribible(perfil):
                respuesta = _menu_curses(stdscr, "CONFIGURACIÓN DEL COMANDO", "¿Agregar el comando al PATH?",
                    ["Sí, añadir al PATH", "No, conservar mi configuración"],
                    [f"Se añadiría un bloque identificado a: {perfil}",
                     f"Si eliges No, puedes usar el comando por su ruta: {directorio / configuracion[1]}"],
                    pasos="5/5 VALIDACIÓN", inicial=1)
                if respuesta is None:
                    continue
                agregar_path = respuesta == 0
        return configuracion, 0, reutilizar, agregar_path


def _valida_instalacion(destino: Path) -> dict | None:
    try:
        if destino.is_symlink() or not destino.is_dir():
            return None
        destino = destino.absolute()
        marcador = destino / ".translator-install.json"
        if marcador.is_symlink() or not marcador.is_file():
            return None
        datos = json.loads(marcador.read_text(encoding="utf-8"))
        archivos = datos.get("managed_files")
        if (datos.get("source") == "translator-project" and datos.get("version") == 1
                and isinstance(archivos, list) and "translate.py" in archivos
                and all(isinstance(item, str) and item and not Path(item).is_absolute()
                        and ".." not in Path(item).parts and Path(item).parts
                        and item != ".translator-install.json" for item in archivos)
                and (destino / "translate.py").is_file() and not (destino / "translate.py").is_symlink()):
            return datos
    except (OSError, json.JSONDecodeError, AttributeError):
        pass
    return None


def _script_desde_launcher(contenido: str) -> Path | None:
    """Lee el argumento literal de runpy sin ejecutar el lanzador."""
    try:
        arbol = ast.parse(contenido)
    except (SyntaxError, ValueError, TypeError):
        return None
    for nodo in ast.walk(arbol):
        if (isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Attribute)
                and isinstance(nodo.func.value, ast.Name) and nodo.func.value.id == "runpy"
                and nodo.func.attr == "run_path" and nodo.args and isinstance(nodo.args[0], ast.Constant)
                and isinstance(nodo.args[0].value, str)):
            return Path(nodo.args[0].value).expanduser()
    return None


def _instalaciones_encontradas() -> list[tuple[Path, dict]]:
    """Acepta solo lanzadores cuyo contenido exacto apunta a una instalación marcada válida."""
    rutas: dict[Path, dict] = {}
    carpeta = _directorio_launcher()
    if carpeta.is_dir():
        for launcher in carpeta.iterdir():
            if launcher.is_symlink() or not launcher.is_file():
                continue
            try:
                contenido = launcher.read_text(encoding="utf-8", errors="replace")
                if not contenido.startswith(f"#!/usr/bin/env python3\n{MARCADOR}\n"):
                    continue
                script = _script_desde_launcher(contenido)
                if script is None:
                    continue
                destino = script.parent.absolute()
                if script != destino / "translate.py" or _contenido_launcher(script) != contenido:
                    continue
                datos = _valida_instalacion(destino)
                if datos:
                    rutas[destino.resolve()] = datos
            except OSError:
                continue
    try:
        for nombre in _lee_registro():
            destino = Path(nombre)
            datos = _valida_instalacion(destino)
            if datos:
                rutas[destino.resolve()] = datos
    except (OSError, ValueError):
        print("Aviso: no se pudo verificar el registro de instalaciones; se conservará el entorno compartido.")
    return [(ruta, rutas[ruta]) for ruta in sorted(rutas, key=lambda p: str(p).casefold())]


def _perfil_shell() -> Path:
    shell = Path(os.environ.get("SHELL", "")).name
    if shell == "zsh":
        return Path.home() / ".zprofile"
    if shell == "bash" and sys.platform == "darwin":
        return Path.home() / ".bash_profile"
    if shell == "bash":
        return Path.home() / ".bashrc"
    return Path.home() / ".profile"


def _agrega_path(directorio: Path, *, autorizado: bool | None = None) -> Path | bool | None:
    if str(directorio) in os.environ.get("PATH", "").split(os.pathsep):
        return None
    perfil = _perfil_shell()
    if autorizado is None:
        print(f"\nPara que el comando funcione desde una terminal nueva, hay que agregar {directorio} al PATH.")
    if perfil.is_symlink() or (perfil.exists() and not perfil.is_file()):
        return False
    if autorizado is None:
        autorizado = input(f"¿Agrego un bloque identificado al final de {perfil}? [s/N]: ").strip().lower() in ("s", "si", "sí")
    if not autorizado:
        return False
    contenido = perfil.read_text(encoding="utf-8") if perfil.is_file() else ""
    if MARCADOR_PATH not in contenido:
        bloque = (f"\n{MARCADOR_PATH}\nexport PATH=\"$HOME/.local/bin:$PATH\"\n{FIN_PATH}\n")
        perfil.parent.mkdir(parents=True, exist_ok=True)
        _escribe_seguro(perfil, (contenido + bloque).encode(), perfil.stat().st_mode & 0o777 if perfil.exists() else 0o644)
    return perfil


def _archivos_distribuibles() -> list[str]:
    return sorted(nombre for nombre in ARCHIVOS_APP if (RAIZ / nombre).is_file()
                  and not (RAIZ / nombre).is_symlink()
                  and not any(p.is_symlink() for p in (RAIZ / nombre).parents if p != RAIZ and p.is_relative_to(RAIZ)))


def _requiere_reutilizacion(destino: Path) -> bool:
    """Una carpeta con datos previos sin marcador necesita consentimiento explícito."""
    return destino.is_dir() and not _valida_instalacion(destino) and any(destino.iterdir())


def _verifica_destino(destino: Path, *, permitir_reutilizar: bool = False) -> dict:
    if destino.is_symlink() or destino.resolve() == RAIZ or destino.resolve().is_relative_to(RAIZ):
        raise ValueError("elige una carpeta distinta al repositorio fuente, sin enlace simbólico")
    if destino.exists() and not destino.is_dir():
        raise ValueError(f"la ruta no es una carpeta: {destino}")
    datos = _valida_instalacion(destino)
    marcador = destino / ".translator-install.json"
    if not datos and (marcador.exists() or marcador.is_symlink()):
        raise ValueError(f"el marcador de instalación no es válido; no se sobrescribe: {marcador}")
    if _requiere_reutilizacion(destino) and not permitir_reutilizar:
        raise ValueError(f"la carpeta contiene archivos previos; confirma su reutilización: {destino}")
    anteriores = set((datos or {}).get("managed_files", []))
    for nombre in _archivos_distribuibles():
        ruta = destino / nombre
        if any(p.exists() and not p.is_dir() for p in ruta.parents if p != destino and p.is_relative_to(destino)):
            raise ValueError(f"un archivo impide crear el destino de {ruta}")
        if ruta.is_symlink() or any(p.is_symlink() for p in ruta.parents if p != destino and p.is_relative_to(destino)):
            raise ValueError(f"no se sobrescribe un enlace simbólico: {ruta}")
        if ruta.exists() and (nombre not in anteriores or not ruta.is_file()):
            raise ValueError(f"no se sobrescribe un archivo ajeno: {ruta}")
    return datos or {}


def _escribe_seguro(ruta: Path, contenido: bytes, modo: int = 0o644) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    fd, temporal = tempfile.mkstemp(prefix=".translator-", dir=ruta.parent)
    try:
        with os.fdopen(fd, "wb") as salida:
            salida.write(contenido)
        os.chmod(temporal, modo)
        os.replace(temporal, ruta)
    finally:
        Path(temporal).unlink(missing_ok=True)


def _copia_aplicacion(destino: Path, *, permitir_reutilizar: bool = False) -> bool:
    """Copia exclusivamente archivos publicados, sin seguir enlaces ni tocar archivos añadidos."""
    datos = _verifica_destino(destino, permitir_reutilizar=permitir_reutilizar)
    archivos = _archivos_distribuibles()
    nueva = not datos
    for nombre in archivos:
        _escribe_seguro(destino / nombre, (RAIZ / nombre).read_bytes())
    datos.update(version=1, source="translator-project", managed_files=archivos)
    _escribe_seguro(destino / ".translator-install.json", (json.dumps(datos, indent=2) + "\n").encode())
    if not nueva:
        print(f"   Se actualizaron los archivos de Translator Project en {destino}; modelos y archivos añadidos se conservaron.")
    return nueva


def _instala_launcher(comando: str, destino: Path) -> Path:
    _verifica_launcher_disponible(comando, destino)
    ejecutable = _directorio_launcher() / comando
    _escribe_seguro(ejecutable, _contenido_launcher(destino / "translate.py").encode(), 0o755)
    return ejecutable


def _contenido_launcher(script: Path) -> str:
    script = script.resolve()
    return ("#!/usr/bin/env python3\n" + MARCADOR + "\n"
            "import os, ssl\n"
            "if not os.environ.get('SSL_CERT_FILE') and not os.environ.get('SSL_CERT_DIR'):\n"
            "    _paths = ssl.get_default_verify_paths()\n"
            "    _cafile = _paths.cafile or _paths.openssl_cafile\n"
            "    _capath = _paths.capath or _paths.openssl_capath\n"
            "    if not ((_cafile and os.path.isfile(_cafile) and os.path.getsize(_cafile)) or "
            "(_capath and os.path.isdir(_capath) and os.listdir(_capath))):\n"
            "        try:\n"
            "            import certifi\n"
            "            if os.path.isfile(certifi.where()) and os.path.getsize(certifi.where()):\n"
            "                os.environ['SSL_CERT_FILE'] = certifi.where()\n"
            "        except ImportError:\n"
            "            pass\n"
            "import runpy\n"
            f"runpy.run_path({str(script)!r}, run_name='__main__')\n")


def _guarda_configuracion(destino: Path, comando: str, perfil_path: Path | bool | None) -> None:
    marca = destino / ".translator-install.json"
    datos = json.loads(marca.read_text(encoding="utf-8"))
    datos["command"] = comando
    if isinstance(perfil_path, Path):
        datos["path_profile"] = str(perfil_path)
    _escribe_seguro(marca, (json.dumps(datos, indent=2) + "\n").encode())
    _actualiza_registro(destino, True)


def _candidatos_launcher(destino: Path) -> list[Path]:
    carpeta = _directorio_launcher()
    if not carpeta.is_dir():
        return []
    esperado = _contenido_launcher(destino / "translate.py")
    encontrados = []
    for ruta in carpeta.iterdir():
        if ruta.is_file() and not ruta.is_symlink():
            try:
                if ruta.read_text(encoding="utf-8", errors="replace") == esperado:
                    encontrados.append(ruta)
            except OSError:
                continue
    return encontrados


def _registro() -> Path:
    return _directorio_launcher() / ".translator-installations.json"


def _lee_registro() -> list[str]:
    archivo = _registro()
    if archivo.is_symlink():
        raise ValueError("el registro de instalaciones es un enlace simbólico")
    if not archivo.exists():
        return []
    datos = json.loads(archivo.read_text(encoding="utf-8"))
    if (not isinstance(datos, dict) or datos.get("source") != "translator-project"
            or not isinstance(datos.get("paths"), list)
            or not all(isinstance(p, str) and Path(p).is_absolute() for p in datos["paths"])):
        raise ValueError("el registro de instalaciones no es verificable")
    return datos["paths"]


def _actualiza_registro(destino: Path, agregar: bool) -> None:
    rutas = set(_lee_registro())
    ruta = str(destino.resolve())
    if agregar:
        rutas.add(ruta)
    else:
        rutas.discard(ruta)
    _escribe_seguro(_registro(), json.dumps({"source": "translator-project", "paths": sorted(rutas)}).encode())


def _hay_lanzadores_gestionados() -> bool:
    try:
        return bool(_instalaciones_encontradas()) or bool(_lee_registro())
    except (OSError, ValueError):
        return True  # Ante incertidumbre, conservar recursos compartidos.


def _cache_propio(cache: Path) -> bool:
    motor = cache / "motor-venv"
    marca = motor / ".translator-engine"
    try:
        return (not cache.is_symlink() and not motor.is_symlink() and motor.is_dir()
                and motor.resolve().parent == cache.resolve() and not marca.is_symlink()
                and marca.read_text(encoding="utf-8") == "translator-project engine v1\n")
    except OSError:
        return False


def _quita_archivos_gestionados(destino: Path, datos: dict) -> tuple[int, int]:
    """Quita solo archivos del manifiesto y modelos Argos completos; deja archivos añadidos por la persona."""
    quitados = 0
    preservados = 0
    archivos = datos.get("managed_files", [])
    if not isinstance(archivos, list):
        raise ValueError("el marcador no contiene un inventario válido de archivos")
    for relativo in archivos:
        if not isinstance(relativo, str):
            raise ValueError("el marcador contiene una ruta inválida")
        ruta_relativa = Path(relativo)
        if ruta_relativa.is_absolute() or ".." in ruta_relativa.parts:
            raise ValueError("el marcador contiene una ruta fuera de la instalación")
        if relativo not in ARCHIVOS_APP:
            preservados += 1
            continue
        ruta = destino / ruta_relativa
        padres = ruta.parents
        if any(padre != destino and padre.is_symlink() for padre in padres if padre.is_relative_to(destino)):
            preservados += 1
            continue
        if ruta.is_symlink() or ruta.is_file():
            ruta.unlink()
            quitados += 1
        elif ruta.exists():
            preservados += 1

    carpetas_propias = {destino / Path(nombre).parent for nombre in archivos if nombre in ARCHIVOS_APP}
    carpeta_modelos = destino / "modelo"
    if carpeta_modelos.is_dir() and not carpeta_modelos.is_symlink():
        for ruta in carpeta_modelos.iterdir():
            if not ruta.is_dir() or ruta.is_symlink():
                continue
            marca_modelo = ruta / ".translator-model.json"
            try:
                if marca_modelo.is_symlink():
                    continue
                inventario = json.loads(marca_modelo.read_text(encoding="utf-8"))
                if not isinstance(inventario, list) or not all(isinstance(n, str) and Path(n).parts
                        and not Path(n).is_absolute() and ".." not in Path(n).parts for n in inventario):
                    continue
            except (OSError, ValueError):
                preservados += 1
                continue
            for nombre in inventario:
                archivo = ruta / nombre
                if any(p.is_symlink() for p in archivo.parents if p.is_relative_to(ruta)):
                    preservados += 1
                    continue
                if archivo.is_file() and not archivo.is_symlink():
                    archivo.unlink()
                    quitados += 1
                    carpetas_propias.update(p for p in archivo.parents if p.is_relative_to(ruta))
            marca_modelo.unlink()
            carpetas_propias.add(ruta)
    # Retirar solo bytecode correspondiente a módulos inventariados.
    for nombre in archivos:
        ruta = destino / nombre
        if ruta.suffix != ".py" or nombre not in ARCHIVOS_APP:
            continue
        cache = ruta.parent / "__pycache__"
        if cache.is_dir() and not cache.is_symlink() and not any(p.is_symlink() for p in cache.parents if p.is_relative_to(destino)):
            for archivo in cache.glob(ruta.stem + ".*.pyc"):
                if archivo.is_file() and not archivo.is_symlink():
                    archivo.unlink()
                    quitados += 1
            carpetas_propias.add(cache)

    marca = destino / ".translator-install.json"
    if marca.is_file() or marca.is_symlink():
        marca.unlink()
    for carpeta in sorted((p for p in carpetas_propias if p != destino and p.is_dir() and not p.is_symlink()
                           and not any(a.is_symlink() for a in p.parents if a.is_relative_to(destino))),
                          key=lambda p: len(p.parts), reverse=True):
        try:
            carpeta.rmdir()
        except OSError:
            preservados += 1
    try:
        destino.rmdir()
    except OSError:
        preservados += 1
    return quitados, preservados


def _quita_bloque_path(perfil: Path) -> bool:
    if (perfil.is_symlink() or not perfil.is_file() or perfil.parent != Path.home()
            or perfil.name not in {".zprofile", ".bash_profile", ".bashrc", ".profile"}):
        return False
    contenido = perfil.read_text(encoding="utf-8")
    patron = re.compile(
        rf"(?m)^\n?{re.escape(MARCADOR_PATH)}\n"
        rf"export PATH=\"\$HOME/\.local/bin:\$PATH\"\n"
        rf"{re.escape(FIN_PATH)}\n?"
    )
    nuevo, cantidad = patron.subn("\n", contenido, count=1)
    if cantidad:
        _escribe_seguro(perfil, nuevo.encode(), perfil.stat().st_mode & 0o777)
    return bool(cantidad)


def _resumen_desinstalacion(seleccion, halladas):
    """Información y restricciones comunes a ambas interfaces; no modifica nada."""
    resumen = []
    for destino, _ in seleccion:
        cmds = _candidatos_launcher(destino)
        resumen.extend([f"Aplicación: {destino}",
                        f"Comando(s): {', '.join(str(p) for p in cmds) if cmds else 'ninguno coincidente'}"])
    resumen.append("Los archivos y modelos sin inventario verificable se conservarán.")
    cache = Path(os.environ.get("TRADUCOR_CACHE") or Path.home() / ".cache" / "traductor").expanduser()
    cache_motor = cache / "motor-venv"
    try:
        pendientes = set(_lee_registro()) - {str(r.resolve()) for r, _ in seleccion}
    except (OSError, ValueError):
        pendientes = {"desconocida"}
    queda_otro = len(seleccion) < len(halladas) or bool(pendientes)
    puede_borrar = _cache_propio(cache) and not queda_otro
    nota = ""
    if cache_motor.exists() and queda_otro:
        nota = f"Se conservará el entorno compartido porque otra instalación puede seguir usándolo: {cache_motor}"
    elif cache_motor.exists() and not puede_borrar:
        nota = f"Se conservará el entorno porque no se puede verificar que sea propio del proyecto: {cache_motor}"
    return resumen, cache, puede_borrar, nota


def _seleccion_desinstalacion_curses(stdscr, halladas):
    """Selecciona primero y confirma después. Cancelar es la opción segura del borrado."""
    opciones = [f"{i}. {datos.get('command', 'sin comando')} · {ruta.name}"
                for i, (ruta, datos) in enumerate(halladas, 1)]
    todas = len(halladas) > 1
    if todas:
        opciones.append(f"Todas las instalaciones ({len(halladas)})")
    opciones.append("Cancelar")
    cursor = 0
    while True:
        def detalles(indice):
            if indice < len(halladas):
                ruta, datos = halladas[indice]
                return [f"Carpeta: {ruta}", f"Comando: {datos.get('command', 'no registrado')}"]
            if todas and indice == len(halladas):
                return [f"{ruta} · {datos.get('command', 'sin comando')}" for ruta, datos in halladas]
            return ["No se modificará ningún archivo."]
        opcion = _menu_curses(stdscr, "DESINSTALADOR", "Elige las instalaciones que quieres quitar",
                              opciones, detalles, inicial=cursor, pasos="1/2 INSTALACIONES · 2/2 CONFIRMACIÓN")
        if opcion is None or opcion == len(opciones)-1:
            return None
        cursor = opcion
        seleccion = halladas if todas and opcion == len(halladas) else [halladas[opcion]]
        resumen, cache, puede_borrar, nota = _resumen_desinstalacion(seleccion, halladas)
        borrar_cache = False
        if puede_borrar:
            respuesta = _menu_curses(stdscr, "DESINSTALADOR", "¿Qué hacer con el entorno del motor local?",
                                      ["Conservar entorno y caché", "Eliminar entorno y caché"],
                                      [f"Entorno compartido: {cache / 'motor-venv'}",
                                       "Contiene las dependencias del motor. Puedes conservarlo para otra instalación."],
                                      pasos="2/2 CONFIRMACIÓN · ENTORNO")
            if respuesta is None:
                continue
            borrar_cache = respuesta == 1
            nota = f"{'Se eliminará' if borrar_cache else 'Se conservará'} el entorno: {cache / 'motor-venv'}"
        if nota:
            resumen.append(nota)
        confirmar = _menu_curses(stdscr, "DESINSTALADOR", "¿Confirmas la desinstalación?",
                                  ["Sí, desinstalar", "No, cancelar", "Volver a instalaciones"],
                                  resumen, inicial=1, pasos="2/2 CONFIRMACIÓN")
        if confirmar == 0:
            return seleccion, cache, borrar_cache
        if confirmar == 1:
            return None
        # Esc y Volver regresan sin realizar cambios.


def desinstalar() -> int:
    """Descubre y elimina instalaciones administradas solo tras confirmación explícita."""
    if os.name == "nt":
        print("El desinstalador con limpieza del PATH está disponible por ahora en macOS y Linux.", file=sys.stderr)
        return 2
    if not _terminal_interactiva():
        print("El desinstalador requiere una terminal interactiva para confirmar el borrado.", file=sys.stderr)
        return 2
    try:
        halladas = _instalaciones_encontradas()
        if not halladas:
            print("No se encontraron instalaciones administradas de Translator Project.")
            return 0
        if sys.stdin.isatty() and sys.stdout.isatty() and os.environ.get("TERM") != "dumb":
            try:
                import curses
                plan = curses.wrapper(_seleccion_desinstalacion_curses, halladas)
            except ImportError:
                pass
            except curses.error:
                print("La terminal no admite el menú visual; usaré el modo de texto.")
            else:
                if plan is None:
                    print("Cancelado; no se modificó nada.")
                    return 0
                with _sesion_visual("DESINSTALACIÓN · RESULTADO"):
                    return _ejecuta_desinstalacion(*plan)
        return _desinstalar_confirmado(halladas)
    except (KeyboardInterrupt, EOFError):
        print("\nDesinstalación interrumpida.")
        return 130
    except (OSError, ValueError) as error:
        print(f"No se pudo completar la desinstalación: {error}", file=sys.stderr)
        return 1


def _desinstalar_confirmado(halladas) -> int:
    """Alternativa numerada legible sin ANSI; conserva los atajos anteriores."""
    _titulo("Desinstalador", "Selecciona las instalaciones administradas que quieres quitar")
    _seccion("1/2", "Instalaciones")
    lineas = [f"[{i}] {ruta} · comando: {datos.get('command', 'no registrado')}"
              for i, (ruta, datos) in enumerate(halladas, 1)]
    lineas.extend([f"[{len(halladas)+1}] Todas", f"[{len(halladas)+2}] Cancelar"])
    _panel(f"{len(halladas)} instalación(es) detectada(s)", lineas)
    opcion = input("  Elige el número de la opción: ").strip().lower()
    if opcion in ("q", "salir", "cancelar", str(len(halladas)+2)):
        print("Cancelado; no se modificó nada.")
        return 0
    if opcion in ("a", "todas", str(len(halladas)+1)):
        seleccion = halladas
    elif opcion.isdigit() and 1 <= int(opcion) <= len(halladas):
        seleccion = [halladas[int(opcion) - 1]]
    else:
        print("Selección inválida; no se modificó nada.", file=sys.stderr)
        return 1
    resumen, cache, puede_borrar, nota = _resumen_desinstalacion(seleccion, halladas)
    _seccion("2/2", "Resumen y confirmación")
    _panel("SE QUITARÁ", resumen)
    borrar_cache = False
    if puede_borrar:
        _panel("OPCIÓN ADICIONAL", [f"Entorno del motor: {cache / 'motor-venv'}",
                                    "Contiene dependencias compartidas; los modelos están en cada app."])
        borrar_cache = input("¿Eliminar también ese entorno y caché? [S/N]: ").strip().lower() in ("s", "si", "sí", "y", "yes")
    elif nota:
        print(nota)
    confirmar = input("\n¿Continuar con la desinstalación? [S/N]: ").strip().lower()
    if confirmar not in ("s", "si", "sí", "y", "yes"):
        print("Cancelado; no se modificó nada.")
        return 0
    return _ejecuta_desinstalacion(seleccion, cache, borrar_cache)


def _ejecuta_desinstalacion(seleccion, cache: Path, borrar_cache: bool) -> int:
    cache_motor = cache / "motor-venv"
    total_quitados = total_preservados = 0
    perfiles = set()
    for destino, datos in seleccion:
        if datos.get("path_profile"):
            perfiles.add(Path(datos["path_profile"]).expanduser())
        try:
            quitados, preservados = _quita_archivos_gestionados(destino, datos)
            total_quitados += quitados
            total_preservados += preservados
            for launcher in _candidatos_launcher(destino):
                launcher.unlink(missing_ok=True)
            if str(destino.resolve()) in _lee_registro():
                _actualiza_registro(destino, False)
            print(f"  Quitada: {destino}")
        except (OSError, ValueError) as error:
            print(f"No se pudo completar {destino}: {error}", file=sys.stderr)
            return 1
    if not _hay_lanzadores_gestionados():
        for perfil in perfiles:
            _quita_bloque_path(perfil)
    if borrar_cache:
        if _cache_propio(cache) and not _hay_lanzadores_gestionados():
            shutil.rmtree(cache_motor)
            print("Se quitó el entorno y caché del motor local.")
        else:
            print("Se conservó el entorno: no se pudo comprobar que fuera seguro quitarlo.")
    print(f"Se quitaron {total_quitados} elementos de Translator Project.")
    if total_preservados:
        print(f"Se conservaron {total_preservados} elementos no verificables o añadidos por el usuario (incluidos modelos antiguos sin inventario).")
    return 0


def _verifica_launcher_disponible(comando: str, destino: Path) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", comando):
        raise ValueError("nombre de comando inválido")
    _lee_registro()  # No sobrescribir un registro ajeno o inaccesible.
    ejecutable = _directorio_launcher() / comando
    if ejecutable.is_symlink() or ejecutable.parent.is_symlink():
        raise FileExistsError(f"ya existe un enlace en {ejecutable}; no se sobrescribe")
    if not ejecutable.exists():
        return
    if (not ejecutable.is_file() or not _valida_instalacion(destino)
            or ejecutable.read_text(encoding="utf-8", errors="replace") != _contenido_launcher(destino / "translate.py")):
        raise FileExistsError(f"el comando pertenece a otra instalación o programa: {ejecutable}")


def ejecutar() -> int:
    if os.name == "nt":
        print("El asistente de instalación con comando PATH está disponible por ahora en macOS y Linux.",
              file=sys.stderr)
        return 2
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("El asistente requiere una terminal interactiva.", file=sys.stderr)
        print("Para instalar un modelo directamente: translate.py --instalar --desde en --idioma es-MX",
              file=sys.stderr)
        return 2

    try:
        usar_curses = False
        reutilizar = False
        agregar_path = None
        if os.environ.get("TERM") != "dumb":
            try:
                import curses
            except ImportError as error:
                print(f"La interfaz de pantalla completa no está disponible ({error}); usaré el modo de texto.")
            else:
                try:
                    configuracion, codigo, reutilizar, agregar_path = curses.wrapper(_flujo_curses, catalogo())
                    if configuracion is None:
                        return codigo
                    destino, comando, modelos = configuracion
                    usar_curses = True
                except curses.error as error:
                    print(f"La terminal no pudo abrir la interfaz de pantalla completa ({error}); usaré el modo de texto.")
        if not usar_curses:
            _titulo("Asistente de instalación", "Prepararemos la app, el comando y los modelos locales")
            _titulo("Paso 1 de 5 · Ubicación", "Elige dónde vivirá la aplicación")
            destino = _elige_carpeta()
            _titulo("Paso 2 de 5 · Comando", "Elige cómo abrir Translator Project desde terminal")
            comando = _elige_comando()
            modelos = _elige_modelos(catalogo())
            _titulo("Paso 4 de 5 · Resumen")
            _panel("CONFIGURACIÓN", [str(destino), comando, ", ".join(f"{m['from']}→{m['to']}" for m in modelos)])
            correctos, errores = revisar_requisitos(destino, comando, modelos)
            _titulo("Paso 5 de 5 · Validación", "Todavía no se han cambiado archivos ni instalado dependencias")
            for nota in correctos:
                _estado(nota)
            if errores:
                for error in errores:
                    print(f"  ! {error}", file=sys.stderr)
                print("\nNo se inició la instalación. Corrige los puntos indicados y vuelve a ejecutar el asistente.",
                      file=sys.stderr)
                return 1
            _titulo("Validación · Confirmación", "Revisa el resumen y confirma para continuar")
            _estado("Todos los requisitos previos están listos.")
            _verifica_launcher_disponible(comando, destino)
            total = _descarga_estimada(destino, modelos)
            resumen = [f"Aplicación: {destino}"]
            if (destino / ".translator-install.json").is_file():
                resumen.append("Actualización: conserva modelos y archivos añadidos")
            resumen.extend([f"Comando: {comando}",
                            "Modelos: " + ", ".join(m["from"] + "→" + m["to"] for m in modelos),
                            f"Descarga de modelos: aproximadamente {_bytes_legibles(total)}"])
            _panel("RESUMEN", resumen)
            reutilizar = _requiere_reutilizacion(destino)
            if reutilizar:
                _panel("REUTILIZAR CARPETA EXISTENTE", [
                    "Se conservarán los archivos y modelos previos sin sobrescribir datos ajenos.",
                    "Solo se agregarán los archivos propios del programa y los modelos nuevos seleccionados."])
                confirmar = input("\n¿Reutilizar esta carpeta e instalar? [S/N]: ").strip().lower()
                aceptado = confirmar in ("s", "si", "sí")
            else:
                confirmar = input("\n¿Continuar con la instalación? [S/n]: ").strip().lower()
                aceptado = confirmar in ("", "s", "si", "sí")
            if not aceptado:
                print("Instalación cancelada; no se copiaron archivos.")
                return 0
            directorio = _directorio_launcher()
            agregar_path = False
            if str(directorio) not in os.environ.get("PATH", "").split(os.pathsep):
                perfil = _perfil_shell()
                if not perfil.is_symlink() and (not perfil.exists() or perfil.is_file()) and _ruta_escribible(perfil):
                    print(f"El comando se instalará en {directorio}.")
                    agregar_path = input(f"¿Añadir un bloque identificado al PATH en {perfil}? [s/N]: ").strip().lower() in ("s", "sí", "si")

        with _sesion_visual("INSTALACIÓN · PASO 5/5"):
            return _instala_configuracion(destino, comando, modelos, permitir_reutilizar=reutilizar, agregar_path=agregar_path)
    except (KeyboardInterrupt, EOFError):
        print("\nInstalación interrumpida; si ya había empezado, vuelve a ejecutar el asistente para completarla.")
        return 130
    except (OSError, ValueError, RuntimeError) as error:
        print(f"No se pudo completar la instalación: {error}", file=sys.stderr)
        return 1


def _instala_configuracion(destino: Path, comando: str, modelos: list[dict],
                          *, permitir_reutilizar: bool = False, agregar_path: bool | None = None) -> int:
    print("\nCopiando la aplicación...")
    _verifica_launcher_disponible(comando, destino)
    nueva = _copia_aplicacion(destino, permitir_reutilizar=permitir_reutilizar)
    launcher = _instala_launcher(comando, destino)
    _guarda_configuracion(destino, comando, None)
    en_path = _agrega_path(launcher.parent, autorizado=agregar_path)
    _guarda_configuracion(destino, comando, en_path)
    disponible_path = en_path is not False
    if not disponible_path:
        print(f"El comando quedó instalado en {launcher}; esa carpeta no se agregó al PATH.")

    fallidos = []
    for modelo in modelos:
        par = f"{modelo['from']} → {modelo['to']}"
        print(f"\nInstalando el modelo {par} ({modelo['license']})...")
        codigo = _ejecuta_modelo([
            sys.executable, str(destino / "translate.py"), "--instalar",
            "--desde", _codigo_para_cli(modelo["from"]),
            "--idioma", _codigo_para_cli(modelo["to"])
        ], env={**os.environ, "PYTHONUNBUFFERED": "1", "PIP_NO_COLOR": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1"})
        if codigo:
            fallidos.append(par)

    if fallidos:
        print("\nLa aplicación quedó instalada, pero no todos los modelos se pudieron instalar.")
        print("Modelos pendientes: " + ", ".join(fallidos))
        for modelo in modelos:
            par = f"{modelo['from']} → {modelo['to']}"
            if par in fallidos:
                print(f"  Reintenta solo este modelo: {shlex.quote(str(launcher))} --instalar --desde "
                      f"{_codigo_para_cli(modelo['from'])} --idioma {_codigo_para_cli(modelo['to'])}")
        return 1
    print("\nAplicación instalada." if nueva else "\nAplicación actualizada.")
    print(f"Prueba el comando: {comando} --estado")
    if not disponible_path:
        print(f"O ejecútalo ahora como: {launcher} --estado")
    elif isinstance(en_path, Path):
        print("Abre una terminal nueva para que se aplique el PATH actualizado.")
    return 0
