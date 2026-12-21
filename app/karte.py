"""Stammdaten und Berechnungen für die Karteikarte.

Weinfarben, Geschmacksprofil, Aromen, Speisen und Anlässe. Aromen und ihre Gruppen
folgen dem Aromen-Rad aus dem Design-Dokument.
"""

from __future__ import annotations

import math
import re
from datetime import date

# ---------------------------------------------------------------- Weinfarbe

DEPTHS = ["blass", "mittel", "tief"]
DEPTH_ADJECTIVE = {"blass": "blasses", "mittel": "mittleres", "tief": "tiefes"}

# Schlüssel: (Name, Farbfamilie, Hex für blass / mittel / tief)
HUES = {
    "zitronengelb": ("Zitronengelb", "Weiß", ("#F6F2C9", "#EEE59A", "#E3D46A")),
    "goldgelb": ("Goldgelb", "Weiß", ("#F3E3A6", "#E8CB6E", "#D9AE3E")),
    "bernstein": ("Bernstein", "Weiß", ("#E7C089", "#D49A4E", "#B8742A")),
    "rosa": ("Rosa", "Rosé", ("#F7D3D6", "#F0AEB6", "#E38493")),
    "lachs": ("Lachs", "Rosé", ("#F8D2C2", "#F1AE95", "#E58C6E")),
    "orange": ("Orange", "Rosé", ("#F3C9A3", "#E9A673", "#D9834A")),
    "purpur": ("Purpur", "Rot", ("#8E3B6E", "#6E1F55", "#4A0E3C")),
    "rubin": ("Rubin", "Rot", ("#B5344A", "#941B33", "#6B0F24")),
    "granat": ("Granat", "Rot", ("#A2413A", "#82272A", "#5E1A1F")),
    "ziegelrot": ("Ziegelrot", "Rot", ("#B5603E", "#9A4A2E", "#74351F")),
}
FAMILIES = ["Weiß", "Rosé", "Rot"]

# Farbtupfer, solange nur die Weinart bekannt ist
TYPE_HEX = {
    "Rot": "#941B33", "Weiß": "#EEE59A", "Rosé": "#F0AEB6",
    "Schaumwein": "#F3E3A6", "Süßwein": "#D9AE3E", "Orange": "#D49A4E",
}
TYPE_NAME = {"Rot": "Rotwein", "Weiß": "Weißwein", "Rosé": "Roséwein", "Orange": "Orangewein"}


def color_hex(hue: str | None, depth: str | None, wine_type: str | None = None) -> str | None:
    if hue in HUES and depth in DEPTHS:
        return HUES[hue][2][DEPTHS.index(depth)]
    return TYPE_HEX.get(wine_type)


def color_name(hue: str | None, depth: str | None) -> str | None:
    if hue in HUES and depth in DEPTHS:
        return f"{DEPTH_ADJECTIVE[depth]} {HUES[hue][0]}"
    return None


# ---------------------------------------------------------------- Geschmacksprofil

# Reihenfolge im Uhrzeigersinn, beginnend oben
PROFILE = [
    ("profile_body", "Körper"),
    ("profile_sweet", "Süße"),
    ("profile_tannin", "Tannin"),
    ("profile_acid", "Säure"),
    ("profile_alcohol", "Alkohol"),
]
LEVELS = ["keine Angabe", "niedrig", "mittel-minus", "mittel", "mittel-plus", "hoch"]

RADAR = {"width": 340, "height": 244, "cx": 170, "cy": 134, "r": 84}


def _point(index: int, radius: float) -> tuple[float, float]:
    angle = math.radians(-90 + 72 * index)
    return (round(RADAR["cx"] + radius * math.cos(angle), 1),
            round(RADAR["cy"] + radius * math.sin(angle), 1))


def _polygon(radii) -> str:
    return " ".join("{},{}".format(*_point(i, r)) for i, r in enumerate(radii))


def radar(values: list[int | None]) -> dict:
    """Geometrie des Fünfecks. Fehlende Werte liegen in der Mitte."""
    r = RADAR["r"]
    levels = [v or 0 for v in values]
    axes = []
    for i, (key, label) in enumerate(PROFILE):
        x, y = _point(i, r + 14)
        anchor = "middle" if i == 0 else ("start" if i in (1, 2) else "end")
        axes.append({
            "key": key, "label": label, "level": LEVELS[levels[i]], "anchor": anchor,
            "end": _point(i, r), "dot": _point(i, r * levels[i] / 5), "value": levels[i],
            "x": x, "y": y - 14 if i == 0 else y,
        })
    return {
        **RADAR, "axes": axes, "known": any(levels),
        "rings": [_polygon([r * step / 5] * 5) for step in range(1, 6)],
        "area": _polygon([r * v / 5 for v in levels]),
        "summary": ", ".join(f"{a['label']} {a['level']}" for a in axes),
    }


# ---------------------------------------------------------------- Aromen

AROMA_GROUPS = {
    "dunkel": ("Dunkle Frucht", "primär", "#8E3044"),
    "rot": ("Rote Frucht", "primär", "#C8281E"),
    "trocken": ("Trockenobst", "primär", "#C4473A"),
    "tropen": ("Tropenfrucht", "primär", "#DE8420"),
    "baum": ("Baumfrucht und Melone", "primär", "#DBA331"),
    "zitrus": ("Zitrus", "primär", "#DCC03C"),
    "bluete": ("Blüte", "primär", "#97A6B3"),
    "kraut": ("Gemüse und Kräuter", "primär", "#9BA344"),
    "gewuerz": ("Gewürz", "primär", "#A596A8"),
    "erde": ("Erde und Anderes", "sekundär", "#B8993F"),
    "ausbau": ("Ausbau und Reife", "tertiär", "#B9703A"),
}

# Je Gruppe: (Name, Icon). Mehrere Aromen dürfen sich ein Icon teilen, bis es ein eigenes gibt.
_AROMAS = {
    "dunkel": [
        ("Schwarzkirsche", "kirsche"), ("Schwarze Johannisbeere", "johannisbeere"),
        ("Brombeere", "brombeere"), ("Heidelbeere", "heidelbeere"),
        ("Boysenbeere", "brombeere"), ("Olive", "olive"), ("Pflaume", "pflaume"),
    ],
    "rot": [
        ("Kirsche", "kirsche"), ("Cranberry", "cranberry"), ("Granatapfel", "granatapfel"),
        ("Himbeere", "himbeere"), ("Rote Johannisbeere", "johannisbeere"),
        ("Rote Pflaume", "pflaume"), ("Sauerkirsche", "kirsche"), ("Erdbeere", "erdbeere"),
        ("Tomate", "tomate"),
    ],
    "trocken": [
        ("Dattel", "dattel"), ("Drachenfrucht", "drachenfrucht"), ("Feige", "feige"),
        ("Früchtekuchen", "kuchen"), ("Rosinen", "rosinen"),
    ],
    "tropen": [
        ("Kaugummi", "kaugummi"), ("Guave", "guave"), ("Kiwi", "kiwi"), ("Litschi", "litschi"),
        ("Mango", "mango"), ("Ananas", "ananas"),
    ],
    "baum": [
        ("Apfel", "apfel"), ("Aprikose", "pfirsich"), ("Nektarine", "pfirsich"),
        ("Honigmelone", "melone"), ("Pfirsich", "pfirsich"), ("Birne", "birne"),
        ("Quitte", "quitte"),
    ],
    "zitrus": [
        ("Grapefruit", "orange"), ("Zitrone", "zitrone"), ("Limette", "limette"),
        ("Orangenmarmelade", "marmelade"), ("Orange", "orange"),
    ],
    "bluete": [
        ("Akazie", "zweig"), ("Holunderblüte", "dolde"), ("Hibiskus", "hibiskus"),
        ("Geißblatt", "bluete"), ("Iris", "iris"), ("Jasmin", "bluete"),
        ("Lavendel", "lavendel"), ("Flieder", "lavendel"), ("Pfingstrose", "rose"),
        ("Potpourri", "bluete"), ("Rose", "rose"), ("Veilchen", "veilchen"),
    ],
    "kraut": [
        ("Gras", "gras"), ("Grüne Paprika", "paprika"), ("Paprikablüten", "bluete"),
        ("Schwarzer Tee", "tee"), ("Getrocknete Kräuter", "zweig"),
        ("Eukalyptus", "eukalyptus"), ("Fenchel", "fenchel"), ("Stachelbeere", "stachelbeere"),
        ("Grüne Mandeln", "mandel"), ("Minze", "minze"), ("Oregano", "zweig"),
        ("Thymian", "zweig"), ("Tomatenblätter", "minze"),
    ],
    "gewuerz": [
        ("Anis", "anis"), ("Fünf-Gewürze-Pulver", "anis"), ("Schwarzer Pfeffer", "pfeffer"),
        ("Zimt", "zimt"), ("Roter Pfeffer", "pfeffer"), ("Weißer Pfeffer", "pfeffer"),
    ],
    "erde": [
        ("Butter", "butter"), ("Sahne", "sahne"), ("Brioche", "brioche"), ("Honig", "honig"),
        ("Pilze", "pilz"), ("Blumenerde", "topf"), ("Tontopf", "topf"), ("Schiefer", "schiefer"),
        ("Schotter", "stein"), ("Nasser Kies", "stein"), ("Vulkangestein", "vulkan"),
        ("Petroleum", "petroleum"), ("Rauch", "rauch"), ("Teer", "petroleum"),
        ("Pökelfleisch", "fleisch"), ("Lagerbier", "bier"),
    ],
    "ausbau": [
        ("Vanille", "vanille"), ("Zedernholz", "zeder"), ("Tabak", "tabak"), ("Leder", "leder"),
        ("Kaffee", "kaffee"), ("Espresso", "kaffee"), ("Schokolade", "schokolade"),
        ("Nüsse", "nuss"), ("Trockenobst", "rosinen"), ("Backgewürze", "zimt"),
        ("Zigarrenkiste", "zigarre"), ("Kokosnuss", "kokosnuss"), ("Coca-Cola", "cola"),
    ],
}


def slug(text: str) -> str:
    text = text.strip().lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


AROMAS = {
    slug(name): {"key": slug(name), "name": name, "icon": icon, "group": group,
                 "hex": AROMA_GROUPS[group][2]}
    for group, entries in _AROMAS.items() for name, icon in entries
}
AROMA_ORDER = {key: i for i, key in enumerate(AROMAS)}


def aroma_picker() -> list[dict]:
    return [
        {"key": g, "name": name, "stage": stage, "hex": hex_,
         "aromas": [a for a in AROMAS.values() if a["group"] == g]}
        for g, (name, stage, hex_) in AROMA_GROUPS.items()
    ]


# ---------------------------------------------------------------- Speisen und Anlässe

FOODS = ["Rind", "Wild", "Geflügel", "Fisch", "Meeresfrüchte", "Pasta", "Pizza", "Käse",
         "Vegetarisch", "Asiatisch", "Dessert"]
OCCASIONS = ["Feierabend", "Grillabend", "Festessen", "Aperitif", "Mit Gästen", "Geschenk"]


def clean_tags(values, known: list[str]) -> list[str]:
    """Schlagworte säubern: Leerzeichen, Dubletten und Schreibweise der festen Liste."""
    canon = {k.casefold(): k for k in known}
    result = {}
    for value in values:
        value = " ".join(str(value).split())[:40]
        if value:
            result.setdefault(value.casefold(), canon.get(value.casefold(), value))
    return list(result.values())


# ---------------------------------------------------------------- Zeit

def wine_age(vintage: int | None, today: date) -> str | None:
    if not vintage or vintage > today.year:
        return None
    years = today.year - vintage
    if years == 0:
        return "Wein ist aus diesem Jahr"
    return f"Wein ist {years} Jahr{'e' if years != 1 else ''} alt"


def owned_since(start: date | None, today: date) -> str | None:
    if not start or start > today:
        return None
    days = (today - start).days
    months = (today.year - start.year) * 12 + today.month - start.month
    if today.day < start.day:
        months -= 1
    if days == 0:
        return "Seit heute bei dir"
    if months < 1:
        return f"Seit {days} Tag{'en' if days != 1 else ''} bei dir"
    if months < 24:
        return f"Seit {months} Monat{'en' if months != 1 else ''} bei dir"
    return f"Seit {months // 12} Jahren bei dir"
