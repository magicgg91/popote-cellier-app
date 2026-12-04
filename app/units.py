"""Unités de cuisine et lecture d'une ligne d'ingrédient en texte libre.

Les unités connues sont rangées sous une clé stable (`g`, `tbsp`, `pinch`…),
affichée par l'interface dans la langue choisie. Une unité inconnue reste
telle qu'elle a été saisie.
"""

from __future__ import annotations

import re
import unicodedata
from fractions import Fraction

# Clé : (famille, facteur dans l'unité de base de la famille).
# Les conversions ne se font qu'à l'intérieur d'une famille.
UNITS: dict[str, tuple[str, float]] = {
    "mg": ("mass", 0.001),
    "g": ("mass", 1),
    "kg": ("mass", 1000),
    "ml": ("volume", 1),
    "cl": ("volume", 10),
    "dl": ("volume", 100),
    "l": ("volume", 1000),
    "tsp": ("spoon", 1),
    "tbsp": ("spoon", 3),
    "cup": ("cup", 1),
    "glass": ("count", 1),
    "pinch": ("count", 1),
    "dash": ("count", 1),
    "drop": ("count", 1),
    "knob": ("count", 1),
    "handful": ("count", 1),
    "clove": ("count", 1),
    "slice": ("count", 1),
    "bunch": ("count", 1),
    "sprig": ("count", 1),
    "leaf": ("count", 1),
    "can": ("count", 1),
    "jar": ("count", 1),
    "sachet": ("count", 1),
    "packet": ("count", 1),
    "cube": ("count", 1),
    "stick": ("count", 1),
}

# Écritures reconnues, comparées une fois repliées (minuscules, sans accents,
# sans points ni espaces). Les unités « compte » ne sont reconnues que suivies
# de « de » : « 2 noix » reste un ingrédient, « 1 noix de beurre » une quantité.
# Exception : un nom en majuscule juste après (« 3 gousse(s) Ail », écriture
# de certains sites).
_ALIASES: dict[str, list[str]] = {
    "mg": ["mg", "milligramme", "milligrammes"],
    "g": ["g", "gr", "grs", "gramme", "grammes"],
    "kg": ["kg", "kgs", "kilo", "kilos", "kilogramme", "kilogrammes"],
    "ml": ["ml", "millilitre", "millilitres"],
    "cl": ["cl", "centilitre", "centilitres"],
    "dl": ["dl", "decilitre", "decilitres"],
    "l": ["l", "litre", "litres", "lt"],
    "tsp": [
        "cac", "cc", "cacafe", "cuilleracafe", "cuilleresacafe", "cuillereacafe", "cuilacafe",
        "cuillacafe", "petitecuillere", "petitescuilleres", "tsp",
    ],
    "tbsp": [
        "cas", "cs", "casoupe", "cuillerasoupe", "cuilleresasoupe", "cuillereasoupe", "cuilasoupe",
        "cuillasoupe", "grandecuillere", "grandescuilleres", "tbsp",
    ],
    "cup": ["tasse", "tasses", "mug", "mugs"],
    "glass": ["verre", "verres"],
    "pinch": ["pincee", "pincees"],
    "dash": ["trait", "traits", "filet", "filets"],
    "drop": ["goutte", "gouttes"],
    "knob": ["noix", "noisette"],
    "handful": ["poignee", "poignees"],
    "clove": ["gousse", "gousses"],
    "slice": ["tranche", "tranches"],
    "bunch": ["botte", "bottes", "bouquet", "bouquets"],
    "sprig": ["brin", "brins", "branche", "branches"],
    "leaf": ["feuille", "feuilles"],
    "can": ["boite", "boites", "conserve", "conserves"],
    "jar": ["pot", "pots", "bocal", "bocaux"],
    "sachet": ["sachet", "sachets"],
    "packet": ["paquet", "paquets"],
    "cube": ["cube", "cubes"],
    "stick": ["baton", "batons"],
}
ALIASES = {alias: key for key, aliases in _ALIASES.items() for alias in aliases}

_UNICODE_FRACTIONS = {"½": "1/2", "⅓": "1/3", "⅔": "2/3", "¼": "1/4", "¾": "3/4", "⅕": "1/5", "⅛": "1/8"}
_NUMBER = r"\d+(?:[.,]\d+)?(?:\s+\d+/\d+)?|\d+/\d+"
_QUANTITY = re.compile(rf"^(?P<min>{_NUMBER})(?:\s*(?:-|–|à|a|ou)\s*(?P<max>{_NUMBER}))?(?=\s|[^\d\s/.,]|$)\s*", re.IGNORECASE)
_BULLET = re.compile(r"^\s*(?:[-–•*·▪◦]|\d+[.)]\s)\s*")
_ABOUT = re.compile(r"^(?:env\.?|environ|~)\s*", re.IGNORECASE)
_OF = re.compile(r"^(?:de\s+|d['’]\s*)", re.IGNORECASE)
_QUALIFIER = re.compile(r"^((?:bien\s+)?(?:rases?|bomb[ée]es?|pleines?|g[ée]n[ée]reuses?|grosses?|petites?))\s+", re.IGNORECASE)
_HEADERS = {"ingredients", "ingredient", "les ingredients"}
_PLURAL_MARK = re.compile(r"(?<=\w)\((?:s|x|es)\)", re.IGNORECASE)


def fold(text: str) -> str:
    """Forme de comparaison : minuscules, sans accents (œ devient oe)."""
    text = text.lower().replace("œ", "oe").replace("æ", "ae")
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def _compact(text: str) -> str:
    return re.sub(r"[\s.]+", "", fold(text))


def parse_number(text: str) -> float:
    """« 1,5 », « 1/2 », « 1 1/2 » → nombre."""
    total = Fraction(0)
    for part in text.replace(",", ".").split():
        total += Fraction(part)
    return round(float(total), 4)


def normalize_unit(text: str) -> str:
    """Clé connue pour une unité écrite librement, sinon le texte nettoyé."""
    text = text.strip()
    return ALIASES.get(_compact(text), text)


def _split_unit(rest: str) -> tuple[str, str]:
    """Cherche une unité au début de `rest` (jusqu'à quatre mots)."""
    words = rest.split()
    for size in range(min(4, len(words)), 0, -1):
        key = ALIASES.get(_compact("".join(words[:size])))
        if not key:
            continue
        after = " ".join(words[size:])
        if UNITS[key][0] == "count" and not _OF.match(after) and not after[:1].isupper():
            continue
        return key, after
    return "", rest


def _split_note(text: str) -> tuple[str, str]:
    """« beurre froid, en dés » → (« beurre froid », « en dés ») ;
    « farine (type 55) » → (« farine », « type 55 »)."""
    notes = []
    match = re.search(r"\s*\(([^)]*)\)\s*", text)
    if match:
        notes.append(match.group(1).strip())
        text = (text[: match.start()] + " " + text[match.end() :]).strip()
    if "," in text:
        text, after = text.split(",", 1)
        notes.insert(0, after.strip())
    return text.strip(), ", ".join(n for n in notes if n)


# Préparation écrite après le nom, sans virgule : « oignon émincé », « persil finement haché »,
# « beurre en dés ». Elle passe dans la note, pour que la liste de courses dise « oignon ».
# Participes toujours « de préparation » ; les autres (râpé, pelé…) ne comptent qu'avec un
# des premiers (« oignon pelé et émincé »), car « gruyère râpé » ou « tomates pelées » s'achètent tels quels.
_PREP = re.compile(
    r"^(?:emince|cisele|hache|ecrase|presse|battu|fondu|coupe|epluche|lave|egoutte|denoyaute|epepine|"
    r"effeuille|equeute|emiette|ramolli)(?:e|s|es)?$"
)
_PREP_SOFT = re.compile(r"^(?:rape|pele|tranche|concasse|effile|seche)(?:e|s|es)?$")
_PREP_ADVERBS = {"finement", "grossierement", "tres", "bien", "fraichement"}
_CUTS = {"des", "rondelles", "lamelles", "morceaux", "cubes", "tranches", "julienne", "brunoise", "quartiers", "batonnets", "lanieres", "puree"}
_CUT_SIZES = {"petit", "petits", "petite", "petites", "gros", "grosse", "grosses", "fines", "fins", "fine", "minces", "mince"}
# « Viande hachée », « bœuf haché » : le produit acheté.
_MINCED_PRODUCTS = {"viande", "steak", "steaks", "boeuf", "porc", "veau", "agneau", "chair", "poulet", "dinde"}


def split_preparation(name: str) -> tuple[str, str]:
    """« oignon émincé » → (« oignon », « émincé ») ; sans préparation reconnue, le nom tel quel."""
    words = name.split()
    folded = [fold(word) for word in words]
    end, strong, minced = len(words), False, False
    while end > 1:
        last = folded[end - 1]
        if end >= 4 and folded[end - 3 : end] == ["a", "temperature", "ambiante"]:
            end, strong = end - 3, True
        elif last in _CUTS and end >= 3 and folded[end - 2] == "en":
            end, strong = end - 2, True
        elif last in _CUTS and end >= 4 and folded[end - 2] in _CUT_SIZES and folded[end - 3] == "en":
            end, strong = end - 3, True
        elif _PREP.match(last) or last == "pommade":
            strong, minced = True, minced or last.startswith("hache")
            end -= 1
        elif _PREP_SOFT.match(last) or last in _PREP_ADVERBS or last == "et":
            end -= 1
        else:
            break
    # Ne pas commencer la préparation par « et » ni par un adverbe laissé au nom.
    while end < len(words) and folded[end] == "et":
        end += 1
    if not strong or end == 0 or end == len(words) or (minced and folded[0] in _MINCED_PRODUCTS):
        return name, ""
    return " ".join(words[:end]), " ".join(words[end:])


def parse_line(line: str) -> dict:
    """Lit une ligne d'ingrédient : quantité (ou fourchette), unité, nom, note."""
    text = _PLURAL_MARK.sub("", _BULLET.sub("", line)).strip()
    for symbol, fraction in _UNICODE_FRACTIONS.items():
        text = re.sub(rf"(\d)\s*{symbol}", rf"\1 {fraction}", text).replace(symbol, fraction)
    text = _ABOUT.sub("", text)
    quantity = quantity_max = None
    unit = ""
    match = _QUANTITY.match(text)
    if match:
        quantity = parse_number(match.group("min"))
        if match.group("max"):
            quantity_max = parse_number(match.group("max"))
            if quantity_max <= quantity:
                quantity_max = None
        unit, text = _split_unit(text[match.end() :])
        qualifier = _QUALIFIER.match(text) if unit else None
        if qualifier:
            text = text[qualifier.end() :]
        text = _OF.sub("", text)
    name, note = _split_note(text)
    name, preparation = split_preparation(name)
    note = ", ".join(n for n in (preparation, note) if n)
    if match and qualifier:
        note = ", ".join(n for n in (qualifier.group(1), note) if n)
    return {"quantity": quantity, "quantity_max": quantity_max, "unit": unit, "name": name, "note": note}


def parse_list(text: str) -> list[dict]:
    """Lit une liste collée, une ligne par ingrédient. Une ligne terminée par
    « : » ou commençant par « Pour » sans chiffre ouvre un groupe."""
    items, group = [], ""
    for raw in text.splitlines():
        line = _BULLET.sub("", raw).strip()
        if not line:
            continue
        folded = fold(line).rstrip(" :")
        if folded in _HEADERS:
            continue
        if line.endswith(":") or (folded.startswith("pour ") and not re.search(r"\d", line) and len(line) <= 60):
            group = line.rstrip(" :")
            continue
        item = parse_line(line)
        if item["name"]:
            items.append({"group": group, **item})
    return items
