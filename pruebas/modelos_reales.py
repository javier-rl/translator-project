"""Puerta de publicación: ambos modelos base deben traducir frases reales offline."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import translate as T


def prueba(desde, hasta, frases, palabras):
    motor = T.abrir_motor_local(None, desde, hasta)
    salida = motor.traduce_frases(frases)
    print(f"{desde} → {hasta}: {salida}")
    assert len(salida) == len(frases), "cantidad de resultados incorrecta"
    for origen, traduccion, opciones in zip(frases, salida, palabras):
        assert traduccion.strip() and traduccion.casefold() != origen.casefold(), (origen, traduccion)
        assert any(p in traduccion.casefold() for p in opciones), (origen, traduccion, opciones)
    assert len(set(salida)) == len(salida), "el modelo repitió la misma salida"
    if (desde, hasta) == ("es", "en"):
        for _ in range(3):
            assert motor.traduce_frases(frases) == salida, "la inferencia BPE no fue estable"


if __name__ == "__main__":
    prueba("en", "es", ["The sun is shining.", "The house is red."], [("sol",), ("casa",)])
    prueba("es", "en", ["El sol brilla.", "La casa es roja."], [("sun",), ("house", "home")])
