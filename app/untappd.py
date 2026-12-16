"""Fiches de bières d'Untappd (untappd.com), à la demande, avec l'accord du site.

Recherche : la page de recherche du site interroge son service de recherche (Algolia) avec une
configuration publique servie dans la page (identifiant d'application, clé de recherche, nom de
l'index). Le serveur lit cette configuration sur la page (gardée en mémoire un jour, relue si la
recherche est refusée), jamais écrite dans le dépôt ni en base, puis interroge l'index comme le
ferait la page. Le navigateur ne parle qu'à Popote.

Fiche : la page `untappd.com/b/<nom>/<numéro>` est lue une fois et donne le nom, la brasserie, le
style, le degré, l'amertume (IBU), le pays et la région, la description et l'étiquette. La note
du site n'est pas reprise.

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
from urllib.parse import quote, urlencode, urlsplit

from . import beer_styles, importer, sources
from .lmdw import COUNTRIES, USER_AGENT, _fold, _number

SOURCE = "untappd"
HOSTS = ("untappd.com", "www.untappd.com")
MAX_BYTES = 3 * 1024 * 1024
DELAY = 2.0
CACHE_SECONDS = 24 * 3600
CACHE_SIZE = 200
DESCRIPTION_MAX = 3000
SEARCH_PAGE = "https://untappd.com/search?q=beer&type=beer"
SEARCH_MAX = 8
SEARCH_BYTES = 1024 * 1024
IMAGE_HOSTS = ("assets.untappd.com",)
THUMB_BYTES = 2 * 1024 * 1024
THUMB_CACHE_SIZE = 300

_PATH = re.compile(r"^/b/([A-Za-z0-9._~%-]{1,200})/(\d{1,12})/?$")
_CONFIG = re.compile(r"UNTAPPD_SEARCH_CONFIG\s*=\s*(\{.*?\});", re.S)
_APP_ID = re.compile(r"^[A-Za-z0-9]{6,20}$")
_KEY = re.compile(r"^[A-Za-z0-9]{16,64}$")
_INDEX = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_NAME = re.compile(r'<div class="name">\s*<h1>(.*?)</h1>', re.S)
_BREWERY = re.compile(r'<p class="brewery">\s*(?:<a[^>]*>)?(.*?)<', re.S)
_STYLE = re.compile(r'<p class="style">(.*?)<', re.S)
_ABV = re.compile(r'<p class="abv">\s*([\d.,]+)\s*%', re.S)
_IBU = re.compile(r'<p class="ibu">\s*(\d+)\s*IBU', re.S)
_DESCRIPTION = re.compile(r'<div class="beer-descrption-read-less"[^>]*>(.*?)</div>', re.S)
_READ_LINK = re.compile(r'<a[^>]*class="read-(?:more|less)[^"]*"[^>]*>.*?</a>', re.S)
_LABEL = re.compile(r'class="label image-big"[^>]*data-image="([^"]+)"')
_KEYWORDS = re.compile(r'<meta name="keywords" content="([^"]*)"')
# Pays d'Untappd (en anglais) absents de la liste de whisky.fr.
_MORE_COUNTRIES = {
    "czech republic": "République tchèque", "czechia": "République tchèque", "austria": "Autriche", "poland": "Pologne",
    "denmark": "Danemark", "norway": "Norvège", "finland": "Finlande", "new zealand": "Nouvelle-Zélande",
    "switzerland": "Suisse", "portugal": "Portugal", "brazil": "Brésil", "china": "Chine", "estonia": "Estonie",
    "lithuania": "Lituanie", "luxembourg": "Luxembourg", "south africa": "Afrique du Sud", "argentina": "Argentine",
}

_lock = threading.Lock()
_last = 0.0
_cache: OrderedDict[str, tuple[float, dict]] = OrderedDict()
_search_cache: OrderedDict[str, tuple[float, list]] = OrderedDict()
_thumb_cache: OrderedDict[str, bytes] = OrderedDict()
_config: dict = {}


class UntappdError(sources.SourceError):
    """Lecture impossible, expliquée par un code (traduit dans l'interface) et un statut HTTP."""


def check_url(url: str) -> str:
    """Adresse d'une fiche de bière d'Untappd (https), sans paramètres ni ancre."""
    url = str(url or "").strip()
    parts = urlsplit(url)
    match = _PATH.match(parts.path)
    if parts.scheme != "https" or parts.hostname not in HOSTS or not match or parts.username or parts.port:
        raise UntappdError("untappd_url_invalid")
    return f"https://untappd.com/b/{match.group(1)}/{match.group(2)}"


def _clean(text: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text or "")).split())


def _country(text: str) -> str:
    folded = _fold(text)
    return COUNTRIES.get(folded) or _MORE_COUNTRIES.get(folded) or text


def _description(fragment: str) -> str:
    raw = _READ_LINK.sub("", fragment)
    raw = re.sub(r"<br\s*/?>", "\n", raw, flags=re.I)
    lines = [" ".join(html.unescape(re.sub(r"<[^>]+>", "", line)).split()) for line in raw.split("\n")]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    if len(text) > DESCRIPTION_MAX:
        text = text[: DESCRIPTION_MAX - 1].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"
    return text


def image_url(url: str) -> str:
    """Adresse d'une étiquette du catalogue du site ; sinon UntappdError."""
    url = str(url or "").strip()
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in IMAGE_HOSTS or parts.username or parts.port or not parts.path.startswith("/site/"):
        raise UntappdError("untappd_image_invalid")
    return url


def from_html(page: str, url: str) -> dict:
    """Brouillon de fiche : {fields, origin, bottle, barcode, photo_url, url}."""
    match = _NAME.search(page)
    name = _clean(match.group(1)) if match else ""
    if not name:
        raise UntappdError("untappd_unreadable")
    fields: dict = {"type": "beer", "name": name[:120], "details": {}}
    details = fields["details"]
    # Les blocs qui suivent le nom (les bières voisines reprennent les mêmes classes plus bas).
    head = page[match.end():]
    brewery = _BREWERY.search(head)
    if brewery and _clean(brewery.group(1)):
        fields["producer"] = _clean(brewery.group(1))[:120]
    style = _STYLE.search(head)
    if style and _clean(style.group(1)):
        details["style"] = _clean(style.group(1))[:100]
    abv = _ABV.search(head)
    value = _number(abv.group(1)) if abv else None
    if value is not None and 0 < value <= 100:
        fields["abv"] = round(value, 1)
    ibu = _IBU.search(head)
    if ibu and 0 <= int(ibu.group(1)) <= 300:
        details["ibu"] = int(ibu.group(1))
    # Pays et région : les mots-clés de la page sont « nom, brasserie, style, pays, région ».
    keywords = _KEYWORDS.search(page)
    if keywords:
        prefix = ", ".join(_clean(p) for p in (name, fields.get("producer", ""), details.get("style", ""))) + ", "
        content = _clean(keywords.group(1))
        if content.startswith(prefix):
            rest = [p.strip() for p in content[len(prefix):].split(",") if p.strip()]
            if rest:
                fields["country"] = _country(rest[0])[:60]
            if len(rest) > 1:
                fields["region"] = rest[1][:80]
    description = _DESCRIPTION.search(head)
    if description and _description(description.group(1)):
        details["description"] = _description(description.group(1))
    # « Belgian Tripel » devient le style Triple ; « Blonde Ale », la couleur Blonde.
    beer_styles.apply(details)
    details["source_url"] = url
    label = _LABEL.search(page)
    try:
        photo_url = image_url(html.unescape(label.group(1))) if label else None
    except UntappdError:
        photo_url = None
    entry = {"source": SOURCE, "method": "read", "confidence": "high", "reader": ""}
    origin = {key: dict(entry) for key in fields if key not in ("type", "details")}
    origin.update({key: dict(entry) for key in details if key != "source_url"})
    return {"fields": fields, "origin": origin, "bottle": {}, "barcode": None, "photo_url": photo_url, "url": url}


def _polite_fetch(url: str, max_bytes: int, accept: str = "text/html,*/*;q=0.8", headers: dict | None = None) -> bytes:
    """Une requête au site à la fois, au moins DELAY secondes après la précédente."""
    global _last
    with _lock:
        wait = _last + DELAY - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        try:
            return importer.fetch(url, max_bytes, accept=accept, user_agent=USER_AGENT, extra_headers=headers)[2]
        finally:
            _last = time.monotonic()


def read(url: str) -> dict:
    """Lit la fiche (ou la reprend du cache). Lève UntappdError si l'adresse ou la page ne conviennent pas."""
    url = check_url(url)
    cached = _cache.get(url)
    if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
        _cache.move_to_end(url)
        return json.loads(json.dumps(cached[1]))
    try:
        content = _polite_fetch(url, MAX_BYTES)
    except importer.ImportFailed as error:
        raise UntappdError("untappd_not_found" if error.status == 404 else "untappd_unavailable", 422 if error.status == 404 else 503) from error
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


# --- Recherche par le nom, par le service de recherche du site.


def config_from_page(page: str) -> dict:
    """Identifiant, clé publique et index de recherche lus dans la page ; sinon UntappdError."""
    match = _CONFIG.search(page)
    try:
        data = json.loads(match.group(1)) if match else {}
    except ValueError:
        data = {}
    indexes = data.get("indexes") if isinstance(data, dict) else None
    beer = indexes.get("beer") if isinstance(indexes, dict) else None
    index = (beer.get("all") if isinstance(beer, dict) else beer) or "beer"
    app_id, key = str(data.get("appId") or ""), str(data.get("searchKey") or "")
    if not _APP_ID.match(app_id) or not _KEY.match(key) or not isinstance(index, str) or not _INDEX.match(index):
        raise UntappdError("untappd_search_unreadable", 502)
    return {"app_id": app_id, "key": key, "index": index, "at": time.monotonic()}


def _search_config(fresh: bool = False) -> dict:
    if not fresh and _config and time.monotonic() - _config["at"] < CACHE_SECONDS:
        return _config
    try:
        page = _polite_fetch(SEARCH_PAGE, MAX_BYTES).decode("utf-8", errors="replace")
    except importer.ImportFailed as error:
        raise UntappdError("untappd_unavailable", 503) from error
    _config.clear()
    _config.update(config_from_page(page))
    return _config


def _query(config: dict, term: str) -> bytes:
    host = f"{config['app_id'].lower()}-dsn.algolia.net"
    url = f"https://{host}/1/indexes/{quote(config['index'])}?{urlencode({'query': term, 'hitsPerPage': 20})}"
    headers = {"X-Algolia-Application-Id": config["app_id"], "X-Algolia-API-Key": config["key"]}
    return _polite_fetch(url, SEARCH_BYTES, accept="application/json", headers=headers)


def _result(hit) -> dict | None:
    if not isinstance(hit, dict):
        return None
    slug, bid = str(hit.get("beer_slug") or ""), hit.get("bid")
    try:
        url = check_url(f"https://untappd.com/b/{slug}/{int(bid)}")
    except (UntappdError, TypeError, ValueError):
        return None
    name = " ".join(str(hit.get("beer_name") or "").split())
    if not name:
        return None
    abv, ibu = _number(hit.get("beer_abv")), _number(hit.get("beer_ibu"))
    try:
        image = image_url(hit.get("beer_label"))
    except UntappdError:
        image = ""
    return {
        "name": name[:200], "producer": " ".join(str(hit.get("brewery_name") or "").split())[:200], "type": "beer",
        "family": " ".join(str(hit.get("beer_style") or "").split())[:100],
        "country": _country(" ".join(str(hit.get("brewery_country") or "").split()))[:60],
        "abv": round(abv, 1) if abv and 0 < abv <= 100 else None,
        "ibu": int(ibu) if ibu and 0 < ibu <= 300 else None,
        "volume_ml": None, "url": url, "image": image,
    }


def search(term: str) -> list[dict]:
    """Bières trouvées pour ce texte (cache d'un jour)."""
    term = " ".join(str(term or "").split())[:200]
    if len(term) < 2:
        return []
    key = _fold(term)
    cached = _search_cache.get(key)
    if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
        _search_cache.move_to_end(key)
        return json.loads(json.dumps(cached[1]))
    try:
        try:
            content = _query(_search_config(), term)
        except importer.ImportFailed as error:
            # Clé changée par le site : la page est relue une fois.
            if error.code != "refused":
                raise
            content = _query(_search_config(fresh=True), term)
    except importer.ImportFailed as error:
        raise UntappdError("untappd_unavailable", 503) from error
    try:
        hits = json.loads(content)["hits"]
        if not isinstance(hits, list):
            raise TypeError
    except (ValueError, KeyError, TypeError) as error:
        raise UntappdError("untappd_search_unreadable", 502) from error
    found, seen = [], set()
    for hit in hits:
        result = _result(hit)
        if result and result["url"] not in seen:
            seen.add(result["url"])
            found.append(result)
    found = found[:SEARCH_MAX]
    _search_cache[key] = (time.monotonic(), found)
    while len(_search_cache) > CACHE_SIZE:
        _search_cache.popitem(last=False)
    return json.loads(json.dumps(found))


def find(query: str = "", producer: str = "", name: str = "", kind: str = "") -> dict:
    """Recherche d'une bière : le texte tapé tel quel, ou la brasserie et le nom (puis le nom seul)."""
    from .lmdw import search_terms

    terms = [" ".join(query.split())] if query.strip() else search_terms(producer, name)
    if not query.strip() and len(terms) > 1:
        # Le nom d'une bière seul est plus parlant que la brasserie seule.
        terms = [terms[0], *reversed(terms[1:])]
    for term in terms:
        results = search(term)
        if results:
            return {"query": term, "results": results}
    return {"query": terms[0] if terms else "", "results": []}


def thumbnail(url: str) -> bytes:
    """Miniature JPEG d'une étiquette du catalogue (gardée en mémoire)."""
    url = image_url(url)
    if url in _thumb_cache:
        _thumb_cache.move_to_end(url)
        return _thumb_cache[url]
    try:
        data = sources.thumbnail_jpeg(importer.fetch(url, THUMB_BYTES, accept="image/avif,image/webp,image/*;q=0.8", user_agent=USER_AGENT)[2])
    except importer.ImportFailed as error:
        raise UntappdError("untappd_unavailable", 503) from error
    except ValueError as error:
        raise UntappdError("untappd_image_invalid") from error
    _thumb_cache[url] = data
    while len(_thumb_cache) > THUMB_CACHE_SIZE:
        _thumb_cache.popitem(last=False)
    return data
