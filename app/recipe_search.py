"""Chercher une recette sur les sites sources (Marmiton, 750g, Cuisine AZ, Ptitchef, Cookomix,
Papilles et Pupilles) sans quitter Popote.

Chaque recherche part d'un geste de la personne : une seule page de résultats par site, lue
comme le ferait son navigateur, jamais de parcours automatique. Les résultats ne sont que des
liens ; « Importer » passe ensuite par l'import par lien habituel (importer.from_url) et la
relecture. Les miniatures sont récupérées par le serveur : le navigateur ne contacte pas les sites.
"""

from __future__ import annotations

import html
import json
import re
import unicodedata
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from itertools import zip_longest
from urllib.parse import quote, quote_plus, urljoin, urlsplit

from . import importer, sources

MAX_PAGE_BYTES = 3 * 1024 * 1024
MAX_RESULTS = 12
SEARCH_WAIT = 20
THUMB_BYTES = 3 * 1024 * 1024
THUMB_CACHE_SIZE = 300
_thumb_cache: OrderedDict[str, bytes] = OrderedDict()


class SearchError(Exception):
    """Recherche impossible, expliquée par un code traduit dans l'interface."""

    def __init__(self, code: str, status: int = 422) -> None:
        super().__init__(code)
        self.code = code
        self.status = status


def _text(fragment: str) -> str:
    """Texte d'un bout de HTML : balises ôtées, entités décodées, espaces resserrés."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def _number(text: str | None) -> float | None:
    try:
        value = float((text or "").replace(",", "."))
    except ValueError:
        return None
    return value if 0 <= value <= 5 else None


def _count(text: str | None) -> int | None:
    digits = re.sub(r"\D", "", text or "")
    return int(digits) if digits and len(digits) < 8 else None


def _minutes(text: str) -> int | None:
    """« 1 h 15 », « 20 min », « 1 h » → minutes ; None si rien n'est lu."""
    text = text.strip()
    match = re.fullmatch(r"(\d+)\s*h\s*(\d+)?(?:\s*min)?|(\d+)\s*min", text, re.IGNORECASE)
    if not match:
        return None
    if match.group(3):
        return int(match.group(3))
    return int(match.group(1)) * 60 + int(match.group(2) or 0)


def _result(site: str, url: str, title: str, image: str = "", rating: float | None = None, votes: int | None = None, minutes: int | None = None) -> dict:
    return {"site": site, "url": url, "title": title, "image": image, "rating": rating, "votes": votes, "minutes": minutes}


def _blocks(page: str, marker: str) -> list[str]:
    """Morceaux de la page qui commencent chacun à `marker` (une fiche de résultat)."""
    parts = page.split(marker)
    return [marker + part for part in parts[1:]]


# --- Marmiton : liste schema.org ItemList (adresse, titre, photo), note et avis dans chaque fiche.

MARMITON_RECIPE = re.compile(r"^https://www\.marmiton\.org/recettes/recette_[a-z0-9-]+_\d+\.aspx$")


def _marmiton_search_url(query: str) -> str:
    return f"https://www.marmiton.org/recettes/recherche.aspx?aqt={quote_plus(query)}"


def _marmiton(page: str) -> list[dict]:
    listed: dict[str, dict] = {}
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page, re.S):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        nodes = data.get("@graph", [data]) if isinstance(data, dict) else data if isinstance(data, list) else []
        for node in nodes:
            if isinstance(node, dict) and node.get("@type") == "ItemList":
                for item in node.get("itemListElement") or []:
                    if isinstance(item, dict) and isinstance(item.get("url"), str):
                        listed.setdefault(item["url"], item)
    results = []
    for block in _blocks(page, 'class="search-list__item"'):
        link = re.search(r'href="(/recettes/recette_[^"]+\.aspx)"[^>]*class="card-content__title[^"]*"[^>]*>(.*?)</a>', block, re.S)
        if not link:
            continue
        url = urljoin("https://www.marmiton.org", html.unescape(link.group(1)))
        if not MARMITON_RECIPE.match(url):
            continue
        item = listed.get(url, {})
        rating = re.search(r'class="rating__rating"[^>]*>\s*([\d.,]+)\s*/\s*5', block)
        votes = re.search(r'class="rating__nbreviews"[^>]*>\s*([\d\s \xa0]+)\s*avis', block)
        title = _text(link.group(2)) or str(item.get("name") or "")
        image = item.get("image") if isinstance(item.get("image"), str) else ""
        results.append(_result("marmiton", url, title, image, _number(rating and rating.group(1)), _count(votes and votes.group(1))))
    return results


# --- 750g : une fiche par <article class="news-card">.

G750_RECIPE = re.compile(r"^https://www\.750g\.com/[a-z0-9-]+-r\d+\.htm$")


def _750g_search_url(query: str) -> str:
    return f"https://www.750g.com/recherche/?q={quote_plus(query)}"


def _750g(page: str) -> list[dict]:
    results = []
    for block in _blocks(page, '<article class="news-card'):
        link = re.search(r'<a href="([^"]+)"[^>]*class="news-card-link"[^>]*>(.*?)</a>', block, re.S)
        if not link:
            continue
        url = urljoin("https://www.750g.com/", html.unescape(link.group(1)))
        if not G750_RECIPE.match(url):
            continue
        image = re.search(r'<img[^>]+src="(https://static\.750g\.com/[^"]+)"', block)
        votes = re.search(r'class="rating-votes"[^>]*>\s*\(([\d\s \xa0]+)\s*notes?\)', block)
        results.append(_result("750g", url, _text(link.group(2)), html.unescape(image.group(1)) if image else "", votes=_count(votes and votes.group(1))))
    return results


# --- Cuisine AZ : une fiche par <article … class="tile searchResult">, avec note, votes et temps.

CUISINEAZ_RECIPE = re.compile(r"^https://www\.cuisineaz\.com/recettes/[a-z0-9-]+-\d+\.aspx$")


def _slug(query: str) -> str:
    """« Crème brûlée » → « creme-brulee » : la recherche de Cuisine AZ attend des mots liés par des tirets."""
    plain = unicodedata.normalize("NFKD", query).encode("ascii", "ignore").decode().lower()
    return "-".join(re.findall(r"[a-z0-9]+", plain))


def _cuisineaz_search_url(query: str) -> str:
    return f"https://www.cuisineaz.com/recettes/recherche_terme.aspx?recherche={quote(_slug(query))}"


def _cuisineaz(page: str) -> list[dict]:
    results = []
    for block in _blocks(page, 'class="tile searchResult"'):
        link = re.search(r'<a href="(/recettes/[^"]+\.aspx)"[^>]*>(.*?)</a>', block, re.S)
        if not link:
            continue
        url = urljoin("https://www.cuisineaz.com", html.unescape(link.group(1)))
        if not CUISINEAZ_RECIPE.match(url):
            continue
        title = re.sub(r"^Recette\s*:\s*", "", _text(link.group(2)), flags=re.IGNORECASE)
        image = re.search(r'<img[^>]+src="(https://img\.cuisineaz\.com/[^"]+)"', block)
        rating = re.search(r'class="value"[^>]*>\s*([\d.,]+)\s*/\s*5', block)
        votes = re.search(r'class="count"[^>]*>\s*\(([\d\s \xa0]+)\s*votes?\)', block)
        times = [_minutes(_text(p)) for p in re.findall(r'title="Temps de (?:préparation|cuisson)"[^>]*>.*?<p>(.*?)</p>', block, re.S)]
        minutes = sum(m for m in times if m) or None
        results.append(_result("cuisineaz", url, title, html.unescape(image.group(1)) if image else "", _number(rating and rating.group(1)), _count(votes and votes.group(1)), minutes))
    return results


def _ld_items(page: str) -> list[dict]:
    """Recettes d'une liste schema.org ItemList dans le JSON-LD de la page (élément ou `item`)."""
    found = []
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page, re.S):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        nodes = data.get("@graph", [data]) if isinstance(data, dict) else data if isinstance(data, list) else []
        for node in nodes:
            types = node.get("@type") if isinstance(node, dict) else None
            if "ItemList" not in (types if isinstance(types, list) else [types]):
                continue
            for entry in node.get("itemListElement") or []:
                item = entry.get("item") if isinstance(entry, dict) and isinstance(entry.get("item"), dict) else entry
                if isinstance(item, dict) and isinstance(item.get("url"), str):
                    found.append(item)
    return found


# --- Ptitchef : liste schema.org ItemList (adresse, titre, photo, note) ; quand les mots forment
# un thème du site, la recherche mène à la page du thème, qui porte la même liste.

PTITCHEF_RECIPE = re.compile(r"^https://www\.ptitchef\.com/recettes/[a-z0-9-]+/[a-z0-9-]+-fid-\d+$")


def _ptitchef_search_url(query: str) -> str:
    return f"https://www.ptitchef.com/index.php?obj=feed&action=list&q={quote_plus(query)}"


def _ptitchef(page: str) -> list[dict]:
    results = []
    for item in _ld_items(page):
        url = item["url"].split("#")[0]
        if not PTITCHEF_RECIPE.match(url):
            continue
        rating = item.get("aggregateRating") if isinstance(item.get("aggregateRating"), dict) else {}
        image = item.get("image") if isinstance(item.get("image"), str) else ""
        results.append(_result("ptitchef", url, _text(str(item.get("name") or "")), image,
                               _number(str(rating.get("ratingValue") or "")), _count(str(rating.get("ratingCount") or ""))))
    return results


# --- Cookomix (recettes Thermomix) : une fiche par <div class="cx-recette …">, avec note, notes et temps total.

COOKOMIX_RECIPE = re.compile(r"^https://www\.cookomix\.com/recettes/[a-z0-9-]+/$")


def _cookomix_search_url(query: str) -> str:
    return f"https://www.cookomix.com/recherche/?q={quote_plus(query)}"


def _short_minutes(text: str) -> int | None:
    """« 1h 40m », « 43m », « 2h » → minutes."""
    match = re.fullmatch(r"(?:(\d+)\s*h)?\s*(?:(\d+)\s*m(?:in)?)?", text.strip(), re.IGNORECASE)
    if not match or not any(match.groups()):
        return None
    return int(match.group(1) or 0) * 60 + int(match.group(2) or 0)


def _cookomix(page: str) -> list[dict]:
    results = []
    for block in _blocks(page, '<div class="cx-recette '):
        link = re.search(r'class="cx-recette__lien"[^>]*href="([^"]+)"', block)
        title = re.search(r'class="cx-recette__titre"[^>]*>(.*?)</h\d>', block, re.S)
        if not link or not title:
            continue
        url = urljoin("https://www.cookomix.com/", html.unescape(link.group(1)))
        if not COOKOMIX_RECIPE.match(url):
            continue
        image = re.search(r'<img[^>]+class="cx-recette__photo"[^>]*?(?:data-lazy-src|src)="(https://www\.cookomix\.com/[^"]+)"', block)
        rating = re.search(r'aria-label="([\d.,]+) sur 5"', block)
        votes = re.search(r"</span>\s*([\d\s \xa0]+)\s*notes?\s*</span>", block)
        total = re.search(r'class="cx-recette__duree"[^>]*>(.*?)</span>', block, re.S)
        results.append(_result("cookomix", url, _text(title.group(1)), html.unescape(image.group(1)) if image else "",
                               _number(rating and rating.group(1)), _count(votes and votes.group(1)), total and _short_minutes(_text(total.group(1)))))
    return results


# --- Papilles et Pupilles : recherche WordPress (« ?s= »), un <article> par billet. Lecture
# volontairement souple (le site n'a pas pu être consulté depuis le dév) : lien du billet, titre,
# photo du site s'il y en a une.

PAPILLES_POST = re.compile(r"^https://www\.papillesetpupilles\.fr/(?!(?:category|tag|author|page|wp-[a-z]+)/)[a-z0-9/._-]+$")


def _papilles_search_url(query: str) -> str:
    return f"https://www.papillesetpupilles.fr/?s={quote_plus(query)}"


def _papilles(page: str) -> list[dict]:
    results = []
    for block in _blocks(page, "<article"):
        block = block.split("</article>")[0]
        heading = re.search(r"<h[1-4][^>]*>(.*?)</h[1-4]>", block, re.S)
        link = re.search(r'<a[^>]+href="([^"]+)"', heading.group(1) if heading else block)
        if not link:
            continue
        url = html.unescape(link.group(1))
        if not PAPILLES_POST.match(url):
            continue
        title = _text(heading.group(1)) if heading else ""
        image = re.search(r'<img[^>]+?(?:data-lazy-src|data-src|src)="(https://www\.papillesetpupilles\.fr/[^"]+)"', block)
        results.append(_result("papilles", url, title, html.unescape(image.group(1)) if image else ""))
    return results


# Sites, dans l'ordre de présentation : adresse de recherche, lecture de la page, hôtes des photos.
SITES = {
    "marmiton": {"label": "Marmiton", "search": _marmiton_search_url, "parse": _marmiton, "images": ("assets.afcdn.com",)},
    "750g": {"label": "750g", "search": _750g_search_url, "parse": _750g, "images": ("static.750g.com",)},
    "cuisineaz": {"label": "Cuisine AZ", "search": _cuisineaz_search_url, "parse": _cuisineaz, "images": ("img.cuisineaz.com",)},
    "ptitchef": {"label": "Ptitchef", "search": _ptitchef_search_url, "parse": _ptitchef, "images": ("www.ptitchef.com",)},
    "cookomix": {"label": "Cookomix", "search": _cookomix_search_url, "parse": _cookomix, "images": ("www.cookomix.com",)},
    "papilles": {"label": "Papilles et Pupilles", "search": _papilles_search_url, "parse": _papilles, "images": ("www.papillesetpupilles.fr",)},
}


def _search_site(name: str, query: str) -> list[dict]:
    site = SITES[name]
    try:
        _, _, content = importer.fetch(site["search"](query), MAX_PAGE_BYTES)
    except importer.ImportFailed as error:
        raise SearchError(f"{name}_unavailable", 503) from error
    page = content.decode("utf-8", errors="replace")
    seen, results = set(), []
    for result in site["parse"](page):
        if result["title"] and result["url"] not in seen:
            seen.add(result["url"])
            results.append(result)
    return results[:MAX_RESULTS]


def search(query: str, names: list[str] | None = None) -> dict:
    """Cherche sur les sites demandés (tous par défaut), en parallèle ; chaque site répond ou
    échoue seul. Les résultats alternent d'un site à l'autre, chacun dans son ordre."""
    query = " ".join(query.split())
    if len(query) < 2:
        raise SearchError("search_short")
    names = [n for n in SITES if n in (names or SITES)]
    if not names:
        raise SearchError("search_sites")
    answers: dict[str, list[dict] | SearchError] = {}
    with ThreadPoolExecutor(max_workers=len(names)) as pool:
        futures = {name: pool.submit(_search_site, name, query) for name in names}
        for name, future in futures.items():
            try:
                answers[name] = future.result(timeout=SEARCH_WAIT)
            except SearchError as error:
                answers[name] = error
            except TimeoutError:
                answers[name] = SearchError(f"{name}_unavailable", 503)
    errors = {name: answer.code for name, answer in answers.items() if isinstance(answer, SearchError)}
    lists = [answer for answer in answers.values() if not isinstance(answer, SearchError)]
    if not lists:
        raise SearchError("search_unavailable", 503)
    results = [item for row in zip_longest(*lists) for item in row if item]
    return {"query": query, "results": results, "errors": errors}


def _image_url(url: str) -> str:
    """Adresse https d'une photo d'un des sites ; SearchError sinon (pas de relais vers ailleurs)."""
    parts = urlsplit(url)
    hosts = {host for site in SITES.values() for host in site["images"]}
    if parts.scheme != "https" or parts.hostname not in hosts or parts.port or parts.username:
        raise SearchError("image_refused", 404)
    return url


def thumbnail(url: str) -> bytes:
    """Miniature JPEG d'une photo de résultat (gardée en mémoire)."""
    url = _image_url(url)
    if url in _thumb_cache:
        _thumb_cache.move_to_end(url)
        return _thumb_cache[url]
    try:
        data = sources.thumbnail_jpeg(importer.fetch(url, THUMB_BYTES, accept="image/avif,image/webp,image/*;q=0.8")[2])
    except importer.ImportFailed as error:
        raise SearchError("image_unavailable", 404) from error
    except ValueError as error:
        raise SearchError("image_invalid", 404) from error
    _thumb_cache[url] = data
    while len(_thumb_cache) > THUMB_CACHE_SIZE:
        _thumb_cache.popitem(last=False)
    return data
