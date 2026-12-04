import json
import re
from pathlib import Path

from app import __version__

WEB = Path(__file__).resolve().parent.parent / "web"


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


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
        # tn("clé", n) : la clé suivie de .one et .other.
        used |= {f"{key}.{form}" for key in re.findall(r'\btn\("([^"]+)"', text) for form in ("one", "other")}
    missing = sorted(key for key in used if key not in messages)
    assert not missing, missing


def test_translations_match():
    """Chaque langue a les mêmes clés que le français, avec les mêmes paramètres."""
    reference = json.loads((WEB / "i18n" / "fr.json").read_text(encoding="utf-8"))
    for file in (WEB / "i18n").glob("*.json"):
        messages = json.loads(file.read_text(encoding="utf-8"))
        assert list(messages) == list(reference), file.name
        for key, text in reference.items():
            assert sorted(re.findall(r"\{(\w+)\}", messages[key])) == sorted(re.findall(r"\{(\w+)\}", text)), (file.name, key)
