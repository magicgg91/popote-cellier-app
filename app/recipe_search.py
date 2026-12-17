"""Chercher une recette sur les sites sources (Marmiton, 750g, Cuisine AZ, Ptitchef, Cookomix,
cocktail.fr, 1001 Cocktails) sans quitter Popote.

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


# --- cocktail.fr (cocktails) : une fiche par <article class="cf-card cf-card--cocktail …">, note et avis lus
# dans le texte pour lecteur d'écran (« Note : 4,6 sur 5, 87 avis »). Le filtre type=recettes écarte le magazine.

COCKTAILFR_RECIPE = re.compile(r"^https://www\.cocktail\.fr/recettes/[a-z0-9-]+/$")


def _cocktailfr_search_url(query: str) -> str:
    return f"https://www.cocktail.fr/?s={quote_plus(query)}&type=recettes"


def _cocktailfr(page: str) -> list[dict]:
    results = []
    for block in _blocks(page, '<article class="cf-card cf-card--cocktail'):
        block = block.split("</article>")[0]
        link = re.search(r'class="cf-card__link"[^>]*href="([^"]+)"', block)
        title = re.search(r'class="cf-card__title"[^>]*>(.*?)</h\d>', block, re.S)
        if not link or not title:
            continue
        url = html.unescape(link.group(1))
        if not COCKTAILFR_RECIPE.match(url):
            continue
        image = re.search(r'<img[^>]+src="(https://www\.cocktail\.fr/wp-content/uploads/[^"]+)"', block)
        rating = re.search(r"Note\s*:\s*([\d.,]+)\s*sur\s*5(?:,\s*([\d\s\xa0]+)\s*avis)?", block)
        results.append(_result("cocktailfr", url, _text(title.group(1)), html.unescape(image.group(1)) if image else "",
                               _number(rating and rating.group(1)), _count(rating and rating.group(2))))
    return results


# --- 1001cocktails : une fiche par <article class="recipe-card">, après le compte des résultats. Un bloc
# « recettes les plus populaires » suit, avec les mêmes fiches : on coupe avant. Une recette sans photo a
# une vignette floue générique, écartée.

COCKTAILS1001_RECIPE = re.compile(r"^https://www\.1001cocktails\.com/recettes/recette_[a-z0-9-]+_\d+\.aspx$")


def _1001cocktails_search_url(query: str) -> str:
    return f"https://www.1001cocktails.com/recettes/recherche.aspx?aqt={quote_plus(query)}"


def _1001cocktails(page: str) -> list[dict]:
    start = page.find("cocktails-search__count")
    page = page[max(start, 0):]
    page = re.split(r"post-most-popular|les plus populaires", page, maxsplit=1, flags=re.IGNORECASE)[0]
    results = []
    for block in _blocks(page, '<article class="recipe-card'):
        block = block.split("</article>")[0]
        link = re.search(r'<a[^>]+href="([^"]*recette_[^"]+\.aspx)"', block)
        title = re.search(r'class="recipe-card__title"[^>]*>(.*?)</h\d>', block, re.S)
        if not link or not title:
            continue
        url = urljoin("https://www.1001cocktails.com/", html.unescape(link.group(1)))
        if not COCKTAILS1001_RECIPE.match(url):
            continue
        image = re.search(r'<img[^>]+?(?:data-src|src)="(https://www\.1001cocktails\.com/wp-content/uploads/[^"]+)"', block)
        votes = re.search(r'class="number-reviews"[^>]*>\s*([\d\s\xa0]+)\s*avis', block)
        results.append(_result("1001cocktails", url, _text(title.group(1)), html.unescape(image.group(1)) if image else "",
                               votes=_count(votes and votes.group(1))))
    return results


# Sites, dans l'ordre de présentation : adresse de recherche, lecture de la page, hôtes des photos.
SITES = {
    "marmiton": {"label": "Marmiton", "search": _marmiton_search_url, "parse": _marmiton, "images": ("assets.afcdn.com",)},
    "750g": {"label": "750g", "search": _750g_search_url, "parse": _750g, "images": ("static.750g.com",)},
    "cuisineaz": {"label": "Cuisine AZ", "search": _cuisineaz_search_url, "parse": _cuisineaz, "images": ("img.cuisineaz.com",)},
    "ptitchef": {"label": "Ptitchef", "search": _ptitchef_search_url, "parse": _ptitchef, "images": ("www.ptitchef.com",)},
    "cookomix": {"label": "Cookomix", "search": _cookomix_search_url, "parse": _cookomix, "images": ("www.cookomix.com",)},
    "cocktailfr": {"label": "cocktail.fr", "search": _cocktailfr_search_url, "parse": _cocktailfr, "images": ("www.cocktail.fr",)},
    "1001cocktails": {"label": "1001 Cocktails", "search": _1001cocktails_search_url, "parse": _1001cocktails,
                      "images": ("www.1001cocktails.com",)},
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
