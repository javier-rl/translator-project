"""Los idiomas y acentos que este paquete sabe traducir, y el guion con el que se pide cada uno.

La tabla es propia de este paquete. De cada idioma guarda su nombre en español y en su idioma, el acento o el
mercado al que pertenece, y el `guion`: cómo se le pide ese texto al motor de traducción para que suene a ese
mercado y no a otro.

    import idiomas
    idiomas.IDIOMAS["es-MX"]["nombre"]      -> 'Español (México)'
    idiomas.IDIOMAS["es-MX"]["guion"]       -> 'español de Latinoamérica (neutro, voz mexicana)'

Los códigos (`es-MX`, `es-ES`, `en-GB`) son para las personas. Al motor se le pasa siempre el código base (`es`,
`en`), que es el que entiende.
"""
from __future__ import annotations

import os
from pathlib import Path

CACHE = Path(os.environ.get("TRADUCOR_CACHE") or Path.home() / ".cache" / "traductor")

# clave: (código, nombre en español, nombre en su idioma, acento, código ISO del país,
#         cómo se pide el texto)
_TABLA = [
    ("es-ES", "Español", "Español", "España", "es", "español de España"),
    ("es-MX", "Español", "Español", "México", "mx", "español de Latinoamérica (neutro, voz mexicana)"),
    ("es-AR", "Español", "Español", "Argentina", "ar", "español de Argentina (rioplatense, con voseo)"),
    ("es-CO", "Español", "Español", "Colombia", "co", "español de Colombia"),
    ("es-DO", "Español", "Español", "República Dominicana", "do", "español de la República Dominicana"),
    ("es-PA", "Español", "Español", "Panamá", "pa", "español de Panamá"),
    ("es-PR", "Español", "Español", "Puerto Rico", "pr", "español de Puerto Rico"),
    ("es-BO", "Español", "Español", "Bolivia", "bo", "español de Bolivia"),
    ("en", "Inglés", "English", "Estados Unidos", "us", "inglés americano"),
    ("en-GB", "Inglés", "English", "Reino Unido", "gb", "inglés británico"),
    ("en-AU", "Inglés", "English", "Australia", "au", "inglés australiano"),
    ("en-CA", "Inglés", "English", "Canadá", "ca", "inglés de Canadá"),
    ("en-IE", "Inglés", "English", "Irlanda", "ie", "inglés de Irlanda"),
    ("en-IN", "Inglés", "English", "India", "in", "inglés de la India"),
    ("en-SG", "Inglés", "English", "Singapur", "sg", "inglés de Singapur"),
    ("en-ZA", "Inglés", "English", "Sudáfrica", "za", "inglés de Sudáfrica"),
    ("pt-BR", "Portugués", "Português", "Brasil", "br", "portugués de Brasil"),
    ("pt-PT", "Portugués", "Português", "Portugal", "pt", "portugués de Portugal"),
    ("fr-FR", "Francés", "Français", "Francia", "fr", "francés de Francia"),
    ("fr-CA", "Francés", "Français", "Canadá", "ca", "francés de Quebec"),
    ("fr-MA", "Francés", "Français", "Marruecos", "ma", "francés de Marruecos"),
    ("de-DE", "Alemán", "Deutsch", "Alemania", "de", "alemán"),
    ("it-IT", "Italiano", "Italiano", "Italia", "it", "italiano"),
    ("nl-NL", "Neerlandés", "Nederlands", "Países Bajos", "nl", "neerlandés de los Países Bajos"),
    ("pl-PL", "Polaco", "Polski", "Polonia", "pl", "polaco"),
    ("sv-SE", "Sueco", "Svenska", "Suecia", "se", "sueco"),
    ("da-DK", "Danés", "Dansk", "Dinamarca", "dk", "danés"),
    ("no-NO", "Noruego", "Norsk", "Noruega", "no", "noruego (bokmål)"),
    ("fi-FI", "Finés", "Suomi", "Finlandia", "fi", "finés"),
    ("cs-CZ", "Checo", "Čeština", "Chequia", "cz", "checo"),
    ("sk-SK", "Eslovaco", "Slovenčina", "Eslovaquia", "sk", "eslovaco"),
    ("hu-HU", "Húngaro", "Magyar", "Hungría", "hu", "húngaro"),
    ("ro-RO", "Rumano", "Română", "Rumanía", "ro", "rumano"),
    ("hr-HR", "Croata", "Hrvatski", "Croacia", "hr", "croata"),
    ("bg-BG", "Búlgaro", "Български", "Bulgaria", "bg", "búlgaro"),
    ("ru-RU", "Ruso", "Русский", "Rusia", "ru", "ruso"),
    ("uk-UA", "Ucraniano", "Українська", "Ucrania", "ua", "ucraniano"),
    ("el-GR", "Griego", "Ελληνικά", "Grecia", "gr", "griego"),
    ("tr-TR", "Turco", "Türkçe", "Turquía", "tr", "turco"),
    ("ar-SA", "Árabe", "العربية", "Arabia Saudí", "sa", "árabe estándar moderno"),
    ("he-IL", "Hebreo", "עברית", "Israel", "il", "hebreo"),
    ("ka-GE", "Georgiano", "ქართული", "Georgia", "ge", "georgiano"),
    ("hi-IN", "Hindi", "हिन्दी", "India", "in", "hindi"),
    ("mr-IN", "Maratí", "मराठी", "India", "in", "maratí"),
    ("bn-BD", "Bengalí", "বাংলা", "Bangladés", "bd", "bengalí"),
    ("gu-IN", "Guyaratí", "ગુજરાતી", "India", "in", "guyaratí"),
    ("pa-IN", "Panyabí", "ਪੰਜਾਬੀ", "India", "in", "panyabí (gurmukhi)"),
    ("or-IN", "Oriya", "ଓଡ଼ିଆ", "India", "in", "oriya"),
    ("ta-IN", "Tamil", "தமிழ்", "India", "in", "tamil"),
    ("te-IN", "Telugu", "తెలుగు", "India", "in", "telugu"),
    ("kn-IN", "Canarés", "ಕನ್ನಡ", "India", "in", "canarés"),
    ("ml-IN", "Malayalam", "മലയാളം", "India", "in", "malayalam"),
    ("ur-IN", "Urdu", "اردو", "India", "in", "urdu"),
    ("id-ID", "Indonesio", "Bahasa Indonesia", "Indonesia", "id", "indonesio"),
    ("ms-MY", "Malayo", "Bahasa Melayu", "Malasia", "my", "malayo"),
    ("tl-PH", "Tagalo", "Tagalog", "Filipinas", "ph", "tagalo (filipino)"),
    ("vi-VN", "Vietnamita", "Tiếng Việt", "Vietnam", "vn", "vietnamita"),
]

IDIOMAS = {k: {"idioma": i, "nativo": n, "acento": a, "bandera": b, "guion": g,
               "base": k.split("-")[0],
               "nombre": f"{i} ({a})", "corto": k.split("-")[-1].upper() if "-" in k else "EN"}
           for k, i, n, a, b, g in _TABLA}


def nombre(codigo: str) -> str:
    """El nombre del idioma, como se le enseña a quien usa el programa."""
    i = IDIOMAS.get(codigo)
    return i["nombre"] if i else codigo


def guion(codigo: str) -> str:
    """Cómo se pide ese idioma: «español de Latinoamérica (neutro, voz mexicana)» y cosas así."""
    i = IDIOMAS.get(codigo)
    return i["guion"] if i else codigo


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    for k, i in IDIOMAS.items():
        print(f"{k:6} {i['nombre']:34} {i['nativo']:18} {i['guion']}")
