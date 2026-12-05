"""Ranger les préparations restées dans le nom des ingrédients déjà enregistrés."""

from app.db import connect


def add(client, title, ingredients):
    response = client.post("/api/recipes", json={"title": title, "ingredients": ingredients})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def ingredients(client, recipe_id):
    return [(i["name"], i["note"]) for i in client.get(f"/api/recipes/{recipe_id}").json()["ingredients"]]


def test_preview_groups_by_recipe(logged_client):
    tart = add(logged_client, "Tarte d'essai", [
        {"quantity": 3, "name": "poireaux émincés"},
        {"quantity": 1, "name": "échalote ciselée", "note": "bio"},
        {"quantity": 100, "unit": "g", "name": "gruyère râpé"},
    ])
    add(logged_client, "Crêpes d'essai", [{"quantity": 250, "unit": "g", "name": "farine"}])
    data = logged_client.get("/api/admin/preparations").json()
    assert data["count"] == 2
    assert [r["id"] for r in data["recipes"]] == [tart]
    assert data["recipes"][0]["items"][0] | {"id": 0} == {"id": 0, "before": "poireaux émincés", "after": "poireaux", "preparation": "émincés", "note": ""}
    assert data["recipes"][0]["items"][1]["note"] == "bio"
    # Rien n'a changé tant qu'on n'applique pas.
    assert ingredients(logged_client, tart)[0] == ("poireaux émincés", "")


def test_apply_only_the_chosen_lines(logged_client):
    tart = add(logged_client, "Tarte d'essai", [
        {"name": "poireaux émincés"},
        {"name": "échalote ciselée", "note": "bio"},
        {"name": "beurre fondu"},
    ])
    items = logged_client.get("/api/admin/preparations").json()["recipes"][0]["items"]
    chosen = [items[0]["id"], items[1]["id"], 999999]
    response = logged_client.post("/api/admin/preparations", json={"ids": chosen})
    assert response.json() == {"changed": 2, "recipes": 1, "left": 1}
    assert ingredients(logged_client, tart) == [("poireaux", "émincés"), ("échalote", "ciselée, bio"), ("beurre fondu", "")]
    # Une seconde fois : déjà rangés, rien à refaire.
    assert logged_client.post("/api/admin/preparations", json={"ids": chosen}).json()["changed"] == 0


def test_admin_only(logged_client, settings):
    conn = connect(settings.db_path)
    try:
        conn.execute("UPDATE users SET is_admin = 0")
    finally:
        conn.close()
    assert logged_client.get("/api/admin/preparations").status_code == 403
    assert logged_client.post("/api/admin/preparations", json={"ids": [1]}).status_code == 403
