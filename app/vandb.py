"""Fiches de V and B (www.vandb.fr) : vins, bières et spiritueux, à la demande, avec l'accord du site.

Recherche : la page `/recherche?q=…` du site, rendue côté serveur, liste des produits (nom, ligne
« type - style - degré - producteur - pays », contenance, image). Seules les boissons sont gardées
(pas les coffrets, verres ni épicerie).

Fiche : la page `/eshop/<catégorie>/<nom>` donne le nom, l'image et la description courte (données
structurées de la page), puis des caractéristiques étiquetées : type ou couleur et style ou
appellation, degré, contenance, producteur, provenance, saveurs (œil, nez, bouche), accords,
température de dégustation et données techniques (IBU, âge, cépage, millésime, garde…). Le prix et
les allergènes ne sont pas repris.

Politesse : une requête à la fois, au moins deux secondes entre deux, un User-Agent qui nomme
l'appli, et un cache des fiches et des recherches.
"""

from __future__ import annotations

import html
import json
import re
import threading
import time
from collections import OrderedDict
from urllib.parse import parse_qs, quote, urlsplit

from . import beer_styles, importer, sources
from .lmdw import USER_AGENT, _fold, _gin_style, _number, _place, _rum_category, _type, _whisky_category, search_terms, spirit_flags

SOURCE = "vandb"
HOSTS = ("www.vandb.fr", "vandb.fr")
MAX_BYTES = 3 * 1024 * 1024
DELAY = 2.0
CACHE_SECONDS = 24 * 3600
CACHE_SIZE = 200
DESCRIPTION_MAX = 3000
NOTE_MAX = 1000
SEARCH_MAX = 8
IMAGE_HOSTS = ("s3.eu-central-1.amazonaws.com",)
IMAGE_PREFIX = "/medusajs."
THUMB_BYTES = 2 * 1024 * 1024
THUMB_CACHE_SIZE = 300

_PATH = re.compile(r"^/eshop/([a-z0-9-]{1,60})/([A-Za-z0-9._~-]{1,200})/?$")
# Catégories du site (dans l'adresse) qui sont des boissons, et leur type dans la cave ;
# None : type lu dans la fiche (spiritueux, sans alcool).
CATEGORIES = {"biere": "beer", "vin": "wine", "champagne": "wine", "whisky": "whisky", "rhum": "rum", "gin": "gin", "spiritueux": None, "sans-alcool": None}
COLORS = {"rouge": "red", "blanc": "white", "rose": "rose", "effervescent": "sparkling", "champagne": "sparkling", "petillant": "sparkling", "moelleux": "sweet", "liquoreux": "sweet", "orange": "orange"}
# Producteur tenu secret par le site.
_HIDDEN = {"confidentielle", "confidentiel", "non communique"}
_LD_JSON = re.compile(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.S | re.I)
_TILE = 'data-testid="product-wrapper"'
_TILE_LINK = re.compile(r'href="(/eshop/[^"?#]+)"')
_TILE_TITLE = re.compile(r'data-testid="product-title"[^>]*>(.*?)</', re.S)
_TILE_LINE = re.compile(r'data-testid="product-description"[^>]*>(.*?)</', re.S)
_TILE_VOLUME = re.compile(r"Bouteille de\s*([\d.,]+)\s*(L|cl)\b", re.I)
_SRCSET = re.compile(r'srcSet="[^"]*?url=([^&"]+)')
_ALC = re.compile(r"alc\.?\s*([\d.,]+)\s*%", re.I)
_DT_DD = re.compile(r"<dt[^>]*>(.*?)</dt>\s*<dd[^>]*>(.*?)</dd>", re.S)
_TAG = re.compile(r"<(/?)([a-zA-Z][a-zA-Z0-9]*)([^>]*)>")
_ALT = re.compile(r'\balt="([^"]*)"')
_SRC = re.compile(r'\bsrc="([^"]*)"')
_NOTES = {"oeil": "eye", "nez": "nose", "bouche": "palate"}
_CARDS = {"Type", "Couleur - Style", "Couleur - Appellation", "% d'alcool", "Contenance", "Brasserie", "Distillerie", "Domaine", "Producteur", "Maison", "Provenance"}
_SECTIONS = ("Accords mets", "Température de dégustation", "Moment(s) de dégustation", "Pour les épi'curieux...", "Données techniques", "Conseils de dégustation")

_lock = threading.Lock()
_last = 0.0
_cache: OrderedDict[str, tuple[float, dict]] = OrderedDict()
_search_cache: OrderedDict[str, tuple[float, list]] = OrderedDict()
_thumb_cache: OrderedDict[str, bytes] = OrderedDict()


class VandbError(sources.SourceError):
    """Lecture impossible, expliquée par un code (traduit dans l'interface) et un statut HTTP."""


def check_url(url: str) -> str:
    """Adresse d'une fiche produit de V and B (https), sans paramètres ni ancre."""
    url = str(url or "").strip()
    parts = urlsplit(url)
    match = _PATH.match(parts.path)
    if parts.scheme != "https" or parts.hostname not in HOSTS or not match or parts.username or parts.port or match.group(1) not in CATEGORIES:
        raise VandbError("vandb_url_invalid")
    return f"https://www.vandb.fr/eshop/{match.group(1)}/{match.group(2)}"


def image_url(url: str) -> str:
    """Adresse d'une image du catalogue du site ; sinon VandbError."""
    url = str(url or "").strip()
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in IMAGE_HOSTS or parts.username or parts.port or not parts.path.startswith(IMAGE_PREFIX):
        raise VandbError("vandb_image_invalid")
    return url


def _clean(text: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text or "")).split())


def _cut(text: str, limit: int) -> str:
    text = text.strip()
    if len(text) > limit:
        text = text[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"
    return text


def _volume_ml(value: str, unit: str = "") -> int | None:
    number = _number(value)
    if number is None:
        return None
    unit = (unit or re.sub(r"[\d.,\s]", "", value)).lower()
    ml = number * 10 if unit.startswith("cl") else number * 1000
    return int(round(ml)) if 10 <= ml <= 30000 else None


def _abv(text: str) -> float | None:
    match = _ALC.search(text or "")
    value = _number(match.group(1)) if match else None
    return round(value, 1) if value is not None and 0 <= value <= 100 else None


_TAIL_VOLUME = re.compile(r"\s*[-,]?\s*\d+(?:[.,]\d+)?\s*(?:cl|l|ml)\.?$", re.I)
_TAIL_ABV = re.compile(r"\s*[-,]?\s*\d+(?:[.,]\d+)?\s*%(?:\s*vol\.?)?$", re.I)


def clean_name(text: str, vintage: int | None = None) -> tuple[str, str]:
    """Nom sans la contenance ni le degré qui le terminent (« La Chouffe 75cl », « Lagavulin 16 Ans
    43% »), ni le millésime connu ; « Nom 2023 - Producteur » donne aussi le producteur."""
    name = " ".join(str(text or "").split())
    name, _, tail = name.partition(" - ")
    for _ in range(3):
        name = _TAIL_VOLUME.sub("", name).strip()
        # « Chouffe 0,0 % » : le zéro fait partie du nom.
        abv = _TAIL_ABV.search(name)
        if abv and _number(abv.group(0)):
            name = name[: abv.start()].strip()
    if vintage:
        name = re.sub(rf"\s+{vintage}$", "", name)
    name = re.sub(r"\b(\d+) Ans\b", r"\1 ans", name)
    return name or " ".join(str(text or "").split()), _producer(tail)


def _producer(text: str) -> str:
    text = " ".join(str(text or "").split())
    return "" if _fold(text) in _HIDDEN else text


def _kind(category: str, head: str) -> tuple[str, str] | None:
    """Type de la cave (et sous-type d'un autre spiritueux) d'après la catégorie de l'adresse et le
    premier mot de la fiche (« Gin », « Cognac », « Bière sans alcool ») ; None : pas une boisson gardée."""
    kind = CATEGORIES.get(category, "")
    if kind:
        return kind, ""
    folded = _fold(head)
    if category == "sans-alcool":
        return ("beer", "") if "biere" in folded else ("wine", "") if folded.startswith("vin") else None
    if category == "spiritueux":
        return _type(head, "")
    return None


def _line(text: str) -> dict:
    """« Blanc - Chablis AOP - alc. 13 % vol. - Domaine X - France » : parties avant le degré
    (type, style ou appellation), degré, producteur et pays (le dernier)."""
    parts = [p.strip() for p in html.unescape(text or "").split(" - ") if p.strip()]
    index = next((i for i, p in enumerate(parts) if _ALC.search(p)), None)
    if index is None:
        return {"family": parts, "abv": None, "producer": "", "country": ""}
    after = parts[index + 1:]
    return {
        "family": parts[:index], "abv": _abv(parts[index]),
        "producer": _producer(after[0]) if len(after) > 1 else "", "country": _place(after[-1]) if after else "",
    }


# --- Recherche


def _tile(tile: str) -> dict | None:
    link = _TILE_LINK.search(tile)
    title = _TILE_TITLE.search(tile)
    line = _TILE_LINE.search(tile)
    if not link or not title or not line:
        return None
    try:
        url = check_url("https://www.vandb.fr" + link.group(1))
    except VandbError:
        return None
    name, info = clean_name(_clean(title.group(1)))[0], _line(_clean(line.group(1)))
    kind = _kind(url.split("/")[4], info["family"][0] if info["family"] else "")
    if not name or not kind:
        return None
    volume = _TILE_VOLUME.search(_clean(tile))
    image = ""
    src = _SRCSET.search(tile)
    if src:
        try:
            image = image_url(html.unescape(parse_qs("u=" + src.group(1))["u"][0]))
        except (VandbError, KeyError):
            image = ""
    return {
        "name": name[:200], "producer": info["producer"][:200], "type": kind[0],
        "family": " - ".join(info["family"])[:100], "country": info["country"][:60], "abv": info["abv"], "ibu": None,
        "volume_ml": _volume_ml(volume.group(1), volume.group(2)) if volume else None, "url": url, "image": image,
    }


def results_from_page(page: str) -> list[dict]:
    found, seen = [], set()
    for tile in page.split(_TILE)[1:]:
        result = _tile(tile.split("</li>", 1)[0])
        if result and result["url"] not in seen:
            seen.add(result["url"])
            found.append(result)
    return found[:SEARCH_MAX]


def _polite_fetch(url: str, max_bytes: int, accept: str = "text/html,*/*;q=0.8") -> bytes:
    """Une requête au site à la fois, au moins DELAY secondes après la précédente."""
    global _last
    with _lock:
        wait = _last + DELAY - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        try:
            return importer.fetch(url, max_bytes, accept=accept, user_agent=USER_AGENT)[2]
        finally:
            _last = time.monotonic()


def search(term: str) -> list[dict]:
    """Boissons trouvées pour ce texte (cache d'un jour)."""
    term = " ".join(str(term or "").split())[:200]
    if len(term) < 2:
        return []
    key = _fold(term)
    cached = _search_cache.get(key)
    if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
        _search_cache.move_to_end(key)
        return json.loads(json.dumps(cached[1]))
    try:
        content = _polite_fetch(f"https://www.vandb.fr/recherche?q={quote(term)}", MAX_BYTES)
    except importer.ImportFailed as error:
        raise VandbError("vandb_unavailable", 503) from error
    found = results_from_page(content.decode("utf-8", errors="replace"))
    _search_cache[key] = (time.monotonic(), found)
    while len(_search_cache) > CACHE_SIZE:
        _search_cache.popitem(last=False)
    return json.loads(json.dumps(found))


def find(query: str = "", producer: str = "", name: str = "", kind: str = "") -> dict:
    """Recherche : le texte tapé tel quel, ou le producteur et le nom (puis l'un ou l'autre).
    Le type connu de la bouteille fait passer ce type en premier."""
    terms = [" ".join(query.split())] if query.strip() else search_terms(producer, name)
    for term in terms:
        results = search(term)
        if results:
            if kind:
                results.sort(key=lambda r: r["type"] != kind)
            return {"query": term, "results": results}
    return {"query": terms[0] if terms else "", "results": []}


# --- Fiche


def _ld_nodes(page: str) -> list[dict]:
    nodes = []
    for match in _LD_JSON.finditer(page):
        try:
            data = json.loads(match.group(1))
        except ValueError:
            continue
        nodes.extend(node for node in (data if isinstance(data, list) else [data]) if isinstance(node, dict))
    return nodes


def _tokens(page: str) -> list[tuple[str, str, str]]:
    """Suite des textes et des images (alt, src) du corps de la page, dans l'ordre."""
    body = page.split("<body", 1)[-1]
    body = re.sub(r"<(script|style|svg)\b.*?</\1>", "", body, flags=re.S | re.I)
    tokens: list[tuple[str, str, str]] = []
    position = 0
    for match in _TAG.finditer(body):
        text = " ".join(html.unescape(body[position:match.start()]).split())
        if text:
            tokens.append(("text", text, ""))
        position = match.end()
        if match.group(2).lower() == "img" and not match.group(1):
            alt, src = _ALT.search(match.group(3)), _SRC.search(match.group(3))
            tokens.append(("img", " ".join(html.unescape(alt.group(1)).split()) if alt else "", src.group(1) if src else ""))
    return tokens


def _cards(tokens: list) -> dict:
    """Caractéristiques en tête de fiche : une image dont l'alt est l'étiquette, l'étiquette, la valeur."""
    cards: dict = {}
    for i in range(len(tokens) - 2):
        kind, label, _ = tokens[i]
        if kind == "img" and label in _CARDS and tokens[i + 1] == ("text", label, "") and tokens[i + 2][0] == "text":
            cards.setdefault(label, tokens[i + 2][1])
    return cards


def _after(tokens: list, title: str) -> list[str]:
    """Images (leur alt) d'une rubrique, jusqu'à la rubrique suivante."""
    start = next((i for i, t in enumerate(tokens) if t == ("text", title, "")), None)
    if start is None:
        return []
    values = []
    for kind, value, _ in tokens[start + 1:]:
        if kind == "text" and value in _SECTIONS:
            break
        if kind == "img" and value and value not in values:
            values.append(value)
    return values


def _notes(tokens: list) -> dict:
    notes = {}
    for kind, value, src in tokens:
        name = src.rsplit("/", 1)[-1].split(".", 1)[0] if kind == "img" else ""
        if name in _NOTES and value:
            notes.setdefault(_NOTES[name], _cut(value, NOTE_MAX))
    return notes


def from_html(page: str, url: str) -> dict:
    """Brouillon de fiche : {fields, origin, bottle, barcode, photo_url, url}."""
    nodes = _ld_nodes(page)
    product = next((n for n in nodes if n.get("@type") == "Product"), {})
    tokens = _tokens(page)
    cards = _cards(tokens)
    name = " ".join(str(product.get("name") or "").split())
    if not name or not cards:
        raise VandbError("vandb_unreadable")
    techniques = {_clean(k): _clean(v) for k, v in _DT_DD.findall(page)}
    head = cards.get("Type") or cards.get("Couleur - Style") or cards.get("Couleur - Appellation") or ""
    head_parts = [p.strip() for p in head.split(" - ") if p.strip()]
    kind = _kind(url.split("/")[4], head_parts[0] if head_parts else "")
    if kind is None:
        raise VandbError("vandb_unreadable")
    item_type, subtype = kind
    vintage = _number(techniques.get("Millésime"))
    vintage = int(vintage) if vintage is not None and vintage.is_integer() and 1800 <= vintage <= 2200 else None
    name, tail = clean_name(name, vintage)
    fields: dict = {"type": item_type, "name": name[:120], "details": {}}
    details = fields["details"]
    if subtype:
        fields["subtype"] = subtype[:60]
    producer = _producer(cards.get("Brasserie") or cards.get("Distillerie") or cards.get("Domaine") or cards.get("Producteur") or cards.get("Maison") or "") or tail
    if producer:
        fields["producer"] = producer[:120]
    if cards.get("Provenance"):
        fields["country"] = _place(cards["Provenance"])[:60]
    abv = _abv(cards.get("% d'alcool", ""))
    if abv is not None and abv > 0:
        fields["abv"] = abv
    if vintage:
        fields["vintage"] = vintage
    if item_type == "wine":
        color = COLORS.get(_fold(head_parts[0])) if head_parts else None
        if color:
            details["color"] = color
        if len(head_parts) > 1:
            details["appellation"] = " - ".join(head_parts[1:])[:120]
        grapes = [g.strip() for g in re.split(r",|/", techniques.get("Cépage", "")) if g.strip()]
        if grapes:
            details["grapes"] = grapes[:20]
        keep = _number(techniques.get("À consommer"))
        if keep is not None and keep.is_integer() and 0 < keep <= 100 and fields.get("vintage"):
            details["drink_until"] = fields["vintage"] + int(keep)
    elif item_type == "beer":
        style = " - ".join(head_parts[1:] if len(head_parts) > 1 and "biere" in _fold(head_parts[0]) else head_parts)
        if style:
            details["style"] = style[:100]
            # « Blonde - Triple » : la couleur Blonde et le style Triple.
            beer_styles.apply(details)
        ibu = _number(techniques.get("IBU"))
        if ibu is not None and ibu.is_integer() and 0 < ibu <= 300:
            details["ibu"] = int(ibu)
    else:
        family = " ".join([head, name])
        age = _number(techniques.get("Nombre d'année") or techniques.get("Âge"))
        if age is not None and age.is_integer() and 0 < age <= 100:
            details["age"] = int(age)
        cask = techniques.get("Fût", "")
        if cask and _fold(cask) not in _HIDDEN:
            details["cask"] = cask[:120]
        if item_type == "whisky":
            category = _whisky_category(family)
            bottler = _fold(techniques.get("Embouteillage", ""))
            if category:
                details["category"] = category
            if "independant" in bottler:
                details["bottler"] = "independent"
            elif "officiel" in bottler:
                details["bottler"] = "official"
        elif item_type == "rum":
            category = _rum_category(family) or ("agricole" if "tradition francaise" in _fold(head) and "agricole" in _fold(name) else None)
            if category:
                details["category"] = category
        elif item_type == "gin":
            style = _gin_style(family)
            if style:
                details["style"] = style
    pairings = _after(tokens, "Accords mets")
    if pairings:
        details["pairings"] = pairings[:20]
    temperature = _after(tokens, "Température de dégustation")
    if temperature and item_type in ("wine", "beer"):
        details["serving_temp"] = temperature[0][:120]
    description = _cut(" ".join(str(product.get("description") or "").split()), DESCRIPTION_MAX)
    if description:
        details["description"] = description
        if item_type not in ("wine", "beer"):
            details.update(spirit_flags(description))
    notes = _notes(tokens)
    if item_type not in ("wine", "beer"):
        for key in ("nose", "palate"):
            if notes.get(key):
                details[key] = notes[key]
    elif item_type == "wine" and notes:
        labels = {"eye": "Œil", "nose": "Nez", "palate": "Bouche"}
        details["tasting_note"] = "\n".join(f"{labels[k]} : {notes[k]}" for k in ("eye", "nose", "palate") if notes.get(k))
    details["source_url"] = url
    bottle: dict = {}
    volume = _volume_ml(cards.get("Contenance", ""))
    if volume:
        bottle["volume_ml"] = volume
    images = product.get("image")
    image = images[0] if isinstance(images, list) and images else images
    try:
        photo_url = image_url(image) if isinstance(image, str) else None
    except VandbError:
        photo_url = None
    entry = {"source": SOURCE, "method": "read", "confidence": "high", "reader": ""}
    origin = {key: dict(entry) for key in fields if key not in ("type", "details")}
    origin.update({key: dict(entry) for key in details if key != "source_url"})
    return {"fields": fields, "origin": origin, "bottle": bottle, "barcode": None, "photo_url": photo_url, "url": url}


def read(url: str) -> dict:
    """Lit la fiche (ou la reprend du cache). Lève VandbError si l'adresse ou la page ne conviennent pas."""
    url = check_url(url)
    cached = _cache.get(url)
    if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
        _cache.move_to_end(url)
        return json.loads(json.dumps(cached[1]))
    try:
        content = _polite_fetch(url, MAX_BYTES)
    except importer.ImportFailed as error:
        raise VandbError("vandb_not_found" if error.status == 404 else "vandb_unavailable", 422 if error.status == 404 else 503) from error
    result = from_html(content.decode("utf-8", errors="replace"), url)
    _cache[url] = (time.monotonic(), result)
    while len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)
    return json.loads(json.dumps(result))


COLUMNS = sources.COLUMNS


def changes(item: dict, found: dict) -> dict:
    return sources.changes(item, found, SOURCE)


def updated_values(item: dict, found: dict, fields: list[str]) -> tuple[dict, dict]:
    return sources.updated_values(item, found, fields, SOURCE)


def thumbnail(url: str) -> bytes:
    """Miniature JPEG d'une image du catalogue (gardée en mémoire)."""
    url = image_url(url)
    if url in _thumb_cache:
        _thumb_cache.move_to_end(url)
        return _thumb_cache[url]
    try:
        data = sources.thumbnail_jpeg(importer.fetch(url, THUMB_BYTES, accept="image/avif,image/webp,image/*;q=0.8", user_agent=USER_AGENT)[2])
    except importer.ImportFailed as error:
        raise VandbError("vandb_unavailable", 503) from error
    except ValueError as error:
        raise VandbError("vandb_image_invalid") from error
    _thumb_cache[url] = data
    while len(_thumb_cache) > THUMB_CACHE_SIZE:
        _thumb_cache.popitem(last=False)
    return data
