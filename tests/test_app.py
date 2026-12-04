import json
from pathlib import Path

from app import __version__


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


def test_pages_served(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Popote &amp; Cellier" in response.text


def test_database_created_in_data_dir(client, settings):
    assert settings.db_path.exists()


def test_translation_keys_used_in_pages_exist():
    web = Path(__file__).resolve().parent.parent / "web"
    messages = json.loads((web / "i18n" / "fr.json").read_text(encoding="utf-8"))
    html = (web / "index.html").read_text(encoding="utf-8")
    import re

    for key in re.findall(r'data-i18n="([^"]+)"', html):
        assert key in messages, key
