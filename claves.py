"""Las claves de este paquete: de dónde sale cada una, sin enseñarla nunca.

Por este orden: la variable de entorno; el `.env` en la raíz del paquete (lo que rellenas tú; no se sube a ningún
sitio); y el fichero que señale `TRADUCOR_CLAVES`, si lo hay.

El paquete no necesita ninguna clave para funcionar: todo es gratis y sin cuentas. La única que admite es el correo
opcional de MyMemory, que sube el tope diario de 5 000 a 50 000 caracteres (también gratis, y también sin cuenta).

    from claves import clave
    clave("TRADUCOR_EMAIL")                # la devuelve, o None si no hay ninguna
    python claves.py                       # qué claves hay (sin su valor)
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
FICHEROS = [RAIZ / ".env"]
if os.environ.get("TRADUCOR_CLAVES"):
    FICHEROS.append(Path(os.environ["TRADUCOR_CLAVES"]))
TODAS = ("TRADUCOR_EMAIL",)


class FaltaClave(RuntimeError):
    pass


def _de_fichero(nombre: str) -> str | None:
    for f in FICHEROS:
        if not f.is_file():
            continue
        for linea in f.read_text(encoding="utf-8-sig").splitlines():
            m = re.match(r"^\s*([A-Z_0-9]+)\s*=\s*(.*)$", linea)
            if m and m.group(1) == nombre and m.group(2).strip():
                return m.group(2).strip().strip("\"'")
    return None


def clave(nombre: str, obligatoria: bool = False) -> str | None:
    """La clave de ese nombre, o None. Sin claves obligatorias: este paquete funciona sin cuentas."""
    v = (os.environ.get(nombre) or "").strip() or _de_fichero(nombre)
    if not v and obligatoria:
        raise FaltaClave(f"falta {nombre}: ponla en el entorno o en {RAIZ / '.env'} (una línea {nombre}=...)")
    return v or None


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for n in TODAS:
        v = clave(n)
        print(f"{n:22} {'puesta (…' + v[-4:] + ')' if v else 'no puesta'}")
