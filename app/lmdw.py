"""Lecture d'une fiche produit de La Maison du Whisky (whisky.fr), à la demande.

La personne colle l'adresse d'une fiche ; le serveur la lit une fois (avec l'accord
de La Maison du Whisky), en tire un brouillon de fiche de cave, et la personne le
relit avant d'enregistrer. Sont repris : nom, distillerie, pays, région, âge,
degré, contenance, catégorie, embouteilleur, tourbe, code-barres, photo, la
description courte et les notes de dégustation (nez, bouche, finale) ; le prix et
les avis restent sur le site, qu'un lien permet d'ouvrir.

Politesse : une requête à la fois, au moins deux secondes entre deux lectures,
un User-Agent qui nomme l'appli, et un cache des fiches déjà lues.
"""

from __future__ import annotations

import html
import json
import re
import threading
import time
import unicodedata
from collections import OrderedDict
from urllib.parse import urlsplit

from . import __version__, importer

SOURCE = "lmdw"
HOSTS = ("www.whisky.fr", "whisky.fr")
USER_AGENT = f"PopoteCellier/{__version__} (lecture d'une fiche a la demande; +https://github.com/magicgg91/popote-cellier-app)"
MAX_BYTES = 3 * 1024 * 1024
DELAY = 2.0
CACHE_SECONDS = 24 * 3600
CACHE_SIZE = 200
# Longueurs acceptées par la cave (cellar.LONG_MAX, cellar.NOTE_MAX).
DESCRIPTION_MAX = 3000
NOTE_MAX = 1000

_lock = threading.Lock()
_last = 0.0
_cache: OrderedDict[str, tuple[float, dict]] = OrderedDict()

_NEXT_DATA = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
_LD_JSON = re.compile(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.S | re.I)
_NUMBER = re.compile(r"(\d+(?:[.,]\d+)?)")
# Mots gardés en capitales quand le nom est remis en casse normale.
_KEEP_UPPER = {"XO", "XXO", "VS", "VSOP", "VO", "PX", "NAS", "II", "III", "IV", "VI", "USA", "UK", "AOC", "GSM"}
COUNTRIES = {
    "ecosse": "Écosse", "irlande": "Irlande", "japon": "Japon", "etats-unis": "États-Unis", "etats unis": "États-Unis",
    "france": "France", "inde": "Inde", "taiwan": "Taïwan", "canada": "Canada", "angleterre": "Angleterre",
    "pays de galles": "Pays de Galles", "allemagne": "Allemagne", "suede": "Suède", "australie": "Australie",
    "barbade": "Barbade", "jamaique": "Jamaïque", "martinique": "Martinique", "guadeloupe": "Guadeloupe",
    "la reunion": "La Réunion", "reunion": "La Réunion", "venezuela": "Venezuela", "guatemala": "Guatemala",
    "guyana": "Guyana", "trinidad": "Trinité-et-Tobago", "cuba": "Cuba", "panama": "Panama", "nicaragua": "Nicaragua",
    "republique dominicaine": "République dominicaine", "haiti": "Haïti", "maurice": "Maurice", "ile maurice": "Maurice",
    "espagne": "Espagne", "italie": "Italie", "pays-bas": "Pays-Bas", "belgique": "Belgique", "mexique": "Mexique",
    # Fiches en anglais (/en/…).
    "scotland": "Écosse", "ireland": "Irlande", "japan": "Japon", "united states": "États-Unis", "usa": "États-Unis",
    "england": "Angleterre", "wales": "Pays de Galles", "germany": "Allemagne", "sweden": "Suède", "india": "Inde",
    "australia": "Australie", "barbados": "Barbade", "jamaica": "Jamaïque", "trinidad and tobago": "Trinité-et-Tobago",
    "dominican republic": "République dominicaine", "mauritius": "Maurice", "spain": "Espagne", "italy": "Italie",
    "netherlands": "Pays-Bas", "belgium": "Belgique", "mexico": "Mexique",
}


class LmdwError(Exception):
    """Lecture impossible, expliquée par un code (traduit dans l'interface) et un statut HTTP."""

    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.code = code
        self.status = status


def _fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(text or "").lower()) if not unicodedata.combining(c)).strip()


def check_url(url: str) -> str:
    """Adresse d'une fiche produit de whisky.fr (https, page .html), sans paramètres ni ancre."""
    url = str(url or "").strip()
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in HOSTS or not parts.path.endswith(".html") or parts.username or parts.port:
        raise LmdwError("lmdw_url_invalid")
    return f"https://www.whisky.fr{parts.path}"


def _label(value) -> str:
    """Premier libellé d'un attribut de liste (« [{label: "ecosse"}] »)."""
    if isinstance(value, list):
        for entry in value:
            if isinstance(entry, dict) and str(entry.get("label") or "").strip():
                return str(entry["label"]).strip()
        return ""
    if isinstance(value, dict):
        return str(value.get("label") or "").strip()
    return str(value or "").strip()


def _capitalize(part: str) -> str:
    """« HENDRICK'S » → « Hendrick's », « D'USSE » → « D'Usse »."""
    head, quote, tail = part.replace("’", "'").partition("'")
    if quote and len(head) == 1:
        return head.upper() + "'" + tail[:1].upper() + tail[1:].lower()
    return part[:1].upper() + part[1:].lower()


def nice_name(text: str) -> str:
    """« PORT CHARLOTTE 10 ans » → « Port Charlotte 10 ans » (les mots tout en capitales seulement)."""
    words = []
    for word in str(text or "").split():
        letters = [c for c in word if c.isalpha()]
        if len(letters) > 1 and all(c.isupper() for c in letters) and word.strip(".,'’()") not in _KEEP_UPPER:
            word = "-".join(_capitalize(part) for part in word.split("-"))
        words.append(word)
    return " ".join(words)


def _place(text: str) -> str:
    folded = _fold(text)
    if folded in COUNTRIES:
        return COUNTRIES[folded]
    return nice_name(text.upper()) if text.islower() else text


def _type(category: str, family: str) -> tuple[str, str]:
    """Type de la cave (et sous-type d'un autre spiritueux) d'après la catégorie du site."""
    words = f"{_fold(category)} {_fold(family)}"
    if "whisk" in words or "bourbon" in words:
        return "whisky", ""
    if "rhum" in words or "rum" in words:
        return "rum", ""
    if "gin" in words.split() or words.startswith("gin"):
        return "gin", ""
    return "other_spirit", (category[:1].upper() + category[1:]) if category else ""


def _whisky_category(family: str) -> str | None:
    family = _fold(family)
    for words, code in (
        ("single malt", "single_malt"), ("blended malt", "blended_malt"), ("pure malt", "blended_malt"),
        ("single grain", "single_grain"), ("grain", "single_grain"), ("bourbon", "bourbon"), ("rye", "rye"), ("blend", "blend"),
    ):
        if words in family:
            return code
    return None


def _rum_category(family: str) -> str | None:
    family = _fold(family)
    for words, code in (("agricole", "agricole"), ("traditionnel", "traditional"), ("melasse", "molasses"), ("epice", "spiced"), ("arrange", "spiced"), ("spiced", "spiced")):
        if words in family:
            return code
    return None


def _gin_style(family: str) -> str | None:
    family = _fold(family)
    for words, code in (("london dry", "london_dry"), ("plymouth", "plymouth"), ("old tom", "old_tom"), ("navy", "navy_strength"), ("sloe", "sloe")):
        if words in family:
            return code
    return None


def _peat(text: str) -> str | None:
    text = _fold(text)
    if not text:
        return None
    if "non tourbe" in text or "pas tourbe" in text:
        return "none"
    if "legerement" in text or "peu tourbe" in text:
        return "light"
    if "tourbe" in text:
        return "peated"
    return None


def _number(value) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    match = _NUMBER.search(str(value or ""))
    return float(match.group(1).replace(",", ".")) if match else None


def _ld_product(page: str) -> dict:
    for match in _LD_JSON.finditer(page):
        try:
            data = json.loads(match.group(1))
        except ValueError:
            continue
        for node in data if isinstance(data, list) else [data]:
            if isinstance(node, dict) and node.get("@type") == "Product":
                return node
    return {}


def _next_product(page: str) -> dict:
    match = _NEXT_DATA.search(page)
    if not match:
        return {}
    try:
        data = json.loads(match.group(1))
    except ValueError:
        return {}
    product = (((data.get("props") or {}).get("pageProps") or {}).get("productFromServer")) if isinstance(data, dict) else None
    return product if isinstance(product, dict) else {}


def _text(value, limit: int) -> str:
    """Texte simple tiré d'un fragment HTML de la fiche : paragraphes gardés, intertitres
    en capitales remis en casse (« WHISKY ÉCOSSAIS » → « Whisky écossais »), coupé au mot."""
    if isinstance(value, dict):
        value = value.get("html")
    if not isinstance(value, str):
        return ""
    raw = re.sub(r"<(strong|b)>([^<]{1,60})</\1>", lambda m: m.group(2).capitalize() if m.group(2).isupper() else m.group(2), value)
    raw = re.sub(r"<br\s*/?>|</p>|</li>", "\n", raw, flags=re.I)
    raw = html.unescape(re.sub(r"<[^>]+>", "", raw))
    lines = [re.sub(r"[ \t\u00a0]+", " ", line).strip() for line in raw.split("\n")]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    if len(text) > limit:
        text = text[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"
    return text[:1].upper() + text[1:]


def from_html(page: str, url: str) -> dict:
    """Brouillon de fiche : {fields, origin, bottle, barcode, photo_url, url}."""
    product = _next_product(page)
    ld = _ld_product(page)
    name = str(product.get("name") or ld.get("name") or "").strip()
    if not name:
        raise LmdwError("lmdw_unreadable")
    category = _label(product.get("m3_category"))
    family = _label(product.get("m3_family")) or _label(product.get("m3_subfamily"))
    item_type, subtype = _type(category, family)
    fields: dict = {"type": item_type, "name": nice_name(name)[:120], "details": {}}
    details = fields["details"]
    if subtype:
        fields["subtype"] = subtype[:60]
    brand = ld.get("brand", {}).get("name") if isinstance(ld.get("brand"), dict) else ""
    producer = str(product.get("distillery") or "").strip() or str((product.get("lmdw_complex_brand") or {}).get("name") or brand or "").strip()
    if producer:
        fields["producer"] = nice_name(producer)[:120]
    country = _label(product.get("origin_country"))
    if country:
        fields["country"] = _place(country)[:60]
    region = _label(product.get("origin_region"))
    if region:
        fields["region"] = _place(region)[:80]
    strength = _number(product.get("strength"))
    if strength is not None and 0 < strength <= 100:
        fields["abv"] = round(strength, 1)
    raw_vintage = product.get("vintage")
    vintage = _number(_label(raw_vintage) if isinstance(raw_vintage, (list, dict)) else raw_vintage)
    if vintage is not None and vintage.is_integer() and 1800 <= vintage <= 2200:
        fields["vintage"] = int(vintage)
    age = _number(_label(product.get("age")))
    if age is not None and age.is_integer() and 0 < age <= 100:
        details["age"] = int(age)
    if item_type == "whisky":
        category_code = _whisky_category(family)
        bottler = _fold(_label(product.get("merchant")))
        peat = _peat(_label(product.get("tourbe")))
        if category_code:
            details["category"] = category_code
        if "independant" in bottler:
            details["bottler"] = "independent"
        elif "officiel" in bottler:
            details["bottler"] = "official"
        if peat:
            details["peat"] = peat
    elif item_type == "rum":
        category_code = _rum_category(family)
        if category_code:
            details["category"] = category_code
    elif item_type == "gin":
        style = _gin_style(family)
        if style:
            details["style"] = style
    description = _text(product.get("short_description"), DESCRIPTION_MAX) or _text(product.get("descriptionHTML"), DESCRIPTION_MAX)
    if description:
        details["description"] = description
    # Notes de dégustation : nez, bouche et finale (« overall » sur le site).
    for key, source in (("nose", "nose"), ("palate", "palate"), ("finish", "overall")):
        note = _text(product.get(source), NOTE_MAX)
        if note:
            details[key] = note
    details["source_url"] = url
    bottle: dict = {}
    volume = _number(product.get("volume"))
    if volume is not None and 0.01 <= volume <= 30:
        bottle["volume_ml"] = int(round(volume * 1000))
    barcode = str(product.get("ean") or ld.get("gtin13") or "").strip()
    barcode = barcode if barcode.isdigit() and len(barcode) in (8, 12, 13, 14) else None
    image = ld.get("image")
    photo_url = (image.get("contentUrl") if isinstance(image, dict) else image) or (product.get("image") or {}).get("url")
    photo_url = photo_url if isinstance(photo_url, str) and photo_url.startswith("https://") else None
    entry = {"source": SOURCE, "method": "read", "confidence": "high", "reader": ""}
    origin = {key: dict(entry) for key in fields if key not in ("type", "details")}
    origin.update({key: dict(entry) for key in details if key != "source_url"})
    return {"fields": fields, "origin": origin, "bottle": bottle, "barcode": barcode, "photo_url": photo_url, "url": url}


def read(url: str) -> dict:
    """Lit la fiche (ou la reprend du cache). Lève LmdwError si l'adresse ou la page ne conviennent pas."""
    global _last
    url = check_url(url)
    now = time.monotonic()
    cached = _cache.get(url)
    if cached and now - cached[0] < CACHE_SECONDS:
        _cache.move_to_end(url)
        return json.loads(json.dumps(cached[1]))
    with _lock:
        wait = _last + DELAY - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        try:
            _, _, content = importer.fetch(url, MAX_BYTES, user_agent=USER_AGENT)
        except importer.ImportFailed as error:
            raise LmdwError("lmdw_not_found" if error.status == 404 else "lmdw_unavailable", 422 if error.status == 404 else 503) from error
        finally:
            _last = time.monotonic()
    result = from_html(content.decode("utf-8", errors="replace"), url)
    _cache[url] = (time.monotonic(), result)
    while len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)
    return json.loads(json.dumps(result))


# --- Mise à jour d'une fiche déjà enregistrée : la fiche du site est relue, chaque champ comparé,
# et la personne choisit ce qu'elle reprend.

COLUMNS = ("name", "subtype", "producer", "country", "region", "vintage", "abv")


def _empty(value) -> bool:
    return value is None or value == "" or value == []


def _candidates(item: dict, found: dict) -> dict:
    """Valeurs du site comparables à la fiche : {champ: (valeur du site, valeur actuelle)}."""
    fields = found["fields"]
    same_type = fields.get("type") == item["type"]
    result = {}
    for key in COLUMNS:
        if key in fields and (same_type or key != "subtype"):
            result[key] = (fields[key], item.get(key))
    for key, value in (fields.get("details") or {}).items():
        # Une catégorie ou un style n'a de sens que pour le même type de spiritueux.
        if key == "source_url" or (not same_type and key in ("category", "style")):
            continue
        result[key] = (value, item["details"].get(key))
    return result


def changes(item: dict, found: dict) -> dict:
    """Champs qui diffèrent, chacun avec son état : « new » (champ vide), « changed » (valeur lue
    sur le site et laissée telle quelle : le site a changé), « edited » (saisie de la personne
    ou d'une autre source, à ne pas remplacer d'office) ; et la liste des champs identiques."""
    result, same = [], []
    for key, (value, current) in _candidates(item, found).items():
        if value == current:
            same.append(key)
            continue
        if _empty(current):
            status = "new"
        elif (item["provenance"].get(key) or {}).get("source") == SOURCE:
            status = "changed"
        else:
            status = "edited"
        result.append({"field": key, "value": value, "current": None if _empty(current) else current, "status": status})
    return {"changes": result, "same": same}


def updated_values(item: dict, found: dict, fields: list[str]) -> tuple[dict, dict]:
    """Données complètes de la fiche avec les champs choisis repris du site, et leur provenance.
    Un champ qui n'est pas (ou plus) proposé est refusé."""
    candidates = _candidates(item, found)
    proposed = {c["field"] for c in changes(item, found)["changes"]}
    if any(f not in proposed for f in fields):
        raise LmdwError("lmdw_fields_invalid", 422)
    data = {key: item.get(key) for key in COLUMNS}
    data.update(type=item["type"], details=dict(item["details"]), photo_id=item.get("photo_id"))
    entry = {"source": SOURCE, "method": "read", "confidence": "high", "reader": ""}
    for key in fields:
        if key in COLUMNS:
            data[key] = candidates[key][0]
        else:
            data["details"][key] = candidates[key][0]
    return data, {key: dict(entry) for key in fields}
