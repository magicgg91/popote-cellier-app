"""Données pour l'usage hors ligne : tout ce que l'appareil garde, en une seule requête.

La réponse est une table {adresse : réponse} : chaque entrée est exactement ce que
renverrait la route de lecture correspondante. Le service worker les range dans son
cache sous ces adresses ; sans réseau, les écrans les lisent comme d'habitude.
Seules les fonctions activées par la personne sont incluses.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, Query, Request

from . import cellar, home, recipes, seasons, stock, translation, units, users
from .api_home import _day as home_day
from .api_home import get_tiles
from .api_recipes import recipes_meta
from .auth import current_user_id, refuse
from .db import get_db

router = APIRouter(prefix="/api/offline")

PARTS = ("cellar", "stock", "recipes")


def _day(day: str | None) -> date:
    if day:
        try:
            return date.fromisoformat(day)
        except ValueError:
            refuse("date_invalid", 422)
    return datetime.now(UTC).date()


def _cellar(conn, user_id: int, today: date, entries: dict, thumbs: set) -> int:
    """Cave de chaque foyer, chaque fiche et chaque emplacement.

    Le foyer affiché est retenu par le serveur quand on en demande un : on remet ensuite
    celui que la personne regardait.
    """
    shown = cellar.current_household(conn, user_id)
    if shown is None:
        entries["/api/cellar"] = cellar.overview(conn, user_id, None, today)
        return 0
    bottles = 0
    for household in cellar.readable_households(conn, user_id):
        data = cellar.overview(conn, user_id, household["id"], today)
        bottles += data["bottles"]
        entries[f"/api/cellar?household={household['id']}"] = data
        for summary in data["items"]:
            entries[f"/api/cellar/items/{summary['id']}"] = translation.with_view(conn, "cellar", cellar.item(conn, summary["id"], user_id, today))
            if summary["photo_id"]:
                thumbs.add(summary["photo_id"])
        for place in data["places"]:
            entries[f"/api/cellar/places/{place['id']}"] = cellar.place(conn, place["id"], user_id)
    cellar.current_household(conn, user_id, shown)
    entries["/api/cellar"] = entries[f"/api/cellar?household={shown}"]
    return bottles


def _stock(conn, user_id: int, today: date, language: str, entries: dict, thumbs: set) -> int:
    """Stock de chaque foyer et chaque fiche produit ; le foyer affiché est remis ensuite."""
    shown = stock.current_household(conn, user_id)
    if shown is None:
        entries["/api/stock"] = stock.overview(conn, user_id, None, today, language)
        return 0
    products = 0
    for household in stock.readable_households(conn, user_id):
        data = stock.overview(conn, user_id, household["id"], today, language)
        entries[f"/api/stock?household={household['id']}"] = data
        products += len(data["products"])
        for summary in data["products"]:
            entries[f"/api/stock/products/{summary['id']}"] = stock.product(conn, summary["id"], user_id, today)
            if summary["photo_id"]:
                thumbs.add(summary["photo_id"])
    stock.current_household(conn, user_id, shown)
    entries["/api/stock"] = entries[f"/api/stock?household={shown}"]
    return products


def _recipes(conn, user_id: int, today: date, language: str, entries: dict, thumbs: set, full: set) -> int:
    """Toutes les recettes. La liste complète porte en plus, pour les filtres faits sur
    l'appareil sans réseau, la date de création et les mots cherchables (titre,
    ingrédients, étiquettes) sous leur forme de comparaison."""
    items = recipes.list_recipes(conn, user_id)
    created = dict(conn.execute("SELECT id, created_at FROM recipes"))
    fresh = seasons.in_season_ids(conn, today.month)
    for summary in items:
        recipe = translation.with_view(conn, "recipe", recipes.get_recipe(conn, user_id, summary["id"]))
        recipe["season"] = seasons.of_recipe(conn, summary["id"], today.month, language)
        summary["in_season"] = summary["id"] in fresh
        entries[f"/api/recipes/{summary['id']}"] = recipe
        words = [summary["title"], *summary["tags"], *(i["name"] for i in recipe["ingredients"])]
        summary["created_at"] = created.get(summary["id"])
        summary["search"] = units.fold(" ".join(words))
        if summary["photo_id"]:
            thumbs.add(summary["photo_id"])
            full.add(summary["photo_id"])
    entries["/api/recipes#all"] = {"items": items, "total": recipes.count(conn)}
    entries["/api/recipes/meta"] = recipes_meta(user_id, conn)
    return len(items)


@router.get("")
def get_offline(
    request: Request,
    parts: str = Query(default=",".join(PARTS), max_length=40),
    day: str | None = Query(default=None, max_length=10),
    user_id: int = Depends(current_user_id),
    conn=Depends(get_db),
) -> dict:
    wanted = {part for part in parts.split(",") if part}
    if wanted - set(PARTS):
        refuse("parts_invalid", 422)
    today = _day(day)
    enabled = {m["id"] for m in users.modules(conn, user_id) if m["enabled"]}
    language = users.language(conn, user_id, request.headers.get("accept-language", ""))
    # Toujours : de quoi ouvrir l'appli sans réseau (profil, accueil et ses tuiles).
    entries: dict = {
        "/api/me": users.profile(conn, user_id),
        "/api/me/tiles": get_tiles(user_id, conn),
        # Même jour que la route de l'accueil (celui de l'appareil, à un jour près du serveur).
        "/api/home": home.home(conn, user_id, home_day(day)),
    }
    thumbs: set = set()
    full: set = set()
    done = [part for part in PARTS if part in wanted and part in enabled]
    # Nombres montrés dans Réglages › Hors ligne : bouteilles, produits, recettes gardés.
    counts = {}
    if "cellar" in done:
        counts["cellar"] = _cellar(conn, user_id, today, entries, thumbs)
    if "stock" in done:
        counts["stock"] = _stock(conn, user_id, today, language, entries, thumbs)
    if "recipes" in done:
        counts["recipes"] = _recipes(conn, user_id, today, language, entries, thumbs, full)
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "parts": done,
        "counts": counts,
        "entries": entries,
        "photos": {"thumb": sorted(thumbs), "full": sorted(full)},
    }
