"""Import d'une recette par photos de ses pages ou par un PDF : brouillon tiré de ce que le
modèle recopie, lecteurs et plafond partagés avec la cave, lecture des PDF (texte ou scannés).
Les modèles sont simulés ; recettes et fichiers inventés."""

import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import importer, pdf_reader, vision
from app.db import connect
from app.main import create_app
from tests.conftest import make_settings

READING = {
    "title": "Tarte d'essai aux pommes",
    "servings": "6",
    "prep_minutes": "20",
    "cook_minutes": "35",
    "rest_minutes": "",
    "ingredients": [
        {"group": "Pour la pâte :", "line": "1 pâte brisée", "sure": True},
        {"group": "", "line": "4 pommes", "sure": True},
        {"group": "", "line": "50 g de sucre", "sure": False},
        {"group": "", "line": "", "sure": True},
    ],
    "steps": [
        {"text": "1. Étaler la pâte dans le moule.", "sure": True},
        {"text": "Cuire 35 minutes à 180 °C.", "sure": True},
    ],
}


def jpeg(color=(200, 120, 60)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (60, 80), color).save(out, "JPEG")
    return out.getvalue()


def text_pdf(lines: list[str], pages: int = 1) -> bytes:
    """PDF « texte » minimal (Helvetica), une ou plusieurs pages identiques."""
    def escape(text):
        return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    stream = "BT /F1 11 Tf 40 780 Td 14 TL " + " ".join(f"({escape(line)}) Tj T*" for line in lines) + " ET"
    data = stream.encode("latin-1")
    kids = " ".join(f"{4 + 2 * n} 0 R" for n in range(pages))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {pages} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    for n in range(pages):
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * n} 0 R >>".encode())
        objects.append(b"<< /Length " + str(len(data)).encode() + b" >>\nstream\n" + data + b"\nendstream")
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        out.write(f"{offset:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


def scanned_pdf(pages: int = 2) -> bytes:
    """PDF « scanné » : une image par page, comme le fait un scanner."""
    images = [Image.new("RGB", (300, 400), (240, 230, 210 - 40 * n)) for n in range(pages)]
    out = io.BytesIO()
    images[0].save(out, "PDF", save_all=True, append_images=images[1:])
    return out.getvalue()


RECIPE_LINES = [
    "Gâteau d'essai au yaourt",
    "Pour 6 personnes",
    "Ingrédients",
    "1 pot de yaourt nature",
    "3 pots de farine",
    "2 pots de sucre",
    "Préparation",
    "1. Mélanger le yaourt et le sucre.",
    "2. Ajouter la farine, puis cuire 30 minutes.",
]


# --- Brouillon


def test_draft_from_reading():
    draft = importer.from_reading(READING, {"kind": "photo", "pages": 2})
    assert draft["title"] == "Tarte d'essai aux pommes" and draft["servings"] == 6
    assert (draft["prep_minutes"], draft["cook_minutes"], draft["rest_minutes"]) == (20, 35, None)
    # Les lignes passent par le découpage habituel ; une ligne mal lue est à vérifier.
    sugar = draft["ingredients"][2]
    assert (sugar["quantity"], sugar["unit"], sugar["name"], sugar["doubt"]) == (50, "g", "sucre", True)
    assert draft["ingredients"][0]["group"] == "Pour la pâte" and not draft["ingredients"][1]["doubt"]
    assert len(draft["ingredients"]) == 3
    assert draft["steps"] == [{"text": "Étaler la pâte dans le moule.", "timer_minutes": None}, {"text": "Cuire 35 minutes à 180 °C.", "timer_minutes": 35}]
    assert draft["provenance"]["title"] == {"method": "read", "confidence": "high"}
    assert draft["provenance"]["ingredients"] == {"method": "read", "confidence": "medium"}
    assert draft["provenance"]["steps"] == {"method": "read", "confidence": "high"}
    assert draft["warnings"] == []
    unsure = importer.from_reading({**READING, "servings": "", "steps": [{"text": "Mélanger ?", "sure": False}]}, {})
    assert unsure["provenance"]["steps"]["confidence"] == "low" and unsure["warnings"] == ["servings"]
    with pytest.raises(importer.ImportFailed) as error:
        importer.from_reading({"title": "Rien", "ingredients": [], "steps": []}, {})
    assert error.value.code == "nothing_read"
    with pytest.raises(importer.ImportFailed):
        importer.from_reading("pas un objet", {})


# --- Lecteurs


def test_ask_ollama_sends_pages_and_recipe_schema(monkeypatch):
    sent = {}

    def post(url, json, timeout):
        sent.update(body=json, timeout=timeout)
        import httpx

        return httpx.Response(200, json={"message": {"content": '{"title": "x"}'}}, request=httpx.Request("POST", url))

    monkeypatch.setattr(vision.httpx, "post", post)
    vision.ask_ollama("http://ollama:11434", "m", ["cGFnZTE=", "cGFnZTI="], task=vision.recipe_task())
    message = sent["body"]["messages"][0]
    assert message["images"] == ["cGFnZTE=", "cGFnZTI="] and sent["body"]["format"] == vision.RECIPE_SCHEMA
    assert message["content"] == vision.RECIPE_PROMPT and sent["timeout"] == vision.RECIPE_OLLAMA_TIMEOUT
    # Texte d'un PDF : ajouté à la consigne, sans image.
    vision.ask_ollama("http://ollama:11434", "m", [], task=vision.recipe_task("Gâteau d'essai"))
    message = sent["body"]["messages"][0]
    assert "images" not in message and message["content"].endswith("Recipe text:\nGâteau d'essai")


@pytest.fixture
def readers(monkeypatch):
    seen = {"ollama": [], "openai": [], "local": READING, "remote": READING}

    def ollama(url, model, images, task):
        seen["ollama"].append((images, task.name))
        if isinstance(seen["local"], Exception):
            raise seen["local"]
        return seen["local"]

    def openai(url, key, model, images, task):
        seen["openai"].append((images, task.name))
        return seen["remote"]

    monkeypatch.setattr(vision, "ask_ollama", ollama)
    monkeypatch.setattr(vision, "ask_openai", openai)
    return seen


@pytest.fixture
def settings(tmp_path):
    return make_settings(tmp_path, POPOTE_OLLAMA_URL="http://ollama:11434")


def test_read_recipe_shares_readers_and_limit(tmp_path, settings, readers):
    app = create_app(settings)
    with TestClient(app):
        conn = connect(settings.db_path)
        conn.execute("INSERT INTO users (username, display_name, is_admin) VALUES ('camille', 'Camille', 1)")
        found = vision.read_recipe(conn, settings, app.state.sealer, 1, [b"page1", b"page2"])
        assert found["reader"] == "house" and not found["fallback"]
        assert readers["ollama"][-1] == (["cGFnZTE=", "cGFnZTI="], "recipe")
        # La maison ne lit rien : le service de la personne prend le relais, et compte.
        vision.update(conn, app.state.sealer, 1, {"provider": "openai", "api_key": "sk-essai-0000000000001234", "limit": 1})
        readers["local"] = {**READING, "ingredients": [], "steps": []}
        found = vision.read_recipe(conn, settings, app.state.sealer, 1, [b"page1"])
        assert found["reader"] == "mine" and found["fallback"] and vision.used(conn, 1) == 1
        # Plafond atteint : la réponse vide de la maison est gardée.
        assert vision.read_recipe(conn, settings, app.state.sealer, 1, [b"page1"])["reader"] == "house"
        vision.update(conn, app.state.sealer, 1, {"mode": "off"})
        with pytest.raises(vision.VisionError) as error:
            vision.read_recipe(conn, settings, app.state.sealer, 1, [b"page1"])
        assert error.value.code == "vision_off"


# --- PDF


def test_pdf_text_and_scanned():
    found = pdf_reader.read(text_pdf(RECIPE_LINES))
    assert found["pages"] == 1 and found["images"] == [] and "1 pot de yaourt nature" in found["text"]
    scanned = pdf_reader.read(scanned_pdf(2))
    assert scanned["text"] == "" and len(scanned["images"]) == 2
    assert all(Image.open(io.BytesIO(image)).format == "JPEG" for image in scanned["images"])
    # Au-delà de 4 pages, seules les premières sont lues.
    long = pdf_reader.read(scanned_pdf(6))
    assert (long["pages"], long["read"], len(long["images"])) == (6, 4, 4)
    for content, expected in ((b"pas un pdf", "pdf_invalid"), (b"%PDF-1.4\nabime", "pdf_invalid"), (text_pdf(["Page 1"]), "pdf_empty")):
        with pytest.raises(pdf_reader.PdfError) as error:
            pdf_reader.read(content)
        assert error.value.code == expected


# --- API


@pytest.fixture
def client(settings, readers):
    with TestClient(create_app(settings), base_url="http://testserver") as test_client:
        assert test_client.get("/auth/login", follow_redirects=False).status_code == 303
        yield test_client


def upload(client) -> str:
    response = client.post("/api/photos", content=jpeg(), headers={"Content-Type": "image/jpeg"})
    assert response.status_code == 201
    return response.json()["id"]


def test_import_photos_then_save(client, readers):
    reading = client.get("/api/import/reading").json()
    assert reading["available"] and not reading["remote"] and reading["mode"] == "house_first" and reading["max_pages"] == 4
    ids = [upload(client), upload(client)]
    draft = client.post("/api/import/photos", json={"photo_ids": ids}).json()
    assert draft["title"] == "Tarte d'essai aux pommes" and draft["photo_id"] is None
    assert draft["origin"] == {"kind": "photo", "pages": 2, "reader": "house", "service": "", "fallback": False}
    assert draft["provenance_source"] == "photo" and len(readers["ollama"][-1][0]) == 2
    # Enregistrée avec sa provenance « lu par un modèle » ; comptée à part dans les statistiques.
    recipe = {
        "title": draft["title"], "servings": draft["servings"], "ingredients": [{"name": "pommes", "quantity": 4}],
        "steps": [{"text": s["text"]} for s in draft["steps"]],
        "provenance": {"source": "photo", "fields": {"title": draft["provenance"]["title"]}},
    }
    saved = client.post("/api/recipes", json=recipe)
    assert saved.status_code == 201
    assert client.get(f"/api/recipes/{saved.json()['id']}").json()["provenance"]["title"]["method"] == "read"
    assert client.get("/api/stats/recipes").json()["origins"]["scan"] == 1
    # Trop de pages, photo inconnue, lecteur en panne.
    assert client.post("/api/import/photos", json={"photo_ids": ids * 3}).status_code == 422
    assert client.post("/api/import/photos", json={"photo_ids": ["0" * 32]}).json()["detail"]["code"] == "photo_invalid"
    readers["local"] = vision.VisionError("vision_local_failed")
    failed = client.post("/api/import/photos", json={"photo_ids": ids})
    assert failed.status_code == 503 and failed.json()["detail"]["code"] == "vision_local_failed"


def test_import_pdf(client, readers, settings):
    headers = {"Content-Type": "application/pdf"}
    # PDF texte, lu par le service de lecture ; le texte part avec la consigne, sans image.
    draft = client.post("/api/import/pdf", content=text_pdf(RECIPE_LINES), headers=headers).json()
    assert draft["origin"]["kind"] == "pdf" and draft["origin"]["reader"] == "house" and draft["provenance_source"] == "pdf"
    assert readers["ollama"][-1] == ([], "recipe")
    # PDF scanné : ses images de pages ; au-delà de 4 pages, signalé.
    long = client.post("/api/import/pdf", content=scanned_pdf(5), headers=headers).json()
    assert len(readers["ollama"][-1][0]) == 4 and long["warnings"] == ["pages_cut"] and long["origin"]["pages"] == 4
    # Sans service de lecture : le texte est lu comme un texte collé ; un scan ne peut pas l'être.
    conn = connect(settings.db_path)
    vision.update(conn, client.app.state.sealer, 1, {"mode": "off"})
    calls = len(readers["ollama"])
    pasted = client.post("/api/import/pdf", content=text_pdf(RECIPE_LINES), headers=headers).json()
    assert pasted["title"] == "Gâteau d'essai au yaourt" and pasted["servings"] == 6 and len(readers["ollama"]) == calls
    assert pasted["provenance"]["ingredients"]["method"] == "text" and pasted["origin"]["kind"] == "pdf"
    off = client.post("/api/import/pdf", content=scanned_pdf(1), headers=headers)
    assert off.status_code == 409 and off.json()["detail"]["code"] == "vision_off"
    # Mauvais type, fichier abîmé, trop lourd.
    assert client.post("/api/import/pdf", content=b"%PDF", headers={"Content-Type": "text/plain"}).status_code == 415
    assert client.post("/api/import/pdf", content=b"pas un pdf", headers=headers).json()["detail"]["code"] == "pdf_invalid"
    big = client.post("/api/import/pdf", content=b"%PDF" + b"0" * pdf_reader.MAX_BYTES, headers=headers)
    assert big.status_code == 413 and big.json()["detail"]["code"] == "pdf_too_big"
