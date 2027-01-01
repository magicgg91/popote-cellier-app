"""Recettes : API, recherche, données propres à chaque personne, photos.
Jeux d'essai inventés."""

import io
from datetime import UTC, datetime, timedelta

import pytest
from PIL import Image

from app import photos, recipes
from app.db import connect, migrate
from tests.conftest import add_user

TART = {
    "title": "Tarte d'essai aux légumes",
    "category": "main",
    "servings": 6,
    "prep_minutes": 20,
    "cook_minutes": 45,
    "rest_minutes": None,
    "source": "",
    "tags": ["Végétarien", " rapide ", "végétarien"],
    "ingredients": [
        {"group": "Pour la pâte", "quantity": 200, "unit": "grammes", "name": "farine"},
        {"group": "Pour la pâte", "quantity": 1, "unit": "pincée", "name": "sel"},
        {"group": "Pour la garniture", "quantity": 2, "quantity_max": 3, "unit": "", "name": "Courgettes", "note": "en rondelles"},
        {"group": "", "quantity": None, "quantity_max": 4, "unit": "", "name": "poivre"},
    ],
    "steps": [{"text": "Préparer la pâte."}, {"text": "Cuire.", "timer_minutes": 45}],
}


def jpeg(width=64, height=48, color=(200, 120, 60)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buffer, "JPEG")
    return buffer.getvalue()


def create(client, **changes):
    response = client.post("/api/recipes", json={**TART, **changes})
    assert response.status_code == 201, response.text
    return response.json()


def test_recipes_require_login(client):
    assert client.get("/api/recipes").status_code == 401


def test_create_and_read(logged_client):
    recipe = create(logged_client)
    assert recipe["title"] == "Tarte d'essai aux légumes"
    assert recipe["tags"] == ["rapide", "Végétarien"]
    assert recipe["author"] == "Camille"
    ingredients = recipe["ingredients"]
    assert [i["unit"] for i in ingredients] == ["g", "pinch", "", ""]
    assert ingredients[2] == {"group": "Pour la garniture", "quantity": 2, "quantity_max": 3, "unit": "", "name": "Courgettes", "note": "en rondelles"}
    assert ingredients[3]["quantity_max"] is None  # pas de maximum sans minimum
    assert [s["timer_minutes"] for s in recipe["steps"]] == [None, 45]
    assert recipe["me"] == {"favorite": False, "rating": None, "comment": "", "cooked": []}
    read = logged_client.get(f"/api/recipes/{recipe['id']}").json()
    assert read.pop("season")["month"] in range(1, 13)
    assert read == recipe


def test_validation(logged_client):
    assert logged_client.post("/api/recipes", json={**TART, "title": "  "}).status_code == 422
    assert logged_client.post("/api/recipes", json={**TART, "servings": 0}).status_code == 422
    assert logged_client.post("/api/recipes", json={**TART, "category": "brunch"}).status_code == 422
    assert logged_client.post("/api/recipes", json={**TART, "unknown": 1}).status_code == 422
    assert logged_client.post("/api/recipes", json={**TART, "photo_id": "0" * 32}).status_code == 422
    assert logged_client.post("/api/recipes", json={**TART, "parent_id": 999}).status_code == 422
    assert logged_client.get("/api/recipes/999").status_code == 404


def test_update_replaces_everything(logged_client):
    recipe = create(logged_client)
    changed = {**TART, "title": "Tarte modifiée", "tags": [], "ingredients": TART["ingredients"][:1], "steps": []}
    response = logged_client.put(f"/api/recipes/{recipe['id']}", json=changed)
    assert response.status_code == 200
    data = response.json()
    assert (data["title"], data["tags"], len(data["ingredients"]), data["steps"]) == ("Tarte modifiée", [], 1, [])
    assert logged_client.put("/api/recipes/999", json=changed).status_code == 404


def test_versions(logged_client):
    original = create(logged_client)
    variant = create(logged_client, title="Tarte pour 2", servings=2, parent_id=original["id"])
    assert variant["parent"] == {"id": original["id"], "title": original["title"]}
    assert logged_client.get(f"/api/recipes/{original['id']}").json()["versions"] == [{"id": variant["id"], "title": "Tarte pour 2"}]
    # Supprimer l'original garde la variante.
    assert logged_client.delete(f"/api/recipes/{original['id']}").status_code == 204
    assert logged_client.get(f"/api/recipes/{variant['id']}").json()["parent"] is None


def test_list_search_and_filters(logged_client):
    tart = create(logged_client)
    soup = create(
        logged_client,
        title="Soupe d'essai",
        category="starter",
        tags=["Hiver"],
        ingredients=[{"name": "Pommes de terre"}, {"name": "Œufs"}],
    )
    create(logged_client, title="Crème brûlée d'essai", category="dessert", tags=[], ingredients=[])

    def titles(**params):
        return [r["title"] for r in logged_client.get("/api/recipes", params=params).json()["items"]]

    assert titles() == ["Crème brûlée d'essai", "Soupe d'essai", "Tarte d'essai aux légumes"]
    assert titles(q="creme BRULEE") == ["Crème brûlée d'essai"]
    assert titles(q="oeufs") == ["Soupe d'essai"]  # ingrédient, sans accents
    assert titles(q="vegetarien") == ["Tarte d'essai aux légumes"]  # étiquette
    assert titles(q="essai pommes") == ["Soupe d'essai"]  # tous les mots
    assert titles(q="100%") == []
    assert titles(category="starter") == ["Soupe d'essai"]
    assert titles(tag="hiver") == ["Soupe d'essai"]
    assert titles(sort="recent")[0] == "Crème brûlée d'essai"

    logged_client.patch(f"/api/recipes/{soup['id']}/me", json={"favorite": True, "rating": 4.5})
    logged_client.patch(f"/api/recipes/{tart['id']}/me", json={"rating": 2})
    assert titles(favorite=True) == ["Soupe d'essai"]
    assert titles(sort="rating") == ["Soupe d'essai", "Tarte d'essai aux légumes", "Crème brûlée d'essai"]

    listing = logged_client.get("/api/recipes", params={"q": "tarte"}).json()
    assert listing["total"] == 3
    item = listing["items"][0]
    assert item["total_minutes"] == 65 and item["rating"] == 2 and item["favorite"] is False
    assert logged_client.get("/api/recipes", params={"sort": "random"}).status_code == 422


def test_personal_data(logged_client):
    recipe_id = create(logged_client)["id"]
    url = f"/api/recipes/{recipe_id}/me"
    assert logged_client.patch(url, json={"favorite": True}).json()["favorite"] is True
    data = logged_client.patch(url, json={"rating": 3.5, "comment": "  Plus de sel.  "}).json()
    assert (data["favorite"], data["rating"], data["comment"]) == (True, 3.5, "Plus de sel.")
    assert logged_client.patch(url, json={"rating": 3.3}).status_code == 422
    assert logged_client.patch(url, json={"rating": 6}).status_code == 422
    assert logged_client.patch(url, json={"rating": None}).json()["rating"] is None
    assert logged_client.patch(url, json={"rating": 0}).json()["rating"] is None
    assert logged_client.patch("/api/recipes/999/me", json={"favorite": True}).status_code == 404


def test_cooked_history(logged_client):
    recipe_id = create(logged_client)["id"]
    url = f"/api/recipes/{recipe_id}/cooked"
    logged_client.post(url, json={"date": "2026-11-28"})
    data = logged_client.post(url, json={"date": "2026-12-02"}).json()
    assert [c["date"] for c in data["cooked"]] == ["2026-12-02", "2026-11-28"]
    later = (datetime.now(UTC) + timedelta(days=10)).date().isoformat()
    assert logged_client.post(url, json={"date": later}).status_code == 422
    assert logged_client.post(url, json={"date": "2026-02-30"}).status_code == 422
    entry = data["cooked"][0]["id"]
    assert [c["date"] for c in logged_client.delete(f"{url}/{entry}").json()["cooked"]] == ["2026-11-28"]
    assert logged_client.delete(f"{url}/{entry}").status_code == 404
    # Une date plus ancienne notée par erreur se retire de la liste, et « Annuler » la remet.
    older = logged_client.post(url, json={"date": "2026-10-03"}).json()["cooked"][-1]
    assert older["date"] == "2026-10-03"
    assert [c["date"] for c in logged_client.delete(f"{url}/{older['id']}").json()["cooked"]] == ["2026-11-28"]
    assert [c["date"] for c in logged_client.post(url, json={"date": "2026-10-03"}).json()["cooked"]] == ["2026-11-28", "2026-10-03"]


def test_parse_ingredients(logged_client):
    items = logged_client.post("/api/recipes/parse-ingredients", json={"text": "Pour la pâte :\n200 g de farine"}).json()["items"]
    assert items == [{"group": "Pour la pâte", "quantity": 200, "quantity_max": None, "unit": "g", "name": "farine", "note": ""}]


def test_meta(logged_client):
    create(logged_client)
    meta = logged_client.get("/api/recipes/meta").json()
    assert "dessert" in meta["categories"]
    assert meta["category_counts"] == {"main": 1}
    assert {"tag": "Végétarien", "count": 1} in meta["tags"]
    assert {"key": "tbsp", "family": "spoon", "factor": 3} in meta["units"]


def test_delete(logged_client):
    recipe_id = create(logged_client)["id"]
    assert logged_client.delete(f"/api/recipes/{recipe_id}").status_code == 204
    assert logged_client.get(f"/api/recipes/{recipe_id}").status_code == 404
    assert logged_client.delete(f"/api/recipes/{recipe_id}").status_code == 404


# --- Photos


def test_photo_upload_and_use(logged_client, settings):
    response = logged_client.post("/api/photos", content=jpeg(3000, 2000), headers={"Content-Type": "image/jpeg"})
    assert response.status_code == 201
    photo = response.json()
    assert (photo["width"], photo["height"]) == (1600, 1067)
    full = logged_client.get(f"/api/photos/{photo['id']}")
    assert full.status_code == 200 and full.headers["content-type"] == "image/jpeg"
    assert "immutable" in full.headers["cache-control"]
    thumb = Image.open(io.BytesIO(logged_client.get(f"/api/photos/{photo['id']}", params={"size": "thumb"}).content))
    assert max(thumb.size) == 480
    recipe = create(logged_client, photo_id=photo["id"], steps=[{"text": "Cuire.", "photo_id": photo["id"]}])
    assert recipe["photo_id"] == photo["id"] and recipe["steps"][0]["photo_id"] == photo["id"]


def test_photo_rejects_non_images(logged_client):
    assert logged_client.post("/api/photos", content=b"hello", headers={"Content-Type": "text/plain"}).status_code == 415
    assert logged_client.post("/api/photos", content=b"not an image", headers={"Content-Type": "image/png"}).status_code == 415
    assert logged_client.get("/api/photos/../../session.key").status_code == 404
    assert logged_client.get("/api/photos/" + "a" * 32).status_code == 404


def test_photo_strips_transparency_and_metadata(logged_client):
    buffer = io.BytesIO()
    Image.new("RGBA", (10, 10), (0, 0, 0, 0)).save(buffer, "PNG")
    photo = logged_client.post("/api/photos", content=buffer.getvalue(), headers={"Content-Type": "image/png"}).json()
    image = Image.open(io.BytesIO(logged_client.get(f"/api/photos/{photo['id']}").content))
    assert image.mode == "RGB" and image.getpixel((5, 5))[0] > 240
    assert not image.getexif()


@pytest.fixture
def conn(tmp_path):
    connection = connect(tmp_path / "test.sqlite3")
    migrate(connection)
    yield connection
    connection.close()


def test_garbage_collection(conn, tmp_path):
    user = add_user(conn, "anne", "Anne")
    used = photos.store(conn, tmp_path, jpeg(), user)["id"]
    orphan = photos.store(conn, tmp_path, jpeg(), user)["id"]
    fresh = photos.store(conn, tmp_path, jpeg(), user)
    conn.execute("UPDATE photos SET created_at = '2020-01-01T00:00:00Z' WHERE id IN (?, ?)", (used, orphan))
    recipes.save_recipe(conn, user, {"title": "Essai", "servings": 2, "photo_id": used})
    assert photos.collect_garbage(conn, tmp_path) == [orphan]
    assert not photos.file_path(tmp_path, orphan, "full").exists()
    assert photos.file_path(tmp_path, used, "thumb").exists()
    assert photos.exists(conn, fresh["id"])  # trop récente pour être supprimée


def test_personal_data_is_per_person(conn):
    alice = add_user(conn, "alice", "Alice")
    bob = add_user(conn, "bob", "Bob")
    recipe_id = recipes.save_recipe(conn, alice, {"title": "Essai", "servings": 2})
    recipes.update_personal(conn, alice, recipe_id, {"favorite": True, "rating": 5, "comment": "Top"})
    recipes.add_cooked(conn, alice, recipe_id, "2026-12-01")
    assert recipes.personal(conn, bob, recipe_id) == {"favorite": False, "rating": None, "comment": "", "cooked": []}
    assert recipes.list_recipes(conn, bob, favorite=True) == []
    assert len(recipes.list_recipes(conn, alice, favorite=True)) == 1


def test_only_author_or_admin_can_delete(conn):
    admin = add_user(conn, "alice", "Alice")  # premier compte
    author = add_user(conn, "bob", "Bob")
    other = add_user(conn, "carol", "Carol")
    recipe_id = recipes.save_recipe(conn, author, {"title": "Essai", "servings": 2})
    assert recipes.can_delete(conn, author, recipe_id)
    assert recipes.can_delete(conn, admin, recipe_id)
    assert not recipes.can_delete(conn, other, recipe_id)
