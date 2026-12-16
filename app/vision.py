"""Lecture d'une étiquette de bouteille par un modèle de vision.

Deux lecteurs possibles pour chaque personne :

- le modèle de la maison : un serveur Ollama, réglé par l'administrateur dans Réglages ›
  Connexions (POPOTE_OLLAMA_URL et POPOTE_OLLAMA_MODEL ne donnent qu'une valeur de départ),
  commun à tous ;
- son propre service d'IA, relié dans Réglages › Connexions : OpenAI (ChatGPT), Anthropic
  (Claude), Mistral, Google Gemini, OpenRouter, ou une adresse libre compatible OpenAI
  (Ollama sur son ordinateur, LM Studio…). Tous sauf Anthropic parlent le protocole
  d'OpenAI (`/chat/completions`) ; Anthropic garde son SDK officiel.

Le mode, choisi par chacun, dit lequel servir :

- house_first : le modèle de la maison, puis son service s'il échoue ou ne trouve pas de nom ;
- house : le modèle de la maison seulement (rien ne sort de chez soi) ;
- mine : son service seulement ;
- off : pas de lecture.

La clé est chiffrée dans la base avec un contexte propre au compte : personne d'autre,
pas même l'administrateur, ne peut la lire, et elle n'est jamais renvoyée au navigateur
(4 derniers caractères seulement). Changer de service ou d'adresse sans donner de clé
efface l'ancienne : une clé n'est jamais envoyée à une autre adresse que la sienne.
Les lectures par son service sont comptées par mois et plafonnées par la personne.

Rien n'est enregistré ici : la lecture donne un brouillon de fiche, avec la
provenance de chaque champ (lu sur l'étiquette ou déduit, et une confiance),
que la personne relit avant d'ajouter la bouteille.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import sqlite3
import time
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx

from . import cellar, netguard
from .config import Settings
from .sealing import Sealer

log = logging.getLogger("popote.vision")
# Transport HTTP du service d'IA de chacun, remplaçable par les tests (httpx.MockTransport).
# Les appels passent par netguard : réseau local refusé, sauf les noms autorisés par l'administrateur.
transport: httpx.BaseTransport | None = None

MODES = ("house_first", "house", "mine", "off")
DEFAULT_MODE = "house_first"
DEFAULT_LIMIT = 50
MAX_LIMIT = 10_000
OLLAMA_TIMEOUT = 180.0
REMOTE_TIMEOUT = 120.0
CHECK_TIMEOUT = 15.0
# Essai de lecture du test de l'administrateur : le premier appel charge le modèle en mémoire.
TRIAL_TIMEOUT = 120.0
# Le modèle de la maison reçoit une photo réduite (moins d'éléments d'image à traiter), reste
# chargé en mémoire entre deux lectures et ne réfléchit pas avant de répondre.
HOUSE_IMAGE_SIDE = 1024
HOUSE_KEEP_ALIVE = "30m"
HOUSE_MAX_TOKENS = 512
# Services proposés : adresse de l'API et modèle suggéré (modifiable). « custom » : adresse libre.
PROVIDERS = {
    "openai": {"name": "OpenAI (ChatGPT)", "short": "ChatGPT", "url": "https://api.openai.com/v1", "model": "gpt-5-mini"},
    "anthropic": {"name": "Anthropic (Claude)", "short": "Claude", "url": "https://api.anthropic.com", "model": "claude-opus-5-5"},
    "mistral": {"name": "Mistral", "short": "Mistral", "url": "https://api.mistral.ai/v1", "model": "mistral-medium-latest"},
    "gemini": {"name": "Google Gemini", "short": "Gemini", "url": "https://generativelanguage.googleapis.com/v1beta/openai", "model": "gemini-2.5-flash"},
    "openrouter": {"name": "OpenRouter", "short": "OpenRouter", "url": "https://openrouter.ai/api/v1", "model": "openai/gpt-5-mini"},
    "custom": {"name": "", "url": "", "model": ""},
}
DEFAULT_OLLAMA_MODEL = "qwen2.5vl"
# Usages du modèle de la maison : chacun peut avoir son modèle (vide : le modèle par défaut).
# Les étiquettes et les recettes se lisent sur des images ; la traduction est du texte seul.
USAGES = ("label", "recipe", "translation")
IMAGE_USAGES = ("label", "recipe")
# Anciens réglages de l'administrateur (avant la lecture par compte), repris une fois au démarrage.
LEGACY_KEY_CONTEXT = "vision:claude-key"
LEGACY_MODES = {"local_first": "house_first", "local": "house", "claude": "mine", "off": "off"}
FIELDS = (
    "name", "producer", "appellation", "region", "country", "vintage", "color", "abv", "volume_cl",
    "grapes", "subtype", "age", "drink_from", "drink_until",
)

PROMPT = """You read the label of a bottle (wine, beer or spirit) from a photo.
Identify the bottle type: wine, beer, whisky, rum, gin, or other_spirit (cognac, armagnac, calvados, vodka, liqueur...).
For each field, give:
- value: the text as it should be stored, or an empty string when unknown;
- printed: true only if the value is printed on the label you see;
- sure: true only if you are confident the value is right.
Fields:
- name: the cuvée or the product name (without the producer), e.g. "Les Grandes Terres";
- producer: estate, château, distillery, brewery or brand;
- appellation: wine appellation (AOC, DOC...), empty for spirits;
- region, country: in French (e.g. "Bourgogne", "France", "Écosse");
- vintage: four-digit year, empty if none (non-vintage wines, beers, most spirits);
- color: for wine only, one of red, white, rose, sparkling, sweet, orange;
- abv: alcohol by volume as a number, e.g. "13.5";
- volume_cl: bottle size in centilitres, e.g. "75";
- grapes: comma-separated grape varieties;
- subtype: for other_spirit only, its kind in French (e.g. "Calvados");
- age: age statement of a spirit in years, e.g. "12";
- drink_from, drink_until: for wine only, the years of the drinking window. They are rarely printed:
  you may deduce them from the appellation, colour and vintage (printed false, sure false).
Never invent a printed value. Answer with the JSON object only."""

FIELD_SCHEMA = {
    "type": "object",
    "properties": {"value": {"type": "string"}, "printed": {"type": "boolean"}, "sure": {"type": "boolean"}},
    "required": ["value", "printed", "sure"],
    "additionalProperties": False,
}
SCHEMA = {
    "type": "object",
    "properties": {
        "type": {"type": "string", "enum": list(cellar.TYPES)},
        **{field: FIELD_SCHEMA for field in FIELDS},
    },
    "required": ["type", *FIELDS],
    "additionalProperties": False,
}


# Lecture rapide pour le modèle de la maison (Ollama, souvent sans carte graphique) : le but est
# d'abord le nom ; consigne courte, réponse à plat (une chaîne par champ et la liste des champs
# douteux), sans cépages ni fenêtre de dégustation. La réponse est remise au format des triplets.
HOUSE_FIELDS = (
    "name", "producer", "appellation", "region", "country", "vintage", "color", "abv", "volume_cl", "subtype", "age",
)
HOUSE_PROMPT = """Read this bottle label. Copy only what is printed; leave a field empty if it is not printed.
type: wine, beer, whisky, rum, gin or other_spirit. name: the product or cuvée name, short (a few words), without the
producer; never a slogan or a description.
producer: estate, distillery, brewery or brand. region, country: in French. vintage: 4-digit year.
color (wine only): red, white, rose, sparkling, sweet or orange. abv: number, e.g. 13.5.
volume_cl: number, e.g. 70. subtype (other_spirit only): kind in French, e.g. Calvados. age: years, e.g. 12.
unsure: the fields you are not sure of."""
HOUSE_SCHEMA = {
    "type": "object",
    "properties": {
        "type": {"type": "string", "enum": list(cellar.TYPES)},
        **{field: {"type": "string"} for field in HOUSE_FIELDS},
        "unsure": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["type", *HOUSE_FIELDS, "unsure"],
    "additionalProperties": False,
}


# Lecture d'une recette (photos de pages, ou texte d'un PDF) : le modèle recopie, le
# découpage des ingrédients (quantité, unité, nom) reste celui de l'import par texte.
RECIPE_PROMPT = """You read a cooking recipe from photos of its pages (in order), or from its text.
Copy it faithfully, in its original language: never translate, never invent, never complete a missing part.
- title: the recipe's name;
- servings: the number of servings or people, digits only, empty if not given;
- prep_minutes, cook_minutes, rest_minutes: preparation, cooking and resting times in minutes, digits only, empty if not given;
- ingredients: one entry per ingredient line, in order, written as printed (quantity, unit, name and details,
  e.g. "200 g de farine"); group: the sub-heading the line belongs to (e.g. "Pour la pâte"), or empty;
  sure: false when the line is hard to read or you guessed part of it;
- steps: one entry per step, in order, without its number; sure: false when part of it is hard to read.
If the pages hold several recipes, keep only the first complete one. Answer with the JSON object only."""
RECIPE_TEXT = "\n\nRecipe text:\n"
RECIPE_SCHEMA = {
    "type": "object",
    "properties": {
        **{field: {"type": "string"} for field in ("title", "servings", "prep_minutes", "cook_minutes", "rest_minutes")},
        "ingredients": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"group": {"type": "string"}, "line": {"type": "string"}, "sure": {"type": "boolean"}},
                "required": ["group", "line", "sure"],
                "additionalProperties": False,
            },
        },
        "steps": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"text": {"type": "string"}, "sure": {"type": "boolean"}},
                "required": ["text", "sure"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["title", "servings", "prep_minutes", "cook_minutes", "rest_minutes", "ingredients", "steps"],
    "additionalProperties": False,
}
# Une recette sur plusieurs pages demande plus de temps qu'une étiquette.
RECIPE_OLLAMA_TIMEOUT = 300.0
RECIPE_REMOTE_TIMEOUT = 180.0


class Task:
    """Ce qu'on demande au modèle : consigne, schéma de la réponse, délai."""

    def __init__(self, name: str, prompt: str, schema: dict, local_timeout: float, remote_timeout: float):
        self.name, self.prompt, self.schema = name, prompt, schema
        self.local_timeout, self.remote_timeout = local_timeout, remote_timeout


LABEL = Task("bottle_label", PROMPT, SCHEMA, OLLAMA_TIMEOUT, REMOTE_TIMEOUT)
HOUSE_LABEL = Task("bottle_label", HOUSE_PROMPT, HOUSE_SCHEMA, OLLAMA_TIMEOUT, REMOTE_TIMEOUT)
TRIAL_TEXT = "POPOTE 2019"
TRIAL = Task("trial", "Copy the text printed in this image.", {
    "type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"], "additionalProperties": False,
}, TRIAL_TIMEOUT, TRIAL_TIMEOUT)


# Traduction : une liste de textes, rendue dans le même ordre (voir translation.py).
TEXTS_SCHEMA = {
    "type": "object",
    "properties": {"texts": {"type": "array", "items": {"type": "string"}}},
    "required": ["texts"],
    "additionalProperties": False,
}
TRANSLATION_TRIAL = Task("translation", 'Translate each text of this JSON list from French to English. Answer {"texts": [...]}.\n["Poulet rôti au citron"]',
                         TEXTS_SCHEMA, TRIAL_TIMEOUT, TRIAL_TIMEOUT)


def from_house(answer: dict) -> dict:
    """Réponse à plat de la lecture rapide, remise en triplets {value, printed, sure}."""
    if not isinstance(answer, dict):
        raise TypeError("réponse qui n'est pas un objet")
    unsure = answer.get("unsure") if isinstance(answer.get("unsure"), list) else []
    result = {"type": answer.get("type")}
    for field in HOUSE_FIELDS:
        value = answer.get(field)
        value = "" if value is None else str(value).strip()
        result[field] = {"value": value, "printed": bool(value), "sure": field not in unsure}
    return result


def shrink(image: bytes, side: int = HOUSE_IMAGE_SIDE) -> bytes:
    """Photo ramenée à `side` pixels de côté au plus (JPEG) ; la photo telle quelle si elle ne
    peut pas être lue."""
    try:
        from PIL import Image

        with Image.open(io.BytesIO(image)) as picture:
            if max(picture.size) <= side:
                return image
            picture = picture.convert("RGB")
            picture.thumbnail((side, side))
            out = io.BytesIO()
            picture.save(out, "JPEG", quality=85)
            return out.getvalue()
    except Exception:  # noqa: BLE001 — une photo illisible part telle quelle
        return image


def trial_image() -> str:
    """Petite image de test (texte noir sur fond blanc), en base64."""
    from PIL import Image, ImageDraw, ImageFont

    picture = Image.new("RGB", (480, 160), "white")
    try:
        font = ImageFont.load_default(size=56)
    except (TypeError, OSError):
        font = ImageFont.load_default()
    ImageDraw.Draw(picture).text((30, 45), TRIAL_TEXT, fill="black", font=font)
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=90)
    return base64.b64encode(out.getvalue()).decode()


def recipe_task(text: str = "") -> Task:
    """Lecture d'une recette : sur des photos, ou dans un texte (ajouté à la consigne)."""
    prompt = RECIPE_PROMPT + (RECIPE_TEXT + text if text else "")
    return Task("recipe", prompt, RECIPE_SCHEMA, RECIPE_OLLAMA_TIMEOUT, RECIPE_REMOTE_TIMEOUT)


def _images(images) -> list[str]:
    """Une image (base64) ou plusieurs, dans l'ordre."""
    return [images] if isinstance(images, str) else list(images)


class VisionError(Exception):
    """Lecture impossible, expliquée par un code (traduit dans l'interface) et un statut HTTP."""

    def __init__(self, code: str, status: int = 503, **values):
        super().__init__(code)
        self.code = code
        self.status = status
        # Précisions reprises dans le message (nom du modèle, délai…).
        self.values = values


# --- Modèle de la maison (administrateur)


def _setting(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def _put_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO app_settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, value),
    )


def house(conn: sqlite3.Connection, settings: Settings) -> dict:
    """Adresse et modèle du serveur Ollama de la maison : ceux réglés dans l'interface, sinon
    ceux des variables d'environnement (valeur de départ). Adresse vide : pas de modèle de la maison.
    models : le modèle propre à chaque usage ("" : le modèle par défaut)."""
    url = _setting(conn, "ollama_url")
    model = _setting(conn, "ollama_model")
    return {
        "url": settings.ollama_url if url is None else url,
        "model": (settings.ollama_model if model is None else model) or DEFAULT_OLLAMA_MODEL,
        "models": {usage: _setting(conn, f"ollama_model_{usage}") or "" for usage in USAGES},
    }


def house_model(home: dict, usage: str) -> str:
    """Modèle de la maison pour un usage : le sien, sinon le modèle par défaut."""
    return home["models"].get(usage) or home["model"]


def house_status(conn: sqlite3.Connection, settings: Settings) -> dict:
    current = house(conn, settings)
    return {
        **current, "configured": bool(current["url"]), "checked_at": _setting(conn, "ollama_checked_at"),
        "from_env": _setting(conn, "ollama_url") is None and bool(settings.ollama_url),
        "trial_seconds": _trial_seconds(conn),
    }


def _trial_seconds(conn: sqlite3.Connection) -> float | None:
    """Temps du dernier essai de lecture réussi du test de l'administrateur (montré à tous)."""
    try:
        return float(_setting(conn, "ollama_trial_seconds") or "")
    except ValueError:
        return None


def update_house(conn: sqlite3.Connection, changes: dict) -> None:
    """Règle l'adresse ("" : plus de modèle de la maison), le modèle par défaut du serveur Ollama
    et le modèle de chaque usage ("" : le modèle par défaut)."""
    url = changes.get("url")
    if url is not None:
        url = clean_url(url) if url.strip() else ""
    model = changes.get("model")
    if model is not None:
        model = clean_model(model)
    models = changes.get("models")
    if models is not None:
        if not isinstance(models, dict) or set(models) - set(USAGES):
            raise VisionError("vision_model_invalid", 422)
        models = {usage: clean_model(value) if str(value or "").strip() else "" for usage, value in models.items()}
    if url is not None:
        _put_setting(conn, "ollama_url", url)
    if model is not None:
        _put_setting(conn, "ollama_model", model)
    for usage, value in (models or {}).items():
        if value:
            _put_setting(conn, f"ollama_model_{usage}", value)
        else:
            conn.execute("DELETE FROM app_settings WHERE key = ?", (f"ollama_model_{usage}",))
    if url is not None or model is not None or models:
        # Autre serveur ou autre modèle : la dernière vérification ne vaut plus.
        conn.execute("DELETE FROM app_settings WHERE key IN ('ollama_checked_at', 'ollama_trial_seconds')")


def check_house(conn: sqlite3.Connection, settings: Settings) -> dict:
    """Vérifie que le serveur Ollama répond et que le modèle y est installé, puis lui fait lire
    une petite image de test : le résultat donne le temps de réponse."""
    current = house(conn, settings)
    if not current["url"]:
        raise VisionError("vision_house_missing", 409)
    try:
        response = httpx.get(f"{current['url']}/api/tags", timeout=CHECK_TIMEOUT)
        response.raise_for_status()
        names = [str(m.get("name", "")) for m in response.json().get("models", [])]
    except httpx.HTTPStatusError as error:
        log.warning("Ollama %s : liste des modèles refusée (HTTP %s)", current["url"], error.response.status_code)
        raise VisionError("vision_local_failed") from error
    except httpx.HTTPError as error:
        log.warning("Ollama %s injoignable : %s", current["url"], _cause(error))
        raise VisionError("vision_local_unreachable") from error
    except (ValueError, AttributeError, TypeError) as error:
        log.warning("Ollama %s : liste des modèles illisible (%s)", current["url"], _cause(error))
        raise VisionError("vision_local_unreadable") from error
    _put_setting(conn, "ollama_checked_at", datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
    tried: dict[tuple[str, str], dict] = {}
    usages = []
    for usage in USAGES:
        model = house_model(current, usage)
        kind = "image" if usage in IMAGE_USAGES else "text"
        if (model, kind) not in tried:
            tried[(model, kind)] = _trial(current["url"], model, kind, names)
        usages.append({"usage": usage, "model": model, "own": bool(current["models"].get(usage)), **tried[(model, kind)]})
    label = usages[0]
    if label.get("trial", {}).get("ok"):
        _put_setting(conn, "ollama_trial_seconds", str(label["trial"]["seconds"]))
    else:
        conn.execute("DELETE FROM app_settings WHERE key = 'ollama_trial_seconds'")
    # model_found et trial : ceux du modèle des étiquettes (lecture d'origine).
    # installed : les modèles présents dans Ollama (« models » est déjà le modèle de chaque usage).
    return {"ok": True, "model_found": label["model_found"], "installed": names[:50], "usages": usages,
            **({"trial": label["trial"]} if "trial" in label else {})}


def _installed(model: str, names: list[str]) -> bool:
    # Ollama lit un nom sans étiquette comme « :latest » : « qwen3-vl » ne désigne pas « qwen3-vl:8b ».
    return (model if ":" in model else f"{model}:latest") in names


def _trial(url: str, model: str, kind: str, names: list[str]) -> dict:
    """Essai d'un modèle installé : lecture d'une petite image, ou petite traduction."""
    if not _installed(model, names):
        return {"model_found": False}
    started = time.monotonic()
    try:
        if kind == "image":
            answer = ask_ollama(url, model, trial_image(), TRIAL)
            text = " ".join(str(answer.get("text") or "").split())[:80]
        else:
            answer = ask_ollama(url, model, [], TRANSLATION_TRIAL)
            texts = answer.get("texts") if isinstance(answer, dict) else None
            if not isinstance(texts, list) or len(texts) != 1:
                raise VisionError("vision_local_unreadable")
            text = " ".join(str(texts[0]).split())[:80]
        return {"model_found": True, "trial": {"ok": True, "seconds": round(time.monotonic() - started, 1), "text": text}}
    except VisionError as error:
        return {"model_found": True, "trial": {"ok": False, "code": error.code, "seconds": round(time.monotonic() - started, 1), **error.values}}


# --- Réglages de la personne


def _month(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).strftime("%Y-%m")


def _context(user_id: int) -> str:
    return f"ai-key:{user_id}"


def _row(conn: sqlite3.Connection, user_id: int):
    return conn.execute("SELECT * FROM user_ai WHERE user_id = ?", (user_id,)).fetchone()


def used(conn: sqlite3.Connection, user_id: int, now: datetime | None = None) -> int:
    row = conn.execute("SELECT count FROM user_ai_usage WHERE user_id = ? AND month = ?", (user_id, _month(now))).fetchone()
    return row["count"] if row else 0


def _count(conn: sqlite3.Connection, user_id: int) -> None:
    conn.execute(
        "INSERT INTO user_ai_usage (user_id, month, count) VALUES (?, ?, 1)"
        " ON CONFLICT (user_id, month) DO UPDATE SET count = count + 1",
        (user_id, _month()),
    )


def _key(conn: sqlite3.Connection, sealer: Sealer, user_id: int, row=None) -> str:
    row = row if row is not None else _row(conn, user_id)
    if row is None or not row["sealed"]:
        return ""
    try:
        return sealer.open(row["sealed"], _context(user_id)).decode()
    except Exception:
        # Clé maîtresse changée ou valeur abîmée : comme s'il n'y avait pas de clé.
        return ""


def service_name(row) -> str:
    """Nom affiché du service : celui du fournisseur, ou l'hôte d'une adresse libre."""
    if row is None or not row["provider"]:
        return ""
    if row["provider"] == "custom":
        return urlsplit(row["base_url"]).hostname or row["base_url"]
    return PROVIDERS[row["provider"]]["name"]


def service_short(row) -> str:
    """Nom court du service pour les phrases de l'interface (« Seulement Claude ») : le produit,
    ou l'hôte d'une adresse libre."""
    if row is None or not row["provider"]:
        return ""
    if row["provider"] == "custom":
        return service_name(row)
    return PROVIDERS[row["provider"]]["short"]


def _url(row) -> str:
    return row["base_url"] if row["provider"] == "custom" else PROVIDERS[row["provider"]]["url"]


def _ready(conn: sqlite3.Connection, sealer: Sealer, user_id: int, row) -> bool:
    """Son service est utilisable : relié, avec un modèle, une clé (sauf adresse libre) et un plafond."""
    if row is None or not row["provider"] or not row["model"] or row["monthly_limit"] <= 0:
        return False
    return row["provider"] == "custom" or bool(_key(conn, sealer, user_id, row))


def _mode(row) -> str:
    return row["mode"] if row is not None else DEFAULT_MODE


def _readers(conn: sqlite3.Connection, settings: Settings, sealer: Sealer, user_id: int) -> list[str]:
    """Lecteurs à essayer, dans l'ordre, selon le mode de la personne et ce qui est relié."""
    row = _row(conn, user_id)
    house_ = ["house"] if house(conn, settings)["url"] else []
    mine = ["mine"] if _ready(conn, sealer, user_id, row) else []
    return {"house_first": house_ + mine, "house": house_, "mine": mine, "off": []}[_mode(row)]


def readers(conn: sqlite3.Connection, settings: Settings, sealer: Sealer, user_id: int) -> list[str]:
    """Lecteurs de la personne, dans l'ordre (« house », « mine ») : pour dire où partira un texte."""
    return _readers(conn, settings, sealer, user_id)


def user_service(conn: sqlite3.Connection, user_id: int):
    """Service d'IA relié par la personne (ligne brute, sans la clé déchiffrée)."""
    return _row(conn, user_id)


def status(conn: sqlite3.Connection, settings: Settings, sealer: Sealer, user_id: int) -> dict:
    """Réglages de la personne (jamais la clé elle-même)."""
    row = _row(conn, user_id)
    key = _key(conn, sealer, user_id, row)
    provider = row["provider"] if row is not None else None
    home = house(conn, settings)
    return {
        "provider": provider,
        "service": service_name(row),
        "service_short": service_short(row),
        "base_url": row["base_url"] if provider == "custom" else "",
        "model": row["model"] if provider else "",
        "key_set": bool(key),
        # Les quatre derniers caractères seulement, pour reconnaître la clé.
        "key_hint": row["hint"] if key else "",
        "checked_at": row["checked_at"] if provider else None,
        "mode": _mode(row),
        "modes": list(MODES),
        "limit": row["monthly_limit"] if row is not None else DEFAULT_LIMIT,
        "used": used(conn, user_id),
        "ready": _ready(conn, sealer, user_id, row),
        "available": bool(_readers(conn, settings, sealer, user_id)),
        "house": {"configured": bool(home["url"]), "model": home["model"] if home["url"] else "", "trial_seconds": _trial_seconds(conn) if home["url"] else None},
        "providers": [{"id": pid, "name": info["name"], "model": info["model"]} for pid, info in PROVIDERS.items()],
    }


def available(conn: sqlite3.Connection, settings: Settings, sealer: Sealer, user_id: int) -> dict:
    """Ce que voit la personne en ajoutant une bouteille : la lecture est-elle possible, et vers quel service part la photo ?"""
    readers = _readers(conn, settings, sealer, user_id)
    service = service_name(_row(conn, user_id)) if "mine" in readers else ""
    return {"available": bool(readers), "remote": bool(service), "service": service}


def clean_url(value: str) -> str:
    url = (value or "").strip().rstrip("/")
    parts = urlsplit(url)
    if (
        len(url) > 300 or parts.scheme not in ("http", "https") or not parts.hostname
        or parts.username or parts.password or parts.query or parts.fragment or not url.isprintable()
    ):
        raise VisionError("vision_url_invalid", 422)
    return url


def clean_key(value: str) -> str:
    key = (value or "").strip()
    if not 8 <= len(key) <= 300 or not key.isprintable() or any(c.isspace() for c in key):
        raise VisionError("vision_key_invalid", 422)
    return key


def clean_model(value: str) -> str:
    model = (value or "").strip()
    if not 1 <= len(model) <= 120 or not model.isprintable() or any(c.isspace() for c in model):
        raise VisionError("vision_model_invalid", 422)
    return model


def update(conn: sqlite3.Connection, sealer: Sealer, user_id: int, changes: dict) -> None:
    """Change le service (provider "" : le retirer), l'adresse, le modèle, la clé ("" : la retirer),
    le mode ou le plafond. Un autre service ou une autre adresse sans nouvelle clé efface l'ancienne."""
    row = _row(conn, user_id)
    current = dict(row) if row is not None else {
        "provider": None, "base_url": "", "model": "", "sealed": None, "hint": "", "mode": DEFAULT_MODE,
        "monthly_limit": DEFAULT_LIMIT, "checked_at": None,
    }
    new = dict(current)
    if "mode" in changes:
        if changes["mode"] not in MODES:
            raise VisionError("vision_mode_invalid", 422)
        new["mode"] = changes["mode"]
    if "limit" in changes:
        value = changes["limit"]
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MAX_LIMIT:
            raise VisionError("vision_limit_invalid", 422)
        new["monthly_limit"] = value
    if "provider" in changes:
        provider = changes["provider"] or None
        if provider is not None and provider not in PROVIDERS:
            raise VisionError("vision_provider_invalid", 422)
        new["provider"] = provider
        if provider != current["provider"]:
            new["model"] = PROVIDERS[provider]["model"] if provider else ""
            new["base_url"] = ""
    if new["provider"] == "custom":
        if "base_url" in changes:
            new["base_url"] = clean_url(changes["base_url"])
        if not new["base_url"]:
            raise VisionError("vision_url_invalid", 422)
    if new["provider"] and changes.get("model") is not None:
        new["model"] = clean_model(changes["model"])
    if new["provider"] and not new["model"]:
        raise VisionError("vision_model_invalid", 422)
    # Une clé ne suit jamais un changement de service ou d'adresse.
    if (new["provider"], new["base_url"]) != (current["provider"], current["base_url"]):
        new["sealed"], new["hint"], new["checked_at"] = None, "", None
    key = changes.get("api_key")
    if key is not None and new["provider"]:
        if key.strip():
            key = clean_key(key)
            new["sealed"], new["hint"], new["checked_at"] = sealer.seal(key.encode(), _context(user_id)), key[-4:], None
        else:
            new["sealed"], new["hint"], new["checked_at"] = None, "", None
    if not new["provider"]:
        new.update(base_url="", model="", sealed=None, hint="", checked_at=None)
    conn.execute(
        "INSERT INTO user_ai (user_id, provider, base_url, model, sealed, hint, mode, monthly_limit, checked_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
        " ON CONFLICT (user_id) DO UPDATE SET provider = excluded.provider, base_url = excluded.base_url, model = excluded.model,"
        " sealed = excluded.sealed, hint = excluded.hint, mode = excluded.mode, monthly_limit = excluded.monthly_limit,"
        " checked_at = excluded.checked_at, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')",
        (user_id, new["provider"], new["base_url"], new["model"], new["sealed"], new["hint"], new["mode"], new["monthly_limit"], new["checked_at"]),
    )


def check(conn: sqlite3.Connection, sealer: Sealer, user_id: int) -> dict:
    """Vérifie que le service accepte la clé, par la liste des modèles (gratuite, sans photo).
    Dit aussi si le modèle choisi y figure (None : le service ne le dit pas)."""
    row = _row(conn, user_id)
    if row is None or not row["provider"]:
        raise VisionError("vision_no_service", 409)
    key = _key(conn, sealer, user_id, row)
    if row["provider"] != "custom" and not key:
        raise VisionError("vision_key_missing", 409)
    models = list_models(row["provider"], _url(row), key)
    conn.execute("UPDATE user_ai SET checked_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE user_id = ?", (user_id,))
    return {"ok": True, "model_found": (row["model"] in models) if models else None}


# --- Reprise des anciens réglages de l'administrateur


def adopt_legacy(conn: sqlite3.Connection, sealer: Sealer) -> bool:
    """Avant la lecture par compte, l'administrateur réglait une clé Claude pour tous : elle passe
    sur le compte du plus ancien administrateur actif, avec son mode et son plafond. Une fois."""
    rows = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM app_settings WHERE key LIKE 'vision\\_%' ESCAPE '\\'")}
    if not rows:
        return False
    admin = conn.execute("SELECT id FROM users WHERE is_admin = 1 AND active = 1 ORDER BY id LIMIT 1").fetchone()
    key = ""
    if rows.get("vision_claude_key"):
        try:
            key = sealer.open(rows["vision_claude_key"], LEGACY_KEY_CONTEXT).decode()
        except Exception:
            key = ""
    conn.execute("BEGIN IMMEDIATE")
    try:
        if admin is not None and key and _row(conn, admin["id"]) is None:
            limit = rows.get("vision_claude_limit", "")
            update(conn, sealer, admin["id"], {
                "provider": "anthropic", "api_key": key,
                "mode": LEGACY_MODES.get(rows.get("vision_mode", ""), DEFAULT_MODE),
                "limit": min(int(limit), MAX_LIMIT) if limit.isdigit() else DEFAULT_LIMIT,
            })
        conn.execute("DELETE FROM app_settings WHERE key LIKE 'vision\\_%' ESCAPE '\\'")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return True


# --- Appels aux modèles (remplacés dans les tests)


def _cause(error: BaseException) -> str:
    """Cause d'une erreur pour les journaux, sans le contenu envoyé."""
    return f"{type(error).__name__}: {str(error)[:200]}"


def ask_ollama(url: str, model: str, image_b64, task: Task = HOUSE_LABEL) -> dict:
    """Protocole d'Ollama (`/api/chat`). Chaque échec a sa cause : serveur injoignable, modèle
    absent, délai dépassé ou réponse illisible, notée dans les journaux du serveur."""
    images = _images(image_b64)
    body = {
        "model": model,
        "messages": [{"role": "user", "content": task.prompt, **({"images": images} if images else {})}],
        "stream": False,
        "format": task.schema,
        "think": False,
        "keep_alive": HOUSE_KEEP_ALIVE,
        "options": {"temperature": 0, **({"num_predict": HOUSE_MAX_TOKENS} if task in (HOUSE_LABEL, TRIAL) else {})},
    }
    where = f"Ollama {url} ({model}, {task.name})"
    started = time.monotonic()
    try:
        response = httpx.post(f"{url}/api/chat", json=body, timeout=task.local_timeout)
        # Un modèle qui ne sait pas couper sa réflexion refuse « think » : nouvelle demande sans.
        if response.status_code == 400 and "think" in response.text:
            body.pop("think")
            response = httpx.post(f"{url}/api/chat", json=body, timeout=task.local_timeout)
    except (httpx.ConnectError, httpx.ConnectTimeout) as error:
        log.warning("%s injoignable : %s", where, _cause(error))
        raise VisionError("vision_local_unreachable") from error
    except httpx.TimeoutException as error:
        log.warning("%s : pas de réponse en %.0f s", where, task.local_timeout)
        raise VisionError("vision_local_timeout", seconds=int(task.local_timeout)) from error
    except httpx.HTTPError as error:
        log.warning("%s : échec de la demande : %s", where, _cause(error))
        raise VisionError("vision_local_failed") from error
    if response.status_code == 404:
        log.warning("%s : modèle absent (%s)", where, response.text[:200])
        raise VisionError("vision_local_model_missing", model=model)
    if response.status_code >= 400:
        log.warning("%s : HTTP %s (%s)", where, response.status_code, response.text[:200])
        raise VisionError("vision_local_failed")
    try:
        answer = json.loads(response.json()["message"]["content"])
        if task is HOUSE_LABEL:
            answer = from_house(answer)
    except (KeyError, ValueError, TypeError) as error:
        log.warning("%s : réponse illisible : %s (%s)", where, _cause(error), response.text[:200])
        raise VisionError("vision_local_unreadable") from error
    log.info("%s : réponse en %.1f s", where, time.monotonic() - started)
    return answer


def _json_text(text: str) -> dict:
    """Réponse JSON d'un modèle, parfois entourée d'un bloc de code."""
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError("objet attendu")
    return value


def _remote_error(status: int) -> VisionError:
    if status in (401, 403):
        return VisionError("vision_key_rejected")
    if status == 429:
        return VisionError("vision_busy")
    if status == 404:
        return VisionError("vision_model_unknown")
    return VisionError("vision_remote_failed")


def ask_openai(url: str, key: str, model: str, image_b64, task: Task = LABEL) -> dict:
    """Protocole d'OpenAI (`/chat/completions`), parlé par OpenAI, Mistral, Gemini, OpenRouter,
    Ollama, LM Studio… Réponse demandée au format du schéma ; un service qui ne connaît pas ce
    format reçoit une seconde demande en JSON simple."""
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    message = {"role": "user", "content": [
        {"type": "text", "text": task.prompt},
        *({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image}"}} for image in _images(image_b64)),
    ]}
    formats = (
        {"type": "json_schema", "json_schema": {"name": task.name, "schema": task.schema, "strict": True}},
        {"type": "json_object"},
    )
    for attempt, response_format in enumerate(formats):
        try:
            with netguard.client(transport, timeout=task.remote_timeout) as http:
                response = http.post(
                    f"{url}/chat/completions",
                    json={"model": model, "messages": [message], "response_format": response_format},
                    headers=headers,
                )
        except netguard.Blocked as error:
            log.warning("Service %s : adresse refusée (%s)", url, error.code)
            raise VisionError("vision_url_private", 422) from error
        except httpx.TimeoutException as error:
            log.warning("Service %s (%s) : pas de réponse en %.0f s", url, model, task.remote_timeout)
            raise VisionError("vision_remote_timeout", seconds=int(task.remote_timeout)) from error
        except httpx.HTTPError as error:
            log.warning("Service %s (%s) : échec de la demande : %s", url, model, _cause(error))
            raise VisionError("vision_remote_failed") from error
        if response.status_code == 400 and attempt == 0:
            continue
        if response.status_code >= 400:
            log.warning("Service %s (%s) : HTTP %s", url, model, response.status_code)
            raise _remote_error(response.status_code)
        try:
            return _json_text(response.json()["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError, ValueError, AttributeError) as error:
            raise VisionError("vision_remote_failed") from error
    raise VisionError("vision_remote_failed")


def ask_claude(key: str, model: str, image_b64, task: Task = LABEL) -> dict:
    import anthropic

    client = anthropic.Anthropic(api_key=key, timeout=task.remote_timeout, max_retries=1)
    try:
        response = client.messages.create(
            model=model,
            max_tokens=8000,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": task.schema}},
            messages=[{
                "role": "user",
                "content": [
                    *({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": image}} for image in _images(image_b64)),
                    {"type": "text", "text": task.prompt},
                ],
            }],
        )
    except anthropic.AuthenticationError as error:
        raise VisionError("vision_key_rejected") from error
    except anthropic.NotFoundError as error:
        raise VisionError("vision_model_unknown") from error
    except anthropic.RateLimitError as error:
        raise VisionError("vision_busy") from error
    except (anthropic.APIStatusError, anthropic.APIConnectionError) as error:
        raise VisionError("vision_remote_failed") from error
    if response.stop_reason == "refusal":
        raise VisionError("vision_remote_failed")
    text = next((block.text for block in response.content if block.type == "text"), "")
    try:
        return _json_text(text)
    except ValueError as error:
        raise VisionError("vision_remote_failed") from error


def list_models(provider: str, url: str, key: str) -> list[str]:
    """Modèles que le service propose à cette clé (une clé refusée lève vision_key_rejected)."""
    if provider == "anthropic":
        import anthropic

        client = anthropic.Anthropic(api_key=key, timeout=CHECK_TIMEOUT, max_retries=0)
        try:
            return [model.id for model in client.models.list(limit=1000)]
        except anthropic.AuthenticationError as error:
            raise VisionError("vision_key_rejected") from error
        except (anthropic.APIStatusError, anthropic.APIConnectionError) as error:
            raise VisionError("vision_remote_failed") from error
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        with netguard.client(transport, timeout=CHECK_TIMEOUT) as http:
            response = http.get(f"{url}/models", headers=headers)
    except netguard.Blocked as error:
        raise VisionError("vision_url_private", 422) from error
    except httpx.HTTPError as error:
        raise VisionError("vision_remote_failed") from error
    if response.status_code >= 400:
        raise _remote_error(response.status_code)
    try:
        return [str(model.get("id", "")).removeprefix("models/") for model in response.json().get("data", [])]
    except (ValueError, AttributeError, TypeError):
        return []


# --- Lecture


def _confidence(field: dict) -> str:
    printed, sure = bool(field.get("printed")), bool(field.get("sure"))
    if printed and sure:
        return "high"
    return "medium" if printed or sure else "low"


def _number(text: str) -> float | None:
    cleaned = text.replace(",", ".").replace("%", "").replace("cl", "").replace("vol", "").replace("°", "").strip()
    try:
        return float(cleaned)
    except ValueError:
        return None


def draft(answer: dict, reader: str) -> dict:
    """Brouillon de fiche tiré de la réponse du modèle : chaque valeur est vérifiée une à une,
    une valeur refusée est simplement laissée de côté."""
    item_type = answer.get("type") if answer.get("type") in cellar.TYPES else "wine"
    fields: dict = {"type": item_type, "details": {}}
    origin: dict = {}
    bottle: dict = {}

    def raw(name: str) -> dict:
        value = answer.get(name)
        return value if isinstance(value, dict) else {}

    def keep(name: str, value, into: dict, key: str | None = None) -> None:
        key = key or name
        into[key] = value
        origin[key] = {"source": "label", "method": "read" if raw(name).get("printed") else "deduced", "confidence": _confidence(raw(name)), "reader": reader}

    def text(name: str) -> str:
        return " ".join(str(raw(name).get("value") or "").split())

    for name in ("name", "producer", "region", "country"):
        value = text(name)[:120 if name in ("name", "producer") else 60]
        if value:
            keep(name, value, fields)
    if item_type == "other_spirit" and text("subtype"):
        keep("subtype", text("subtype")[:60], fields)
    for name, low, high in (("vintage", 1800, 2200),):
        number = _number(text(name))
        if item_type == "beer":
            # Une bière n'a pas de millésime dans la cave.
            break
        if number is not None and number.is_integer() and low <= number <= high:
            keep(name, int(number), fields)
    abv = _number(text("abv"))
    if abv is not None and 0 < abv <= 100:
        keep("abv", round(abv, 1), fields)
    volume = _number(text("volume_cl"))
    if volume is not None and 1 <= volume <= 3000:
        bottle["volume_ml"] = int(round(volume * 10))
    details: dict = {}
    if item_type == "wine":
        if text("appellation"):
            details["appellation"] = text("appellation")[:120]
        if text("color") in cellar.COLORS:
            details["color"] = text("color")
        if text("grapes"):
            details["grapes"] = [g.strip() for g in text("grapes").split(",") if g.strip()][:30]
        for name in ("drink_from", "drink_until"):
            number = _number(text(name))
            if number is not None and number.is_integer() and 1800 <= number <= 2300:
                details[name] = int(number)
        if details.get("drink_from") and details.get("drink_until") and details["drink_from"] > details["drink_until"]:
            details.pop("drink_from")
            details.pop("drink_until")
    elif item_type != "beer":
        age = _number(text("age"))
        if age is not None and age.is_integer() and 0 < age <= 100:
            details["age"] = int(age)
    for key, value in details.items():
        keep(key, value, fields["details"])
    # Dernière vérification par les règles de la cave ; le nom peut manquer (à saisir).
    try:
        cellar.clean_details(item_type, fields["details"])
    except cellar.CellarError:
        fields["details"] = {}
        origin = {k: v for k, v in origin.items() if k not in details}
    return {"fields": fields, "origin": origin, "bottle": bottle}


def _house_images(image_b64: str) -> str:
    """Photo d'étiquette réduite pour le modèle de la maison."""
    image = base64.b64decode(image_b64)
    smaller = shrink(image)
    return image_b64 if smaller is image else base64.b64encode(smaller).decode()


def _ask_each(conn: sqlite3.Connection, settings: Settings, sealer: Sealer, user_id: int, images: list[str], task: Task | None, enough) -> dict:
    """Essaie les lecteurs de la personne dans l'ordre, jusqu'à une réponse jugée suffisante
    (enough) ou le dernier lecteur. task None : lecture d'étiquette (appel d'origine)."""
    row = _row(conn, user_id)
    if _mode(row) == "off":
        raise VisionError("vision_off", 409)
    readers = _readers(conn, settings, sealer, user_id)
    if not readers:
        raise VisionError("vision_unavailable", 409)
    image_arg = images[0] if task is None and len(images) == 1 else images
    extra = {"task": task} if task is not None else {}
    started = time.monotonic()
    last: VisionError | None = None
    found = None
    tried = []
    for reader in readers:
        if reader == "mine":
            if used(conn, user_id) >= row["monthly_limit"]:
                last = last or VisionError("vision_limit_reached", 429)
                continue
            _count(conn, user_id)
        tried.append(reader)
        try:
            if reader == "house":
                home = house(conn, settings)
                model = house_model(home, "label" if task is None or task.name == "bottle_label" else task.name)
                answer = ask_ollama(home["url"], model, _house_images(image_arg) if task is None else image_arg, **extra)
            elif row["provider"] == "anthropic":
                answer = ask_claude(_key(conn, sealer, user_id, row), row["model"], image_arg, **extra)
            else:
                answer = ask_openai(_url(row), _key(conn, sealer, user_id, row), row["model"], image_arg, **extra)
        except VisionError as error:
            last = error
            continue
        found = {"answer": answer, "reader": reader, "service": service_name(row) if reader == "mine" else ""}
        if enough(answer) or reader == readers[-1]:
            break
    if found is None:
        raise last or VisionError("vision_unavailable", 409)
    found["seconds"] = round(time.monotonic() - started, 1)
    found["fallback"] = len(tried) > 1
    return found


def read(conn: sqlite3.Connection, settings: Settings, sealer: Sealer, user_id: int, image: bytes) -> dict:
    """Lit l'étiquette (photo en JPEG) avec le premier lecteur qui donne un nom ; en mode
    house_first, le service de la personne n'est appelé que si le modèle de la maison échoue
    ou ne trouve pas de nom."""
    image_b64 = base64.b64encode(image).decode()
    found = _ask_each(conn, settings, sealer, user_id, [image_b64], None, lambda answer: bool(draft(answer, "house")["fields"].get("name")))
    result = draft(found["answer"], found["reader"])
    return {**result, **{k: found[k] for k in ("reader", "service", "seconds", "fallback")}}


def ask_text(conn: sqlite3.Connection, settings: Settings, sealer: Sealer, user_id: int, task: Task, enough) -> dict:
    """Demande sans image (traduction…), avec les lecteurs de la personne et les mêmes règles."""
    return _ask_each(conn, settings, sealer, user_id, [], task, enough)


def _recipe_enough(answer: dict) -> bool:
    return isinstance(answer, dict) and bool(answer.get("ingredients") or answer.get("steps"))


def read_recipe(conn: sqlite3.Connection, settings: Settings, sealer: Sealer, user_id: int, images: list[bytes], text: str = "") -> dict:
    """Lit une recette sur des photos de pages (JPEG, dans l'ordre) ou dans un texte, avec les
    lecteurs de la personne (mêmes réglages et même plafond que les étiquettes). Le service de
    la personne n'est appelé, en mode house_first, que si la maison échoue ou ne lit rien."""
    encoded = [base64.b64encode(image).decode() for image in images]
    return _ask_each(conn, settings, sealer, user_id, encoded, recipe_task(text), _recipe_enough)
