"""Planning des repas : cases du foyer, déplacement, échange, cuisiné, réglages. Données inventées."""

from datetime import date

import pytest

from app import households, planning, recipes, users
from app.db import connect, migrate
from app.planning import PlanningError
from tests.conftest import add_user

THURSDAY = date(2026, 12, 10)


@pytest.fixture
def home(tmp_path):
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    alix, basile, chloe = add_user(conn, "alix", "Alix"), add_user(conn, "basile", "Basile"), add_user(conn, "chloe", "Chloé")
    hid = households.create(conn, alix, "Maison")
    # Basile n'a accès ni au stock ni à la cave : il voit et modifie quand même le planning.
    households.request_join(conn, hid, basile)
    households.accept(conn, hid, alix, basile, {"stock": "none", "cellar": "none"})
    gratin = recipes.save_recipe(conn, alix, {"title": "Gratin dauphinois", "servings": 6})
    soup = recipes.save_recipe(conn, alix, {"title": "Soupe de potiron", "servings": 4})
    return conn, hid, alix, basile, chloe, gratin, soup


def code(action):
    with pytest.raises(PlanningError) as error:
        action()
    return error.value.code


def test_week_of_household_for_every_member(home):
    conn, hid, alix, basile, chloe, gratin, _ = home
    planning.add(conn, alix, hid, "2026-12-11", "dinner", recipe_id=gratin, servings=4)
    planning.add(conn, basile, hid, "2026-12-12", "lunch", label="Resto")
    view = planning.week(conn, basile, None, THURSDAY, THURSDAY)
    assert view["household"] == {"id": hid, "name": "Maison"}
    assert view["start"] == "2026-12-07" and view["days"][-1] == "2026-12-13"
    assert view["moments"] == ["lunch", "dinner"]
    first, second = view["meals"]
    assert first["recipe"]["title"] == "Gratin dauphinois" and first["servings"] == 4 and first["author"]["name"] == "Alix"
    assert second["recipe"] is None and second["label"] == "Resto"
    # Une personne hors du foyer ne voit rien et ne peut rien y ajouter.
    assert planning.week(conn, chloe, None, THURSDAY, THURSDAY)["household"] is None
    assert code(lambda: planning.week(conn, chloe, hid, THURSDAY, THURSDAY)) == "not_found"
    assert code(lambda: planning.add(conn, chloe, hid, "2026-12-11", "lunch", label="Pizza")) == "not_found"
    assert code(lambda: planning.meal(conn, first["id"], chloe)) == "not_found"


def test_add_rules(home):
    conn, hid, alix, _, _, gratin, _ = home
    planning.add(conn, alix, hid, "2026-12-11", "dinner", recipe_id=gratin)
    assert code(lambda: planning.add(conn, alix, hid, "2026-12-11", "dinner", label="Pizza")) == "slot_taken"
    assert code(lambda: planning.add(conn, alix, hid, "2026-12-11", "lunch")) == "label_invalid"
    assert code(lambda: planning.add(conn, alix, hid, "2026-13-11", "lunch", label="x")) == "date_invalid"
    assert code(lambda: planning.add(conn, alix, hid, "2026-12-11", "brunch", label="x")) == "moment_invalid"
    assert code(lambda: planning.add(conn, alix, hid, "2026-12-11", "lunch", recipe_id=999)) == "recipe_not_found"
    assert code(lambda: planning.add(conn, alix, hid, "2026-12-11", "lunch", label="x" * 101)) == "label_invalid"
    assert code(lambda: planning.add(conn, alix, hid, "2026-12-11", "lunch", label="x", servings=0)) == "servings_invalid"
    # Une recette demande le module Recettes.
    basile = add_user(conn, "dora", "Dora")
    households.request_join(conn, hid, basile)
    households.accept(conn, hid, alix, basile, {"stock": "none", "cellar": "none"})
    users.set_allowed(conn, basile, "recipes", False)
    assert code(lambda: planning.add(conn, basile, hid, "2026-12-12", "lunch", recipe_id=gratin)) == "module_forbidden"
    assert planning.add(conn, basile, hid, "2026-12-12", "lunch", label="  Pique-nique ")["label"] == "Pique-nique"


def test_update(home):
    conn, hid, alix, basile, _, gratin, _ = home
    meal = planning.add(conn, alix, hid, "2026-12-11", "dinner", recipe_id=gratin)
    assert planning.update(conn, meal["id"], basile, {"servings": 3})["servings"] == 3
    assert code(lambda: planning.update(conn, meal["id"], basile, {"label": "Autre"})) == "label_invalid"
    free = planning.add(conn, alix, hid, "2026-12-12", "lunch", label="Resto")
    assert planning.update(conn, free["id"], alix, {"label": "Chez des amis"})["label"] == "Chez des amis"
    assert code(lambda: planning.update(conn, free["id"], alix, {"label": " "})) == "label_invalid"


def test_move_and_swap(home):
    conn, hid, alix, basile, _, gratin, soup = home
    a = planning.add(conn, alix, hid, "2026-12-11", "dinner", recipe_id=gratin)
    b = planning.add(conn, alix, hid, "2026-12-12", "lunch", recipe_id=soup)
    moved = planning.move(conn, a["id"], basile, "2026-12-13", "dinner")
    assert (moved["meal"]["day"], moved["meal"]["moment"]) == ("2026-12-13", "dinner") and moved["swapped"] is None
    swapped = planning.move(conn, a["id"], basile, "2026-12-12", "lunch")
    assert (swapped["meal"]["day"], swapped["meal"]["moment"]) == ("2026-12-12", "lunch")
    assert swapped["swapped"]["id"] == b["id"] and (swapped["swapped"]["day"], swapped["swapped"]["moment"]) == ("2026-12-13", "dinner")
    assert planning.move(conn, a["id"], alix, "2026-12-12", "lunch")["swapped"] is None
    planning.remove(conn, a["id"], basile)
    assert code(lambda: planning.meal(conn, a["id"], alix)) == "not_found"


def test_cooked_from_planning_adds_history(home):
    conn, hid, alix, _, _, gratin, _ = home
    meal = planning.add(conn, alix, hid, "2026-12-10", "dinner", recipe_id=gratin)
    done = planning.mark_cooked(conn, meal["id"], alix, "2026-12-10")
    assert done["cooked_on"] == "2026-12-10"
    assert [c["date"] for c in recipes.personal(conn, alix, gratin)["cooked"]] == ["2026-12-10"]
    # Deux fois : rien de plus.
    planning.mark_cooked(conn, meal["id"], alix, "2026-12-10")
    assert len(recipes.personal(conn, alix, gratin)["cooked"]) == 1
    undone = planning.unmark_cooked(conn, meal["id"], alix)
    assert undone["cooked_on"] is None and recipes.personal(conn, alix, gratin)["cooked"] == []
    # Un repas libre se marque aussi, sans historique.
    free = planning.add(conn, alix, hid, "2026-12-10", "lunch", label="Restes")
    assert planning.mark_cooked(conn, free["id"], alix, "2026-12-10")["cooked_on"] == "2026-12-10"


def test_recipe_cooked_marks_the_planned_meal(home):
    conn, hid, alix, _, _, gratin, soup = home
    lunch = planning.add(conn, alix, hid, "2026-12-10", "lunch", recipe_id=gratin)
    dinner = planning.add(conn, alix, hid, "2026-12-10", "dinner", recipe_id=gratin)
    other = planning.add(conn, alix, hid, "2026-12-11", "dinner", recipe_id=soup)
    entry = recipes.add_cooked(conn, alix, gratin, "2026-12-10")
    assert planning.recipe_cooked(conn, alix, gratin, "2026-12-10", entry) == [lunch["id"]]
    assert planning.meal(conn, dinner["id"], alix)["cooked_on"] is None
    assert planning.meal(conn, other["id"], alix)["cooked_on"] is None
    # L'entrée retirée de l'historique (annuler) : le repas redevient prévu.
    recipes.delete_cooked(conn, alix, gratin, entry)
    assert planning.meal(conn, lunch["id"], alix)["cooked_on"] is None
    # Planning désactivé par la personne : rien n'est marqué.
    users.set_module(conn, alix, "planning", False)
    entry = recipes.add_cooked(conn, alix, gratin, "2026-12-10")
    assert planning.recipe_cooked(conn, alix, gratin, "2026-12-10", entry) == []


def test_deleted_recipe_keeps_its_title(home):
    conn, hid, alix, _, _, gratin, _ = home
    meal = planning.add(conn, alix, hid, "2026-12-09", "dinner", recipe_id=gratin)
    planning.mark_cooked(conn, meal["id"], alix, "2026-12-09")
    recipes.delete_recipe(conn, gratin)
    kept = planning.meal(conn, meal["id"], alix)
    assert kept["recipe"] is None and kept["label"] == "Gratin dauphinois" and kept["cooked_on"] == "2026-12-09"


def test_settings_and_upcoming(home):
    conn, hid, alix, basile, _, gratin, _ = home
    assert planning.settings(conn, alix) == {"moments": ["lunch", "dinner"]}
    assert planning.update_settings(conn, alix, ["dinner", "breakfast", "snack"]) == {"moments": ["breakfast", "snack", "dinner"]}
    assert code(lambda: planning.update_settings(conn, alix, [])) == "moments_invalid"
    assert code(lambda: planning.update_settings(conn, alix, ["brunch"])) == "moments_invalid"
    # Basile garde ses propres moments.
    assert planning.moments(conn, basile) == ["lunch", "dinner"]
    planning.add(conn, alix, hid, "2026-12-11", "dinner", recipe_id=gratin)
    tile = planning.upcoming(conn, alix, THURSDAY)
    assert [(s["day"], s["moment"]) for s in tile["slots"]] == [
        ("2026-12-10", "breakfast"), ("2026-12-10", "snack"), ("2026-12-10", "dinner"),
        ("2026-12-11", "breakfast"), ("2026-12-11", "snack"), ("2026-12-11", "dinner"),
    ]
    assert tile["slots"][-1]["meal"]["recipe"]["title"] == "Gratin dauphinois"


def test_household_choice_is_remembered(home):
    conn, hid, alix, _, _, _, _ = home
    other = households.create(conn, alix, "Chalet")
    assert planning.week(conn, alix, other, THURSDAY, THURSDAY)["household"]["name"] == "Chalet"
    assert planning.week(conn, alix, None, THURSDAY, THURSDAY)["household"]["id"] == other
    assert planning.current_household(conn, alix, hid) == hid


def test_ideas(home):
    conn, _, alix, _, _, gratin, soup = home
    recipes.update_personal(conn, alix, gratin, {"favorite": True})
    recipes.update_personal(conn, alix, soup, {"favorite": True})
    recipes.add_cooked(conn, alix, soup, "2026-12-01")
    found = planning.ideas(conn, alix, THURSDAY)
    # La soupe, faite il y a 9 jours, n'est pas « oubliée ».
    assert [r["title"] for r in found["favorites"]] == ["Gratin dauphinois"]
    assert found["stock"] is not None
    users.set_module(conn, alix, "stock", False)
    assert planning.ideas(conn, alix, THURSDAY)["stock"] is None
    users.set_module(conn, alix, "recipes", False)
    assert planning.ideas(conn, alix, THURSDAY) == {"stock": None, "season": None, "favorites": None}


# --- API


def make_household(client, name="Maison"):
    return client.post("/api/households", json={"name": name}).json()["id"]


def test_api_flow(logged_client):
    client = logged_client
    hid = make_household(client)
    recipe = client.post("/api/recipes", json={"title": "Tarte fine", "servings": 4}).json()["id"]
    week = client.get("/api/planning", params={"day": "2026-12-10"}).json()
    assert week["household"]["id"] == hid and week["start"] == "2026-12-07" and week["recipes"] is True
    meal = client.post("/api/planning/meals", json={"household_id": hid, "day": "2026-12-10", "moment": "dinner", "recipe_id": recipe, "servings": 2})
    assert meal.status_code == 201
    meal_id = meal.json()["id"]
    taken = client.post("/api/planning/meals", json={"household_id": hid, "day": "2026-12-10", "moment": "dinner", "label": "Pizza"})
    assert taken.status_code == 409 and taken.json()["detail"]["code"] == "slot_taken"
    assert client.patch(f"/api/planning/meals/{meal_id}", json={"servings": 5}).json()["servings"] == 5
    moved = client.post(f"/api/planning/meals/{meal_id}/move", json={"day": "2026-12-11", "moment": "lunch"}).json()
    assert moved["meal"]["day"] == "2026-12-11"
    # Fin du mode cuisine : la recette notée cuisinée le 11 marque le repas.
    client.post(f"/api/recipes/{recipe}/cooked", json={"date": "2026-12-11"})
    assert client.get(f"/api/planning/meals/{meal_id}").json()["cooked_on"] == "2026-12-11"
    assert client.delete(f"/api/planning/meals/{meal_id}/cooked").json()["cooked_on"] is None
    assert client.get(f"/api/recipes/{recipe}").json()["me"]["cooked"] == []
    assert client.post(f"/api/planning/meals/{meal_id}/cooked", json={"day": "2026-12-11"}).json()["cooked_on"] == "2026-12-11"
    assert client.put("/api/planning/settings", json={"moments": ["breakfast", "dinner"]}).json() == {"moments": ["breakfast", "dinner"]}
    assert client.put("/api/planning/settings", json={"moments": ["brunch"]}).status_code == 422
    assert client.get("/api/planning/ideas").status_code == 200
    assert client.delete(f"/api/planning/meals/{meal_id}").status_code == 204
    assert client.get(f"/api/planning/meals/{meal_id}").status_code == 404


def test_api_home_tile(logged_client):
    client = logged_client
    hid = make_household(client)
    today = date.today().isoformat()
    client.post("/api/planning/meals", json={"household_id": hid, "day": today, "moment": "dinner", "label": "Raclette"})
    home = client.get("/api/home", params={"day": today}).json()
    assert "planning_menu" in [t["id"] for t in home["tiles"]]
    slots = home["data"]["planning_menu"]["slots"]
    assert any(s["meal"] and s["meal"]["label"] == "Raclette" for s in slots)


def test_week_kcal_follows_nutrition_setting(logged_client):
    """Calories prévues : seulement avec « Afficher la nutrition » ; par personne comme la
    fiche de la recette, en tout selon les personnes du repas ; rien pour un repas libre."""
    client = logged_client
    hid = make_household(client)
    site = client.post("/api/recipes", json={
        "title": "Velouté d'essai", "servings": 4, "nutrition": {"kcal": 190},
        "provenance": {"source": "https://recettes.example/veloute", "fields": {"nutrition": {"method": "page", "confidence": "high"}}},
    }).json()["id"]
    computed = client.post("/api/recipes", json={"title": "Beurre d'essai", "servings": 2, "ingredients": [
        {"quantity": 100, "unit": "g", "name": "beurre"}, {"quantity": 1, "unit": "", "name": "épice introuvable xyz"},
    ]}).json()["id"]
    empty = client.post("/api/recipes", json={"title": "Sans ingrédient", "servings": 4}).json()["id"]
    plan = [("2026-12-10", "lunch", {"recipe_id": site, "servings": 3}), ("2026-12-10", "dinner", {"recipe_id": computed}),
            ("2026-12-11", "lunch", {"label": "Restes"}), ("2026-12-11", "dinner", {"recipe_id": empty})]
    for day, moment, what in plan:
        assert client.post("/api/planning/meals", json={"household_id": hid, "day": day, "moment": moment, **what}).status_code == 201
    week = client.get("/api/planning", params={"day": "2026-12-10"}).json()
    assert week["nutrition"] is False and all("kcal" not in meal for meal in week["meals"])
    client.patch("/api/me/settings", json={"show_nutrition": True})
    week = client.get("/api/planning", params={"day": "2026-12-10"}).json()
    assert week["nutrition"] is True
    kcal = {(m["day"], m["moment"]): m["kcal"] for m in week["meals"]}
    assert kcal[("2026-12-10", "lunch")] == {"per_person": 190, "total": 570, "partial": False}
    butter = client.get(f"/api/recipes/{computed}/nutrition").json()
    assert kcal[("2026-12-10", "dinner")] == {
        "per_person": round(butter["per_serving"]["kcal"], 1), "total": round(butter["per_serving"]["kcal"] * 2, 1), "partial": True,
    }
    assert kcal[("2026-12-11", "lunch")] is None
    assert kcal[("2026-12-11", "dinner")] == {"per_person": None, "total": None, "partial": False}
    # Sans le module Recettes, pas de calories.
    client.put("/api/me/modules/recipes", json={"enabled": False})
    assert client.get("/api/planning", params={"day": "2026-12-10"}).json()["nutrition"] is False
