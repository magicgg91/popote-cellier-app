"""Fiches de Whiskies du Monde : pages et résultats de recherche inventés, réduits à la structure
utile (aucun texte réel de fiche), sans appel réseau."""

import io

import pytest
from PIL import Image

from app import importer, sites, sources, wdm

URL = "https://www.whiskiesdumonde.fr/fr/whiskies/kilnaver/kilnaver-12-ans"
COGNAC_URL = "https://www.whiskiesdumonde.fr/fr/cognacs/maison-essai/maison-essai-vsop"
IMAGE = "https://www.whiskiesdumonde.fr/media/cache/products_show/upload/media/products/essai/kilnaver.webp"
THUMB = "/media/cache/products_list/upload/media/products/essai/kilnaver.webp"


def product_page(name="Kilnaver 12 ans", category=("whiskies", "Whiskies"), brand=("kilnaver", "Kilnaver"), places=("Écosse", "Islay"),
                 numbers=("70CL", "46°"), families=("SINGLE MALT",), infos=("Vieilli 12 ans en fûts de bourbon", "Non filtré à froid"),
                 notes=(("Nez", "Tourbe douce"), ("Bouche", "Miel, poivre"), ("Finale", "Longue"))) -> str:
    slug, label = category
    brand_slug, brand_name = brand
    return f"""<html><head><meta property="og:image" content="{IMAGE}" /></head><body>
<header><nav><a href="/fr/{slug}/autre-marque">Autre marque</a><form><span>&gt;</span></form></nav></header>
<div><a href="/fr/">Accueil</a><span>&gt;</span><a href="/fr/{slug}">{label}</a><span>&gt;</span>
<a href="/fr/{slug}/{brand_slug}">{brand_name}</a><span>&gt;</span> {name}</div>
<div><div>{"".join(f"<div>{p}</div>" for p in places)}</div>
<h1 class="t">{name}</h1><div>{"".join(f"<div>{n}</div>" for n in numbers)}</div>
<div>{"".join(f"<div>{f}</div>" for f in families)}</div>
<div><div data-controller="product-slider"><img src="{IMAGE}" /></div></div>
<div><h4 class="t">Infos techniques</h4><div class="x"><p>{"<br />".join(f"&bull; {i}" for i in infos)}</p></div></div>
<h4>Notes de dégustation</h4><dl>{"".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in notes)}</dl>
<a href="/fr/downloadpdf/x"><span>Télécharger la fiche</span></a></div>
<div><h2>Focus marque</h2><a href="/fr/{slug}/{brand_slug}">Découvrir</a></div></body></html>"""


def tile(href, category, name, tail, family="", image=THUMB):
    family_span = f'<span class="ml-2">{family}</span>' if family else ""
    return f"""<a
    href="{href}" class="group text-center">
    <span class="block relative before:content-['']"><img src="{image}" alt="x" class="mx-auto"></span>
    <span class="font-normal flex"><span>{category}</span>{family_span}</span>
    <span class="">{name}</span><br>
    {tail}
</a>"""


def search_page() -> str:
    return f"""<html><body><header><nav>
<a class="p-2" href="/fr/whiskies/kilnaver">
    Kilnaver
</a><a href="/fr/cognacs/maison-essai">Maison Essai</a><a href="/fr/whiskies">Whiskies</a></nav></header>
<div>{tile("/fr/whiskies/kilnaver/kilnaver-12-ans", "Whiskies", "Kilnaver 12 ans", "70CL / 46°", "SINGLE MALT")}
{tile("/fr/whiskies/kilnaver/coffret-kilnaver-12-ans", "Whiskies", "Coffret Kilnaver 12 ans", "70CL / 46°")}
{tile("/fr/cognacs/maison-essai/maison-essai-vsop", "Cognacs", "Maison Essai VSOP 50cl", "50CL / 40°", image="https://ailleurs.invalid/x.webp")}
{tile("/fr/whiskies/kilnaver/kilnaver-12-ans", "Whiskies", "Kilnaver 12 ans (doublon)", "70CL / 46°")}
<a href="/fr/p/mentions-legales">Mentions légales</a></div></body></html>"""


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(wdm, "DELAY", 0)
    wdm._cache.clear()
    wdm._search_cache.clear()
    wdm._thumb_cache.clear()


def test_check_url():
    assert wdm.check_url("https://whiskiesdumonde.fr/fr/whiskies/kilnaver/kilnaver-12-ans/?ref=x#top") == URL
    for bad in ("http://www.whiskiesdumonde.fr/fr/whiskies/kilnaver/x", "https://exemple.invalid/fr/whiskies/kilnaver/x",
                "https://www.whiskiesdumonde.fr/fr/whiskies/kilnaver", "https://www.whiskiesdumonde.fr/en/whiskies/kilnaver/x",
                "https://u:p@www.whiskiesdumonde.fr/fr/whiskies/kilnaver/x"):
        with pytest.raises(wdm.WdmError):
            wdm.check_url(bad)


def test_whisky_page():
    found = wdm.from_html(product_page(), URL)
    fields = found["fields"]
    assert (fields["type"], fields["name"], fields["producer"], fields["country"], fields["region"], fields["abv"]) == (
        "whisky", "Kilnaver 12 ans", "Kilnaver", "Écosse", "Islay", 46.0)
    assert fields["details"] == {
        "age": 12, "category": "single_malt", "non_chill_filtered": True,
        "description": "Vieilli 12 ans en fûts de bourbon\nNon filtré à froid",
        "nose": "Tourbe douce", "palate": "Miel, poivre", "finish": "Longue", "source_url": URL,
    }
    assert found["bottle"] == {"volume_ml": 700} and found["photo_url"] == IMAGE and found["barcode"] is None
    assert found["origin"]["region"]["source"] == "wdm" and "source_url" not in found["origin"]


def test_other_spirit_page():
    """Un cognac : autre spiritueux, sous-type d'après la catégorie ; millésime entre parenthèses ;
    pas d'âge tiré des infos techniques."""
    page = product_page(
        name="Maison Essai VSOP (2015)", category=("cognacs", "Cognacs"), brand=("maison-essai", "Maison Essai"),
        places=("France",), numbers=("50CL", "40.5°"), families=(), infos=("Vieilli 4 ans en fût",), notes=(),
    )
    fields = wdm.from_html(page, COGNAC_URL)["fields"]
    assert (fields["type"], fields["subtype"], fields["producer"], fields["country"], fields["vintage"], fields["abv"]) == (
        "other_spirit", "Cognac", "Maison Essai", "France", 2015, 40.5)
    assert "region" not in fields and set(fields["details"]) == {"description", "source_url"}


def test_arranged_rum_and_unknown_category():
    rum = wdm.from_html(product_page(name="Rhum d'essai Ananas", category=("rhums-arranges", "Rhums arrangés"), families=(), infos=()),
                        "https://www.whiskiesdumonde.fr/fr/rhums-arranges/kilnaver/rhum-d-essai-ananas")["fields"]
    assert rum["type"] == "rum" and rum["details"]["category"] == "spiced"
    other = wdm.from_html(product_page(category=("calvados-2", "Calvados"), families=(), infos=()),
                          "https://www.whiskiesdumonde.fr/fr/calvados-2/kilnaver/x")["fields"]
    assert (other["type"], other["subtype"]) == ("other_spirit", "Calvados")


def test_flags_from_infos():
    details = wdm.from_html(product_page(infos=("Vieilli en fûts de bourbon", "Ni coloré, ni filtré à froid")), URL)["fields"]["details"]
    assert details["non_chill_filtered"] is True and details["natural_color"] is True


def test_unreadable():
    for page in ("<html><body>pas une fiche</body></html>", "<html><body><h1>Nom seul</h1></body></html>"):
        with pytest.raises(wdm.WdmError) as error:
            wdm.from_html(page, URL)
        assert error.value.code == "wdm_unreadable"


def test_read_cached(monkeypatch):
    calls = []
    monkeypatch.setattr(importer, "fetch", lambda url, *a, **k: calls.append(url) or (url, "text/html", product_page().encode()))
    assert wdm.read(URL)["fields"]["name"] == "Kilnaver 12 ans"
    assert wdm.read(URL + "?x=1")["fields"]["name"] == "Kilnaver 12 ans" and calls == [URL]

    def missing(url, *a, **k):
        raise importer.ImportFailed("http", "absente", 404)

    monkeypatch.setattr(importer, "fetch", missing)
    with pytest.raises(wdm.WdmError) as error:
        wdm.read("https://www.whiskiesdumonde.fr/fr/whiskies/kilnaver/absente")
    assert error.value.code == "wdm_not_found"


def test_search(monkeypatch):
    calls = []
    monkeypatch.setattr(importer, "fetch", lambda url, *a, **k: calls.append(url) or (url, "text/html", search_page().encode()))
    results = wdm.search("kilnaver 12")
    assert calls == ["https://www.whiskiesdumonde.fr/fr/recherche-libre?q=kilnaver%2012"]
    # Sans coffret ni doublon ; la marque nommée par le menu sert de producteur.
    assert [(r["name"], r["type"], r["producer"]) for r in results] == [("Kilnaver 12 ans", "whisky", "Kilnaver"), ("Maison Essai VSOP", "other_spirit", "Maison Essai")]
    first, second = results
    assert (first["family"], first["abv"], first["volume_ml"], first["url"], first["image"]) == (
        "Single malt", 46.0, 700, URL, "https://www.whiskiesdumonde.fr" + THUMB)
    assert (second["volume_ml"], second["image"], second["family"]) == (500, "", "")
    assert wdm.search("Kilnaver  12") == results and len(calls) == 1
    assert wdm.search("k") == []

    def down(url, *a, **k):
        raise importer.ImportFailed("unreachable", "injoignable")

    monkeypatch.setattr(importer, "fetch", down)
    with pytest.raises(wdm.WdmError) as error:
        wdm.search("autre")
    assert error.value.code == "wdm_unavailable" and error.value.status == 503


def test_find_puts_type_first(monkeypatch):
    monkeypatch.setattr(wdm, "search", lambda term: [{"name": "A", "type": "other_spirit"}, {"name": "B", "type": "whisky"}] if term == "Kilnaver" else [])
    found = wdm.find(producer="", name="Kilnaver", kind="whisky")
    assert found["query"] == "Kilnaver" and [r["name"] for r in found["results"]] == ["B", "A"]


def test_thumbnail(monkeypatch):
    source = io.BytesIO()
    Image.new("RGB", (400, 600), (90, 30, 30)).save(source, "PNG")
    monkeypatch.setattr(importer, "fetch", lambda url, *a, **k: (url, "image/png", source.getvalue()))
    with Image.open(io.BytesIO(wdm.thumbnail(IMAGE))) as image:
        assert image.format == "JPEG" and max(image.size) == sources.THUMB_SIDE
    for bad in ("https://ailleurs.invalid/media/a.png", "https://www.whiskiesdumonde.fr/fr/whiskies"):
        with pytest.raises(wdm.WdmError):
            wdm.thumbnail(bad)


def test_update_proposals():
    found = wdm.from_html(product_page(), URL)
    item = {
        "type": "whisky", "name": "Kilnaver 12 ans", "producer": "Kilnaver", "country": None, "region": "Islay", "vintage": None,
        "abv": 46.0, "subtype": "", "photo_id": None, "details": {"age": 10}, "provenance": {"age": {"source": "lmdw"}},
    }
    result = wdm.changes(item, found)
    statuses = {c["field"]: c["status"] for c in result["changes"]}
    assert statuses["country"] == "new" and statuses["age"] == "edited" and "abv" in result["same"]
    data, origin = wdm.updated_values(item, found, ["country", "nose"])
    assert data["country"] == "Écosse" and data["details"]["nose"] == "Tourbe douce" and origin["country"]["source"] == "wdm"


def test_site_wiring():
    assert sites.for_type("whisky") == ["lmdw", "wdm", "vandb"]
    assert sites.of_url(URL) == "wdm" and sites.LABELS["wdm"] == "Whiskies du Monde"
