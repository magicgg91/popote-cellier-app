"""Fruits et légumes de saison (calendrier de l'ADEME, France métropolitaine).

Une recette est « de saison » un mois donné si elle compte au moins un fruit ou légume du
calendrier et qu'au moins les trois quarts sont de saison ce mois-là. Les ingrédients sont
reconnus par leur nom (français ou anglais, au singulier, sans accents) : « poireaux »,
« courge butternut », « cherry tomatoes ». Un nom qui en fait un autre aliment (« pomme de
terre », « jus de citron ») ou un produit sec ou en conserve (« raisins secs ») ne compte pas.
"""

from __future__ import annotations

import csv
import sqlite3
from datetime import date
from functools import cache, lru_cache
from pathlib import Path

from . import nutrition

DATA = Path(__file__).parent / "data" / "seasons.csv"
# Part des fruits et légumes de la recette qui doivent être de saison.
SHARE = 0.75
# Mot qui, après le nom, en fait un autre aliment (« pomme de terre », « chou de… » excepté).
_COMPLEMENT = {"de", "d", "du", "des", "a", "au", "aux", "of"}
# Après le nom : un produit qui se garde, sans saison.
_NOT_FRESH = {"sec", "seche", "seches", "secs", "deshydrate", "confit", "surgele", "congele", "conserve", "sirop", "dried", "frozen", "canned", "tinned", "candied"}
# Devant le nom : ignorés (« fresh spinach », « belles tomates ») ou produit qui se garde.
_LEADING = {"fresh", "ripe", "large", "small", "medium", "big", "baby", "organic", "beau", "belle", "gros", "grosse", "petite", "jeune", "frais", "fraiche", "red", "green", "yellow",
            "cooked", "chopped", "sliced", "diced", "peeled", "whole", "cuit", "cuite"}
_LEADING_NOT_FRESH = {"dried", "frozen", "canned", "tinned", "candied"}


@cache
def produce() -> dict[str, dict]:
    """Produits du calendrier par identifiant : noms fr/en et mois de saison."""
    with DATA.open(encoding="utf-8", newline="") as file:
        return {
            row["slug"]: {"slug": row["slug"], "fr": row["fr"], "en": row["en"], "months": frozenset(int(m) for m in row["months"].split()),
                          "names": {row["fr"], row["en"], *filter(None, row["aliases_fr"].split("|")), *filter(None, row["aliases_en"].split("|"))}}
            for row in csv.DictReader(file)
        }


@cache
def _names() -> list[tuple[tuple[str, ...], str]]:
    """(mots du nom, identifiant), les noms les plus longs d'abord (« chou de bruxelles » avant « chou »)."""
    pairs = {tuple(nutrition.key(name).split()): slug for slug, item in produce().items() for name in item["names"]}
    return sorted(pairs.items(), key=lambda pair: -len(pair[0]))


@lru_cache(maxsize=4096)
def match(name: str) -> str | None:
    """Identifiant du fruit ou légume frais que désigne un nom d'ingrédient, sinon None."""
    words = nutrition.key(name).split()
    # Mots de devant passés un à un (« large ripe tomatoes ») ; un produit qui se garde, jamais.
    while words:
        if words[0] in _LEADING_NOT_FRESH:
            return None
        for head, slug in _names():
            if tuple(words[:len(head)]) != head:
                continue
            following = words[len(head)] if len(words) > len(head) else None
            if following in _COMPLEMENT or following in _NOT_FRESH:
                return None
            return slug
        if words[0] not in _LEADING:
            return None
        words = words[1:]
    return None


def label(slug: str, lang: str) -> str:
    item = produce()[slug]
    return item["en"] if lang == "en" else item["fr"]


def judge(names: list[str], month: int) -> dict:
    """Saison d'une liste d'ingrédients : `in_season`, et les produits de saison (`fresh`)
    et hors saison (`out`), chacun une fois, dans l'ordre de la recette."""
    fresh: list[str] = []
    out: list[str] = []
    for name in names:
        slug = match(name)
        if slug and slug not in fresh and slug not in out:
            (fresh if month in produce()[slug]["months"] else out).append(slug)
    counted = len(fresh) + len(out)
    return {"in_season": counted > 0 and len(fresh) >= SHARE * counted, "fresh": fresh, "out": out}


def of_recipe(conn: sqlite3.Connection, recipe_id: int, month: int, lang: str) -> dict:
    """Saison d'une recette, avec les noms à afficher dans la langue de la personne."""
    names = [r["name"] for r in conn.execute("SELECT name FROM recipe_ingredients WHERE recipe_id = ? ORDER BY position", (recipe_id,))]
    result = judge(names, month)
    return {"month": month, "in_season": result["in_season"],
            "fresh": [label(s, lang) for s in result["fresh"]], "out": [label(s, lang) for s in result["out"]]}


def in_season_ids(conn: sqlite3.Connection, month: int) -> dict[int, list[str]]:
    """Recettes de saison ce mois-ci → leurs produits de saison (identifiants)."""
    by_recipe: dict[int, list[str]] = {}
    for row in conn.execute("SELECT recipe_id, name FROM recipe_ingredients ORDER BY recipe_id, position"):
        by_recipe.setdefault(row["recipe_id"], []).append(row["name"])
    result = {}
    for recipe_id, names in by_recipe.items():
        judged = judge(names, month)
        if judged["in_season"]:
            result[recipe_id] = judged["fresh"]
    return result


def this_month(today: date | None = None) -> int:
    return (today or date.today()).month
