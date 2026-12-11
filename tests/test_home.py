"""Accueil à tuiles. Jeux d'essai inventés."""

import random
from datetime import date, datetime, timedelta, timezone

import pytest

from app import home, recipes, users
from app.db import connect, migrate
from tests.conftest import add_user


def today():
    return datetime.now(timezone.utc).date()


def add(client, title, **extra):
    response = client.post("/api/recipes", json={"title": title, "servings": 4, **extra})
    assert response.status_code == 201
    return response.json()["id"]


def test_default_layout(logged_client):
    data = logged_client.get("/api/me/tiles").json()
    assert [t["id"] for t in data["tiles"]] == home.DEFAULT_LAYOUT
    assert {"id": "recipe_of_day", "width": "full", "content": "photo"} in data["tiles"]
    assert {"id": "search", "module": "recipes", "contents": [], "default": {"id": "search", "width": "full", "content": ""}} in data["catalog"]
    assert {"id": "favorites", "module": "recipes", "contents": ["3", "6"], "default": {"id": "favorites", "width": "full", "content": "3"}} in data["catalog"]


def test_home_without_recipes(logged_client):
    data = logged_client.get("/api/home").json()
    empty_stock = {"household": None, "several": False, "items": [], "total": 0}
    assert data["data"] == {
        "recipe_of_day": None, "favorites": {"items": [], "total": 0}, "recent": [],
        "stock_soon": empty_stock, "stock_below": empty_stock, "cellar_now": empty_stock, "cellar_rebuy": empty_stock,
        "stock_recipes": {**empty_stock, "ready": 0},
        "planning_menu": {"household": None, "several": False, "slots": data["data"]["planning_menu"]["slots"]},
    }
    assert all(slot["meal"] is None for slot in data["data"]["planning_menu"]["slots"])


def test_save_and_reset_layout(logged_client):
    tiles = [{"id": "recent", "width": "full", "content": "6"}, {"id": "add_recipe", "width": "half", "content": ""}]
    assert logged_client.put("/api/me/tiles", json={"tiles": tiles}).json()["tiles"] == tiles
    assert logged_client.get("/api/home").json()["tiles"] == tiles
    # Un accueil vidé reste vide.
    assert logged_client.put("/api/me/tiles", json={"tiles": []}).json()["tiles"] == []
    assert logged_client.get("/api/home").json() == {"tiles": [], "data": {}}
    assert [t["id"] for t in logged_client.delete("/api/me/tiles").json()["tiles"]] == home.DEFAULT_LAYOUT


@pytest.mark.parametrize(
    "tiles",
    [
        [{"id": "weather", "width": "full"}],
        [{"id": "search", "width": "large"}],
        [{"id": "search", "width": "full", "content": "6"}],
        [{"id": "recent", "width": "full", "content": "5"}],
        [{"id": "recent", "width": "full"}],
        [{"id": "recent", "size": "wide"}],
        [{"id": "recent", "width": "full", "content": "3"}, {"id": "recent", "width": "half", "content": "6"}],
    ],
)
def test_invalid_layout(logged_client, tiles):
    assert logged_client.put("/api/me/tiles", json={"tiles": tiles}).status_code == 422


def test_tiles_of_disabled_module_are_hidden_but_kept(logged_client):
    logged_client.put("/api/me/tiles", json={"tiles": [{"id": "favorites", "width": "half", "content": "6"}]})
    logged_client.put("/api/me/modules/recipes", json={"enabled": False})
    logged_client.put("/api/me/modules/stock", json={"enabled": False})
    logged_client.put("/api/me/modules/cellar", json={"enabled": False})
    logged_client.put("/api/me/modules/planning", json={"enabled": False})
    assert logged_client.get("/api/me/tiles").json() == {"tiles": [], "catalog": [], "default": home.DEFAULT_LAYOUT}
    logged_client.put("/api/me/tiles", json={"tiles": []})
    logged_client.put("/api/me/modules/recipes", json={"enabled": True})
    assert logged_client.get("/api/me/tiles").json()["tiles"] == [{"id": "favorites", "width": "half", "content": "6"}]


def test_favorites_and_recent(logged_client):
    first = add(logged_client, "Gratin d'essai")
    second = add(logged_client, "Soupe d'essai")
    third = add(logged_client, "Cake d'essai")
    for recipe_id in (first, second, third):
        logged_client.patch(f"/api/recipes/{recipe_id}/me", json={"favorite": True})
    logged_client.patch(f"/api/recipes/{third}/me", json={"rating": 5})
    logged_client.post(f"/api/recipes/{first}/cooked", json={"date": (today() + timedelta(days=1)).isoformat()})
    logged_client.put("/api/me/tiles", json={"tiles": [{"id": "favorites", "width": "full", "content": "3"}, {"id": "recent", "width": "full", "content": "3"}]})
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
    user = add_user(conn, "anne", "Anne")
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
    alice = add_user(conn, "alice", "Alice")
    bob = add_user(conn, "bob", "Bob")
    for n in range(10):
        recipes.save_recipe(conn, alice, {"title": f"Essai {n}", "servings": 2})
    day = date(2026, 12, 4)
    assert home.home(conn, alice, day)["data"]["recipe_of_day"] == home.home(conn, bob, day)["data"]["recipe_of_day"]


def test_stock_tiles_need_the_stock_module(logged_client):
    ids = [t["id"] for t in logged_client.get("/api/me/tiles").json()["catalog"]]
    assert {"stock_soon", "stock_below", "scan_product"} <= set(ids)
    logged_client.put("/api/me/modules/stock", json={"enabled": False})
    data = logged_client.get("/api/me/tiles").json()
    assert not {t["id"] for t in data["catalog"]} & {"stock_soon", "stock_below", "scan_product"}
    assert [t["id"] for t in data["tiles"]] == [t for t in home.DEFAULT_LAYOUT if not t.startswith("stock_")]
    assert "stock_soon" not in logged_client.get("/api/home").json()["data"]


def test_stock_tiles_content(conn):
    """Foyer affiché, tri, nombre limité par la taille ; lecture seule. Produits inventés."""
    from app import households, stock

    alix = add_user(conn, "alix", "Alix")
    basile = add_user(conn, "basile", "Basile")
    hid = households.create(conn, alix, "Chez nous")
    day = date(2026, 12, 4)
    plus = lambda n: (day + timedelta(days=n)).isoformat()  # noqa: E731
    new = lambda name, lots=(), **f: stock.create_product(conn, alix, hid, {"name": name, **f}, list(lots))  # noqa: E731
    new("Yaourts", [{"quantity": 4, "use_by": plus(2)}])
    new("Jambon", [{"quantity": 1, "use_by": plus(-1)}])
    new("Biscuits", [{"quantity": 1, "best_before": plus(6)}])
    new("Riz", [{"quantity": 1, "best_before": plus(30)}])
    new("Lait", [{"quantity": 1}], unit="l", threshold=2)
    new("Café", [{"quantity": 100}], unit="g", threshold=500)
    new("Lessive", threshold=1)
    conn.execute("DELETE FROM stock_locations")  # la tuile n'en crée pas
    home.save_layout(conn, alix, [{"id": "stock_soon", "width": "full", "content": "3"}, {"id": "stock_below", "width": "half", "content": "6"}])
    data = home.home(conn, alix, day)["data"]
    soon, below = data["stock_soon"], data["stock_below"]
    assert soon["household"] == {"id": hid, "name": "Chez nous"} and soon["several"] is False
    assert [p["name"] for p in soon["items"]] == ["Jambon", "Yaourts", "Biscuits"] and soon["total"] == 3
    assert soon["items"][0]["expired"] is True
    # Du plus manquant au moins manquant : rien, un cinquième, la moitié.
    assert [p["name"] for p in below["items"]] == ["Lessive", "Café", "Lait"]
    lait = below["items"][2]
    assert (lait["quantity"], lait["threshold"], lait["unit"]) == (1, 2, "l")
    assert conn.execute("SELECT count(*) FROM stock_locations").fetchone()[0] == 0
    # Contenu « 6 » : six au plus.
    for n in range(8):
        new(f"Fromage {n}", [{"quantity": 1, "use_by": plus(1)}])
    home.save_layout(conn, alix, [{"id": "stock_soon", "width": "full", "content": "6"}])
    soon = home.home(conn, alix, day)["data"]["stock_soon"]
    assert len(soon["items"]) == 6 and soon["total"] == 11
    # Sans foyer : la tuile le dit, sans erreur.
    home.save_layout(conn, basile, [{"id": "stock_soon", "width": "half", "content": "3"}])
    assert home.home(conn, basile, day)["data"]["stock_soon"] == {"household": None, "several": False, "items": [], "total": 0}
    # Deux foyers : le nom du foyer affiché est donné.
    households.create(conn, alix, "Maison de vacances")
    assert home.home(conn, alix, day)["data"]["stock_soon"]["several"] is True



def test_every_tile_takes_both_widths(logged_client):
    # Comme dans Listo : moitié ou pleine largeur pour toutes les tuiles, recherche comprise.
    # (Les tuiles « Courses » demandent Listo : voir plus bas.)
    tiles = [{**home.default_tile(tile), "width": "half"} for tile, spec in home.TILES.items() if spec["module"] != "listo"]
    response = logged_client.put("/api/me/tiles", json={"tiles": tiles})
    assert response.status_code == 200 and response.json()["tiles"] == tiles


def test_old_sizes_converted(tmp_path):
    """Migration 0015 : petite → moitié, large → pleine largeur, grande → pleine largeur avec plus de contenu."""
    from app.db import list_migrations

    conn = connect(tmp_path / "t.sqlite3")
    old = tmp_path / "old-migrations"
    old.mkdir()
    for version, file in list_migrations():
        if version <= 14:
            (old / file.name).write_text(file.read_text(encoding="utf-8"), encoding="utf-8")
    migrate(conn, old)
    uid = add_user(conn, "alix", "Alix")
    old = [("search", "small"), ("recipe_of_day", "wide"), ("favorites", "large"), ("recent", "wide"), ("scan_product", "small"), ("add_recipe", "wide")]
    conn.executemany("INSERT INTO user_tiles (user_id, position, tile, size) VALUES (?, ?, ?, ?)", [(uid, n, t, s) for n, (t, s) in enumerate(old)])
    conn.execute("INSERT INTO user_home (user_id) VALUES (?)", (uid,))
    conn.execute("INSERT INTO user_tiles (user_id, position, tile, size) VALUES (?, 9, 'stock_soon', 'large')", (uid,))
    assert migrate(conn)[0] == 15
    rows = [tuple(r) for r in conn.execute("SELECT tile, width, content FROM user_tiles WHERE user_id = ? ORDER BY position", (uid,))]
    assert rows == [
        ("search", "half", ""), ("recipe_of_day", "full", "compact"), ("favorites", "full", "6"),
        ("recent", "full", "3"), ("scan_product", "half", ""), ("add_recipe", "full", ""), ("stock_soon", "full", "6"),
    ]


def test_stock_recipes_tile_needs_recipes_and_stock(logged_client, settings):
    conn = connect(settings.db_path)
    uid = conn.execute("SELECT id FROM users").fetchone()["id"]
    assert "stock_recipes" in [t["id"] for t in home.catalog(conn, uid)]
    users.set_module(conn, uid, "recipes", False)
    assert "stock_recipes" not in [t["id"] for t in home.catalog(conn, uid)]
    assert "stock_recipes" not in [t["id"] for t in home.layout(conn, uid)]
    # Placée à la main, elle garde sa place pendant que les recettes sont coupées.
    users.set_module(conn, uid, "recipes", True)
    home.save_layout(conn, uid, [home.default_tile("stock_soon"), home.default_tile("stock_recipes")])
    users.set_module(conn, uid, "recipes", False)
    home.save_layout(conn, uid, [home.default_tile("stock_soon")])
    users.set_module(conn, uid, "recipes", True)
    assert [t["id"] for t in home.layout(conn, uid)] == ["stock_soon", "stock_recipes"]
    conn.close()


LIST = "aaaaaaaa-1111-4111-8111-111111111111"


def test_shopping_tiles_need_listo(logged_client, settings):
    # Sans liaison avec Listo, ni dans le catalogue, ni affichées (mais gardées).
    assert not any(c["id"].startswith("shopping_") for c in logged_client.get("/api/me/tiles").json()["catalog"])
    tiles = [{"id": "shopping_1", "width": "half", "content": ""}, {"id": "shopping_2", "width": "full", "content": LIST}]
    assert logged_client.put("/api/me/tiles", json={"tiles": tiles}).json()["tiles"] == []
    conn = connect(settings.db_path)
    user_id = conn.execute("SELECT id FROM users").fetchone()["id"]
    conn.execute("INSERT INTO listo_connections (user_id, base_url, status) VALUES (?, 'https://listo.test', 'connected')", (user_id,))
    data = logged_client.get("/api/me/tiles").json()
    assert data["tiles"] == tiles
    assert [c["id"] for c in data["catalog"] if c["module"] == "listo"] == list(home.SHOPPING_TILES)
    # Le contenu se remplit dans le navigateur : rien dans les données de l'accueil.
    assert logged_client.get("/api/home").json() == {"tiles": tiles, "data": {}}
    conn.execute("UPDATE listo_connections SET status = 'lost' WHERE user_id = ?", (user_id,))
    assert logged_client.get("/api/me/tiles").json()["tiles"] == tiles


@pytest.mark.parametrize("content", ["3", "liste", LIST.upper(), LIST + "0"])
def test_shopping_tile_takes_a_list_id(logged_client, content):
    assert logged_client.put("/api/me/tiles", json={"tiles": [{"id": "shopping_1", "width": "half", "content": content}]}).status_code == 422
