"""Provenance des champs d'une recette importée.

Chaque champ importé garde sa source (adresse de la page, ou « texte collé »),
la méthode de lecture et un niveau de confiance. Quand la personne change ce
champ, la ligne disparaît : la valeur est désormais saisie à la main.
"""

from __future__ import annotations

import sqlite3

FIELDS = (
    "title", "servings", "category", "prep_minutes", "cook_minutes", "rest_minutes",
    "tags", "equipment", "source", "photo", "ingredients", "steps", "nutrition",
)
# read : recopié par un modèle de lecture (photos des pages ou PDF).
METHODS = ("page", "text", "derived", "read")
CONFIDENCES = ("high", "medium", "low")
# Source d'un texte collé, de photos de pages ou d'un PDF (l'interface l'affiche dans sa langue).
PASTED = "paste"
PHOTO = "photo"
PDF = "pdf"


def record(conn: sqlite3.Connection, recipe_id: int, source: str, entries: dict[str, dict]) -> None:
    """Enregistre la provenance des champs donnés (les champs inconnus sont ignorés)."""
    conn.executemany(
        "INSERT OR REPLACE INTO recipe_provenance (recipe_id, field, source, method, confidence) VALUES (?, ?, ?, ?, ?)",
        [
            (recipe_id, field, source, entry["method"], entry["confidence"])
            for field, entry in entries.items()
            if field in FIELDS and entry.get("method") in METHODS and entry.get("confidence") in CONFIDENCES
        ],
    )


def of(conn: sqlite3.Connection, recipe_id: int) -> dict[str, dict]:
    rows = conn.execute(
        "SELECT field, source, method, confidence, imported_at FROM recipe_provenance WHERE recipe_id = ?",
        (recipe_id,),
    )
    return {row["field"]: {k: row[k] for k in ("source", "method", "confidence", "imported_at")} for row in rows}


def snapshot(recipe: dict) -> dict:
    """Valeur comparable de chaque champ suivi, à partir d'une recette de l'API."""
    return {
        **{field: recipe[field] for field in ("title", "servings", "category", "prep_minutes", "cook_minutes", "rest_minutes", "source")},
        "tags": sorted(recipe["tags"]),
        "equipment": sorted(recipe.get("equipment", [])),
        "photo": recipe["photo_id"],
        "ingredients": [
            (i["group"], i["quantity"], i["quantity_max"], i["unit"], i["name"], i["note"]) for i in recipe["ingredients"]
        ],
        "steps": [(s["text"], s["timer_minutes"]) for s in recipe["steps"]],
        # Valeurs du site : jamais modifiées par le formulaire de la recette.
        "nutrition": None,
    }


def forget_changed(conn: sqlite3.Connection, recipe_id: int, before: dict, after: dict) -> None:
    """Retire la provenance des champs que la personne vient de modifier."""
    old, new = snapshot(before), snapshot(after)
    changed = [field for field in FIELDS if old[field] != new[field]]
    conn.executemany("DELETE FROM recipe_provenance WHERE recipe_id = ? AND field = ?", [(recipe_id, f) for f in changed])


def recent_imports(conn: sqlite3.Connection, limit: int = 5) -> list[dict]:
    """Dernières recettes importées (par lien, texte, photos ou PDF), les plus récentes d'abord."""
    rows = conn.execute(
        "SELECT r.id, r.title, p.source, max(p.imported_at) AS imported_at"
        " FROM recipe_provenance p JOIN recipes r ON r.id = p.recipe_id"
        " GROUP BY r.id ORDER BY imported_at DESC, r.id DESC LIMIT ?",
        (limit,),
    )
    return [dict(row) for row in rows]
