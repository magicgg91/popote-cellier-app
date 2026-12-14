"""Fiches de Whiskies du Monde (www.whiskiesdumonde.fr) : spiritueux, à la demande.

Le site est celui d'un importateur et distributeur : pas de prix, mais des fiches pour des
bouteilles introuvables ailleurs.

Recherche : la page `/fr/recherche-libre?q=…`, rendue côté serveur, liste des produits (catégorie,
famille comme « Single malt », nom, contenance et degré, image). Les coffrets ne sont pas gardés.
Le menu de la page nomme chaque marque : son nom sert de producteur.

Fiche : la page `/fr/<catégorie>/<marque>/<produit>` donne le fil d'Ariane (catégorie, marque),
le pays et la région, le nom, la contenance, le degré, la famille, les « Infos techniques » (une
liste à puces, reprise comme description), les notes de dégustation (nez, bouche, finale) et la
photo.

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
from urllib.parse import quote, urlsplit

from . import importer, sources
from .lmdw import USER_AGENT, _fold, _gin_style, _number, _peat, _place, _rum_category, _type, _whisky_category, search_terms
from .vandb import _cut, _volume_ml, clean_name

SOURCE = "wdm"
HOSTS = ("www.whiskiesdumonde.fr", "whiskiesdumonde.fr")
BASE = "https://www.whiskiesdumonde.fr"
MAX_BYTES = 3 * 1024 * 1024
DELAY = 2.0
CACHE_SECONDS = 24 * 3600
CACHE_SIZE = 200
DESCRIPTION_MAX = 3000
NOTE_MAX = 1000
SEARCH_MAX = 8
IMAGE_PREFIX = "/media/"
THUMB_BYTES = 2 * 1024 * 1024
THUMB_CACHE_SIZE = 300

_SLUG = r"[a-z0-9][a-z0-9-]{0,99}"
_PATH = re.compile(rf"^/fr/({_SLUG})/({_SLUG})/({_SLUG})/?$")
# Catégories du site (dans l'adresse, sans suffixe numérique) : type de la cave et sous-type d'un
# autre spiritueux. Une catégorie inconnue prend le nom lu dans le fil d'Ariane.
CATEGORIES = {
    "whiskies": ("whisky", ""), "rhums": ("rum", ""), "rhums-arranges": ("rum", ""), "gins": ("gin", ""),
    "cognacs": ("other_spirit", "Cognac"), "armagnac": ("other_spirit", "Armagnac"), "brandies": ("other_spirit", "Brandy"),
    "vodkas": ("other_spirit", "Vodka"), "tequilas": ("other_spirit", "Tequila"), "mezcals": ("other_spirit", "Mezcal"),
    "liqueurs": ("other_spirit", "Liqueur"), "sakes": ("other_spirit", "Saké"), "shochus": ("other_spirit", "Shōchū"),
    "portos": ("other_spirit", "Porto"), "pastis": ("other_spirit", "Pastis"), "boissons-sans-alcool": ("other_spirit", "Sans alcool"),
}
_VOLUME = re.compile(r"^(\d+(?:[.,]\d+)?)\s*(ML|CL|L)$", re.I)
_DEGREE = re.compile(r"^(\d+(?:[.,]\d+)?)\s*°$")
_TILE_TAIL = re.compile(r"(\d+(?:[.,]\d+)?)\s*(ML|CL|L)\s*/\s*(\d+(?:[.,]\d+)?)\s*°", re.I)
_TAG = re.compile(r"<[^>]+>")
_H1 = re.compile(r"<h1[^>]*>(.*?)</h1>", re.S)
_BRAND_LINK = re.compile(rf'<a\b[^>]*\bhref="/fr/({_SLUG})/({_SLUG})"[^>]*>(.*?)</a>', re.S)
_IMG = re.compile(r'<img\b[^>]*\bsrc="([^"]+)"')
_OG_IMAGE = re.compile(r'<meta property="og:image" content="([^"]+)"')
_INFOS = re.compile(r"<h4[^>]*>\s*Infos techniques\s*</h4>\s*<div[^>]*>(.*?)</div>", re.S)
_NOTES = re.compile(r"<h4[^>]*>\s*Notes de dégustation\s*</h4>\s*<dl[^>]*>(.*?)</dl>", re.S)
_DT_DD = re.compile(r"<dt[^>]*>(.*?)</dt>\s*<dd[^>]*>(.*?)</dd>", re.S)
_NOTE_KEYS = {"nez": "nose", "bouche": "palate", "finale": "finish"}
_AGE = re.compile(r"\b(\d{1,3})\s*ans\b", re.I)
_AGED = re.compile(r"\bvieilli\s+(\d{1,3})\s*ans\b", re.I)
_VINTAGE = re.compile(r"\((\d{4})\)")

_lock = threading.Lock()
_last = 0.0
_cache: OrderedDict[str, tuple[float, dict]] = OrderedDict()
_search_cache: OrderedDict[str, tuple[float, list]] = OrderedDict()
_thumb_cache: OrderedDict[str, bytes] = OrderedDict()


class WdmError(sources.SourceError):
    """Lecture impossible, expliquée par un code (traduit dans l'interface) et un statut HTTP."""


def check_url(url: str) -> str:
    """Adresse d'une fiche produit (en français, https), sans paramètres ni ancre."""
    url = str(url or "").strip()
    parts = urlsplit(url)
    match = _PATH.match(parts.path)
    if parts.scheme != "https" or parts.hostname not in HOSTS or not match or parts.username or parts.port:
        raise WdmError("wdm_url_invalid")
    return f"{BASE}/fr/{match.group(1)}/{match.group(2)}/{match.group(3)}"


def image_url(url: str) -> str:
    """Adresse d'une image du site ; sinon WdmError."""
    url = str(url or "").strip()
    if url.startswith("/"):
        url = BASE + url
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in HOSTS or parts.username or parts.port or not parts.path.startswith(IMAGE_PREFIX):
        raise WdmError("wdm_image_invalid")
    return url


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment or "")).split())


def _texts(fragment: str) -> list[str]:
    """Textes successifs d'un morceau de page (un par élément)."""
    fragment = re.sub(r"<(script|style|svg)\b.*?</\1>", "", fragment or "", flags=re.S | re.I)
    return [t for t in (" ".join(html.unescape(part).split()) for part in _TAG.split(fragment)) if t]


def _category(slug: str, label: str = "") -> tuple[str, str]:
    """Type de la cave et sous-type d'après la catégorie de l'adresse (« mezcals-1 » : mezcals)."""
    slug = re.sub(r"-\d+$", "", slug)
    if slug in CATEGORIES:
        return CATEGORIES[slug]
    return _type(label or slug.replace("-", " "), "")


def _abv(value: str) -> float | None:
    number = _number(value)
    return round(number, 1) if number is not None and 0 < number <= 100 else None


def _brands(page: str) -> dict:
    """Noms des marques nommées par les liens de la page : {(catégorie, marque): nom}."""
    names = {}
    for category, brand, label in _BRAND_LINK.findall(page):
        label = _text(label)
        if label and 0 < len(label) <= 80:
            names.setdefault((category, brand), label)
    return names


def _family_details(item_type: str, family: str, name: str, details: dict) -> None:
    """Catégorie d'un whisky ou d'un rhum, style d'un gin, d'après la famille et le nom."""
    words = f"{family} {name}"
    if item_type == "whisky":
        category = _whisky_category(family)
        if category:
            details["category"] = category
    elif item_type == "rum":
        category = _rum_category(words)
        if category:
            details["category"] = category
    elif item_type == "gin":
        style = _gin_style(words)
        if style:
            details["style"] = style


# --- Recherche


def _tile(tile: str, brands: dict) -> dict | None:
    href = re.match(r'\s+[^>]*?href="([^"]+)"', tile)
    if not href:
        return None
    try:
        url = check_url(BASE + href.group(1))
    except WdmError:
        return None
    body = tile.split("</a>", 1)[0]
    head, _, tail = body.rpartition("<br")
    spans = [_text(s) for s in re.findall(r"<span\b[^>]*>([^<]*)</span>", head)]
    spans = [s for s in spans if s]
    if not spans:
        return None
    category_slug, brand_slug, product_slug = url.split("/")[4:7]
    raw_name = spans[-1]
    if _fold(raw_name).startswith("coffret") or product_slug.startswith("coffret"):
        return None
    item_type, _ = _category(category_slug, spans[0] if len(spans) > 1 else "")
    family = " ".join(s.capitalize() if s.isupper() else s for s in spans[1:-1])
    name = clean_name(raw_name)[0]
    numbers = _TILE_TAIL.search(_text(tail.split(">", 1)[-1]))
    image = ""
    src = _IMG.search(head)
    if src:
        try:
            image = image_url(html.unescape(src.group(1)))
        except WdmError:
            image = ""
    return {
        "name": name[:200], "producer": brands.get((category_slug, brand_slug), "")[:200], "type": item_type,
        "family": family[:100], "country": "", "abv": _abv(numbers.group(3)) if numbers else None, "ibu": None,
        "volume_ml": _volume_ml(numbers.group(1), numbers.group(2)) if numbers else None, "url": url, "image": image,
    }


def results_from_page(page: str) -> list[dict]:
    brands = _brands(page)
    found, seen = [], set()
    for tile in page.split("<a")[1:]:
        if "<br" not in tile.split("</a>", 1)[0]:
            continue
        result = _tile(tile, brands)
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
    """Spiritueux trouvés pour ce texte (cache d'un jour)."""
    term = " ".join(str(term or "").split())[:200]
    if len(term) < 2:
        return []
    key = _fold(term)
    cached = _search_cache.get(key)
    if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
        _search_cache.move_to_end(key)
        return json.loads(json.dumps(cached[1]))
    try:
        content = _polite_fetch(f"{BASE}/fr/recherche-libre?q={quote(term)}", MAX_BYTES)
    except importer.ImportFailed as error:
        raise WdmError("wdm_unavailable", 503) from error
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


def from_html(page: str, url: str) -> dict:
    """Brouillon de fiche : {fields, origin, bottle, barcode, photo_url, url}."""
    body = page.split("</header>", 1)[-1]
    h1 = _H1.search(body)
    if not h1:
        raise WdmError("wdm_unreadable")
    raw_name = _text(h1.group(1))
    category_slug, brand_slug, _ = url.split("/")[4:7]
    # Fil d'Ariane (Accueil > Catégorie > Marque > Nom), puis pays et région, juste avant le nom.
    before = _texts(body[:h1.start()])
    crumbs = [i for i, t in enumerate(before) if t == ">"]
    if not raw_name or len(crumbs) < 2:
        raise WdmError("wdm_unreadable")
    category_label = before[crumbs[0] + 1] if crumbs[0] + 1 < len(before) else ""
    brand = _brands(body).get((category_slug, brand_slug)) or (before[crumbs[1] + 1] if crumbs[1] + 1 < len(before) else "")
    places = before[crumbs[-1] + 2:]
    item_type, subtype = _category(category_slug, category_label)
    # Après le nom : contenance, degré et familles, jusqu'aux photos.
    after = _texts(body[h1.end():].split('data-controller="product-slider"', 1)[0])
    volume = next((_volume_ml(m.group(1), m.group(2)) for t in after if (m := _VOLUME.match(t))), None)
    abv = next((_abv(m.group(1)) for t in after if (m := _DEGREE.match(t))), None)
    family = " ".join(t.capitalize() if t.isupper() else t for t in after if not _VOLUME.match(t) and not _DEGREE.match(t))
    name = clean_name(raw_name)[0]
    fields: dict = {"type": item_type, "name": name[:120], "details": {}}
    details = fields["details"]
    if subtype:
        fields["subtype"] = subtype[:60]
    if brand:
        fields["producer"] = brand[:120]
    if places:
        fields["country"] = _place(places[0])[:60]
    if len(places) > 1:
        fields["region"] = _place(places[1])[:80]
    if abv is not None:
        fields["abv"] = abv
    vintage = _VINTAGE.search(raw_name)
    if vintage and 1800 <= int(vintage.group(1)) <= 2200:
        fields["vintage"] = int(vintage.group(1))
    infos_match = _INFOS.search(body)
    lines = []
    if infos_match:
        raw = re.sub(r"<br\s*/?>|</p>|</li>", "\n", infos_match.group(1))
        lines = [line.lstrip("•·-– ").strip() for line in _text_lines(raw)]
        lines = [line for line in lines if line]
    infos = " ".join(lines)
    # L'âge : celui du nom, sinon « Vieilli 15 ans » dans les infos d'un whisky ou d'un rhum.
    age = _AGE.search(name) or (_AGED.search(infos) if item_type in ("whisky", "rum") else None)
    if age and 0 < int(age.group(1)) <= 100:
        details["age"] = int(age.group(1))
    _family_details(item_type, f"{family} arrangé" if category_slug.startswith("rhums-arranges") else family, name, details)
    if item_type == "whisky":
        peat = _peat(f"{family} {infos}")
        if peat:
            details["peat"] = peat
    folded = _fold(infos)
    if "non filtre a froid" in folded:
        details["non_chill_filtered"] = True
    if "sans colorant" in folded or "couleur naturelle" in folded or "coloration naturelle" in folded:
        details["natural_color"] = True
    if lines:
        details["description"] = _cut("\n".join(lines), DESCRIPTION_MAX)
    notes = _NOTES.search(body)
    for label, value in _DT_DD.findall(notes.group(1)) if notes else []:
        key = _NOTE_KEYS.get(_fold(_text(label)))
        value = _text(value)
        if key and value:
            details.setdefault(key, _cut(value, NOTE_MAX))
    details["source_url"] = url
    bottle: dict = {"volume_ml": volume} if volume else {}
    photo = _OG_IMAGE.search(page)
    try:
        photo_url = image_url(html.unescape(photo.group(1))) if photo else None
    except WdmError:
        photo_url = None
    entry = {"source": SOURCE, "method": "read", "confidence": "high", "reader": ""}
    origin = {key: dict(entry) for key in fields if key not in ("type", "details")}
    origin.update({key: dict(entry) for key in details if key != "source_url"})
    return {"fields": fields, "origin": origin, "bottle": bottle, "barcode": None, "photo_url": photo_url, "url": url}


def _text_lines(fragment: str) -> list[str]:
    return [" ".join(html.unescape(_TAG.sub(" ", line)).split()) for line in fragment.split("\n")]


def read(url: str) -> dict:
    """Lit la fiche (ou la reprend du cache). Lève WdmError si l'adresse ou la page ne conviennent pas."""
    url = check_url(url)
    cached = _cache.get(url)
    if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
        _cache.move_to_end(url)
        return json.loads(json.dumps(cached[1]))
    try:
        content = _polite_fetch(url, MAX_BYTES)
    except importer.ImportFailed as error:
        raise WdmError("wdm_not_found" if error.status == 404 else "wdm_unavailable", 422 if error.status == 404 else 503) from error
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
    """Miniature JPEG d'une image du site (gardée en mémoire)."""
    url = image_url(url)
    if url in _thumb_cache:
        _thumb_cache.move_to_end(url)
        return _thumb_cache[url]
    try:
        data = sources.thumbnail_jpeg(importer.fetch(url, THUMB_BYTES, accept="image/avif,image/webp,image/*;q=0.8", user_agent=USER_AGENT)[2])
    except importer.ImportFailed as error:
        raise WdmError("wdm_unavailable", 503) from error
    except ValueError as error:
        raise WdmError("wdm_image_invalid") from error
    _thumb_cache[url] = data
    while len(_thumb_cache) > THUMB_CACHE_SIZE:
        _thumb_cache.popitem(last=False)
    return data
