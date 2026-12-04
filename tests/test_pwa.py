"""Application installable et consultable hors ligne : manifeste, icônes, service worker."""

import json
import re
from pathlib import Path

from PIL import Image

from app.main import web_version

WEB = Path(__file__).resolve().parent.parent / "web"


def sw_list(name: str = "SHELL") -> list[str]:
    text = (WEB / "sw.js").read_text(encoding="utf-8")
    block = re.search(rf"const {name} = \[(.*?)\];", text, re.S).group(1)
    return re.findall(r'"([^"]+)"', block)


def test_service_worker_caches_every_page_file():
    expected = {"/"} | {
        "/" + path.relative_to(WEB).as_posix()
        for path in WEB.rglob("*")
        if path.is_file() and path.name not in {"index.html", "sw.js"}
    }
    # SHELL à l'installation, LAZY au premier usage : chaque fichier dans l'une des deux listes.
    shell, lazy = sw_list("SHELL"), sw_list("LAZY")
    assert len(shell) == len(set(shell)) and not set(shell) & set(lazy)
    assert set(shell) | set(lazy) == expected
    assert all(path.startswith("/vendor/") or re.fullmatch(r"/guide/[a-z]+/images/[a-z0-9-]+\.webp", path) for path in lazy)


def test_manifest_and_icons():
    manifest = json.loads((WEB / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert manifest["start_url"] == "/" and manifest["display"] == "standalone"
    purposes = set()
    for entry in manifest["icons"]:
        file = WEB / entry["src"].lstrip("/")
        assert file.is_file(), entry["src"]
        purposes.add(entry.get("purpose", "any"))
        if entry["type"] == "image/png":
            width, height = (int(n) for n in entry["sizes"].split("x"))
            assert Image.open(file).size == (width, height)
    assert purposes == {"any", "maskable"}
    assert Image.open(WEB / "icons" / "apple-touch-icon.png").size == (180, 180)


def test_pwa_files_served(client):
    worker = client.get("/sw.js")
    assert worker.status_code == 200
    assert "javascript" in worker.headers["content-type"]
    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    assert manifest.headers["content-type"].startswith("application/manifest+json")
    page = client.get("/").text
    assert 'rel="manifest"' in page and 'rel="apple-touch-icon"' in page


def test_service_worker_caches_follow_the_version(client):
    worker = client.get("/sw.js")
    assert f'const VERSION = "{web_version()}";' in worker.text
    assert 'const VERSION = "dev";' not in worker.text
    assert worker.headers["cache-control"] == "no-cache"
    assert "popote-shell-${VERSION}" in worker.text and "popote-data-${VERSION}" in worker.text


def test_web_version_changes_with_any_file(tmp_path):
    (tmp_path / "js").mkdir()
    (tmp_path / "js" / "app.js").write_text("un", encoding="utf-8")
    first = web_version(tmp_path)
    assert web_version(tmp_path) == first and len(first) == 12
    (tmp_path / "js" / "app.js").write_text("deux", encoding="utf-8")
    assert web_version(tmp_path) != first


def test_pages_are_revalidated(client):
    for path in ("/", "/js/app.js", "/css/popote.css", "/i18n/fr.json"):
        assert client.get(path).headers["cache-control"] == "no-cache", path
    assert "cache-control" not in client.get("/api/health").headers
