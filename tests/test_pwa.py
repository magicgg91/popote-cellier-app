"""Application installable et consultable hors ligne : manifeste, icônes, service worker."""

import json
import re
from pathlib import Path

from PIL import Image

WEB = Path(__file__).resolve().parent.parent / "web"


def shell_list() -> list[str]:
    text = (WEB / "sw.js").read_text(encoding="utf-8")
    block = re.search(r"const SHELL = \[(.*?)\];", text, re.S).group(1)
    return re.findall(r'"([^"]+)"', block)


def test_service_worker_caches_every_page_file():
    expected = {"/"} | {
        "/" + path.relative_to(WEB).as_posix()
        for path in WEB.rglob("*")
        if path.is_file() and path.name not in {"index.html", "sw.js"}
    }
    shell = shell_list()
    assert len(shell) == len(set(shell))
    assert set(shell) == expected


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
