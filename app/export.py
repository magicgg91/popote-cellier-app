"""Export complet : une archive ZIP avec les données en JSON et les photos.

L'archive contient `export.json` et un dossier `photos/` (photos en pleine
taille, les vignettes se recalculent). Les recettes sont communes à la
famille et toujours incluses ; les données personnelles (favoris, notes,
commentaires, historique, réglages, accueil) sont celles de la personne qui
exporte, ou de toute la famille pour un export d'administrateur.

Chaque module fonctionnel ajoute sa section ; un module sans données n'en a pas.
Les foyers (`households`) : ceux de la personne avec ses accès, ou tous pour la famille ;
le stock (`stock`) : celui des foyers que la personne voit, ou de tous pour la famille ;
la cave (`cellar`) : de même, dans la limite des types et emplacements permis ;
le planning des repas (`planning`) : celui des foyers de la personne, ou de tous ;
les repas partagés (`shared_meals`) de ces foyers, avec leurs réponses (sans les liens).
"""

from __future__ import annotations

import json
import sqlite3
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO

from . import __version__, cellar, equipment, households, nutrition, photos, planning, provenance, stock, translation, users
from . import meals as shared_meals

FORMAT = "popote-cellier-export"
# 2 : les tuiles de l'accueil ont une largeur (half, full) et un contenu au lieu d'une taille.
VERSION = 2


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _rating(value: int | None) -> float | None:
    # Stockée en demi-points (1 à 10), affichée et exportée sur 5.
    return value / 2 if value else None


def _users(conn: sqlite3.Connection, user_ids: list[int]) -> list[dict]:
    marks = ", ".join("?" * len(user_ids))
    result = []
    for user in conn.execute(f"SELECT * FROM users WHERE id IN ({marks}) ORDER BY id", user_ids):
        uid = user["id"]
        settings = conn.execute("SELECT theme, accent, language, onboarded, show_nutrition FROM user_settings WHERE user_id = ?", (uid,)).fetchone()
        home = conn.execute("SELECT customized FROM user_home WHERE user_id = ?", (uid,)).fetchone()
        result.append(
            {
                "id": uid,
                "name": user["display_name"],
                "username": user["username"],
                "email": user["email"],
                "is_admin": bool(user["is_admin"]),
                "created_at": user["created_at"],
                "settings": {**dict(settings), "onboarded": bool(settings["onboarded"]), "show_nutrition": bool(settings["show_nutrition"])}
                if settings
                else None,
                "modules": {
                    row["module"]: bool(row["enabled"])
                    for row in conn.execute("SELECT module, enabled FROM user_modules WHERE user_id = ? ORDER BY module", (uid,))
                },
                # Disposition de l'accueil ; vide tant que la personne n'a rien personnalisé.
                "home_tiles": [
                    dict(row)
                    for row in conn.execute("SELECT tile, width, content FROM user_tiles WHERE user_id = ? ORDER BY position", (uid,))
                ]
                if home and home["customized"]
                else [],
                "recipes": [
                    {"recipe_id": row["recipe_id"], "favorite": bool(row["favorite"]), "rating": _rating(row["rating"]), "comment": row["comment"]}
                    for row in conn.execute(
                        "SELECT recipe_id, favorite, rating, comment FROM recipe_user WHERE user_id = ? ORDER BY recipe_id", (uid,)
                    )
                ],
                "planning": {"moments": planning.moments(conn, uid)},
                "cooked": [
                    {"recipe_id": row["recipe_id"], "date": row["cooked_on"]}
                    for row in conn.execute(
                        "SELECT recipe_id, cooked_on FROM recipe_cooked WHERE user_id = ? ORDER BY cooked_on, id", (uid,)
                    )
                ],
            }
        )
    return result


def _recipes(conn: sqlite3.Connection) -> list[dict]:
    tags: dict[int, list[str]] = {}
    for row in conn.execute("SELECT recipe_id, tag FROM recipe_tags ORDER BY recipe_id, tag"):
        tags.setdefault(row["recipe_id"], []).append(row["tag"])
    gear = equipment.of_recipes(conn, [row[0] for row in conn.execute("SELECT id FROM recipes")])
    ingredients: dict[int, list[dict]] = {}
    for row in conn.execute(
        "SELECT recipe_id, group_name, quantity, quantity_max, unit, name, note FROM recipe_ingredients ORDER BY recipe_id, position"
    ):
        ingredients.setdefault(row["recipe_id"], []).append(
            {k: row[k] for k in ("quantity", "quantity_max", "unit", "name", "note")} | {"group": row["group_name"]}
        )
    steps: dict[int, list[dict]] = {}
    for row in conn.execute("SELECT recipe_id, text, photo_id, timer_minutes FROM recipe_steps ORDER BY recipe_id, position"):
        steps.setdefault(row["recipe_id"], []).append({"text": row["text"], "photo_id": row["photo_id"], "timer_minutes": row["timer_minutes"]})
    result = []
    # Familles de plat choisies pour les accords (absentes : déduites de la recette).
    families = {row["recipe_id"]: json.loads(row["families"]) for row in conn.execute("SELECT recipe_id, families FROM recipe_families")}
    for row in conn.execute("SELECT r.*, u.display_name AS author FROM recipes r LEFT JOIN users u ON u.id = r.created_by ORDER BY r.id"):
        rid = row["id"]
        result.append(
            {
                **{
                    k: row[k]
                    for k in (
                        "id", "title", "category", "servings", "prep_minutes", "cook_minutes", "rest_minutes", "source",
                        "photo_id", "parent_id", "created_by", "author", "created_at", "updated_at", "lang",
                    )
                },
                "tags": tags.get(rid, []),
                "equipment": gear.get(rid, []),
                "ingredients": ingredients.get(rid, []),
                "steps": steps.get(rid, []),
                "provenance": provenance.of(conn, rid),
                "pairing_families": families.get(rid),
                "translations": translation.export(conn, "recipe", rid),
                # Valeurs nutritionnelles données par le site, s'il y en a.
                "nutrition": nutrition.export_recipe(conn, rid),
            }
        )
    return result


def _photos(conn: sqlite3.Connection, data_dir: Path, pantry: list[dict], cave: list[dict] = (), with_recipes: bool = True) -> list[dict]:
    """Photos utilisées par une recette, une étape, un produit ou une fiche de cave exportés (les orphelines sont laissées)."""
    rows = conn.execute(
        "SELECT id, width, height, created_at FROM photos WHERE id IN"
        " (SELECT photo_id FROM recipes UNION SELECT photo_id FROM recipe_steps) ORDER BY id"
    ).fetchall() if with_recipes else []
    known = {row["id"] for row in rows}
    stock_ids = sorted(
        ({p["photo_id"] for home in pantry for p in home["products"] if p["photo_id"]}
         | {i["photo_id"] for home in cave for i in home["items"] if i["photo_id"]}) - known
    )
    if stock_ids:
        marks = ",".join("?" * len(stock_ids))
        rows += conn.execute(f"SELECT id, width, height, created_at FROM photos WHERE id IN ({marks}) ORDER BY id", stock_ids).fetchall()
    result = []
    for row in rows:
        exists = photos.file_path(data_dir, row["id"], "full").exists()
        result.append({**dict(row), "file": f"photos/{row['id']}.jpg" if exists else None})
    return result


def snapshot(conn: sqlite3.Connection, data_dir: Path, user_id: int, family: bool) -> dict:
    """Données exportées, lues d'un seul tenant (une transaction de lecture)."""
    conn.execute("BEGIN")
    try:
        if family:
            user_ids = [row["id"] for row in conn.execute("SELECT id FROM users ORDER BY id")]
        else:
            user_ids = [user_id]
        me = conn.execute("SELECT id, display_name FROM users WHERE id = ?", (user_id,)).fetchone()
        # Export personnel : seulement les modules que l'administrateur ouvre à la personne.
        allowed = (lambda module: True) if family else (lambda module: users.module_allowed(conn, user_id, module))
        data = {
            "format": FORMAT,
            "version": VERSION,
            "app_version": __version__,
            "exported_at": _now(),
            "scope": "family" if family else "me",
            "exported_by": {"id": me["id"], "name": me["display_name"]},
            "users": _users(conn, user_ids),
            "recipes": _recipes(conn) if allowed("recipes") else [],
        }
        if allowed("recipes"):
            # Aliments retenus pour les ingrédients (nutrition), communs à toute la maison.
            data["nutrition_links"] = nutrition.export_links(conn)
        homes = households.export(conn, user_id, family)
        if homes:
            data["households"] = homes
        pantry = stock.export(conn, user_id, family) if allowed("stock") else []
        cave = cellar.export(conn, user_id, family) if allowed("cellar") else []
        data["photos"] = _photos(conn, data_dir, pantry, cave, allowed("recipes"))
        if pantry:
            data["stock"] = pantry
        if cave:
            data["cellar"] = cave
        meals = planning.export(conn, user_id, family) if allowed("planning") else []
        if meals:
            data["planning"] = meals
        gatherings = shared_meals.export(conn, user_id, family) if allowed("meals") else []
        if gatherings:
            data["shared_meals"] = gatherings
        return data
    finally:
        conn.execute("COMMIT")


def write_archive(data: dict, data_dir: Path, out: BinaryIO) -> None:
    """Écrit l'archive ZIP : le JSON compressé, les photos telles quelles (déjà en JPEG)."""
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr(
            "export.json",
            json.dumps(data, ensure_ascii=False, indent=2),
            compress_type=zipfile.ZIP_DEFLATED,
        )
        for photo in data["photos"]:
            if photo["file"]:
                archive.write(photos.file_path(data_dir, photo["id"], "full"), photo["file"], compress_type=zipfile.ZIP_STORED)
