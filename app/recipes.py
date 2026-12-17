"""Recettes partagées par la famille, et ce qui est propre à chaque personne
(favori, note, commentaire, historique « cuisinée le… »)."""

from __future__ import annotations

import logging
import re
import sqlite3
from datetime import UTC, datetime

from . import cooking, equipment, provenance
from .units import fold

CATEGORIES = ("starter", "main", "side", "dessert", "sauce", "drink", "other")
SORTS = ("title", "recent", "rating")
_RECIPE_FIELDS = ("title", "category", "servings", "prep_minutes", "cook_minutes", "rest_minutes", "source", "photo_id")

log = logging.getLogger("popote.recipes")


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _like(word: str) -> str:
    escaped = word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _tags_of(conn: sqlite3.Connection, ids: list[int]) -> dict[int, list[str]]:
    found: dict[int, list[str]] = {i: [] for i in ids}
    if not ids:
        return found
    marks = ",".join("?" * len(ids))
    rows = conn.execute(f"SELECT recipe_id, tag FROM recipe_tags WHERE recipe_id IN ({marks}) ORDER BY fold(tag)", ids)
    for row in rows:
        found[row["recipe_id"]].append(row["tag"])
    return found


def _rating(value: int | None) -> float | None:
    return value / 2 if value else None


def list_recipes(
    conn: sqlite3.Connection,
    user_id: int,
    q: str = "",
    category: str | None = None,
    tag: str | None = None,
    favorite: bool = False,
    sort: str = "title",
    with_equipment: list[str] | None = None,
    without_equipment: list[str] | None = None,
    owned_equipment: list[str] | None = None,
) -> list[dict]:
    """Recettes filtrées. Chaque mot cherché doit apparaître dans le titre,
    un ingrédient ou une étiquette, sans tenir compte des accents. `owned_equipment`
    (si donné) écarte les recettes qui demandent un équipement absent de la liste."""
    where, params = [], [user_id]
    for word in fold(q).split():
        like = _like(word)
        where.append(
            "(fold(r.title) LIKE ? ESCAPE '\\'"
            " OR EXISTS (SELECT 1 FROM recipe_ingredients i WHERE i.recipe_id = r.id AND fold(i.name) LIKE ? ESCAPE '\\')"
            " OR EXISTS (SELECT 1 FROM recipe_tags t WHERE t.recipe_id = r.id AND fold(t.tag) LIKE ? ESCAPE '\\'))"
        )
        params += [like, like, like]
    if category:
        where.append("r.category = ?")
        params.append(category)
    if tag:
        where.append("EXISTS (SELECT 1 FROM recipe_tags t WHERE t.recipe_id = r.id AND fold(t.tag) = ?)")
        params.append(fold(tag))
    if favorite:
        where.append("ru.favorite = 1")
    for key in equipment.clean(with_equipment):
        where.append("EXISTS (SELECT 1 FROM recipe_equipment e WHERE e.recipe_id = r.id AND e.equipment = ?)")
        params.append(key)
    for key in equipment.clean(without_equipment):
        where.append("NOT EXISTS (SELECT 1 FROM recipe_equipment e WHERE e.recipe_id = r.id AND e.equipment = ?)")
        params.append(key)
    if owned_equipment is not None:
        owned = equipment.clean(owned_equipment)
        where.append(
            "NOT EXISTS (SELECT 1 FROM recipe_equipment e WHERE e.recipe_id = r.id"
            + (f" AND e.equipment NOT IN ({','.join('?' * len(owned))})" if owned else "")
            + ")"
        )
        params += owned
    order = {
        "title": "fold(r.title), r.id",
        "recent": "r.created_at DESC, r.id DESC",
        "rating": "ru.rating IS NULL, ru.rating DESC, fold(r.title)",
    }[sort]
    rows = conn.execute(
        "SELECT r.id, r.title, r.category, r.servings, r.prep_minutes, r.cook_minutes, r.rest_minutes,"
        " r.source, r.photo_id, r.created_at, ru.favorite, ru.rating"
        " FROM recipes r LEFT JOIN recipe_user ru ON ru.recipe_id = r.id AND ru.user_id = ?"
        + (" WHERE " + " AND ".join(where) if where else "")
        + f" ORDER BY {order}",
        params,
    ).fetchall()
    ids = [row["id"] for row in rows]
    tags, gear = _tags_of(conn, ids), equipment.of_recipes(conn, ids)
    return [
        {
            "id": row["id"],
            "title": row["title"],
            "category": row["category"],
            "servings": row["servings"],
            "total_minutes": sum(row[k] or 0 for k in ("prep_minutes", "cook_minutes", "rest_minutes")) or None,
            "source": row["source"],
            "photo_id": row["photo_id"],
            "tags": tags[row["id"]],
            "equipment": gear[row["id"]],
            "favorite": bool(row["favorite"]),
            "rating": _rating(row["rating"]),
        }
        for row in rows
    ]


def count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT count(*) FROM recipes").fetchone()[0]


def same_source(conn: sqlite3.Connection, source: str) -> dict | None:
    """Recette déjà importée depuis la même page (à la barre finale près)."""
    bare = source.rstrip("/")
    row = conn.execute(
        "SELECT id, title FROM recipes WHERE source IN (?, ?) ORDER BY id LIMIT 1", (bare, bare + "/")
    ).fetchone()
    return dict(row) if row else None


def get_recipe(conn: sqlite3.Connection, user_id: int, recipe_id: int) -> dict | None:
    row = conn.execute(
        "SELECT r.*, u.display_name AS author FROM recipes r LEFT JOIN users u ON u.id = r.created_by WHERE r.id = ?",
        (recipe_id,),
    ).fetchone()
    if row is None:
        return None
    ingredients = conn.execute(
        "SELECT group_name, quantity, quantity_max, unit, name, note FROM recipe_ingredients"
        " WHERE recipe_id = ? ORDER BY position",
        (recipe_id,),
    ).fetchall()
    steps = conn.execute(
        "SELECT text, photo_id, timer_minutes FROM recipe_steps WHERE recipe_id = ? ORDER BY position",
        (recipe_id,),
    ).fetchall()
    names = [i["name"] for i in ingredients]
    parent = None
    if row["parent_id"]:
        found = conn.execute("SELECT id, title FROM recipes WHERE id = ?", (row["parent_id"],)).fetchone()
        parent = dict(found) if found else None
    versions = conn.execute("SELECT id, title FROM recipes WHERE parent_id = ? ORDER BY id", (recipe_id,)).fetchall()
    return {
        "id": row["id"],
        "title": row["title"],
        "category": row["category"],
        "servings": row["servings"],
        "prep_minutes": row["prep_minutes"],
        "cook_minutes": row["cook_minutes"],
        "rest_minutes": row["rest_minutes"],
        "source": row["source"],
        "photo_id": row["photo_id"],
        "tags": _tags_of(conn, [recipe_id])[recipe_id],
        "equipment": equipment.of_recipes(conn, [recipe_id])[recipe_id],
        "ingredients": [
            {
                "group": i["group_name"],
                "quantity": i["quantity"],
                "quantity_max": i["quantity_max"],
                "unit": i["unit"],
                "name": i["name"],
                "note": i["note"],
            }
            for i in ingredients
        ],
        "steps": [{**dict(s), "ingredients": cooking.step_ingredients(s["text"], names)} for s in steps],
        "parent": parent,
        "versions": [dict(v) for v in versions],
        "created_by": row["created_by"],
        "author": row["author"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "me": personal(conn, user_id, recipe_id),
        "provenance": provenance.of(conn, recipe_id),
    }


def _clean_tags(conn: sqlite3.Connection, tags: list[str]) -> list[str]:
    """Supprime les doublons et reprend l'écriture d'une étiquette déjà connue
    (« vegetarien » devient « Végétarien » si elle existe)."""
    known = {fold(row[0]): row[0] for row in conn.execute("SELECT DISTINCT tag FROM recipe_tags")}
    result: dict[str, str] = {}
    for tag in tags:
        tag = re.sub(r"\s+", " ", tag).strip()
        if tag:
            result.setdefault(fold(tag), known.get(fold(tag), tag))
    return list(result.values())


def save_recipe(conn: sqlite3.Connection, user_id: int, data: dict, recipe_id: int | None = None) -> int:
    """Crée la recette (sans `recipe_id`) ou la remplace entièrement.
    Lève LookupError si la recette n'existe pas, ValueError si une référence
    (photo, recette d'origine) est inconnue."""
    defaults = {"servings": 4, "source": ""}
    values = [data[f] if data.get(f) is not None else defaults.get(f) for f in _RECIPE_FIELDS]
    conn.execute("BEGIN IMMEDIATE")
    try:
        if recipe_id is None:
            parent_id = data.get("parent_id")
            if parent_id is not None and not conn.execute("SELECT 1 FROM recipes WHERE id = ?", (parent_id,)).fetchone():
                raise ValueError("Recette d'origine inconnue")
            cursor = conn.execute(
                f"INSERT INTO recipes ({', '.join(_RECIPE_FIELDS)}, parent_id, created_by)"
                f" VALUES ({', '.join('?' * len(_RECIPE_FIELDS))}, ?, ?)",
                (*values, parent_id, user_id),
            )
            recipe_id = cursor.lastrowid
        else:
            cursor = conn.execute(
                f"UPDATE recipes SET {', '.join(f'{f} = ?' for f in _RECIPE_FIELDS)}, updated_at = ? WHERE id = ?",
                (*values, _now(), recipe_id),
            )
            if cursor.rowcount == 0:
                raise LookupError(recipe_id)
            for table in ("recipe_tags", "recipe_ingredients", "recipe_steps"):
                conn.execute(f"DELETE FROM {table} WHERE recipe_id = ?", (recipe_id,))
        conn.executemany(
            "INSERT INTO recipe_tags (recipe_id, tag) VALUES (?, ?)",
            [(recipe_id, tag) for tag in _clean_tags(conn, data.get("tags", []))],
        )
        equipment.write(conn, recipe_id, data.get("equipment", []))
        conn.executemany(
            "INSERT INTO recipe_ingredients (recipe_id, position, group_name, quantity, quantity_max, unit, name, note)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (recipe_id, n, i.get("group", ""), i.get("quantity"), i.get("quantity_max"), i.get("unit", ""), i["name"], i.get("note", ""))
                for n, i in enumerate(data.get("ingredients", []))
            ],
        )
        conn.executemany(
            "INSERT INTO recipe_steps (recipe_id, position, text, photo_id, timer_minutes) VALUES (?, ?, ?, ?, ?)",
            [(recipe_id, n, s["text"], s.get("photo_id"), s.get("timer_minutes")) for n, s in enumerate(data.get("steps", []))],
        )
        conn.execute("COMMIT")
    except sqlite3.IntegrityError as error:
        conn.execute("ROLLBACK")
        if "FOREIGN KEY" in str(error):
            raise ValueError("Photo inconnue") from error
        # Le texte de SQLite (noms de tables, contraintes) reste dans le journal du serveur.
        log.warning("Recette refusée par la base : %s", error)
        raise ValueError("Recette refusée : données incohérentes") from error
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return recipe_id


def can_delete(conn: sqlite3.Connection, user_id: int, recipe_id: int) -> bool:
    """La personne qui a créé la recette, ou un administrateur."""
    row = conn.execute(
        "SELECT r.created_by, u.is_admin FROM recipes r, users u WHERE r.id = ? AND u.id = ?",
        (recipe_id, user_id),
    ).fetchone()
    return bool(row) and (row["created_by"] == user_id or bool(row["is_admin"]))


def delete_recipe(conn: sqlite3.Connection, recipe_id: int) -> bool:
    return conn.execute("DELETE FROM recipes WHERE id = ?", (recipe_id,)).rowcount > 0


def exists(conn: sqlite3.Connection, recipe_id: int) -> bool:
    return conn.execute("SELECT 1 FROM recipes WHERE id = ?", (recipe_id,)).fetchone() is not None


# --- Ce qui est propre à chaque personne.


def personal(conn: sqlite3.Connection, user_id: int, recipe_id: int) -> dict:
    row = conn.execute(
        "SELECT favorite, rating, comment FROM recipe_user WHERE user_id = ? AND recipe_id = ?",
        (user_id, recipe_id),
    ).fetchone()
    cooked = conn.execute(
        "SELECT id, cooked_on FROM recipe_cooked WHERE user_id = ? AND recipe_id = ? ORDER BY cooked_on DESC, id DESC",
        (user_id, recipe_id),
    ).fetchall()
    return {
        "favorite": bool(row and row["favorite"]),
        "rating": _rating(row["rating"]) if row else None,
        "comment": row["comment"] if row else "",
        "cooked": [{"id": c["id"], "date": c["cooked_on"]} for c in cooked],
    }


def update_personal(conn: sqlite3.Connection, user_id: int, recipe_id: int, changes: dict) -> None:
    """`changes` peut contenir favorite (bool), rating (0 à 5 par demi-points,
    0 ou None pour effacer) et comment (texte)."""
    columns = {}
    if "favorite" in changes:
        columns["favorite"] = int(bool(changes["favorite"]))
    if "rating" in changes:
        rating = changes["rating"]
        if rating is not None and (rating < 0 or rating > 5 or (rating * 2) % 1):
            raise ValueError("Note invalide : de 0 à 5, par demi-points")
        columns["rating"] = int(rating * 2) if rating else None
    if "comment" in changes:
        columns["comment"] = (changes["comment"] or "").strip()
    if not columns:
        return
    names = list(columns)
    conn.execute(
        f"INSERT INTO recipe_user (user_id, recipe_id, {', '.join(names)}) VALUES (?, ?, {', '.join('?' * len(names))})"
        f" ON CONFLICT (user_id, recipe_id) DO UPDATE SET {', '.join(f'{n} = excluded.{n}' for n in names)}",
        (user_id, recipe_id, *columns.values()),
    )


def add_cooked(conn: sqlite3.Connection, user_id: int, recipe_id: int, cooked_on: str) -> int:
    return conn.execute(
        "INSERT INTO recipe_cooked (user_id, recipe_id, cooked_on) VALUES (?, ?, ?)",
        (user_id, recipe_id, cooked_on),
    ).lastrowid


def delete_cooked(conn: sqlite3.Connection, user_id: int, recipe_id: int, entry_id: int) -> bool:
    return (
        conn.execute(
            "DELETE FROM recipe_cooked WHERE id = ? AND user_id = ? AND recipe_id = ?",
            (entry_id, user_id, recipe_id),
        ).rowcount
        > 0
    )


def category_counts(conn: sqlite3.Connection) -> dict[str, int]:
    rows = conn.execute("SELECT category, count(*) FROM recipes WHERE category IS NOT NULL GROUP BY category")
    return {row[0]: row[1] for row in rows}


def tags(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT tag, count(*) AS n FROM recipe_tags GROUP BY tag ORDER BY fold(tag)")
    return [{"tag": row["tag"], "count": row["n"]} for row in rows]
