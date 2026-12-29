#!/usr/bin/env python3
"""El trabajador del motor local: traduce frases en un proceso aparte.

Este archivo NO lo ejecuta el programa principal, sino el Python del entorno propio del motor (el que tiene
CTranslate2, SentencePiece y Sacremoses). El programa principal, que puede estar corriendo con otro Python que no
tiene esas librerías, le pasa las frases por la entrada estándar y lee las traducciones por la salida estándar.

    python motor_local.py <carpeta-del-modelo> [<desde> <hasta>]

Habla en JSON, una línea por mensaje:
    entra   {"frases": ["uno", "dos"]}
    sale    {"traducciones": ["uno", "dos"], "dispositivo": "mps"}
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

# para que este archivo encuentre a translate.py, que está en la misma carpeta
sys.path.insert(0, str(Path(__file__).resolve().parent))

import translate as T  # noqa: E402


def main() -> None:
    carpeta = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    desde = sys.argv[2] if len(sys.argv) > 2 else "en"
    hasta = sys.argv[3] if len(sys.argv) > 3 else "es"
    local = T._Local(carpeta, desde, hasta)
    salida = sys.stdout

    def responde(datos: dict) -> None:
        salida.write(json.dumps(datos, ensure_ascii=False) + "\n")
        salida.flush()

    # la primera línea dice qué dispositivo se usaría, para que el programa principal lo diga también
    responde({"dispositivo": local.dispositivo_preferido})

    for linea in sys.stdin:
        linea = linea.strip()
        if not linea:
            continue
        try:
            frases = json.loads(linea).get("frases") or []
            traducidas = local.traduce_frases(frases)
            responde({"traducciones": traducidas, "dispositivo": local.dispositivo})
        except Exception as e:
            responde({"error": str(e)})


if __name__ == "__main__":
    main()
