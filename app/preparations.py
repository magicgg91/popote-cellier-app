"""Préparations restées dans le nom des ingrédients déjà enregistrés (« oignons émincés »).

Les recettes saisies avant la lecture des préparations gardent « émincés » dans le nom :
la liste de courses et le stock cherchent alors « oignons émincés ». L'administrateur voit
l'aperçu, décoche ce qu'il veut garder, puis applique : la préparation passe dans la précision.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from .units import split_preparation

MAX_IDS = 5000


def _change(name: str, note: str) -> dict | None:
    """Nouveau nom et nouvelle précision, ou None s'il n'y a pas de préparation dans le nom."""
    after, preparation = split_preparation(name)
    if not preparation:
        return None
    return {"after": after, "preparation": preparation, "note": ", ".join(n for n in (preparation, note) if n)}


def pending(conn: sqlite3.Connection) -> dict:
    """Ingrédients à ranger, groupés par recette (titre, puis ordre de la recette)."""
    rows = conn.execute(
        "SELECT i.id, i.recipe_id, i.name, i.note, r.title FROM recipe_ingredients i JOIN recipes r ON r.id = i.recipe_id"
        " ORDER BY r.title COLLATE NOCASE, r.id, i.position"
    ).fetchall()
    recipes: list[dict] = []
    count = 0
    for row in rows:
        change = _change(row["name"], row["note"])
        if change is None:
            continue
        if not recipes or recipes[-1]["id"] != row["recipe_id"]:
            recipes.append({"id": row["recipe_id"], "title": row["title"], "items": []})
        recipes[-1]["items"].append(
            {"id": row["id"], "before": row["name"], "after": change["after"], "preparation": change["preparation"], "note": row["note"]}
        )
        count += 1
    return {"count": count, "recipes": recipes}


def apply(conn: sqlite3.Connection, ids: list[int]) -> dict:
    """Range les ingrédients choisis ; le changement est recalculé ici, jamais repris du navigateur."""
    wanted = sorted(set(ids))[:MAX_IDS]
    changed, recipes = 0, set()
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute("BEGIN IMMEDIATE")
    try:
        for start in range(0, len(wanted), 500):
            chunk = wanted[start : start + 500]
            rows = conn.execute(
                f"SELECT id, recipe_id, name, note FROM recipe_ingredients WHERE id IN ({', '.join('?' * len(chunk))})", chunk
            ).fetchall()
            for row in rows:
                change = _change(row["name"], row["note"])
                if change is None:
                    continue
                conn.execute("UPDATE recipe_ingredients SET name = ?, note = ? WHERE id = ?", (change["after"], change["note"], row["id"]))
                changed += 1
                recipes.add(row["recipe_id"])
        conn.executemany("UPDATE recipes SET updated_at = ? WHERE id = ?", [(stamp, recipe_id) for recipe_id in recipes])
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return {"changed": changed, "recipes": len(recipes)}
