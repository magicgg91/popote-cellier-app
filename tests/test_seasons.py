"""Fruits et légumes de saison : reconnaissance des ingrédients, règle des trois quarts,
liste et fiche des recettes, idées du planning. Recettes inventées."""

from __future__ import annotations

import csv
from datetime import date

import pytest

from app import planning, recipes, seasons
from app.db import connect, migrate
from tests.conftest import add_user


def ingredient(name):
    return {"name": name}


@pytest.mark.parametrize(("name", "slug"), [
    ("poireaux", "poireau"),
    ("Pommes", "pomme"),
    ("courge butternut", "courge"),
    ("potimarron", "courge"),
    ("tomates cerises", "tomate"),
    ("cherry tomatoes", "tomate"),
    ("choux de Bruxelles", "choudebruxelles"),
    ("Brussels sprouts", "choudebruxelles"),
    ("chou rouge", "chou"),
    ("petits pois", "petitpois"),
    ("fresh spinach", "epinard"),
    ("belles tomates", "tomate"),
    ("red bell pepper", "poivron"),
    ("Pêches", "peche"),
    ("large ripe tomatoes", "tomate"),
    ("cooked chestnuts", "chataigne"),
    ("châtaignes cuites", "chataigne"),
])
def test_match_recognises_fresh_produce(name, slug):
    assert seasons.match(name) == slug


@pytest.mark.parametrize("name", [
    "pommes de terre",  # un autre aliment
    "jus de citron",
    "raisins secs",  # se garde
    "dried apricots",
    "petits pois surgelés",
    "oignon",  # condiment, sans saison utile
    "banane",  # toute l'année
    "farine",
    "cerneaux de noix",
])
def test_match_ignores_other_foods(name):
    assert seasons.match(name) is None


def test_judge_three_quarters():
    winter = ["poireaux", "carottes", "navets", "tomates", "sel"]
    # Décembre : 3 sur 4 de saison (la tomate non) → de saison.
    assert seasons.judge(winter, 12) == {"in_season": True, "fresh": ["poireau", "carotte", "navet"], "out": ["tomate"]}
    # Avec une courgette en plus : 3 sur 5 → non.
    assert seasons.judge([*winter, "courgettes"], 12)["in_season"] is False
    # Juillet : l'inverse.
    assert seasons.judge(["tomates", "courgettes", "aubergine", "poivron", "oignon"], 7)["in_season"] is True
    # Sans fruit ni légume reconnu : jamais « de saison ».
    assert seasons.judge(["farine", "beurre", "sucre"], 7) == {"in_season": False, "fresh": [], "out": []}
    # Un même produit ne compte qu'une fois.
    assert seasons.judge(["pommes", "pomme", "compote de pommes"], 10)["fresh"] == ["pomme"]


def test_data_file_is_complete():
    rows = list(csv.DictReader(seasons.DATA.open(encoding="utf-8")))
    assert len(rows) >= 55
    for row in rows:
        months = [int(m) for m in row["months"].split()]
        assert row["fr"] and row["en"] and 1 <= len(months) < 12 and all(1 <= m <= 12 for m in months)


@pytest.fixture
def home(tmp_path):
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    alix = add_user(conn, "alix", "Alix")
    ids = {
        title: recipes.save_recipe(conn, alix, {"title": title, "servings": 4, "ingredients": [ingredient(n) for n in names]})
        for title, names in {
            "Soupe d'hiver": ["poireaux", "pommes de terre", "carottes"],
            "Ratatouille": ["tomates", "courgettes", "aubergine", "poivron"],
            "Velouté de potimarron": ["potimarron", "crème"],
            "Crêpes": ["farine", "lait", "œufs"],
        }.items()
    }
    return conn, alix, ids


def test_planning_ideas_in_season(home):
    conn, alix, ids = home
    recipes.update_personal(conn, alix, ids["Velouté de potimarron"], {"favorite": True})
    winter = date(2026, 12, 10)
    found = planning.ideas(conn, alix, winter)["season"]
    # Favorite d'abord, puis par titre ; ni la ratatouille (hors saison) ni les crêpes (sans légume).
    assert [r["title"] for r in found] == ["Velouté de potimarron", "Soupe d'hiver"]
    assert found[1]["fresh"] == ["poireau", "carotte"]
    # Cuisinée il y a 3 jours : pas proposée.
    recipes.add_cooked(conn, alix, ids["Soupe d'hiver"], "2026-12-07")
    assert [r["title"] for r in planning.ideas(conn, alix, winter)["season"]] == ["Velouté de potimarron"]
    assert [r["title"] for r in planning.ideas(conn, alix, date(2026, 7, 10))["season"]] == ["Ratatouille"]


def test_api_list_and_recipe(logged_client):
    def add(title, names):
        return logged_client.post("/api/recipes", json={"title": title, "ingredients": [ingredient(n) for n in names]}).json()["id"]

    soup = add("Soupe d'hiver", ["poireaux", "pommes de terre", "carottes"])
    add("Ratatouille", ["tomates", "courgettes", "aubergine", "poivron"])
    add("Crêpes", ["farine", "lait"])
    listed = logged_client.get("/api/recipes", params={"month": 12}).json()["items"]
    assert {r["title"]: r["in_season"] for r in listed} == {"Soupe d'hiver": True, "Ratatouille": False, "Crêpes": False}
    only = logged_client.get("/api/recipes", params={"month": 7, "season": True}).json()["items"]
    assert [r["title"] for r in only] == ["Ratatouille"]
    season = logged_client.get(f"/api/recipes/{soup}", params={"month": 12}).json()["season"]
    assert season == {"month": 12, "in_season": True, "fresh": ["poireau", "carotte"], "out": []}
    logged_client.patch("/api/me/settings", json={"language": "en"})
    season = logged_client.get(f"/api/recipes/{soup}", params={"month": 5}).json()["season"]
    assert season == {"month": 5, "in_season": False, "fresh": [], "out": ["leek", "carrot"]}
    assert logged_client.get("/api/recipes", params={"month": 13}).status_code == 422
