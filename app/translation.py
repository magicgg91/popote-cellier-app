"""Traduction du contenu : recettes et fiches de la cave, du français vers l'anglais et inversement.

Le texte saisi garde sa langue (`lang` sur la recette ou la fiche). Une traduction est gardée à
part de l'original, une par langue, avec sa provenance (IA ou main, lecteur, date) et l'empreinte
de l'original traduit : si l'original change, elle est « à refaire ». Une traduction modifiée à la
main n'est jamais remplacée d'office (seulement par « Retraduire », geste de la personne).

Rien ne part vers l'IA sans un geste : « Traduire » sur une recette ou une fiche, « Tout traduire »
de l'administrateur après une simulation et une confirmation, ou le réglage « Traduire
automatiquement » d'un foyer, que ses gestionnaires activent. L'IA est celle de la lecture
(modèle de la maison, puis service de la personne), avec son plafond.

Les noms propres (producteur, nom d'une cuvée, d'une bière) ne sont jamais traduits : ils ne
font pas partie des textes envoyés ; la consigne demande aussi de garder ceux qui se trouvent dans
le texte. Le rapprochement avec le stock et la cave se fait toujours sur l'original.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
import threading
from datetime import UTC, datetime

from . import db, users, vision
from .config import Settings
from .sealing import Sealer

log = logging.getLogger("popote.translation")

KINDS = ("recipe", "cellar")
LANGS = ("fr", "en")
TARGETS = ("all", "fr", "en")
# Détails d'une fiche de la cave qui se traduisent (texte libre) ; les autres sont des codes,
# des noms ou des nombres.
CELLAR_TEXT = ("description", "tasting_note", "pairing_note", "window_note", "nose", "palate", "finish", "pairings")
LANG_NAMES = {"fr": "French", "en": "English"}
# Une demande porte au plus sur ce nombre de caractères (recette très longue : refusée).
MAX_CHARS = 30_000
TITLE_MAX = 200
TEXT_MAX = 5000
# Lecteurs qui ne répondront pas mieux à l'élément suivant : « Tout traduire » s'arrête.
# Traduction automatique en arrière-plan (les tests la font tout de suite).
BACKGROUND = True
BLOCKING = {"vision_off", "vision_unavailable", "vision_limit_reached", "vision_key_rejected", "vision_house_missing"}


class TranslationError(Exception):
    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.code = code
        self.status = status


def other(lang: str) -> str:
    return "en" if lang == "fr" else "fr"


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- Langue du texte


FR_WORDS = frozenset(
    "le la les de des du un une et est en au aux pour avec dans sur que qui pas ce cette ces son sa ses vous nous à ou "
    "mais très plus faire faites ajoutez mélangez laissez cuire four puis jusqu minutes environ notes nez bouche finale".split()
)
EN_WORDS = frozenset(
    "the and of to a in is with for on that this it as at by from your you are be or until into then add mix stir "
    "bake oven minutes about notes nose palate finish".split()
)
WORD = re.compile(r"[a-zàâçéèêëîïôûùüÿœæ']+")


def detect(text: str) -> str | None:
    """Langue d'un texte (fr ou en) d'après ses mots courants et ses accents ; None si on ne sait pas."""
    words = WORD.findall((text or "").lower())
    fr = sum(1 for w in words if w in FR_WORDS) + 2 * sum(1 for w in words if re.search(r"[àâçéèêëîïôûùœ]", w))
    en = sum(1 for w in words if w in EN_WORDS)
    if fr + en < 2 or fr == en:
        return None
    return "fr" if fr > en else "en"


def _user_language(conn: sqlite3.Connection, user_id: int | None) -> str:
    return users.language(conn, user_id or 0) if user_id else "fr"


# --- Texte original


def source(conn: sqlite3.Connection, kind: str, object_id: int) -> tuple[str | None, dict]:
    """Langue enregistrée et textes traduisibles d'une recette ou d'une fiche."""
    if kind == "recipe":
        row = conn.execute("SELECT title, lang FROM recipes WHERE id = ?", (object_id,)).fetchone()
        if row is None:
            raise TranslationError("not_found", 404)
        ingredients = conn.execute(
            "SELECT group_name, name, note FROM recipe_ingredients WHERE recipe_id = ? ORDER BY position", (object_id,)
        ).fetchall()
        steps = conn.execute("SELECT text FROM recipe_steps WHERE recipe_id = ? ORDER BY position", (object_id,)).fetchall()
        return row["lang"], {
            "title": row["title"],
            "ingredients": [{"group": i["group_name"], "name": i["name"], "note": i["note"]} for i in ingredients],
            "steps": [s["text"] for s in steps],
        }
    row = conn.execute("SELECT details, lang FROM cellar_items WHERE id = ?", (object_id,)).fetchone()
    if row is None:
        raise TranslationError("not_found", 404)
    details = json.loads(row["details"] or "{}")
    return row["lang"], {"details": {key: details[key] for key in CELLAR_TEXT if details.get(key)}}


def strings(content: dict) -> list[str]:
    """Textes à traduire, dans l'ordre, sans doublon ni texte vide."""
    found: dict[str, None] = {}

    def add(value):
        if isinstance(value, str) and value.strip():
            found.setdefault(value.strip())

    if "details" in content:
        for value in content["details"].values():
            for part in value if isinstance(value, list) else [value]:
                add(part)
    else:
        add(content["title"])
        for ingredient in content["ingredients"]:
            add(ingredient["group"])
            add(ingredient["name"])
            add(ingredient["note"])
        for step in content["steps"]:
            add(step)
    return list(found)


def rebuild(content: dict, mapping: dict[str, str]) -> dict:
    """Même forme que l'original, chaque texte remplacé par sa traduction."""
    def tr(value):
        return mapping.get(value.strip(), value) if isinstance(value, str) and value.strip() else value

    if "details" in content:
        return {"details": {k: [tr(v) for v in value] if isinstance(value, list) else tr(value) for k, value in content["details"].items()}}
    return {
        "title": tr(content["title"]),
        "ingredients": [{k: tr(v) for k, v in ingredient.items()} for ingredient in content["ingredients"]],
        "steps": [tr(step) for step in content["steps"]],
    }


def digest(content: dict) -> str:
    return hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:32]


def _detect_content(content: dict) -> str | None:
    return detect(" ".join(strings(content)))


def settle_language(conn: sqlite3.Connection, kind: str, object_id: int, chosen: str | None, user_id: int | None) -> str:
    """Enregistre la langue du texte : celle choisie ; sans choix, celle déjà connue, sinon déduite
    du texte, sinon celle de la personne."""
    current, content = source(conn, kind, object_id)
    if chosen not in LANGS and current in LANGS:
        return current
    lang = chosen if chosen in LANGS else _detect_content(content) or _user_language(conn, user_id)
    table = "recipes" if kind == "recipe" else "cellar_items"
    conn.execute(f"UPDATE {table} SET lang = ? WHERE id = ?", (lang, object_id))  # nosec B608
    return lang


def fill_languages(conn: sqlite3.Connection) -> int:
    """Donne une langue aux recettes et fiches qui n'en ont pas (au démarrage)."""
    count = 0
    for kind, table in (("recipe", "recipes"), ("cellar", "cellar_items")):
        for row in conn.execute(f"SELECT id, created_by FROM {table} WHERE lang IS NULL").fetchall():  # nosec B608
            settle_language(conn, kind, row["id"], None, row["created_by"])
            count += 1
    return count


def language(conn: sqlite3.Connection, kind: str, object_id: int) -> str:
    lang, _ = source(conn, kind, object_id)
    return lang or settle_language(conn, kind, object_id, None, None)


# --- Traductions enregistrées


def _row(conn: sqlite3.Connection, kind: str, object_id: int, lang: str):
    return conn.execute("SELECT * FROM translations WHERE kind = ? AND object_id = ? AND lang = ?", (kind, object_id, lang)).fetchone()


def _out(row, current_digest: str) -> dict:
    return {
        "lang": row["lang"],
        "source_lang": row["source_lang"],
        "content": json.loads(row["content"]),
        "method": row["method"],
        "reader": row["reader"],
        "translated_at": row["translated_at"],
        "stale": row["source_hash"] != current_digest,
    }


def _store(conn: sqlite3.Connection, kind: str, object_id: int, lang: str, source_lang: str, content: dict, source_hash: str,
           method: str, reader: str, user_id: int | None) -> None:
    conn.execute(
        "INSERT INTO translations (kind, object_id, lang, source_lang, content, source_hash, method, reader, created_by, translated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (kind, object_id, lang) DO UPDATE SET source_lang = excluded.source_lang,"
        " content = excluded.content, source_hash = excluded.source_hash, method = excluded.method, reader = excluded.reader,"
        " created_by = excluded.created_by, translated_at = excluded.translated_at",
        (kind, object_id, lang, source_lang, json.dumps(content, ensure_ascii=False), source_hash, method, reader, user_id, _now()),
    )


def view(conn: sqlite3.Connection, kind: str, object_id: int) -> dict:
    """Ce que l'interface montre : langue du texte, la traduction vers l'autre langue s'il y en a
    une (une seule possible), et s'il y a du texte à traduire. L'écran la propose quand la
    langue de la personne n'est pas celle du texte."""
    lang = language(conn, kind, object_id)
    _, content = source(conn, kind, object_id)
    row = _row(conn, kind, object_id, other(lang))
    return {"lang": lang, "has_text": bool(strings(content)), "translation": _out(row, digest(content)) if row else None}


def with_view(conn: sqlite3.Connection, kind: str, found: dict) -> dict:
    """Recette ou fiche telle que l'API la rend, avec sa langue et sa traduction."""
    shown = view(conn, kind, found["id"])
    return {**found, "lang": shown["lang"], "has_text": shown["has_text"], "translation": shown["translation"]}


def fresh(conn: sqlite3.Connection, kind: str, object_id: int, lang: str) -> dict | None:
    """Traduction à jour dans cette langue (pages publiques), sinon None."""
    row = _row(conn, kind, object_id, lang)
    if row is None:
        return None
    _, content = source(conn, kind, object_id)
    return json.loads(row["content"]) if row["source_hash"] == digest(content) else None


def export(conn: sqlite3.Connection, kind: str, object_id: int) -> list[dict]:
    """Traductions d'une recette ou d'une fiche, pour l'export (restaurées telles quelles)."""
    return [
        {k: (json.loads(row[k]) if k == "content" else row[k]) for k in ("lang", "source_lang", "content", "source_hash", "method", "reader", "translated_at")}
        for row in conn.execute("SELECT * FROM translations WHERE kind = ? AND object_id = ? ORDER BY lang", (kind, object_id))
    ]


def restore(conn: sqlite3.Connection, kind: str, object_id: int, entries, user_id: int | None) -> None:
    """Remet les traductions d'une archive ; une entrée mal formée est ignorée."""
    for entry in entries if isinstance(entries, list) else []:
        try:
            if entry["lang"] not in LANGS or entry["source_lang"] not in LANGS or entry["method"] not in ("ai", "manual"):
                continue
            if not isinstance(entry["content"], dict):
                continue
            _store(conn, kind, object_id, entry["lang"], entry["source_lang"], entry["content"], str(entry["source_hash"]),
                   entry["method"], str(entry.get("reader") or ""), user_id)
            if entry.get("translated_at"):
                conn.execute("UPDATE translations SET translated_at = ? WHERE kind = ? AND object_id = ? AND lang = ?",
                             (str(entry["translated_at"]), kind, object_id, entry["lang"]))
        except (KeyError, TypeError):
            continue


def public_recipe(conn: sqlite3.Connection, recipe_id: int, view: dict, lang: str) -> dict:
    """Page publique d'une recette dans la langue du visiteur : la traduction à jour s'il y en a une."""
    content = fresh(conn, "recipe", recipe_id, lang)
    if content is None or len(content["ingredients"]) != len(view["ingredients"]) or len(content["steps"]) != len(view["steps"]):
        return view
    ingredients = [
        {**base, "group_name": tr["group"], "name": tr["name"], "note": tr["note"]}
        for base, tr in zip(view["ingredients"], content["ingredients"], strict=True)
    ]
    return {**view, "title": content["title"], "ingredients": ingredients, "steps": list(content["steps"])}


def public_bottle(conn: sqlite3.Connection, item_id: int, view: dict, lang: str) -> dict:
    """Page publique d'une fiche : les textes montrés remplacés par leur traduction à jour."""
    content = fresh(conn, "cellar", item_id, lang)
    if content is None:
        return view
    details = {k: content["details"].get(k, v) if k in CELLAR_TEXT else v for k, v in view["details"].items()}
    return {**view, "details": details}


# --- Traduire avec l'IA


PROMPT = """Translate each text of the JSON list below from {src} to {dst}. The texts come from {what}.
- Keep proper names as they are: people, places, producers, brands, and the names of wines, beers,
  spirits and dishes that are proper nouns.
- Keep numbers, quantities, units, temperatures and times; translate cooking and tasting words naturally.
- Do not add, explain or drop anything; keep line breaks.
Answer with the JSON object {{"texts": [...]}}: exactly {n} translations, one per text, in the same order.

Texts:
{texts}"""
WHAT = {"recipe": "a cooking recipe (title, ingredient groups, ingredients, notes, steps)",
        "cellar": "the description of a bottle in a cellar (wine, beer or spirit)"}
LOCAL_TIMEOUT = 300.0
REMOTE_TIMEOUT = 180.0


def _task(texts: list[str], src: str, dst: str, kind: str) -> vision.Task:
    prompt = PROMPT.format(src=LANG_NAMES[src], dst=LANG_NAMES[dst], what=WHAT[kind], n=len(texts), texts=json.dumps(texts, ensure_ascii=False))
    return vision.Task("translation", prompt, vision.TEXTS_SCHEMA, LOCAL_TIMEOUT, REMOTE_TIMEOUT)


def _valid(answer, count: int) -> bool:
    texts = answer.get("texts") if isinstance(answer, dict) else None
    return isinstance(texts, list) and len(texts) == count and all(isinstance(t, str) and t.strip() for t in texts)


def translate(conn: sqlite3.Connection, settings: Settings, sealer: Sealer, user_id: int, kind: str, object_id: int, target: str) -> dict:
    """Traduit la recette ou la fiche vers `target` et l'enregistre (remplace la traduction
    existante, même modifiée à la main : c'est « Retraduire »). Lève VisionError si l'IA échoue."""
    if kind not in KINDS or target not in LANGS:
        raise TranslationError("translation_invalid")
    lang = language(conn, kind, object_id)
    if target == lang:
        raise TranslationError("translation_same_language", 409)
    _, content = source(conn, kind, object_id)
    texts = strings(content)
    if not texts:
        raise TranslationError("translation_empty", 409)
    if sum(len(t) for t in texts) > MAX_CHARS:
        raise TranslationError("translation_too_long", 413)
    found = vision.ask_text(conn, settings, sealer, user_id, _task(texts, lang, target, kind), lambda answer: _valid(answer, len(texts)))
    if not _valid(found["answer"], len(texts)):
        log.warning("Traduction %s %s : réponse incomplète (%s)", kind, object_id, found["reader"])
        raise vision.VisionError("vision_local_unreadable" if found["reader"] == "house" else "vision_remote_failed")
    mapping = {text: str(value).strip() for text, value in zip(texts, found["answer"]["texts"], strict=True)}
    _store(conn, kind, object_id, target, lang, rebuild(content, mapping), digest(content), "ai", found["reader"], user_id)
    log.info("Traduction %s %s vers %s : %d textes en %.1f s (%s)", kind, object_id, target, len(texts), found["seconds"], found["reader"])
    return _out(_row(conn, kind, object_id, target), digest(content))


def _clean_text(value, max_len: int, required: bool) -> str:
    if not isinstance(value, str):
        raise TranslationError("translation_invalid")
    value = value.strip()
    if len(value) > max_len or (required and not value):
        raise TranslationError("translation_invalid")
    return value


def _clean(original: dict, content) -> dict:
    """Traduction modifiée à la main : même forme que l'original, textes non vides là où il y en a."""
    if not isinstance(content, dict):
        raise TranslationError("translation_invalid")
    if "details" in original:
        details = content.get("details")
        if not isinstance(details, dict) or set(details) != set(original["details"]):
            raise TranslationError("translation_invalid")
        result = {}
        for key, value in original["details"].items():
            if isinstance(value, list):
                given = details[key]
                if not isinstance(given, list) or len(given) != len(value):
                    raise TranslationError("translation_invalid")
                result[key] = [_clean_text(v, 120, True) for v in given]
            else:
                result[key] = _clean_text(details[key], 3000, True)
        return {"details": result}
    ingredients, steps = content.get("ingredients"), content.get("steps")
    if not isinstance(ingredients, list) or len(ingredients) != len(original["ingredients"]):
        raise TranslationError("translation_invalid")
    if not isinstance(steps, list) or len(steps) != len(original["steps"]):
        raise TranslationError("translation_invalid")
    cleaned = []
    for given, base in zip(ingredients, original["ingredients"], strict=True):
        if not isinstance(given, dict):
            raise TranslationError("translation_invalid")
        cleaned.append({
            "group": _clean_text(given.get("group", ""), 120, bool(base["group"])),
            "name": _clean_text(given.get("name", ""), 200, True),
            "note": _clean_text(given.get("note", ""), 500, False),
        })
    return {
        "title": _clean_text(content.get("title", ""), TITLE_MAX, True),
        "ingredients": cleaned,
        "steps": [_clean_text(step, TEXT_MAX, True) for step in steps],
    }


def save_manual(conn: sqlite3.Connection, user_id: int, kind: str, object_id: int, target: str, content) -> dict:
    """Enregistre une traduction modifiée à la main : à jour de l'original, jamais remplacée d'office."""
    if kind not in KINDS or target not in LANGS:
        raise TranslationError("translation_invalid")
    lang = language(conn, kind, object_id)
    if target == lang:
        raise TranslationError("translation_same_language", 409)
    _, original = source(conn, kind, object_id)
    previous = _row(conn, kind, object_id, target)
    _store(conn, kind, object_id, target, lang, _clean(original, content), digest(original), "manual", previous["reader"] if previous else "", user_id)
    return _out(_row(conn, kind, object_id, target), digest(original))


# --- Traduire automatiquement (réglage du foyer)


def auto_wanted(conn: sqlite3.Connection, kind: str, object_id: int, user_id: int) -> bool:
    """Le foyer de la fiche, ou un foyer de la personne qui enregistre une recette, a demandé
    la traduction automatique."""
    if kind == "cellar":
        row = conn.execute(
            "SELECT h.auto_translate FROM cellar_items i JOIN households h ON h.id = i.household_id WHERE i.id = ?", (object_id,)
        ).fetchone()
        return bool(row and row["auto_translate"])
    return conn.execute(
        "SELECT 1 FROM households h JOIN household_members m ON m.household_id = h.id WHERE m.user_id = ? AND h.auto_translate = 1",
        (user_id,),
    ).fetchone() is not None


def _needed(conn: sqlite3.Connection, kind: str, object_id: int, target: str, content: dict) -> str | None:
    """« new » (pas de traduction), « redo » (traduction de l'IA à refaire), sinon None."""
    if not strings(content):
        return None
    row = _row(conn, kind, object_id, target)
    if row is None:
        return "new"
    if row["method"] == "ai" and row["source_hash"] != digest(content):
        return "redo"
    return None


def auto_translate(conn: sqlite3.Connection, settings: Settings, sealer: Sealer, user_id: int, kind: str, object_id: int,
                   background: bool | None = None) -> None:
    """Après un enregistrement, en arrière-plan : traduit vers l'autre langue si le foyer le
    demande et qu'il manque une traduction (ou que celle de l'IA est à refaire)."""
    def run():
        conn = db.connect(settings.db_path)
        try:
            lang, content = source(conn, kind, object_id)
            target = other(lang or language(conn, kind, object_id))
            if _needed(conn, kind, object_id, target, content):
                translate(conn, settings, sealer, user_id, kind, object_id, target)
        except (TranslationError, vision.VisionError) as error:
            log.info("Traduction automatique %s %s : %s", kind, object_id, getattr(error, "code", error))
        except Exception:  # noqa: BLE001 — l'enregistrement est fait, la traduction pourra être demandée
            log.exception("Traduction automatique %s %s", kind, object_id)
        finally:
            conn.close()

    # Sans réglage du foyer, rien à lancer.
    if not auto_wanted(conn, kind, object_id, user_id):
        return
    if BACKGROUND if background is None else background:
        threading.Thread(target=run, name="popote-translate", daemon=True).start()
    else:
        run()


# --- Tout traduire (administrateur)


def plan(conn: sqlite3.Connection, target: str) -> dict:
    """Simulation : ce que « Tout traduire » enverrait, sans rien envoyer. target : all, fr ou en."""
    if target not in TARGETS:
        raise TranslationError("translation_invalid")
    counts = {"recipe": {"fr": 0, "en": 0}, "cellar": {"fr": 0, "en": 0}}
    redo = done = 0
    items = []
    fill_languages(conn)
    for kind, table in (("recipe", "recipes"), ("cellar", "cellar_items")):
        for row in conn.execute(f"SELECT id, lang FROM {table} ORDER BY id").fetchall():  # nosec B608
            dest = other(row["lang"])
            if target != "all" and dest != target:
                continue
            _, content = source(conn, kind, row["id"])
            if not strings(content):
                continue
            need = _needed(conn, kind, row["id"], dest, content)
            if need == "new":
                counts[kind][dest] += 1
            elif need == "redo":
                redo += 1
            else:
                done += 1
                continue
            items.append((kind, row["id"], dest))
    return {"target": target, "recipes": counts["recipe"], "cellar": counts["cellar"], "redo": redo, "done": done,
            "total": len(items), "at": _now(), "items": items}


_lock = threading.Lock()
_job: dict = {"running": False}
_stop = threading.Event()


def job_status() -> dict:
    with _lock:
        return dict(_job)


def stop() -> dict:
    _stop.set()
    return job_status()


def start(settings: Settings, sealer: Sealer, user_id: int, target: str, background: bool = True) -> dict:
    """Lance « Tout traduire » en arrière-plan avec l'IA de l'administrateur qui le demande."""
    conn = db.connect(settings.db_path)
    try:
        planned = plan(conn, target)
    finally:
        conn.close()
    with _lock:
        if _job.get("running"):
            raise TranslationError("translation_running", 409)
        _stop.clear()
        _job.clear()
        _job.update({"running": True, "target": target, "total": planned["total"], "done": 0, "failed": 0, "retrying": 0,
                     "stopped": False, "error": None, "started_at": _now(), "finished_at": None})
    if background:
        threading.Thread(target=_run, args=(settings, sealer, user_id, planned["items"]), name="popote-translate-all", daemon=True).start()
    else:
        _run(settings, sealer, user_id, planned["items"])
    return job_status()


def _run(settings: Settings, sealer: Sealer, user_id: int, items: list[tuple[str, int, str]]) -> None:
    conn = db.connect(settings.db_path)
    error = None
    try:
        failed = []
        # Un élément en échec est repris une fois, à la fin.
        for round_items, last in ((items, False), (failed, True)):
            for kind, object_id, dest in list(round_items):
                if _stop.is_set():
                    break
                try:
                    _, content = source(conn, kind, object_id)
                    if _needed(conn, kind, object_id, dest, content):
                        translate(conn, settings, sealer, user_id, kind, object_id, dest)
                    with _lock:
                        _job["done"] += 1
                        if last:
                            _job["retrying"] -= 1
                except TranslationError:
                    # Supprimé ou vidé entre-temps : rien à traduire.
                    with _lock:
                        _job["done"] += 1
                        if last:
                            _job["retrying"] -= 1
                except vision.VisionError as failure:
                    if failure.code in BLOCKING:
                        error = failure.code
                        _stop.set()
                        break
                    with _lock:
                        if last:
                            _job["retrying"] -= 1
                            _job["failed"] += 1
                        else:
                            _job["retrying"] += 1
                    if not last:
                        failed.append((kind, object_id, dest))
    except Exception:  # noqa: BLE001 — le travail s'arrête, l'état le dit
        log.exception("Tout traduire")
        error = error or "translation_failed"
    finally:
        conn.close()
        with _lock:
            _job.update({"running": False, "stopped": _stop.is_set() and error is None, "error": error, "finished_at": _now()})
