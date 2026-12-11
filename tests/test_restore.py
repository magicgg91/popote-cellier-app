"""Restauration d'un export de la famille : aller-retour complet, comptes rapprochés par
identifiant, copie de la base et retour en arrière, archives refusées. Données inventées."""

import io
import json
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import accounts, households, photos, restore
from app.db import connect
from app.main import create_app
from tests.conftest import add_user, make_settings
from tests.test_export import add_recipes, archive, upload


def family_data(client, settings) -> dict:
    """Une famille d'essai : recettes et photos, deux comptes, un foyer partagé, stock et cave."""
    made = add_recipes(client)
    client.patch("/api/me/settings", json={"theme": "dark", "accent": "olive"})
    client.put("/api/me/modules/cellar", json={"enabled": True})
    client.put("/api/me/tiles", json={"tiles": [{"id": "recipe_of_day", "width": "full", "content": "photo"}, {"id": "favorites", "width": "half", "content": "3"}]})
    home = client.post("/api/households", json={"name": "Maison d'essai"}).json()
    hid = home["id"]

    conn = connect(settings.db_path)
    other = add_user(conn, "dominique", "Dominique")
    conn.execute("INSERT INTO recipe_user (user_id, recipe_id, favorite, rating) VALUES (?, ?, 1, 7)", (other, made["soup"]["id"]))
    households.request_join(conn, hid, other)
    conn.close()

    # Stock : un emplacement, un produit avec lots, photo et équivalence.
    location = client.post("/api/stock/locations", json={"household_id": hid, "name": "Placard"}).json()
    location_id = location["id"] if "id" in location else location["locations"][0]["id"]
    rice = client.post("/api/stock/products", json={
        "household_id": hid, "name": "Riz d'essai", "unit": "g", "category": "grocery", "threshold": 200,
        "location_id": location_id, "photo_id": upload(client, (90, 90, 10)),
        "lots": [{"quantity": 500, "best_before": "2027-03-01"}, {"quantity": 250}],
    }).json()
    assert client.post(f"/api/stock/products/{rice['id']}/equivalences", json={"unit": "cup", "quantity": 120}).status_code == 201

    # Cave : un casier, un vin avec bouteilles, avis et dégustation.
    place = client.post("/api/cellar/places", json={"household_id": hid, "room": "Cave", "name": "Casier A", "kind": "grid", "rows": 2, "cols": 3}).json()["id"]
    item = client.post("/api/cellar/items", json={
        "household_id": hid, "type": "wine", "name": "Clos des Essais", "producer": "Domaine Inventé", "vintage": 2019,
        "details": {"color": "red"}, "photo_id": upload(client, (120, 10, 40)),
        "bottles": [{"place_id": place, "slot_row": 1, "slot_col": 1, "price": 15}, {"place_id": place, "slot_row": 1, "slot_col": 2, "gift": True, "gift_from": "Paul et Marie"}],
    }, params={"day": "2026-12-05"}).json()
    assert item["bottles"][1]["gift"] is True
    first = item["bottles"][0]["id"]
    client.post(f"/api/cellar/bottles/{first}/out", json={"status": "drunk", "tasting": {"rating": 4.5, "comment": "Superbe", "guests": ["Élise"]}})
    client.put(f"/api/cellar/items/{item['id']}/review", json={"rating": 4, "comment": "Bon"})

    # Dominique entre dans le foyer : stock en lecture, cave limitée au casier.
    accepted = client.post(f"/api/households/{hid}/requests/{other}/accept", json={"access": {"stock": "read", "cellar": "read", "cellar_types": ["wine"], "cellar_places": [place]}})
    assert accepted.status_code == 200

    # Planning : une recette cuisinée, un repas libre, des moments choisis.
    meal = client.post("/api/planning/meals", json={"household_id": hid, "day": "2026-12-09", "moment": "dinner", "recipe_id": made["soup"]["id"], "servings": 3}).json()
    client.post(f"/api/planning/meals/{meal['id']}/cooked", json={"day": "2026-12-09"})
    client.post("/api/planning/meals", json={"household_id": hid, "day": "2026-12-12", "moment": "lunch", "label": "Pique-nique"})
    client.put("/api/planning/settings", json={"moments": ["breakfast", "lunch", "dinner"]})

    # Repas partagé : une réponse sans compte par le lien d'invitation.
    shared = client.post("/api/meals", json={"household_id": hid, "title": "Repas d'essai", "day": "2099-06-15", "time": "19:00", "host_name": "Camille"}).json()
    link = client.post("/api/links", json={"kind": "meal", "object_id": shared["id"]}).json()
    token = link["url"].split("/p/")[1]
    answered = client.post(f"/p/{token}", data={"name": "Inès", "status": "yes", "people": "2", "note": "Avec un dessert"}, follow_redirects=False)
    assert answered.status_code == 303
    dessert = shared["needs"][3]["id"]
    client.post(f"/api/meals/{shared['id']}/contributions", json={"need_id": dessert, "text": "Soupe", "recipe_id": made["soup"]["id"], "servings": 8})
    client.post(answered.headers["location"], data={"action": "contribution_add", "need_id": str(dessert), "text": "Tiramisu", "origin": "made"})
    return {**made, "household": hid, "other": other, "place": place, "item": item["id"]}


def export_bytes(client) -> bytes:
    response = client.get("/api/export?scope=family")
    archive(response)
    return response.content


def comparable(data: dict) -> dict:
    """Export sans ce qui change forcément d'une installation à l'autre."""
    data = json.loads(json.dumps(data))
    data.pop("exported_at", None)
    for user in data["users"]:
        user.pop("created_at", None)
    return data


def new_install(tmp_path: Path, name: str):
    settings = make_settings(tmp_path / name)
    client = TestClient(create_app(settings), base_url="http://testserver")
    client.__enter__()
    assert client.get("/auth/login", follow_redirects=False).status_code == 303
    return settings, client


def save(tmp_path: Path, content: bytes) -> Path:
    path = tmp_path / "archive.zip"
    path.write_bytes(content)
    return path


def camille(settings) -> int:
    conn = connect(settings.db_path)
    try:
        return conn.execute("SELECT id FROM users WHERE username = 'camille'").fetchone()[0]
    finally:
        conn.close()


def test_round_trip(logged_client, settings, tmp_path):
    made = family_data(logged_client, settings)
    content = export_bytes(logged_client)
    before, _ = archive(logged_client.get("/api/export?scope=family"))
    assert [(m["day"], m["cooked_on"], m["label"]) for m in before["planning"][0]["meals"]] == [("2026-12-09", "2026-12-09", ""), ("2026-12-12", None, "Pique-nique")]
    shared = before["shared_meals"][0]
    assert (shared["title"], shared["host_name"]) == ("Repas d'essai", "Camille")
    assert [(r["name"], r["status"], r["people"], r["note"]) for r in shared["responses"]] == [("Inès", "yes", 2, "Avec un dessert")]
    assert [(c["text"], c["need"], c["response"], c["by_hosts"], c["servings"]) for c in shared["contributions"]] == [
        ("Soupe", 3, None, True, 8), ("Tiramisu", 3, 0, False, None)]

    # Ailleurs : une installation neuve où seule Camille existe.
    other_settings, other = new_install(tmp_path, "ailleurs")
    try:
        other.post("/api/recipes", json={"title": "Recette qui va disparaître"})
        conn = connect(other_settings.db_path)
        data = restore.read(save(tmp_path, content))
        shown = restore.preview(conn, data, camille(other_settings), len(content))
        assert shown["counts"] == {"recipes": 2, "households": 1, "products": 1, "bottles": 1, "photos": 4, "users": 2}
        assert shown["current"]["recipes"] == 1
        assert [(a["username"], a["status"]) for a in shown["accounts"]] == [("camille", "me"), ("dominique", "created")]

        done = restore.restore(conn, other_settings.data_dir, save(tmp_path, content), camille(other_settings))
        conn.close()
        assert done["counts"] == {"recipes": 2, "households": 1, "products": 1, "bottles": 1, "photos": 4}
        assert [c["username"] for c in done["created"]] == ["dominique"]
        assert done["backup"]["name"].startswith("avant-restauration-")

        after, files = archive(other.get("/api/export?scope=family"))
        assert comparable(after) == comparable(before)
        # Les photos sont lisibles, vignettes comprises.
        assert other.get(f"/api/photos/{made['cover']}?size=thumb").status_code == 200
        assert len([n for n in files.namelist() if n.startswith("photos/")]) == 4
        # Le compte créé n'a pas de mot de passe.
        conn = connect(other_settings.db_path)
        row = conn.execute("SELECT password_hash FROM users WHERE username = 'dominique'").fetchone()
        assert row["password_hash"] is None
        conn.close()
    finally:
        other.__exit__(None, None, None)


def test_accounts_matched_by_username(logged_client, settings, tmp_path):
    made = family_data(logged_client, settings)
    content = export_bytes(logged_client)

    other_settings, other = new_install(tmp_path, "ailleurs")
    try:
        conn = connect(other_settings.db_path)
        # Numéros différents de l'archive : Alix d'abord, puis Dominique avec un mot de passe.
        alix = add_user(conn, "alix", "Alix")
        dominique = add_user(conn, "dominique", "Dominique", password="mot-de-passe-essai-1")
        hash_before = conn.execute("SELECT password_hash FROM users WHERE id = ?", (dominique,)).fetchone()[0]
        data = restore.read(save(tmp_path, content))
        statuses = {a["username"]: a["status"] for a in restore.preview(conn, data, camille(other_settings), 1)["accounts"]}
        assert statuses == {"camille": "me", "dominique": "kept"}

        done = restore.restore(conn, other_settings.data_dir, save(tmp_path, content), camille(other_settings), keep_copy=False)
        assert done["created"] == [] and done["backup"] is None
        assert conn.execute("SELECT password_hash FROM users WHERE id = ?", (dominique,)).fetchone()[0] == hash_before
        # Les favoris et l'accès au foyer suivent le compte, pas son ancien numéro.
        mark = conn.execute("SELECT favorite, rating FROM recipe_user WHERE user_id = ? AND recipe_id = ?", (dominique, made["soup"]["id"])).fetchone()
        assert tuple(mark) == (1, 7)
        member = conn.execute("SELECT stock_access, cellar_all_places FROM household_members WHERE user_id = ?", (dominique,)).fetchone()
        assert tuple(member) == ("read", 0)
        assert [r[0] for r in conn.execute("SELECT place_id FROM household_cellar_places WHERE user_id = ?", (dominique,))] == [made["place"]]
        # Alix, absente de l'archive, garde son compte mais n'a plus rien.
        assert conn.execute("SELECT count(*) FROM users WHERE id = ?", (alix,)).fetchone()[0] == 1
        assert conn.execute("SELECT count(*) FROM household_members WHERE user_id = ?", (alix,)).fetchone()[0] == 0
        conn.close()
    finally:
        other.__exit__(None, None, None)


def test_backup_and_revert(logged_client, settings, tmp_path):
    logged_client.post("/api/recipes", json={"title": "Avant"})
    content = export_bytes(logged_client)
    logged_client.post("/api/recipes", json={"title": "Ajoutée après l'export"})

    conn = connect(settings.db_path)
    done = restore.restore(conn, settings.data_dir, save(tmp_path, content), camille(settings))
    assert [r[0] for r in conn.execute("SELECT title FROM recipes")] == ["Avant"]
    listed = restore.backups(settings.data_dir)
    assert [b["name"] for b in listed] == [done["backup"]["name"]]

    restore.revert(conn, settings.data_dir, done["backup"]["name"])
    assert sorted(r[0] for r in conn.execute("SELECT title FROM recipes")) == ["Ajoutée après l'export", "Avant"]
    with pytest.raises(restore.RestoreError) as error:
        restore.revert(conn, settings.data_dir, "../popote.sqlite3")
    assert error.value.code == "backup_missing"
    conn.close()
    # L'application tourne toujours sur la base remise.
    assert logged_client.get("/api/recipes").json()["total"] == 2


def test_old_backups_purged_and_photo_files_collected(logged_client, settings, tmp_path):
    photo = upload(logged_client)
    content = export_bytes(logged_client)
    conn = connect(settings.db_path)
    done = restore.restore(conn, settings.data_dir, save(tmp_path, content), camille(settings))
    # La photo n'était utilisée par rien : elle n'est pas dans l'archive, mais son fichier reste
    # tant que la copie existe.
    assert photos.file_path(settings.data_dir, photo, "full").exists()
    assert restore.collect_photo_files(conn, settings.data_dir) == 0

    later = datetime.now(timezone.utc) + timedelta(days=31)
    assert restore.backups(settings.data_dir, later) == []
    assert not (restore.backups_dir(settings.data_dir) / done["backup"]["name"]).exists()
    assert restore.collect_photo_files(conn, settings.data_dir, later) == 2
    assert not photos.file_path(settings.data_dir, photo, "full").exists()
    conn.close()


def zip_with(tmp_path: Path, data, name="export.json") -> Path:
    path = tmp_path / "essai.zip"
    with zipfile.ZipFile(path, "w") as out:
        out.writestr(name, data if isinstance(data, str) else json.dumps(data))
    return path


@pytest.mark.parametrize(
    ("data", "code"),
    [
        ({"format": "popote-cellier-export", "version": 2, "scope": "me", "users": []}, "not_family"),
        ({"format": "popote-cellier-export", "version": 9, "scope": "family"}, "version_unsupported"),
        ({"format": "autre-chose", "version": 2, "scope": "family"}, "archive_invalid"),
        ({"format": "popote-cellier-export", "version": 2, "scope": "family", "recipes": {}}, "archive_invalid"),
        ("pas du json", "archive_invalid"),
    ],
)
def test_refused_archives(tmp_path, data, code):
    with pytest.raises(restore.RestoreError) as error:
        restore.read(zip_with(tmp_path, data))
    assert error.value.code == code


def test_not_a_zip(tmp_path):
    path = tmp_path / "essai.zip"
    path.write_bytes(b"pas une archive")
    with pytest.raises(restore.RestoreError) as error:
        restore.read(path)
    assert error.value.code == "archive_invalid"
    with pytest.raises(restore.RestoreError):
        restore.read(zip_with(tmp_path, {}, name="autre.json"))


def test_broken_archive_changes_nothing(logged_client, settings, tmp_path):
    logged_client.post("/api/recipes", json={"title": "Je reste"})
    data, _ = archive(logged_client.get("/api/export?scope=family"))
    data["recipes"].append({"id": 99, "title": None})  # titre obligatoire
    conn = connect(settings.db_path)
    with pytest.raises(restore.RestoreError) as error:
        restore.restore(conn, settings.data_dir, zip_with(tmp_path, data), camille(settings), keep_copy=False)
    assert error.value.code == "archive_invalid"
    assert [r[0] for r in conn.execute("SELECT title FROM recipes")] == ["Je reste"]
    conn.close()


def test_version_1_tiles(logged_client, settings, tmp_path):
    data, _ = archive(logged_client.get("/api/export?scope=family"))
    data["version"] = 1
    data["users"][0]["home_tiles"] = [{"tile": "recipe_of_day", "size": "large"}, {"tile": "favorites", "size": "small"}]
    conn = connect(settings.db_path)
    restore.restore(conn, settings.data_dir, zip_with(tmp_path, data), camille(settings), keep_copy=False)
    tiles = [tuple(r) for r in conn.execute("SELECT tile, width, content FROM user_tiles ORDER BY position")]
    assert tiles == [("recipe_of_day", "full", "photo"), ("favorites", "half", "3")]
    conn.close()


def test_upload_tokens(settings):
    token, path = restore.new_upload(settings.data_dir)
    path.write_bytes(b"x")
    assert restore.upload_path(settings.data_dir, token) == path
    for bad in ("../popote", "0" * 32, ""):
        with pytest.raises(restore.RestoreError):
            restore.upload_path(settings.data_dir, bad)
    restore.discard(settings.data_dir, token)
    assert not path.exists()


# --- Routes


def test_api_restore_flow(logged_client, settings, tmp_path):
    c = logged_client
    c.post("/api/recipes", json={"title": "Dans l'archive"})
    content = export_bytes(c)
    c.post("/api/recipes", json={"title": "Après l'export"})
    assert c.get("/api/admin/restore").json() == {"backups": []}

    sent = c.post("/api/admin/restore/upload", content=content, headers={"Content-Type": "application/zip"})
    assert sent.status_code == 201
    token, shown = sent.json()["token"], sent.json()["preview"]
    assert shown["counts"]["recipes"] == 1 and shown["current"]["recipes"] == 2
    assert shown["size"] == len(content) and shown["exported_by"] == "Camille"

    # Sans confirmation, rien ne se passe.
    assert c.post("/api/admin/restore", json={"token": token, "confirm": False}).json()["detail"]["code"] == "confirm_required"
    done = c.post("/api/admin/restore", json={"token": token, "confirm": True})
    assert done.status_code == 200
    assert done.json()["counts"]["recipes"] == 1
    assert [r["title"] for r in c.get("/api/recipes").json()["items"]] == ["Dans l'archive"]
    # L'archive déposée est effacée : on ne la restaure pas deux fois.
    again = c.post("/api/admin/restore", json={"token": token, "confirm": True})
    assert again.status_code == 404 and again.json()["detail"]["code"] == "archive_missing"

    backups = c.get("/api/admin/restore").json()["backups"]
    assert [b["name"] for b in backups] == [done.json()["backup"]["name"]]
    name = backups[0]["name"]
    assert c.post(f"/api/admin/restore/backups/{name}/revert", json={"confirm": False}).status_code == 400
    assert c.post(f"/api/admin/restore/backups/{name}/revert", json={"confirm": True}).status_code == 200
    assert sorted(r["title"] for r in c.get("/api/recipes").json()["items"]) == ["Après l'export", "Dans l'archive"]
    assert c.post("/api/admin/restore/backups/inconnue.sqlite3/revert", json={"confirm": True}).status_code == 404


def test_api_upload_refused_and_discarded(logged_client, settings, tmp_path):
    c = logged_client
    bad = c.post("/api/admin/restore/upload", content=b"pas une archive", headers={"Content-Type": "application/zip"})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "archive_invalid"
    mine = c.get("/api/export").content
    refused = c.post("/api/admin/restore/upload", content=mine, headers={"Content-Type": "application/zip"})
    assert refused.json()["detail"]["code"] == "not_family"
    assert list(restore.uploads_dir(settings.data_dir).glob("*.zip")) == []

    token = c.post("/api/admin/restore/upload", content=export_bytes(c), headers={"Content-Type": "application/zip"}).json()["token"]
    assert c.delete(f"/api/admin/restore/upload/{token}").status_code == 204
    assert c.post("/api/admin/restore", json={"token": token, "confirm": True}).status_code == 404


def test_api_restore_admin_only(client, settings):
    conn = connect(settings.db_path)
    add_user(conn, "dominique", "Dominique")
    conn.close()
    client.get("/auth/login", follow_redirects=False)
    assert client.get("/api/admin/restore").status_code == 403
    assert client.post("/api/admin/restore/upload", content=b"x", headers={"Content-Type": "application/zip"}).status_code == 403
    assert client.post("/api/admin/restore", json={"token": "0" * 32, "confirm": True}).status_code == 403
