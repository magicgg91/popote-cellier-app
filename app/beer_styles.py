"""Couleur et style d'une bière : listes de codes (traduits dans l'interface) et rapprochement d'un texte.

Le style reste ouvert : un code de la liste, sinon le texte tel que la personne l'a saisi (« Autre… »).
Un texte importé (Untappd l'écrit en anglais, « Belgian Tripel », V and B en français, « Blonde - Triple »)
est rapproché d'une couleur et d'un style quand c'est possible ; sinon il est gardé tel quel.
"""

from __future__ import annotations

import json
import re
import sqlite3
import unicodedata

COLORS = ("blond", "white", "amber", "red", "brown", "black")

# Familles de styles, dans l'ordre de la liste de choix.
GROUPS = {
    "lager": ("lager", "pils", "bock"),
    "ale": ("pale_ale", "ipa", "neipa", "double_ipa", "session_ipa", "scotch_ale", "barley_wine"),
    "belgian": ("dubbel", "tripel", "quadrupel", "saison", "biere_de_garde", "belgian_strong"),
    "wheat": ("witbier", "weizen"),
    "dark": ("stout", "imperial_stout", "porter"),
    "sour": ("sour", "lambic", "fruit"),
    "seasonal": ("christmas",),
}
STYLES = tuple(code for codes in GROUPS.values() for code in codes)

# Mots de couleur, sur le texte sans accents ni majuscules.
_COLOR_WORDS = {
    "blond": r"blonde?s?|golden",
    "white": r"blanches?|white",
    "amber": r"ambrees?|amber",
    "red": r"rousses?|rouges?|red",
    "brown": r"brunes?|brown|bruin",
    "black": r"noires?|black",
}
_COLOR = [(code, re.compile(rf"\b(?:{words})\b")) for code, words in _COLOR_WORDS.items()]

# Style : le premier motif qui correspond l'emporte (les plus précis d'abord).
_STYLE = [
    ("neipa", r"neipa|new england|hazy|juicy ipa"),
    ("session_ipa", r"session ipa|ipa session|ipa - session"),
    ("double_ipa", r"double ipa|imperial ipa|dipa|triple ipa|ipa double|ipa imperiale?|ipa - (?:imperial|double|triple)"),
    ("ipa", r"ipa|india pale ale"),
    ("imperial_stout", r"imperial stout|stout imperial|stout - imperial|stout imperiale?|russian imperial"),
    ("stout", r"stout"),
    ("porter", r"porter"),
    ("quadrupel", r"quadrupel|quadruple|quad"),
    ("tripel", r"tripel|triple"),
    ("dubbel", r"dubbel|double"),
    ("saison", r"saison|farmhouse"),
    ("biere_de_garde", r"biere de garde"),
    ("belgian_strong", r"belgian strong|strong golden|strong dark|belge forte|forte belge"),
    ("witbier", r"witbier|wit|biere blanche belge"),
    ("weizen", r"dunkelweizen|weizenbock|hefeweizen|weizen|weissbier|weisse|hefeweisse|wheat beer|biere de ble"),
    ("lambic", r"lambic|lambiek|gueuze|geuze"),
    ("fruit", r"kriek|framboise|fruited|fruit(?:ee|e|s)?|aux fruits"),
    ("sour", r"sour|gose|berliner|wild ale|acide"),
    ("barley_wine", r"barley ?wine|barleywine"),
    ("scotch_ale", r"scotch ale|wee heavy|scottish"),
    ("pale_ale", r"pale ale|apa|bitter|esb"),
    ("bock", r"doppelbock|eisbock|maibock|bock"),
    ("pils", r"pilsner|pilsener|pils"),
    ("lager", r"lager|helles|marzen|dunkel|kellerbier|vienna"),
    ("christmas", r"christmas|noel|winter|hiver"),
]
_STYLE_RE = [(code, re.compile(rf"\b(?:{pattern})\b")) for code, pattern in _STYLE]
# Ce qui reste d'un texte sans couleur ni style ne dit rien de plus (« Blonde Ale », « Bière blonde »).
_EMPTY_REST = re.compile(r"^(?:\s|-|/|,|\.|ale|biere|beer|style|de|la|le)*$")


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFD", str(text or "").lower())
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).split())


def read(text: str | None) -> tuple[str | None, str | None]:
    """(couleur, style) d'un texte libre : codes quand ils sont reconnus ; un style inconnu reste en texte."""
    raw = " ".join(str(text or "").split())
    if not raw:
        return None, None
    if raw in STYLES:
        return None, raw
    folded = _fold(raw)
    color = next((code for code, pattern in _COLOR if pattern.search(folded)), None)
    style = next((code for code, pattern in _STYLE_RE if pattern.search(folded)), None)
    # Une blanche belge est une witbier ; une witbier est blanche.
    if style == "witbier":
        color = color or "white"
    if style:
        return color, style
    rest = folded
    for _, pattern in _COLOR:
        rest = pattern.sub(" ", rest)
    if color and _EMPTY_REST.match(rest):
        return color, None
    return color, raw[:120]


def apply(details: dict) -> dict:
    """Rapproche le style d'une bière (texte importé ou saisi) : couleur et style codés quand c'est possible.
    Une couleur déjà choisie n'est jamais remplacée."""
    style = details.get("style")
    if not style or style in STYLES:
        return details
    color, code = read(style)
    if color and not details.get("beer_color"):
        details["beer_color"] = color
    if code:
        details["style"] = code
    else:
        details.pop("style", None)
    return details


# Réglage qui marque le rapprochement des styles déjà enregistrés comme fait.
DONE_KEY = "beer_styles_normalized"


def normalize(conn: sqlite3.Connection) -> int:
    """Au premier démarrage de cette version : rapproche les styles de bière enregistrés en texte libre
    (venus d'Untappd ou de V and B). Une seule fois : un « Autre… » saisi ensuite n'est jamais touché.
    Renvoie le nombre de fiches modifiées."""
    if conn.execute("SELECT 1 FROM app_settings WHERE key = ?", (DONE_KEY,)).fetchone():
        return 0
    changed = 0
    rows = conn.execute("SELECT id, details FROM cellar_items WHERE type = 'beer' AND details LIKE '%\"style\"%'").fetchall()
    for row in rows:
        details = json.loads(row["details"] or "{}")
        before = dict(details)
        apply(details)
        if details != before:
            conn.execute("UPDATE cellar_items SET details = ? WHERE id = ?", (json.dumps(details, ensure_ascii=False), row["id"]))
            changed += 1
    conn.execute("INSERT INTO app_settings (key, value) VALUES (?, '1')", (DONE_KEY,))
    conn.commit()
    return changed
