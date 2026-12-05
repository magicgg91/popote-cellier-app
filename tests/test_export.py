"""Export complet : archive ZIP avec export.json et les photos. Données inventées."""

import io
import json
import zipfile

from PIL import Image

from app import households, users
from app.db import connect
from tests.conftest import add_user


def jpeg(color=(30, 120, 60)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48), color).save(buffer, "JPEG")
    return buffer.getvalue()


def upload(client, color=(30, 120, 60)) -> str:
    response = client.post("/api/photos", content=jpeg(color), headers={"Content-Type": "image/jpeg"})
    assert response.status_code == 201
    return response.json()["id"]


def archive(response) -> tuple[dict, zipfile.ZipFile]:
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["cache-control"] == "no-store"
    files = zipfile.ZipFile(io.BytesIO(response.content))
    return json.loads(files.read("export.json")), files


def add_recipes(client) -> dict:
    cover, step_photo = upload(client), upload(client, (200, 40, 40))
    upload(client, (0, 0, 200))  # photo orpheline, jamais utilisée
    soup = client.post("/api/recipes", json={
        "title": "Soupe d'essai",
        "category": "starter",
        "servings": 3,
        "prep_minutes": 10,
        "photo_id": cover,
        "tags": ["hiver"],
        "ingredients": [{"group": "Bouillon", "quantity": 2, "unit": "l", "name": "eau"}, {"quantity": 1, "quantity_max": 2, "name": "navets", "note": "en dés"}],
        "steps": [{"text": "Chauffer l'eau.", "photo_id": step_photo, "timer_minutes": 5}, {"text": "Servir."}],
        "provenance": {"source": "https://cuisine.example/soupe", "fields": {"title": {"method": "page", "confidence": "high"}}},
    }).json()
    variant = client.post("/api/recipes", json={"title": "Soupe d'essai épicée", "parent_id": soup["id"]}).json()
    client.patch(f"/api/recipes/{soup['id']}/me", json={"favorite": True, "rating": 4.5, "comment": "Très bonne"})
    client.post(f"/api/recipes/{soup['id']}/cooked", json={"date": "2026-11-02"})
    return {"soup": soup, "variant": variant, "cover": cover, "step_photo": step_photo}


def test_export_contains_recipes_photos_and_my_data(logged_client):
    made = add_recipes(logged_client)
    response = logged_client.get("/api/export")
    assert response.headers["content-disposition"].startswith('attachment; filename="popote-export-')
    data, files = archive(response)

    assert (data["format"], data["version"], data["scope"]) == ("popote-cellier-export", 2, "me")
    assert data["exported_by"]["name"] == "Camille"
    assert data["exported_at"].endswith("Z")

    soup, variant = data["recipes"]
    assert soup["title"] == "Soupe d'essai" and soup["author"] == "Camille"
    assert soup["tags"] == ["hiver"]
    assert soup["ingredients"] == [
        {"group": "Bouillon", "quantity": 2.0, "quantity_max": None, "unit": "l", "name": "eau", "note": ""},
        {"group": "", "quantity": 1.0, "quantity_max": 2.0, "unit": "", "name": "navets", "note": "en dés"},
    ]
    assert soup["steps"][0] == {"text": "Chauffer l'eau.", "photo_id": made["step_photo"], "timer_minutes": 5}
    assert soup["provenance"]["title"]["source"] == "https://cuisine.example/soupe"
    assert variant["parent_id"] == soup["id"]

    # Seules les photos utilisées sont exportées, en pleine taille.
    assert sorted(p["id"] for p in data["photos"]) == sorted([made["cover"], made["step_photo"]])
    names = set(files.namelist())
    assert names == {"export.json", f"photos/{made['cover']}.jpg", f"photos/{made['step_photo']}.jpg"}
    with Image.open(io.BytesIO(files.read(f"photos/{made['cover']}.jpg"))) as image:
        assert image.format == "JPEG" and image.size == (64, 48)

    (me,) = data["users"]
    assert me["name"] == "Camille" and me["settings"]["theme"] == "auto"
    assert me["recipes"] == [{"recipe_id": soup["id"], "favorite": True, "rating": 4.5, "comment": "Très bonne"}]
    assert me["cooked"] == [{"recipe_id": soup["id"], "date": "2026-11-02"}]
    assert me["home_tiles"] == []


def test_export_home_tiles_once_customized(logged_client):
    logged_client.put("/api/me/tiles", json={"tiles": [{"id": "recent", "width": "full", "content": "6"}]})
    data, _ = archive(logged_client.get("/api/export"))
    assert data["users"][0]["home_tiles"] == [{"tile": "recent", "width": "full", "content": "6"}]


def test_empty_export(logged_client):
    data, files = archive(logged_client.get("/api/export"))
    assert data["recipes"] == [] and data["photos"] == []
    assert files.namelist() == ["export.json"]


def test_missing_photo_file_is_reported(logged_client, settings):
    made = add_recipes(logged_client)
    for file in (settings.data_dir / "photos").glob(f"{made['cover']}-*.jpg"):
        file.unlink()
    data, files = archive(logged_client.get("/api/export"))
    cover = next(p for p in data["photos"] if p["id"] == made["cover"])
    assert cover["file"] is None
    assert f"photos/{made['cover']}.jpg" not in files.namelist()


def test_family_export_for_admin(logged_client, settings):
    add_recipes(logged_client)
    conn = connect(settings.db_path)
    other = add_user(conn, "dominique", "Dominique")
    soup_id = conn.execute("SELECT id FROM recipes ORDER BY id LIMIT 1").fetchone()[0]
    conn.execute("INSERT INTO recipe_user (user_id, recipe_id, favorite) VALUES (?, ?, 1)", (other, soup_id))
    conn.close()

    mine, _ = archive(logged_client.get("/api/export"))
    assert [u["name"] for u in mine["users"]] == ["Camille"]

    response = logged_client.get("/api/export?scope=family")
    assert 'filename="popote-export-famille-' in response.headers["content-disposition"]
    family, _ = archive(response)
    assert family["scope"] == "family"
    assert [u["name"] for u in family["users"]] == ["Camille", "Dominique"]
    assert family["users"][1]["recipes"] == [{"recipe_id": soup_id, "favorite": True, "rating": None, "comment": ""}]


def test_family_export_refused_to_others(client, settings):
    # Un premier compte existe déjà : Camille n'est pas administratrice.
    conn = connect(settings.db_path)
    add_user(conn, "dominique", "Dominique")
    conn.close()
    client.get("/auth/login", follow_redirects=False)
    assert client.get("/api/me").json()["user"]["is_admin"] is False
    assert client.get("/api/export?scope=family").status_code == 403
    data, _ = archive(client.get("/api/export"))
    assert [u["name"] for u in data["users"]] == ["Camille"]


def test_export_requires_login(client):
    assert client.get("/api/export").status_code == 401
    assert client.get("/api/export?scope=autre").status_code in (401, 422)


def test_households_in_export(logged_client, settings):
    mine, _ = archive(logged_client.get("/api/export"))
    assert "households" not in mine
    home = logged_client.post("/api/households", json={"name": "Chez nous"}).json()
    conn = connect(settings.db_path)
    other = add_user(conn, "dominique", "Dominique")
    households.request_join(conn, home["id"], other)
    households.accept(conn, home["id"], home["members"][0]["id"], other, {"stock": "read", "cellar": "none"})
    conn.close()

    mine, _ = archive(logged_client.get("/api/export"))
    full = {"stock": "write", "cellar": "write", "cellar_types": None, "cellar_places": None}
    assert mine["households"] == [{"id": home["id"], "name": "Chez nous", "role": "owner", "access": full}]
    logged_client.post("/api/stock/products", json={"household_id": home["id"], "name": "Riz", "unit": "kg", "lots": [{"quantity": 2}]})
    mine, _ = archive(logged_client.get("/api/export"))
    assert [p["name"] for p in mine["stock"][0]["products"]] == ["Riz"]
    assert mine["stock"][0]["products"][0]["lots"][0]["quantity"] == 2
    family, _ = archive(logged_client.get("/api/export?scope=family"))
    members = family["households"][0]["members"]
    assert [(m["role"], m["access"]["stock"]) for m in members] == [("owner", "write"), ("member", "read")]
