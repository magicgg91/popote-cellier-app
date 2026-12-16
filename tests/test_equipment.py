"""Équipement d'une recette et de la cuisine d'un foyer : enregistrement, filtres,
déduction à l'import, export et restauration. Jeux d'essai inventés."""

from app import equipment, importer
from tests.test_recipes import TART


def create(client, **changes):
    response = client.post("/api/recipes", json={**TART, **changes})
    assert response.status_code == 201, response.text
    return response.json()


def titles(client, **params):
    return sorted(r["title"] for r in client.get("/api/recipes", params=params).json()["items"])


def household(client) -> int:
    response = client.post("/api/households", json={"name": "Maison d'essai"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_clean_keeps_known_keys_in_order():
    assert equipment.clean(["microwave", "oven", "spoon", "oven", 3]) == ["oven", "microwave"]
    assert equipment.clean(None) == []


def test_guess_from_steps():
    steps = [
        "Préchauffez le four à 180 °C.",
        "Faites revenir les oignons dans une poêle.",
        "Mixez la soupe au mixeur plongeant.",
        "Réchauffez 1 min au micro-ondes.",
    ]
    assert equipment.guess(steps) == ["oven", "hob", "microwave", "blender"]
    assert equipment.guess(["Mélangez la farine et les œufs.", "Laissez reposer."]) == []
    assert equipment.guess(["Mettre 5 sec/vitesse 5 dans le Thermomix."]) == ["cooker_robot"]
    assert equipment.guess(["Faites cuire 10 min à l'autocuiseur, puis grillez à la plancha."]) == ["pressure_cooker", "grill"]
    assert equipment.guess(["Cuire 12 min dans l'air fryer."]) == ["air_fryer"]
    assert equipment.guess(["Pétrir au crochet du robot pâtissier."]) == ["stand_mixer"]
    # « four » au sens du nombre anglais n'est pas un four.
    assert equipment.guess(["Add four eggs and stir."]) == []


def test_recipe_saves_and_returns_equipment(logged_client):
    recipe = create(logged_client, equipment=["microwave", "oven", "oven"])
    assert recipe["equipment"] == ["oven", "microwave"]
    listed = logged_client.get("/api/recipes").json()["items"][0]
    assert listed["equipment"] == ["oven", "microwave"]
    updated = logged_client.put(f"/api/recipes/{recipe['id']}", json={**TART, "equipment": []}).json()
    assert updated["equipment"] == []


def test_unknown_equipment_refused(logged_client):
    response = logged_client.post("/api/recipes", json={**TART, "equipment": ["spoon"]})
    assert response.status_code == 422


def test_filter_with_and_without(logged_client):
    create(logged_client, title="Gratin", equipment=["oven", "hob"])
    create(logged_client, title="Soupe", equipment=["hob", "blender"])
    create(logged_client, title="Salade", equipment=[])
    assert titles(logged_client, **{"with": "hob"}) == ["Gratin", "Soupe"]
    assert titles(logged_client, **{"with": "hob,blender"}) == ["Soupe"]
    assert titles(logged_client, without="oven") == ["Salade", "Soupe"]
    assert titles(logged_client, **{"with": "hob", "without": "blender"}) == ["Gratin"]
    # Une clé inconnue est ignorée.
    assert titles(logged_client, **{"with": "spoon"}) == ["Gratin", "Salade", "Soupe"]
    meta = logged_client.get("/api/recipes/meta").json()
    assert meta["equipment"] == list(equipment.KEYS)
    assert meta["equipment_counts"] == {"oven": 1, "hob": 2, "blender": 1}


def test_can_make_with_household_equipment(logged_client):
    create(logged_client, title="Gratin", equipment=["oven", "hob"])
    create(logged_client, title="Risotto", equipment=["cooker_robot"])
    create(logged_client, title="Salade", equipment=[])
    home = household(logged_client)
    # Rien de déclaré : le filtre n'écarte rien, et l'interface ne le propose pas.
    assert logged_client.get(f"/api/households/{home}").json()["equipment"] is None
    assert logged_client.get("/api/recipes/meta").json()["my_equipment"] is None
    assert titles(logged_client, can_make="true") == ["Gratin", "Risotto", "Salade"]

    response = logged_client.put(f"/api/households/{home}/equipment", json={"equipment": ["hob", "oven"]})
    assert response.status_code == 200
    assert response.json()["equipment"] == ["oven", "hob"]
    assert logged_client.get("/api/recipes/meta").json()["my_equipment"] == ["oven", "hob"]
    assert titles(logged_client, can_make="true") == ["Gratin", "Salade"]

    # Une cuisine sans rien : seules les recettes sans équipement restent.
    logged_client.put(f"/api/households/{home}/equipment", json={"equipment": []})
    assert titles(logged_client, can_make="true") == ["Salade"]
    # Revenir à « rien de déclaré ».
    logged_client.put(f"/api/households/{home}/equipment", json={"equipment": None})
    assert titles(logged_client, can_make="true") == ["Gratin", "Risotto", "Salade"]
    assert logged_client.put(f"/api/households/{home}/equipment", json={"equipment": ["spoon"]}).status_code == 422


def test_mine_joins_declared_households(tmp_path):
    from app import households
    from app.db import connect, migrate
    from tests.conftest import add_user

    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    alix, basile = add_user(conn, "alix", "Alix"), add_user(conn, "basile", "Basile")
    first = households.create(conn, alix, "Maison A")
    second = households.create(conn, basile, "Maison B")
    households.request_join(conn, second, alix)
    households.accept(conn, second, basile, alix, households.FULL_ACCESS)
    assert equipment.mine(conn, alix) is None
    households.set_equipment(conn, first, alix, ["oven"])
    households.set_equipment(conn, second, basile, ["microwave", "oven"])
    assert equipment.mine(conn, alix) == ["oven", "microwave"]
    assert equipment.mine(conn, basile) == ["oven", "microwave"]
    # Seuls ceux qui gèrent le foyer changent son équipement.
    try:
        households.set_equipment(conn, second, alix, [])
    except households.HouseholdError as error:
        assert error.code == "manager_only"
    else:  # pragma: no cover
        raise AssertionError("refus attendu")


def test_import_guesses_equipment():
    page = """<html><head><script type="application/ld+json">{
      "@type": "Recipe", "name": "Gratin d'essai", "recipeYield": "4",
      "recipeIngredient": ["500 g de pommes de terre"],
      "recipeInstructions": ["Préchauffez le four à 200 °C.", "Enfournez 40 min."]
    }</script></head><body></body></html>"""
    draft = importer.from_html(page, "https://exemple.test/gratin")
    assert draft["equipment"] == ["oven"]
    assert draft["provenance"]["equipment"] == {"method": "derived", "confidence": "low"}
    text = importer.from_text("Soupe d'essai\n\nIngrédients\n2 poireaux\n\nPréparation\nMixez le tout au blender.")
    assert text["equipment"] == ["blender"]
    plain = importer.from_text("Salade d'essai\n\nIngrédients\n1 salade\n\nPréparation\nLavez et servez la salade.")
    assert plain["equipment"] == []
    assert "equipment" not in plain["provenance"]


def test_provenance_of_equipment_dropped_when_changed(logged_client):
    recipe = create(
        logged_client,
        equipment=["oven"],
        provenance={"source": "https://exemple.test/tarte", "fields": {"equipment": {"method": "derived", "confidence": "low"}}},
    )
    assert recipe["provenance"]["equipment"]["method"] == "derived"
    updated = logged_client.put(f"/api/recipes/{recipe['id']}", json={**TART, "equipment": ["oven", "hob"]}).json()
    assert "equipment" not in updated["provenance"]


def test_export_and_restore_keep_equipment(logged_client):
    from app import export, restore
    from app.db import connect

    create(logged_client, title="Gratin", equipment=["oven"])
    home = household(logged_client)
    logged_client.put(f"/api/households/{home}/equipment", json={"equipment": ["oven", "grill"]})
    conn = connect(logged_client.app.state.settings.db_path)
    recipes = export._recipes(conn)
    assert recipes[0]["equipment"] == ["oven"]
    homes = [h for h in export.households.export(conn, 0, True) if h["id"] == home]
    assert homes[0]["equipment"] == ["oven", "grill"]
    assert "recipe_equipment" in restore.REPLACED
