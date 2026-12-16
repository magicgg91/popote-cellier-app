"""Liens publics : une recette ou une bouteille ouverte, en lecture seule, à qui a le lien ;
ou l'invitation à un repas partagé, où l'on répond sans compte (voir meals.py).

Règles :
- un jeton aléatoire (128 bits) par objet ; partager de nouveau redonne le même lien ;
- créé par un compte qui voit l'objet, après confirmation dans l'interface ;
- retiré par son créateur ou par une personne qui voit l'objet : la ligne est supprimée ;
- le lien ne répond que si l'administrateur n'a pas coupé les liens publics, et si son
  créateur a toujours le module et l'accès à l'objet ;
- la page publique est construite ici, à partir d'une liste blanche de champs : jamais
  de stock, d'emplacement, de prix, de notes personnelles ni de noms ;
- un champ importé d'un service dont on ne peut pas republier le contenu (GrapeMinds,
  La Maison du Whisky) n'apparaît pas.
"""

from __future__ import annotations

import json
import logging
import re
import secrets
import sqlite3

from . import cellar, meals, recipes, users

log = logging.getLogger("popote.links")

KINDS = {"recipe": "recipes", "bottle": "cellar", "meal": "meals"}
SETTING = "public_links"
TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{22,64}$")
# Sources dont le contenu ne peut pas être republié sur une page publique.
PRIVATE_SOURCES = ("grapeminds", "lmdw", "untappd", "vandb", "wdm")
# Détails d'une bouteille montrés sur la page publique, dans cet ordre.
BOTTLE_DETAILS = ("category", "appellation", "color", "beer_color", "grapes", "age", "cask", "style", "botanicals", "peat", "description", "tasting_note", "nose", "palate", "finish")
MAX_PORTIONS = 100


class LinkError(Exception):
    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.code = code
        self.status = status


# --- Réglage de l'administrateur


def enabled(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (SETTING,)).fetchone()
    return row is None or row["value"] != "off"


def set_enabled(conn: sqlite3.Connection, on: bool) -> None:
    conn.execute(
        "INSERT INTO app_settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        (SETTING, "on" if on else "off"),
    )


# --- Accès


def _module_on(conn: sqlite3.Connection, user_id: int, module: str) -> bool:
    return any(m["id"] == module and m["enabled"] for m in users.modules(conn, user_id))


def can_see(conn: sqlite3.Connection, user_id: int, kind: str, object_id: int) -> bool:
    """La personne a le module de l'objet et voit l'objet."""
    if kind not in KINDS or not _module_on(conn, user_id, KINDS[kind]):
        return False
    if kind == "recipe":
        return recipes.exists(conn, object_id)
    if kind == "meal":
        # Les hôtes d'un repas pas encore archivé.
        return meals.open_meal(conn, object_id) is not None and meals.is_host(conn, object_id, user_id)
    try:
        cellar._item_access(conn, object_id, user_id)
    except cellar.CellarError:
        return False
    return True


def can_share(conn: sqlite3.Connection, user_id: int, kind: str, object_id: int) -> bool:
    """Publier ou retirer un lien demande de pouvoir modifier l'objet (cave : accès « Modifier »)."""
    if not can_see(conn, user_id, kind, object_id):
        return False
    if kind in ("recipe", "meal"):
        return True  # recettes : communes à tous ; repas : réservé aux hôtes (can_see)
    try:
        cellar._item_access(conn, object_id, user_id, write=True)
    except cellar.CellarError:
        return False
    return True


def _check(conn: sqlite3.Connection, user_id: int, kind: str, object_id: int) -> None:
    if kind not in KINDS:
        raise LinkError("kind_invalid")
    if not can_see(conn, user_id, kind, object_id):
        raise LinkError("not_found", 404)


def _title(conn: sqlite3.Connection, kind: str, object_id: int) -> str:
    if kind == "meal":
        return meals.title(conn, object_id)
    table = "recipes" if kind == "recipe" else "cellar_items"
    column = "title" if kind == "recipe" else "name"
    row = conn.execute(f"SELECT {column} AS title FROM {table} WHERE id = ?", (object_id,)).fetchone()
    return row["title"] if row else ""


def _out(conn: sqlite3.Connection, row) -> dict:
    return {
        "id": row["id"],
        "kind": row["kind"],
        "object_id": row["object_id"],
        "title": _title(conn, row["kind"], row["object_id"]),
        "token": row["token"],
        "created_at": row["created_at"],
        "opened": row["opened"],
    }


# --- Liens d'un compte


def find(conn: sqlite3.Connection, user_id: int, kind: str, object_id: int) -> dict | None:
    _check(conn, user_id, kind, object_id)
    row = conn.execute("SELECT * FROM public_links WHERE kind = ? AND object_id = ?", (kind, object_id)).fetchone()
    return _out(conn, row) if row else None


def create(conn: sqlite3.Connection, user_id: int, kind: str, object_id: int) -> tuple[dict, bool]:
    """Le lien de l'objet, créé s'il n'existe pas ; (lien, créé maintenant)."""
    if not enabled(conn):
        raise LinkError("links_disabled", 403)
    if kind == "meal":
        # Un repas passé depuis 7 jours est archivé : son lien ne répondrait plus.
        meals.archive_due(conn)
        if meals.open_meal(conn, object_id) is None and meals.is_host(conn, object_id, user_id):
            raise LinkError("meal_archived", 409)
    existing = find(conn, user_id, kind, object_id)
    if existing:
        return existing, False
    if not can_share(conn, user_id, kind, object_id):
        raise LinkError("read_only", 403)
    cursor = conn.execute(
        "INSERT INTO public_links (token, kind, object_id, created_by) VALUES (?, ?, ?, ?)",
        (secrets.token_urlsafe(16), kind, object_id, user_id),
    )
    row = conn.execute("SELECT * FROM public_links WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return _out(conn, row), True


def remove(conn: sqlite3.Connection, user_id: int, link_id: int) -> None:
    """Retiré par son créateur, ou par une personne qui peut modifier l'objet."""
    row = conn.execute("SELECT * FROM public_links WHERE id = ?", (link_id,)).fetchone()
    if row is None:
        raise LinkError("not_found", 404)
    if row["created_by"] != user_id:
        if not can_see(conn, user_id, row["kind"], row["object_id"]):
            raise LinkError("not_found", 404)
        if not can_share(conn, user_id, row["kind"], row["object_id"]):
            raise LinkError("read_only", 403)
    conn.execute("DELETE FROM public_links WHERE id = ?", (link_id,))


def mine(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Liens créés par la personne, les plus récents d'abord."""
    rows = conn.execute("SELECT * FROM public_links WHERE created_by = ? ORDER BY created_at DESC, id DESC", (user_id,)).fetchall()
    return [_out(conn, row) for row in rows]


# --- Page publique


def refusal(conn: sqlite3.Connection, token: str) -> tuple[object, str | None]:
    """(lien, None) si le lien répond ; sinon (lien ou None, raison du refus)."""
    if not TOKEN_PATTERN.match(token or ""):
        return None, "malformed"
    if not enabled(conn):
        return None, "links_disabled"
    row = conn.execute("SELECT * FROM public_links WHERE token = ?", (token,)).fetchone()
    if row is None or row["kind"] not in KINDS:
        return None, "unknown"
    creator = conn.execute("SELECT active FROM users WHERE id = ?", (row["created_by"],)).fetchone()
    if creator is None or not creator["active"]:
        return row, "creator_inactive"
    if not can_see(conn, row["created_by"], row["kind"], row["object_id"]):
        return row, "no_access"
    return row, None


def resolve(conn: sqlite3.Connection, token: str):
    """Le lien actif de ce jeton, ou None (inconnu, retiré, coupé, créateur sans accès).
    La raison d'un refus va au journal, sans le jeton : « unknown » pour un lien retiré, ou
    créé sur une autre installation (adresse publique erronée)."""
    row, reason = refusal(conn, token)
    if reason is None:
        return row
    detail = f" (lien {row['id']}, {row['kind']})" if row is not None else ""
    log.info("lien public refusé : %s%s", reason, detail)
    return None


def count_open(conn: sqlite3.Connection, link_id: int) -> None:
    conn.execute("UPDATE public_links SET opened = opened + 1 WHERE id = ?", (link_id,))


def _private_fields(conn: sqlite3.Connection, item_id: int) -> set[str]:
    marks = ",".join("?" * len(PRIVATE_SOURCES))
    rows = conn.execute(f"SELECT field FROM cellar_provenance WHERE item_id = ? AND source IN ({marks})", (item_id, *PRIVATE_SOURCES))
    return {r["field"] for r in rows}


def recipe_view(conn: sqlite3.Connection, recipe_id: int) -> dict:
    """Champs publics d'une recette (liste blanche)."""
    row = conn.execute(
        "SELECT title, category, servings, prep_minutes, cook_minutes, rest_minutes, source, photo_id FROM recipes WHERE id = ?",
        (recipe_id,),
    ).fetchone()
    ingredients = conn.execute(
        "SELECT group_name, quantity, quantity_max, unit, name, note FROM recipe_ingredients WHERE recipe_id = ? ORDER BY position",
        (recipe_id,),
    ).fetchall()
    steps = conn.execute("SELECT text FROM recipe_steps WHERE recipe_id = ? ORDER BY position", (recipe_id,)).fetchall()
    source = row["source"] if row["source"].startswith(("https://", "http://")) else ""
    return {
        "title": row["title"],
        "category": row["category"],
        "servings": row["servings"],
        "prep_minutes": row["prep_minutes"],
        "cook_minutes": row["cook_minutes"],
        "rest_minutes": row["rest_minutes"],
        "source": source,
        "photo_id": row["photo_id"],
        "ingredients": [dict(i) for i in ingredients],
        "steps": [s["text"] for s in steps],
    }


def bottle_view(conn: sqlite3.Connection, item_id: int) -> dict:
    """Champs publics d'une fiche de la cave (liste blanche, sans les champs d'une source privée)."""
    row = conn.execute(
        "SELECT type, subtype, name, producer, country, region, vintage, abv, details, photo_id FROM cellar_items WHERE id = ?",
        (item_id,),
    ).fetchone()
    hidden = _private_fields(conn, item_id)
    details = json.loads(row["details"] or "{}")
    shown = {key: details[key] for key in BOTTLE_DETAILS if key in details and key not in hidden}
    source = details.get("source_url", "") if "source_url" not in hidden else ""
    view = {key: (row[key] if key not in hidden else None) for key in ("subtype", "producer", "country", "region", "vintage", "abv")}
    return {
        "type": row["type"],
        "name": row["name"],
        **view,
        "details": shown,
        "source": source,
        "photo_id": None if "photo" in hidden else row["photo_id"],
    }


def photo_of(conn: sqlite3.Connection, row) -> str | None:
    if row["kind"] == "meal":
        return None
    view = recipe_view(conn, row["object_id"]) if row["kind"] == "recipe" else bottle_view(conn, row["object_id"])
    return view["photo_id"]


def portions(value: str | None, default: int) -> int:
    """Nombre de personnes demandé dans l'adresse (?portions=8), borné."""
    try:
        number = int(value or default)
    except ValueError:
        return default
    return min(max(number, 1), MAX_PORTIONS)
