"""Accueil à tuiles. Jeux d'essai inventés."""

import random
from datetime import date, datetime, timedelta, timezone

import pytest

from app import home, recipes, users
from app.db import connect, migrate


def today():
    return datetime.now(timezone.utc).date()


def add(client, title, **extra):
    response = client.post("/api/recipes", json={"title": title, "servings": 4, **extra})
    assert response.status_code == 201
    return response.json()["id"]


def test_default_layout(logged_client):
    data = logged_client.get("/api/me/tiles").json()
    assert [t["id"] for t in data["tiles"]] == home.DEFAULT_LAYOUT
    assert {t["id"]: t["size"] for t in data["tiles"]}["recipe_of_day"] == "large"
    assert {"id": "search", "module": "recipes", "sizes": ["wide"], "default": "wide"} in data["catalog"]


def test_home_without_recipes(logged_client):
    data = logged_client.get("/api/home").json()
    assert data["data"] == {"recipe_of_day": None, "favorites": {"items": [], "total": 0}, "recent": []}


def test_save_and_reset_layout(logged_client):
    tiles = [{"id": "recent", "size": "large"}, {"id": "add_recipe", "size": "small"}]
    assert logged_client.put("/api/me/tiles", json={"tiles": tiles}).json()["tiles"] == tiles
    assert logged_client.get("/api/home").json()["tiles"] == tiles
    # Un accueil vidé reste vide.
    assert logged_client.put("/api/me/tiles", json={"tiles": []}).json()["tiles"] == []
    assert logged_client.get("/api/home").json() == {"tiles": [], "data": {}}
    assert [t["id"] for t in logged_client.delete("/api/me/tiles").json()["tiles"]] == home.DEFAULT_LAYOUT


@pytest.mark.parametrize(
    "tiles",
    [
        [{"id": "weather", "size": "wide"}],
        [{"id": "search", "size": "large"}],
        [{"id": "recent", "size": "wide"}, {"id": "recent", "size": "large"}],
    ],
)
def test_invalid_layout(logged_client, tiles):
    assert logged_client.put("/api/me/tiles", json={"tiles": tiles}).status_code == 422


def test_tiles_of_disabled_module_are_hidden_but_kept(logged_client):
    logged_client.put("/api/me/tiles", json={"tiles": [{"id": "favorites", "size": "large"}]})
    logged_client.put("/api/me/modules/recipes", json={"enabled": False})
    assert logged_client.get("/api/me/tiles").json() == {"tiles": [], "catalog": [], "default": home.DEFAULT_LAYOUT}
    logged_client.put("/api/me/tiles", json={"tiles": []})
    logged_client.put("/api/me/modules/recipes", json={"enabled": True})
    assert logged_client.get("/api/me/tiles").json()["tiles"] == [{"id": "favorites", "size": "large"}]


def test_favorites_and_recent(logged_client):
    first = add(logged_client, "Gratin d'essai")
    second = add(logged_client, "Soupe d'essai")
    third = add(logged_client, "Cake d'essai")
    for recipe_id in (first, second, third):
        logged_client.patch(f"/api/recipes/{recipe_id}/me", json={"favorite": True})
    logged_client.patch(f"/api/recipes/{third}/me", json={"rating": 5})
    logged_client.post(f"/api/recipes/{first}/cooked", json={"date": (today() + timedelta(days=1)).isoformat()})
    logged_client.put("/api/me/tiles", json={"tiles": [{"id": "favorites", "size": "wide"}, {"id": "recent", "size": "wide"}]})
    data = logged_client.get("/api/home").json()["data"]
    assert [r["title"] for r in data["favorites"]["items"]] == ["Cake d'essai", "Gratin d'essai", "Soupe d'essai"]
    assert data["favorites"]["total"] == 3
    assert [(r["title"], r["event"]) for r in data["recent"]] == [
        ("Gratin d'essai", "cooked"),
        ("Cake d'essai", "added"),
        ("Soupe d'essai", "added"),
    ]


def test_recipe_of_day_is_shared_and_stable(logged_client):
    for n in range(5):
        add(logged_client, f"Recette d'essai {n}")
    day = today().isoformat()
    first = logged_client.get("/api/home", params={"day": day}).json()["data"]["recipe_of_day"]
    again = logged_client.get("/api/home", params={"day": day}).json()["data"]["recipe_of_day"]
    assert first is not None and first == again
    # Une date trop éloignée de celle du serveur est ignorée.
    far = logged_client.get("/api/home", params={"day": "2001-01-01"}).json()["data"]["recipe_of_day"]
    assert far == first


@pytest.fixture
def conn(tmp_path):
    connection = connect(tmp_path / "test.sqlite3")
    migrate(connection)
    yield connection
    connection.close()


def test_recipe_of_day_avoids_recent_picks(conn):
    user = users.login(conn, users.Identity(subject="a", display_name="A"))
    ids = [recipes.save_recipe(conn, user, {"title": f"Essai {n}", "servings": 2}) for n in range(4)]
    rng = random.Random(1)
    start = date(2026, 12, 1)
    picks = [home.recipe_of_day(conn, start + timedelta(days=n), rng)["id"] for n in range(4)]
    assert sorted(picks) == ids  # quatre jours, quatre recettes différentes
    # Toutes tirées récemment : on en reprend une plutôt que rien.
    assert home.recipe_of_day(conn, start + timedelta(days=4), rng)["id"] in ids
    # La recette du jour supprimée : une autre est tirée.
    recipes.delete_recipe(conn, picks[0])
    assert home.recipe_of_day(conn, start, rng)["id"] != picks[0]


def test_recipe_of_day_is_the_same_for_everyone(conn):
    alice = users.login(conn, users.Identity(subject="alice", display_name="Alice"))
    bob = users.login(conn, users.Identity(subject="bob", display_name="Bob"))
    for n in range(10):
        recipes.save_recipe(conn, alice, {"title": f"Essai {n}", "servings": 2})
    day = date(2026, 12, 4)
    assert home.home(conn, alice, day)["data"]["recipe_of_day"] == home.home(conn, bob, day)["data"]["recipe_of_day"]
