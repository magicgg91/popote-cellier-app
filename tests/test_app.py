import json
import re
from pathlib import Path

from app import __version__

WEB = Path(__file__).resolve().parent.parent / "web"


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__, "auth": "dev"}


def test_pages_served(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "<title>" in response.text


def test_database_created_in_data_dir(client, settings):
    assert settings.db_path.exists()


def test_translation_keys_exist():
    """Chaque clé utilisée dans les pages et les scripts existe dans fr.json."""
    messages = json.loads((WEB / "i18n" / "fr.json").read_text(encoding="utf-8"))
    used = set()
    for file in [WEB / "index.html", *WEB.glob("js/**/*.js")]:
        text = file.read_text(encoding="utf-8")
        used |= set(re.findall(r'data-i18n(?:-[a-z]+)?="([^"]+)"', text))
        used |= set(re.findall(r'\bt\("([^"]+)"', text))
    missing = sorted(key for key in used if key not in messages)
    assert not missing, missing
