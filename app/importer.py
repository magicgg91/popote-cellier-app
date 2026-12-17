"""Import de recettes : par lien (données schema.org de la page) ou par texte collé.

Rien n'est enregistré ici. On renvoie un brouillon que la personne relit et
corrige avant d'enregistrer. Chaque champ lu porte sa provenance : la manière
dont il a été lu (« page », « text » ou « derived ») et un niveau de confiance
(« high » : lu tel quel ; « medium » : déduit ; « low » : deviné, à vérifier).
"""

from __future__ import annotations

import html
import ipaddress
import json
import re
import socket
import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx

from . import browser, equipment, netguard, nutrition
from .units import fold, parse_line

USER_AGENT = "Mozilla/5.0 (compatible; PopoteCellier/1.0; +recettes familiales)"
TIMEOUT = 15.0
# Délai total d'une lecture : un site qui envoie la page octet par octet ne retient pas le serveur.
TOTAL_TIMEOUT = 30.0
MAX_PAGE_BYTES = 5 * 1024 * 1024
MAX_REDIRECTS = 5
PRIVATE = "Seuls les sites web publics peuvent être lus."
TOO_BIG = "La page est trop lourde pour être lue."
# Transport HTTP remplaçable par les tests (httpx.MockTransport).
transport: httpx.BaseTransport | None = None


class ImportFailed(Exception):
    """Échec expliqué à la personne : un code stable (traduit par l'interface)
    et un message en français pour les journaux et les clients sans traduction."""

    def __init__(self, code: str, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


# --- Lecture réseau, limitée aux adresses publiques : le serveur ne doit pas servir
# de relais vers le réseau local (box, NAS, services internes).


def _resolve(host: str, port: int) -> list[str]:
    try:
        return [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    except socket.gaierror as error:
        raise ImportFailed("unknown_host", "Ce site est introuvable. Vérifiez l'adresse.") from error


def check_url(url: str) -> str:
    """Adresse http(s) d'un site public, sur le port standard ; sinon ImportFailed."""
    url = url.strip()
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ImportFailed("address", "Collez l'adresse complète de la page, commençant par https://.")
    try:
        port = parts.port
    except ValueError as error:
        raise ImportFailed("address", "Adresse invalide.") from error
    if port not in (None, 80, 443):
        raise ImportFailed("private", PRIVATE)
    addresses = _resolve(parts.hostname, port or (443 if parts.scheme == "https" else 80))
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%")[0])
        if not netguard.is_public(ip):
            raise ImportFailed("private", PRIVATE)
    return url


def fetch(url: str, max_bytes: int, accept: str = "text/html,*/*;q=0.8", user_agent: str = USER_AGENT, extra_headers: dict | None = None) -> tuple[str, str, bytes]:
    """Télécharge `url` (redirections vérifiées une à une). Renvoie (adresse finale, type, contenu).
    La connexion part vers l'adresse vérifiée (netguard) : pas de « DNS rebinding »."""
    chosen = browser.custom() if user_agent == USER_AGENT else None
    if chosen:
        # Nom de navigateur choisi par l'administrateur : les en-têtes de ce navigateur, cohérents.
        headers = {**browser.headers(chosen, accept), **(extra_headers or {})}
    else:
        headers = {"User-Agent": user_agent, "Accept": accept, "Accept-Language": "fr-FR,fr;q=0.9", **(extra_headers or {})}
    deadline = time.monotonic() + TOTAL_TIMEOUT
    guard = netguard.GuardedTransport(transport, frozenset(), resolve=lambda host, port: _resolve(host, port))
    try:
        with httpx.Client(timeout=TIMEOUT, follow_redirects=False, headers=headers, transport=guard) as client:
            for _ in range(MAX_REDIRECTS + 1):
                check_url(url)
                with client.stream("GET", url) as response:
                    if response.is_redirect and "location" in response.headers:
                        url = urljoin(url, response.headers["location"])
                        continue
                    if response.status_code in (401, 403, 429):
                        raise ImportFailed("refused", "Le site refuse la lecture automatique. Utilisez le copier-coller.")
                    if response.status_code >= 400:
                        raise ImportFailed("http", f"La page n'a pas pu être lue (erreur {response.status_code}).", response.status_code)
                    content = netguard.read_limited(response, max_bytes, deadline)
                    return url, response.headers.get("content-type", ""), content
    except netguard.Blocked as error:
        if error.code == "too_big":
            raise ImportFailed("too_big", TOO_BIG) from error
        raise ImportFailed("private", PRIVATE) from error
    except httpx.TimeoutException as error:
        raise ImportFailed("timeout", "Le site met trop de temps à répondre. Réessayez ou utilisez le copier-coller.") from error
    except httpx.HTTPError as error:
        raise ImportFailed("unreachable", "Le site n'a pas pu être joint. Réessayez ou utilisez le copier-coller.") from error
    raise ImportFailed("redirects", "La page renvoie vers trop d'adresses successives.")


def _decode(content: bytes, content_type: str) -> str:
    match = re.search(r"charset=([\w-]+)", content_type, re.IGNORECASE) or re.search(rb'<meta[^>]+charset=["\']?([\w-]+)', content[:4096], re.IGNORECASE)
    charset = match.group(1) if match else "utf-8"
    if isinstance(charset, bytes):
        charset = charset.decode("ascii", "ignore")
    try:
        return content.decode(charset, errors="replace")
    except LookupError:
        return content.decode("utf-8", errors="replace")


# --- Lecture de la page : blocs JSON-LD, balises Open Graph, adresse canonique.


class _PageReader(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[str] = []
        self.meta: dict[str, str] = {}
        self.canonical: str | None = None
        self._buffer: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key: value or "" for key, value in attrs}
        if tag == "script" and values.get("type", "").strip().lower() == "application/ld+json":
            self._buffer = []
        elif tag == "meta":
            key = values.get("property") or values.get("name")
            if key in ("og:title", "og:image", "og:site_name") and values.get("content"):
                self.meta.setdefault(key, values["content"])
        elif tag == "link" and "canonical" in values.get("rel", "").lower().split() and values.get("href"):
            self.canonical = self.canonical or values["href"]

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._buffer is not None:
            self.blocks.append("".join(self._buffer))
            self._buffer = None

    def handle_data(self, data: str) -> None:
        if self._buffer is not None:
            self._buffer.append(data)


def _load_json(text: str):
    text = text.strip().removeprefix("<!--").removesuffix("-->").strip()
    for candidate in (text, re.sub(r",\s*([\]}])", r"\1", text)):
        try:
            return json.loads(candidate, strict=False)
        except ValueError:
            continue
    return None


def _is_recipe(node) -> bool:
    kind = node.get("@type")
    kinds = kind if isinstance(kind, list) else [kind]
    return any(isinstance(k, str) and k.split("/")[-1].lower() == "recipe" for k in kinds)


def _find_recipe(node):
    if isinstance(node, list):
        for item in node:
            if (found := _find_recipe(item)) is not None:
                return found
    elif isinstance(node, dict):
        if _is_recipe(node):
            return node
        for key in ("@graph", "mainEntity", "mainEntityOfPage", "itemListElement"):
            if key in node and (found := _find_recipe(node[key])) is not None:
                return found
    return None


# --- Petites conversions.

_TAG = re.compile(r"<[^>]+>")
_ISO_DURATION = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+(?:\.\d+)?)H)?(?:(\d+(?:\.\d+)?)M)?(?:(\d+(?:\.\d+)?)S)?)?$", re.IGNORECASE)


def clean_text(value) -> str:
    """Texte lisible : sans balises HTML ni entités, espaces resserrés."""
    if not isinstance(value, str):
        return ""
    text = html.unescape(_TAG.sub(" ", value.replace("<br>", "\n").replace("<br/>", "\n").replace("<br />", "\n")))
    lines = [re.sub(r"[ \t ]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def iso_minutes(value) -> int | None:
    """« PT1H30M » → 90 ; rien ou zéro → None."""
    if not isinstance(value, str):
        return None
    match = _ISO_DURATION.match(value.strip())
    if not match:
        return None
    days, hours, minutes, seconds = (float(g) if g else 0.0 for g in match.groups())
    total = round(days * 1440 + hours * 60 + minutes + seconds / 60)
    return total if 0 < total <= 100_000 else None


def first_integer(value, low: int = 1, high: int = 100) -> int | None:
    """Premier nombre entier plausible dans une valeur (« 4 personnes », 6, [« 4 »])."""
    values = value if isinstance(value, list) else [value]
    for item in values:
        if isinstance(item, (int, float)) and not isinstance(item, bool):
            number = int(item)
        elif isinstance(item, str) and (match := re.search(r"\d+", item)):
            number = int(match.group())
        else:
            continue
        if low <= number <= high:
            return number
    return None


_CATEGORY_WORDS = (
    ("dessert", "dessert"),
    ("entree", "starter"),
    ("starter", "starter"),
    ("plat", "main"),
    ("main", "main"),
    ("accompagnement", "side"),
    ("side", "side"),
    ("sauce", "sauce"),
    ("boisson", "drink"),
    ("cocktail", "drink"),
    ("drink", "drink"),
    ("aperitif", "other"),
    ("amuse", "other"),
)


def category_of(value) -> str | None:
    """Catégorie de l'appli d'après la catégorie annoncée par le site."""
    values = value if isinstance(value, list) else [value]
    for item in values:
        if not isinstance(item, str):
            continue
        folded = fold(item)
        for word, category in _CATEGORY_WORDS:
            if word in folded:
                return category
    return None


# Durée citée dans une étape : « 15 min », « 1 h 30 », « 2 heures et demie »,
# « 45 minutes », « 12 à 24 heures » (on retient le bas de la fourchette).
_DURATION = re.compile(
    r"(?<![\d,.])(?:(\d+)\s*(?:à|a|-|–|ou)\s*)?(\d+(?:[.,]\d+)?)\s*"
    r"(?:(h|heures?|hrs?|hours?)(?:\s*(\d{1,2})|\s+et\s+(demie|quart))?(?:\s*(?:mins?|minutes?|mn))?|(mins?|minutes?|mn))(?![a-z])",
    re.IGNORECASE,
)
_HALF_HOUR = re.compile(r"\b(?:(?:une\s+)?demi-heure|half\s+an\s+hour)\b", re.IGNORECASE)


def durations(text: str) -> list[int]:
    found = [30] * len(_HALF_HOUR.findall(text))
    for match in _DURATION.finditer(text):
        low, number, hours, extra, fraction, _ = match.groups()
        number = float(low or number.replace(",", "."))
        if hours:
            extra_minutes = int(extra) if extra and not low else {"demie": 30, "quart": 15}.get((fraction or "").lower(), 0)
            minutes = number * 60 + (0 if low else extra_minutes)
        else:
            minutes = number
        if 0 < minutes <= 24 * 60:
            found.append(round(minutes))
    return found


def step_timer(text: str) -> int | None:
    """Minuteur proposé pour une étape : la durée, s'il n'y en a qu'une."""
    found = durations(text)
    return found[0] if len(found) == 1 else None


# Ingrédients sans quantité qu'il est normal de laisser ainsi (premier mot du nom).
_TO_TASTE = {
    "sel", "poivre", "fleur", "muscade", "noix", "piment", "paprika", "cumin", "curry", "cannelle", "eau", "huile",
    "beurre", "laurier", "thym", "persil", "ciboulette", "coriandre", "basilic", "aneth", "estragon", "romarin",
    "herbes", "bouquet", "colorant", "glacons", "glace", "zeste", "zestes",
}


# « Chou-fleur - 700 grammes » (Cookomix) : le nom d'abord, la quantité après un tiret.
_NAME_FIRST = re.compile(r"^(?P<name>[^\d]+?)\s+[-–]\s+(?P<amount>\d.*)$")


def ingredient(line: str, group: str = "") -> dict:
    """Ligne d'ingrédient lue, avec le texte d'origine et un drapeau « à vérifier »."""
    raw = clean_text(line).replace("\n", " ")
    match = _NAME_FIRST.match(raw)
    item = parse_line(f"{match['amount']} {match['name']}" if match else raw)
    name = item["name"]
    if re.match(r"^[A-ZÀ-Ý][a-zà-ÿ]", name):
        # « Carotte » → « carotte » : même écriture d'un site à l'autre.
        name = item["name"] = name[0].lower() + name[1:]
    words = fold(name).split()
    doubt = not name or len(name) > 60 or (item["quantity"] is None and (not words or words[0] not in _TO_TASTE))
    return {"group": group, **item, "raw": raw, "doubt": doubt}


# --- Brouillon commun aux deux méthodes.


def _draft(origin: dict) -> dict:
    return {
        "title": "",
        "servings": None,
        "category": None,
        "prep_minutes": None,
        "cook_minutes": None,
        "rest_minutes": None,
        "tags": [],
        "equipment": [],
        "source": "",
        "ingredients": [],
        "steps": [],
        # Valeurs nutritionnelles par personne données par la page (schema.org), s'il y en a.
        "nutrition": None,
        "image_url": None,
        "provenance": {},
        "warnings": [],
        "origin": origin,
    }


def _set(draft: dict, field: str, value, method: str, confidence: str = "high") -> None:
    if value in (None, "", []):
        return
    draft[field] = value
    draft["provenance"][field] = {"method": method, "confidence": confidence}


def _guess_equipment(draft: dict, *extra: str) -> None:
    """Équipement deviné d'après le titre et les étapes, toujours à vérifier."""
    found = equipment.clean([*equipment.guess([draft["title"], *(step["text"] for step in draft["steps"])]), *extra])
    _set(draft, "equipment", found, "derived", "low")


def _steps(instructions) -> list[str]:
    """recipeInstructions : texte, liste de textes, HowToStep ou HowToSection."""
    if isinstance(instructions, str):
        text = clean_text(instructions)
        numbered = re.split(r"\n|(?:^|\s)(?=\d+[.)]\s)", text)
        return [re.sub(r"^\d+[.)]\s*", "", part).strip() for part in numbered if part.strip()]
    steps: list[str] = []
    if isinstance(instructions, dict):
        instructions = [instructions]
    for item in instructions if isinstance(instructions, list) else []:
        if isinstance(item, str):
            steps.extend(_steps(item))
        elif isinstance(item, dict):
            if "itemListElement" in item:
                steps.extend(_steps(item["itemListElement"]))
            else:
                text = clean_text(item.get("text") or item.get("name") or "")
                if text:
                    steps.append(text)
    return steps


def _image(value) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        for item in value:
            if found := _image(item):
                return found
    if isinstance(value, dict):
        return _image(value.get("url") or value.get("contentUrl"))
    return None


_TITLE_SUFFIX = re.compile(r"\s*[:|–—-]\s*(?:(?:la\s+)?meilleure\s+recette|recette\s+facile)\s*$", re.IGNORECASE)


def title_of(text: str) -> str:
    """Titre sans les formules d'accroche (« Tiramisu : la meilleure recette »)."""
    while (stripped := _TITLE_SUFFIX.sub("", text)) != text:
        text = stripped
    return text


def site_name(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return host.removeprefix("www.")


def _fill(recipe: dict, meta: dict, url: str, confidence: str) -> dict:
    """Brouillon tiré d'une recette au format schema.org (lue dans la page, ou
    rebâtie par recipe-scrapers) ; ImportFailed si elle est incomplète."""
    draft = _draft({"kind": "url", "site": site_name(url)})
    draft["source"] = url.split("#")[0]
    draft["provenance"]["source"] = {"method": "page", "confidence": "high"}
    _set(draft, "title", title_of(clean_text(recipe.get("name")) or clean_text(meta.get("og:title"))), "page", confidence)
    _set(draft, "servings", first_integer(recipe.get("recipeYield")), "page", confidence)
    # Catégorie du site rapprochée des nôtres ; à défaut, devinée d'après les mots-clés.
    _set(draft, "category", category_of(recipe.get("recipeCategory")), "page", "medium")
    if draft["category"] is None:
        keywords = recipe.get("keywords")
        _set(draft, "category", category_of(keywords.split(",") if isinstance(keywords, str) else keywords), "derived", "low")
    prep, cook, total = (iso_minutes(recipe.get(key)) for key in ("prepTime", "cookTime", "totalTime"))
    _set(draft, "prep_minutes", prep, "page", confidence)
    _set(draft, "cook_minutes", cook, "page", confidence)
    if total and total - (prep or 0) - (cook or 0) >= 5:
        # Le reste du temps total est le plus souvent un repos ; à vérifier.
        _set(draft, "rest_minutes", total - (prep or 0) - (cook or 0), "derived", "low")

    lines = recipe.get("recipeIngredient") or recipe.get("ingredients") or []
    items = [ingredient(line) for line in (lines if isinstance(lines, list) else [lines]) if clean_text(line)]
    _set(draft, "ingredients", items, "page", "medium" if any(i["doubt"] for i in items) else confidence)

    steps = [{"text": text, "timer_minutes": step_timer(text)} for text in _steps(recipe.get("recipeInstructions"))]
    _set(draft, "steps", steps, "page", confidence)

    _set(draft, "nutrition", nutrition.from_schema(recipe.get("nutrition"), draft["servings"]), "page", confidence)

    image = _image(recipe.get("image")) or meta.get("og:image")
    if image:
        draft["image_url"] = urljoin(url, image)
    _guess_equipment(draft)
    if not draft["title"] or not (draft["ingredients"] or draft["steps"]):
        raise ImportFailed("incomplete", "La recette de cette page est incomplète. Copiez son texte et utilisez le copier-coller.")
    if draft["servings"] is None:
        draft["warnings"].append("servings")
    return draft


def _scraped(page: str, url: str) -> dict | None:
    """Repli : la recette lue par recipe-scrapers (lecteur propre au site, microdonnées,
    RDFa), remise au format schema.org ; None s'il ne trouve rien. Hors ligne : il ne
    lit que la page déjà téléchargée, jamais le réseau."""
    try:
        from recipe_scrapers import scrape_html
    except ImportError:  # pragma: no cover - dépendance absente : pas de repli
        return None
    try:
        scraper = scrape_html(page, org_url=url, supported_only=False)
    except Exception:  # noqa: BLE001 - page illisible pour lui aussi : on garde l'erreur d'origine
        return None

    def field(name: str):
        # Chaque champ peut manquer (exception propre à la bibliothèque) : on le laisse vide.
        try:
            return getattr(scraper, name)()
        except Exception:  # noqa: BLE001
            return None

    def duration(name: str) -> str | None:
        minutes = field(name)
        return f"PT{minutes}M" if isinstance(minutes, int) and 0 < minutes < 10000 else None

    steps = field("instructions_list") or []
    return {
        "name": field("title"),
        "recipeYield": field("yields"),
        "recipeCategory": field("category"),
        "keywords": field("keywords"),
        "prepTime": duration("prep_time"),
        "cookTime": duration("cook_time"),
        "totalTime": duration("total_time"),
        "recipeIngredient": [line for line in field("ingredients") or [] if isinstance(line, str)],
        "recipeInstructions": [step for step in steps if isinstance(step, str)],
        "image": field("image"),
        "nutrition": field("nutrients"),
    }


# --- Particularités de certains sites, appliquées après la lecture du JSON-LD.

_COOKOMIX_STEP = re.compile(r'<li[^>]*class="cx-fiche__etape"[^>]*>(.*?)</li>', re.S)
_THERMOMIX_SUFFIX = re.compile(r"\s+(?:au|avec le)\s+thermomix\s*$", re.IGNORECASE)


def _cookomix(draft: dict, page: str) -> None:
    """Cookomix : son JSON-LD découpe la recette en micro-étapes (« Ajout du couvercle »,
    « Programmation du Thermomix »…) ; la page montre les mêmes, regroupées, qu'on reprend.
    Le titre perd son « au thermomix »."""
    steps = []
    for block in _COOKOMIX_STEP.findall(page):
        block = re.sub(r'<span[^>]*class="cx-fiche__numero"[^>]*>.*?</span>|<svg.*?</svg>', "", block, flags=re.S)
        # « 5 sec / [icône] / vitesse 5 . » → « 5 sec/vitesse 5. »
        text = re.sub(r"\s+([.,;:])", r"\1", re.sub(r"\s*/(?:\s*/)*\s*", "/", clean_text(block)))
        if text:
            steps.append({"text": text, "timer_minutes": step_timer(text)})
    if steps:
        draft["steps"] = steps
    if draft["title"]:
        draft["title"] = _THERMOMIX_SUFFIX.sub("", draft["title"]) or draft["title"]
    # Tout Cookomix se fait au robot cuiseur.
    _guess_equipment(draft, "cooker_robot")


# 1001cocktails : image du site (logo, vignette floue) quand la recette n'a pas de photo.
_GENERIC_IMAGE = re.compile(r"1001-cocktails-richcard|recipe_default_img", re.IGNORECASE)


def _1001cocktails(draft: dict, page: str) -> None:
    """1001cocktails : les temps valent toujours zéro, et une recette sans photo porte l'image du
    site ; on les laisse vides. Tout y est une boisson."""
    if draft["image_url"] and _GENERIC_IMAGE.search(draft["image_url"]):
        draft["image_url"] = None
    for field in ("prep_minutes", "cook_minutes", "rest_minutes"):
        if draft[field] == 0:
            draft[field] = None
            draft["provenance"].pop(field, None)
    if draft["category"] is None:
        _set(draft, "category", "drink", "derived", "medium")


_SITE_RULES = {"cookomix.com": _cookomix, "1001cocktails.com": _1001cocktails}


def from_html(page: str, url: str) -> dict:
    """Brouillon tiré des données schema.org Recipe d'une page (JSON-LD). Si elles
    manquent ou sont incomplètes, recipe-scrapers prend le relais."""
    reader = _PageReader()
    reader.feed(page)
    recipe = None
    for block in reader.blocks:
        if (recipe := _find_recipe(_load_json(block))) is not None:
            break
    failure = ImportFailed("no_recipe", "Aucune recette lisible sur cette page. Copiez son texte et utilisez le copier-coller.")
    if recipe is not None:
        try:
            draft = _fill(recipe, reader.meta, url, "high")
        except ImportFailed as error:
            failure = error
        else:
            if rule := _SITE_RULES.get(site_name(url)):
                rule(draft, page)
            return draft
    if (fallback := _scraped(page, url)) is not None:
        try:
            draft = _fill(fallback, reader.meta, url, "medium")
        except ImportFailed:
            raise failure from None
        draft["origin"]["reader"] = "recipe-scrapers"
        return draft
    raise failure


def from_url(url: str) -> dict:
    final_url, content_type, content = fetch(check_url(url), MAX_PAGE_BYTES)
    if "html" not in content_type.lower() and not content.lstrip()[:15].lower().startswith((b"<!doctype", b"<html")):
        raise ImportFailed("not_html", "Cette adresse ne mène pas à une page web.")
    return from_html(_decode(content, content_type), final_url)


# --- Texte collé : analyseur à règles, sans modèle de langage.

_INGREDIENT_HEADERS = {"ingredients", "ingredient", "les ingredients", "liste des ingredients", "il vous faut", "you will need", "you'll need"}
_STEP_HEADER = re.compile(
    r"^(?:etapes?|preparation|instructions?|realisation|deroulement|methode|recette|la recette|etapes? de (?:la )?preparation|preparation de (?:la )?recette"
    r"|method|directions?|steps?|how to make it)$"
)
_STEP_NUMBER = re.compile(r"^(?:(?:[ée]tape|step)\s*(\d+)\s*[:.)\-–]?\s*|(\d+)\s*[.)\-–]\s+|(\d+)\s*$)", re.IGNORECASE)
_BULLET = re.compile(r"^[-–•*·▪◦]\s*")
_SERVINGS = re.compile(
    r"(?:pour|portions?\s*:?|serves|servings?\s*:?|makes|yields?\s*:?)\s*(\d{1,3})\b"
    r"|(\d{1,3})\s*(?:personnes?|pers\b\.?|parts?\b|portions?\b|couverts?\b|servings?\b|people\b|persons?\b)",
    re.IGNORECASE,
)
_TIME_LABELS = {
    "prep_minutes": r"pr[ée]paration|pr[ée]p(?:\.|\s+time)?",
    "cook_minutes": r"cuisson|cook(?:ing)?(?:\s+time)?",
    "rest_minutes": r"repos|r[ée]frig[ée]ration|attente|rest(?:ing)?(?:\s+time)?|chill(?:ing)?(?:\s+time)?",
}


def _labelled_minutes(text: str, label: str) -> int | None:
    """« Préparation : 20 min », « 20 min de préparation »."""
    duration = r"(\d+(?:[.,]\d+)?\s*(?:hours?|hrs?|heures?|h|minutes?|mins?|mn)(?:\s*\d{1,2}(?:\s*(?:minutes?|mins?|mn))?)?)"
    for pattern in (rf"(?:{label})\s*(?:[:\-–]|de|du)?\s*{duration}", rf"{duration}\s*(?:de\s+|d['’]\s*|of\s+)?(?:{label})"):
        match = re.search(pattern, text, re.IGNORECASE)
        if match and (found := durations(match.group(1))):
            return found[0]
    return None


def _step_header(folded: str) -> bool:
    return bool(_STEP_HEADER.match(folded)) and not re.search(r"\d", folded)


def from_text(text: str) -> dict:
    """Brouillon tiré d'un texte collé : titre, portions, durées, ingrédients, étapes."""
    draft = _draft({"kind": "text"})
    lines = [line.strip() for line in text.replace("\r\n", "\n").split("\n")]
    if not any(lines):
        raise ImportFailed("empty", "Le texte est vide.")

    title = None
    section = None
    has_headers = False
    group = ""
    ingredient_lines: list[tuple[str, str]] = []
    steps: list[str] = []
    loose: list[str] = []
    step_open = False
    for line in lines:
        if not line:
            step_open = False
            continue
        folded = fold(_BULLET.sub("", line)).strip(" :.-–")
        if folded in _INGREDIENT_HEADERS:
            section, has_headers, group = "ingredients", True, ""
            continue
        if _step_header(folded):
            section, has_headers, step_open = "steps", True, False
            continue
        if title is None and section is None:
            title = line
            continue
        if section == "ingredients":
            bare = _BULLET.sub("", line).strip()
            if bare.endswith(":") or (folded.startswith(("pour ", "for ")) and not re.search(r"\d", bare) and len(bare) <= 60):
                group = bare.rstrip(" :")
                continue
            ingredient_lines.append((bare, group))
        elif section == "steps":
            number = _STEP_NUMBER.match(_BULLET.sub("", line))
            body = _STEP_NUMBER.sub("", _BULLET.sub("", line), count=1).strip() if number else line
            if number or _BULLET.match(line) or not step_open or not steps:
                if body:
                    steps.append(body)
                    step_open = True
                elif number:
                    steps.append("")
                    step_open = True
            else:
                steps[-1] = f"{steps[-1]} {body}".strip() if steps[-1] else body
        else:
            loose.append(line)

    confidence = "high"
    if not has_headers:
        # Sans intertitres : les lignes qui commencent par une quantité sont des ingrédients.
        confidence = "low"
        for line in loose:
            bare = _BULLET.sub("", line)
            parsed = parse_line(bare)
            if parsed["quantity"] is not None and len(bare) <= 80 and not durations(bare):
                ingredient_lines.append((bare, ""))
            elif len(bare) >= 25 or bare.endswith("."):
                steps.append(_STEP_NUMBER.sub("", bare, count=1).strip())
        loose = []

    meta_text = "\n".join([title or "", *loose])
    if title and len(title) <= 150:
        _set(draft, "title", title, "text", confidence if has_headers else "medium")
    servings = _SERVINGS.search(meta_text)
    if servings:
        _set(draft, "servings", first_integer(servings.group(1) or servings.group(2)), "text")
    for field, label in _TIME_LABELS.items():
        _set(draft, field, _labelled_minutes(meta_text, label), "text")
    items = [ingredient(line, group) for line, group in ingredient_lines]
    _set(draft, "ingredients", items, "text", "medium" if confidence == "high" and any(i["doubt"] for i in items) else confidence)
    _set(draft, "steps", [{"text": s, "timer_minutes": step_timer(s)} for s in steps if s], "text", confidence)
    if not draft["ingredients"] and not draft["steps"]:
        raise ImportFailed("nothing", "Ni ingrédients ni étapes reconnus. Ajoutez les intertitres « Ingrédients » et « Préparation ».")
    _guess_equipment(draft)
    if draft["servings"] is None:
        draft["warnings"].append("servings")
    return draft


# --- Recette recopiée par un modèle (photos des pages, ou PDF).

MAX_READ_INGREDIENTS = 200
MAX_READ_STEPS = 100


def from_reading(answer: dict, origin: dict) -> dict:
    """Brouillon tiré de ce qu'un modèle a recopié : chaque ligne d'ingrédient passe par le
    même découpage que l'import par texte ; une ligne que le modèle a mal lue est à vérifier."""
    draft = _draft(origin)
    if not isinstance(answer, dict):
        raise ImportFailed("nothing", "Rien n'a pu être lu.")

    def text(value, limit: int) -> str:
        return clean_text(str(value or "")).replace("\n", " ")[:limit]

    title = text(answer.get("title"), 150)
    _set(draft, "title", title, "read")
    _set(draft, "servings", first_integer(text(answer.get("servings"), 20)), "read")
    for field in ("prep_minutes", "cook_minutes", "rest_minutes"):
        _set(draft, field, first_integer(text(answer.get(field), 20), 1, 2880), "read")
    items = []
    for entry in (answer.get("ingredients") or [])[:MAX_READ_INGREDIENTS]:
        if not isinstance(entry, dict) or not text(entry.get("line"), 300):
            continue
        item = ingredient(text(entry.get("line"), 300), text(entry.get("group"), 60).rstrip(" :"))
        if entry.get("sure") is False:
            item["doubt"] = True
        items.append(item)
    steps, unsure = [], False
    for entry in (answer.get("steps") or [])[:MAX_READ_STEPS]:
        body = text(entry.get("text"), 2000) if isinstance(entry, dict) else ""
        body = _STEP_NUMBER.sub("", body, count=1).strip() if _STEP_NUMBER.match(body) and not body.isdigit() else body
        if body:
            steps.append({"text": body, "timer_minutes": step_timer(body)})
            unsure = unsure or entry.get("sure") is False
    _set(draft, "ingredients", items, "read", "medium" if any(i["doubt"] for i in items) else "high")
    _set(draft, "steps", steps, "read", "low" if unsure else "high")
    if not draft["ingredients"] and not draft["steps"]:
        raise ImportFailed("nothing_read", "Ni ingrédients ni étapes lus.")
    _guess_equipment(draft)
    if draft["servings"] is None:
        draft["warnings"].append("servings")
    return draft
