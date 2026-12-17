"""Nutrition des recettes : table Ciqual, poids, calcul, choix retenus, valeurs d'un site.
Jeux d'essai inventés ; les valeurs viennent de la table livrée avec l'application."""

import pytest

from app import importer, nutrition
from app.db import connect, migrate

ROAST = {
    "title": "Poulet d'essai au citron",
    "servings": 4,
    "ingredients": [
        {"quantity": 1, "unit": "", "name": "poulet"},
        {"quantity": 2, "unit": "", "name": "citrons"},
        {"quantity": 30, "unit": "g", "name": "beurre"},
        {"quantity": 4, "unit": "clove", "name": "ail"},
        {"quantity": None, "unit": "", "name": "sel"},
        {"quantity": 1, "unit": "", "name": "épice introuvable xyz"},
    ],
    "steps": [{"text": "Rôtir."}],
}


def food(code):
    return nutrition.foods()[code]


def create(client, **changes):
    response = client.post("/api/recipes", json={**ROAST, **changes})
    assert response.status_code == 201, response.text
    return response.json()


def test_table_is_bundled_and_complete():
    table = nutrition.foods()
    assert len(table) > 3000
    butter = food("16400")
    assert butter["name_fr"].startswith("Beurre")
    assert butter["name_en"].startswith("Butter")
    assert butter["kcal"] > 700 and butter["fat"] > 80
    # Toutes les correspondances usuelles pointent vers un aliment de la table.
    assert len(nutrition.common()) > 200


@pytest.mark.parametrize(
    ("text", "expected"),
    [("12,5", 12.5), ("traces", 0.0), ("< 0,5", 0.25), ("-", None), ("", None), ("abc", None)],
)
def test_table_values(text, expected):
    assert nutrition._number(text) == expected


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("Oignons", "20034"),
        ("gousses d'ail", "11000"),
        ("huile d'olive vierge extra", "17270"),
        ("farine de sarrasin", None),
        ("pommes de terre nouvelles", "4008"),
        ("fresh thyme", "11070"),
        ("ripe tomatoes", "20385"),
        ("Lemons", "13009"),
    ],
)
def test_guess(name, code):
    found, _ = nutrition._guess(nutrition.key(name))
    if code is None:
        # Pas l'ingrédient courant « farine » : la table a une farine de sarrasin.
        assert found["code"] != "9436" and "sarrasin" in found["name_fr"].lower()
    else:
        assert found["code"] == code


def test_guess_refuses_false_friends():
    # « lait d'amande » n'est ni du lait ni du chocolat au lait.
    found, _ = nutrition._guess(nutrition.key("lait d'amande"))
    assert found is None or "amande" in found["name_fr"].lower()


@pytest.mark.parametrize(
    ("quantity", "unit", "piece", "density", "grams"),
    [
        (1.5, "kg", None, 1, 1500),
        (20, "cl", None, 1, 200),
        (2, "tbsp", None, 0.92, 27.6),
        (2, "clove", None, 1, 10),
        (2, "clove", 7, 1, 14),
        (3, "", 120, 1, 360),
        (3, "", None, 1, None),
        (1, "barquette", None, 1, None),
    ],
)
def test_grams(quantity, unit, piece, density, grams):
    result = nutrition._grams(quantity, unit, piece, density)
    assert result == (pytest.approx(grams) if grams is not None else None)


def test_measure_in_name():
    assert nutrition._measure("sprigs of thyme", "") == ("thyme", "sprig")
    assert nutrition._measure("brins de thym", "") == ("thym", "sprig")
    assert nutrition._measure("noix de coco râpée", "") == ("noix de coco râpée", "")
    assert nutrition._measure("thym", "sprig") == ("thym", "sprig")


def test_recipe_calculation(logged_client):
    recipe = create(logged_client)
    result = logged_client.get(f"/api/recipes/{recipe['id']}/nutrition").json()
    assert result["servings"] == 4
    items = {item["name"]: item for item in result["items"]}
    # Le poulet entier : 1,5 kg dont 60 % mangés.
    assert items["poulet"]["grams"] == 1500 and items["poulet"]["eaten_grams"] == 900
    assert items["citrons"]["eaten_grams"] == pytest.approx(156)
    assert items["ail"]["food"]["code"] == "11000" and items["ail"]["grams"] == 20
    assert items["sel"]["status"] == "ignored"
    assert items["épice introuvable xyz"]["status"] == "unknown"
    assert (result["counted"], result["countable"]) == (4, 5)
    expected = 900 * food("36016")["kcal"] / 100 + 30 * food("16400")["kcal"] / 100
    assert result["total"]["kcal"] > expected
    assert result["per_serving"]["kcal"] == pytest.approx(result["total"]["kcal"] / 4)
    assert result["use"] == "computed" and result["site"] is None


def test_food_names_follow_language(logged_client):
    recipe = create(logged_client)
    logged_client.patch("/api/me/settings", json={"language": "en"})
    items = logged_client.get(f"/api/recipes/{recipe['id']}/nutrition").json()["items"]
    assert items[2]["food"]["name"].startswith("Butter")


def test_search(logged_client):
    found = logged_client.get("/api/nutrition/foods", params={"q": "ail"}).json()["items"]
    assert found[0]["code"] == "11000"
    assert all({"code", "name", "kcal"} <= set(item) for item in found)
    assert logged_client.get("/api/nutrition/foods", params={"q": ""}).json() == {"items": []}
    english = logged_client.get("/api/nutrition/foods", params={"q": "garlic"}).json()["items"]
    assert english[0]["code"] == "11000"


def test_link_is_shared_by_the_house(logged_client):
    first = create(logged_client)
    second = create(logged_client, title="Autre recette d'essai", ingredients=[{"quantity": 2, "unit": "", "name": "Épices introuvables xyz"}])
    unknown = next(i for i in logged_client.get(f"/api/recipes/{first['id']}/nutrition").json()["items"] if i["status"] == "unknown")
    after = logged_client.put(
        f"/api/recipes/{first['id']}/nutrition/link",
        json={"ingredient_id": unknown["ingredient_id"], "food_code": "11023", "piece_grams": 3},
    ).json()
    linked = next(i for i in after["items"] if i["ingredient_id"] == unknown["ingredient_id"])
    assert linked["chosen"] and linked["food"]["code"] == "11023" and linked["grams"] == 3
    assert after["counted"] == 5
    # Même ingrédient (au pluriel, avec une majuscule) dans une autre recette : même choix.
    other = logged_client.get(f"/api/recipes/{second['id']}/nutrition").json()["items"][0]
    assert other["food"]["code"] == "11023" and other["grams"] == 6

    # « Ne pas compter » : l'ingrédient sort du calcul sans manquer.
    ignored = logged_client.put(
        f"/api/recipes/{first['id']}/nutrition/link", json={"ingredient_id": unknown["ingredient_id"], "food_code": None}
    ).json()
    assert (ignored["counted"], ignored["countable"]) == (4, 4)
    # Oublier le choix : de nouveau deviné (donc introuvable).
    forgotten = logged_client.delete(f"/api/recipes/{first['id']}/nutrition/link/{unknown['ingredient_id']}").json()
    assert (forgotten["counted"], forgotten["countable"]) == (4, 5)


def test_link_validation(logged_client):
    recipe = create(logged_client)
    other = create(logged_client, title="Autre")
    ingredient = logged_client.get(f"/api/recipes/{recipe['id']}/nutrition").json()["items"][0]["ingredient_id"]
    url = f"/api/recipes/{recipe['id']}/nutrition/link"
    assert logged_client.put(url, json={"ingredient_id": ingredient, "food_code": "999999999"}).status_code == 422
    assert logged_client.put(url, json={"ingredient_id": ingredient, "food_code": "11000", "piece_grams": 0}).status_code == 422
    # Un ingrédient d'une autre recette.
    foreign = logged_client.get(f"/api/recipes/{other['id']}/nutrition").json()["items"][0]["ingredient_id"]
    assert logged_client.put(url, json={"ingredient_id": foreign, "food_code": "11000"}).status_code == 404
    assert logged_client.get("/api/recipes/99999/nutrition").status_code == 404


def test_requires_recipes_module(client):
    assert client.get("/api/nutrition/foods", params={"q": "ail"}).status_code == 401


SCHEMA_NUTRITION = {
    "@type": "NutritionInformation",
    "calories": "190 kcal",
    "proteinContent": "4,5 g",
    "carbohydrateContent": "12 g",
    "fatContent": "14 g",
    "saturatedFatContent": "9 g",
    "sodiumContent": "400 mg",
}


def test_from_schema():
    values = nutrition.from_schema(SCHEMA_NUTRITION, 4)
    assert values["kcal"] == 190 and values["protein"] == 4.5 and values["sugars"] is None
    assert values["salt"] == pytest.approx(1.0)
    assert nutrition.from_schema({"calories": "800 kJ"}, 2)["kcal"] == pytest.approx(191.2, abs=0.1)
    whole = nutrition.from_schema({"calories": "800 kcal", "servingSize": "pour toute la recette"}, 4)
    assert whole["kcal"] == 200
    assert nutrition.from_schema({"proteinContent": "4 g"}, 4) is None
    assert nutrition.from_schema("190 kcal", 4) is None
    assert nutrition.from_schema([SCHEMA_NUTRITION], 4)["kcal"] == 190


def test_import_keeps_site_values():
    page = """<html><head><script type="application/ld+json">{
        "@context": "https://schema.org", "@type": "Recipe", "name": "Velouté d'essai",
        "recipeYield": "4 personnes", "recipeIngredient": ["1 kg de potiron", "1 oignon"],
        "recipeInstructions": [{"@type": "HowToStep", "text": "Cuire et mixer."}],
        "nutrition": {"@type": "NutritionInformation", "calories": "190 kcal", "fatContent": "14 g"}
    }</script></head><body></body></html>"""
    draft = importer.from_html(page, "https://recettes.example/veloute")
    assert draft["nutrition"]["kcal"] == 190 and draft["nutrition"]["fat"] == 14
    assert draft["provenance"]["nutrition"] == {"method": "page", "confidence": "high"}


def test_site_values_and_choice(logged_client):
    recipe = create(
        logged_client,
        nutrition={"kcal": 190, "fat": 14, "salt": 1.0},
        provenance={"source": "https://recettes.example/veloute", "fields": {"nutrition": {"method": "page", "confidence": "high"}}},
    )
    url = f"/api/recipes/{recipe['id']}/nutrition"
    result = logged_client.get(url).json()
    assert result["use"] == "site"
    assert result["site"]["per_serving"]["kcal"] == 190 and result["site"]["per_serving"]["protein"] is None
    assert result["site"]["source"] == "https://recettes.example/veloute"
    assert logged_client.put(f"{url}/use", json={"computed": True}).json()["use"] == "computed"
    assert logged_client.put(f"{url}/use", json={"computed": False}).json()["use"] == "site"
    # Une recette sans valeurs du site : rien à choisir.
    plain = create(logged_client)
    assert logged_client.put(f"/api/recipes/{plain['id']}/nutrition/use", json={"computed": True}).status_code == 404
    # Les valeurs du site ne s'envoient qu'à la création : ignorées en modifiant une recette.
    update = {**ROAST, "nutrition": {"kcal": 1}}
    assert logged_client.put(f"/api/recipes/{plain['id']}", json=update).status_code == 200
    assert logged_client.get(f"/api/recipes/{plain['id']}/nutrition").json()["site"] is None
    # Modifier la recette garde la provenance des valeurs du site.
    edited = {**ROAST, "title": "Titre changé"}
    assert logged_client.put(f"/api/recipes/{recipe['id']}", json=edited).status_code == 200
    assert logged_client.get(url).json()["site"]["source"] == "https://recettes.example/veloute"


def test_setting_off_by_default(logged_client):
    me = logged_client.get("/api/me").json()
    assert me["settings"]["show_nutrition"] is False
    assert logged_client.patch("/api/me/settings", json={"show_nutrition": True}).status_code == 200
    assert logged_client.get("/api/me").json()["settings"]["show_nutrition"] is True


def test_export_and_restore(tmp_path):
    from app import export, restore

    conn = connect(tmp_path / "popote.sqlite3")
    migrate(conn)
    from tests.conftest import add_user

    user = add_user(conn, "camille")
    rid = conn.execute("INSERT INTO recipes (title, servings) VALUES ('Essai', 2)").lastrowid
    conn.execute("INSERT INTO recipe_ingredients (recipe_id, position, quantity, unit, name) VALUES (?, 0, 2, '', 'citrons')", (rid,))
    nutrition.save_site(conn, rid, {"kcal": 120, "fat": 3})
    nutrition.use_computed(conn, rid, True)
    nutrition.link(conn, user, "Citrons", "13067", 80)
    data = export.snapshot(conn, tmp_path, user, family=True)
    assert data["nutrition_links"][0]["ingredient_key"] == "citron"
    assert data["recipes"][0]["nutrition"]["kcal"] == 120 and data["recipes"][0]["nutrition"]["use_computed"] is True

    conn.execute("DELETE FROM nutrition_links")
    conn.execute("DELETE FROM recipe_nutrition")
    nutrition.restore_links(conn, data["nutrition_links"] + [{"ingredient_key": ""}, "abc", {"ingredient_key": "x", "piece_grams": -1}])
    nutrition.restore_recipe(conn, rid, data["recipes"][0]["nutrition"])
    assert nutrition.of_recipe(conn, rid, "fr")["items"][0]["food"]["code"] == "13067"
    row = conn.execute("SELECT kcal, use_computed FROM recipe_nutrition WHERE recipe_id = ?", (rid,)).fetchone()
    assert (row["kcal"], row["use_computed"]) == (120, 1)
    assert conn.execute("SELECT piece_grams FROM nutrition_links WHERE ingredient_key = 'x'").fetchone()["piece_grams"] is None
    assert restore.REPLACED.index("recipe_nutrition") < restore.REPLACED.index("recipe_ingredients")


def test_list_lightest_first(logged_client):
    """Liste des recettes : sans le réglage, ni calories ni tri « plus léger » ; avec, chaque
    recette porte ses calories par personne et `light` met les plus légères d'abord, les
    recettes sans calories comptées à la fin, par titre."""
    client = logged_client

    def add(title, **extra):
        return client.post("/api/recipes", json={"title": title, "servings": 4, **extra}).json()["id"]

    def site(kcal):
        return {"nutrition": {"kcal": kcal}, "provenance": {"source": "https://recettes.example/r", "fields": {"nutrition": {"method": "page", "confidence": "high"}}}}

    rich = add("Aligot d'essai", **site(780))
    light = add("Velouté d'essai", **site(190))
    add("Bouillon d'essai")
    add("Accras d'essai")
    middle = add("Zeste d'essai", **site(400))
    listed = client.get("/api/recipes", params={"sort": "light"}).json()
    assert listed["nutrition"] is False and "kcal" not in listed["items"][0]
    assert [r["title"] for r in listed["items"]][0] == "Accras d'essai"
    client.patch("/api/me/settings", json={"show_nutrition": True})
    listed = client.get("/api/recipes", params={"sort": "light"}).json()
    assert listed["nutrition"] is True
    assert [r["id"] for r in listed["items"][:3]] == [light, middle, rich]
    assert [r["title"] for r in listed["items"][3:]] == ["Accras d'essai", "Bouillon d'essai"]
    assert listed["items"][0]["kcal"] == {"per_person": 190, "partial": False}
    assert listed["items"][3]["kcal"] == {"per_person": None, "partial": False}
    by_title = client.get("/api/recipes").json()["items"]
    assert by_title[0]["title"] == "Accras d'essai" and by_title[-1]["kcal"]["per_person"] == 400
    assert client.get("/api/recipes", params={"sort": "bad"}).status_code == 422
