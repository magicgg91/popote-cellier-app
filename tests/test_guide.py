"""Guide d'utilisation : pages Markdown de web/guide/<langue>/, servies telles quelles."""

import re
from pathlib import Path

from PIL import Image

GUIDE = Path(__file__).resolve().parent.parent / "web" / "guide"
LANGUAGES = sorted(folder.name for folder in GUIDE.iterdir() if folder.is_dir())
PAGES = sorted(GUIDE.glob("*/*.md"))
LINK = re.compile(r"(?<!!)\[[^\]]+\]\(([^)\s]+)\)")
IMAGE = re.compile(r"^!\[([^\]]*)\]\(([^)\s]+)\)$", re.M)


def _links(page: Path) -> list[str]:
    return LINK.findall(page.read_text(encoding="utf-8"))


def test_pages_have_a_title_and_a_valid_name():
    assert PAGES
    for page in PAGES:
        # Le nom devient la route #/aide/<nom> : minuscules, chiffres, tirets.
        assert re.fullmatch(r"[a-z0-9-]+", page.stem), page.name
        first = page.read_text(encoding="utf-8").splitlines()[0]
        assert first.startswith("# ") and len(first) > 2, page.name


def test_links_lead_to_existing_pages_or_screens():
    for page in PAGES:
        for href in _links(page):
            if href.endswith(".md"):
                assert (page.parent / href).is_file(), f"{page.name} : {href}"
                assert re.fullmatch(r"[a-z0-9-]+\.md", href), f"{page.name} : {href}"
            else:
                # Le rendu n'accepte que les écrans de l'application et les liens https.
                assert href.startswith(("#/", "https://")), f"{page.name} : {href}"


def test_every_page_is_reachable_from_the_contents():
    for language in LANGUAGES:
        index = GUIDE / language / "index.md"
        linked = {href for href in _links(index) if href.endswith(".md")}
        assert linked == {page.name for page in (GUIDE / language).glob("*.md") if page.name != "index.md"}, language


def test_each_language_has_the_same_pages_and_images():
    """Une page garde son nom (sa route #/aide/<nom>) dans chaque langue."""
    assert "fr" in LANGUAGES and "en" in LANGUAGES
    reference = GUIDE / "fr"
    for language in LANGUAGES:
        folder = GUIDE / language
        assert {p.name for p in folder.glob("*.md")} == {p.name for p in reference.glob("*.md")}, language
        for page in folder.glob("*.md"):
            same = reference / page.name
            assert [src for _, src in IMAGE.findall(page.read_text(encoding="utf-8"))] == [src for _, src in IMAGE.findall(same.read_text(encoding="utf-8"))], page
            assert sorted(_links(page)) == sorted(_links(same)), page


def test_images_exist_are_used_and_stay_light():
    used = set()
    for page in PAGES:
        for alt, src in IMAGE.findall(page.read_text(encoding="utf-8")):
            assert alt.strip(), f"{page.name} : texte de remplacement manquant pour {src}"
            assert re.fullmatch(r"images/[a-z0-9-]+\.webp", src), f"{page.name} : {src}"
            assert (page.parent / src).is_file(), f"{page.name} : {src}"
            used.add(f"{page.parent.name}/{src}")
    files = {f"{language}/images/{file.name}" for language in LANGUAGES for file in (GUIDE / language / "images").iterdir()}
    assert files == used, "image orpheline ou manquante"
    for name in files:
        file = GUIDE / name
        assert file.stat().st_size < 120_000, name
        assert Image.open(file).width <= 800, name


def test_guide_is_served(client):
    response = client.get("/guide/fr/index.md")
    assert response.status_code == 200
    assert response.text.startswith("# ")
    assert client.get("/guide/fr/images/stock.webp").headers["content-type"] == "image/webp"
    assert client.get("/guide/fr/nexiste-pas.md").status_code == 404
