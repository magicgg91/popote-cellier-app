"""Fiches de V and B : pages et résultats de recherche inventés, réduits à la structure utile
(aucun texte réel de fiche), sans appel réseau."""

import io
import json

import pytest
from PIL import Image

from app import importer, sources, vandb

URL = "https://www.vandb.fr/eshop/biere/valfroid-triple-33-cl"
WHISKY_URL = "https://www.vandb.fr/eshop/whisky/kilnaver-10-ans-46"
WINE_URL = "https://www.vandb.fr/eshop/vin/les-terres-d-essai-2021"
IMAGE = "https://s3.eu-central-1.amazonaws.com/medusajs.essai/valfroid.png"


def card(label, value):
    return f'<div><img alt="{label}" src="/_next/static/media/x.png"/></div><div><p class="b">{label}</p><p class="v">{value}</p></div>'


def product_page(name="Valfroid Triple 33 cl", cards=None, techniques=None, notes=None, pairings=("Fromage", "Volaille"), temperature="6-8 °C") -> str:
    cards = cards if cards is not None else [
        ("Couleur - Style", "Blonde - Triple"), ("% d'alcool", "alc. 8.5 % vol."), ("Contenance", "0.33 L"),
        ("Brasserie", "Brasserie de Valfroid"), ("Provenance", "Belgique"),
    ]
    techniques = techniques if techniques is not None else [("EBC", "Non Communiqué"), ("IBU", "32")]
    notes = notes if notes is not None else [("oeil", "Dorée, mousse fine"), ("nez", "Épices douces"), ("bouche", "Ronde, finale sèche")]
    ld = {"@context": "https://schema.org", "@type": "Product", "name": name, "image": [IMAGE], "description": "Une triple inventée pour l'essai."}
    return f"""<html><head><script type="application/ld+json">{json.dumps({"@type": "Organization", "name": "Essai"})}</script>
<script type="application/ld+json">{json.dumps(ld)}</script></head><body>
<h1>{name}</h1>{"".join(card(k, v) for k, v in cards)}
<p>Profil</p><p>Saveurs</p>{"".join(f'<img alt="{v}" src="/_next/static/media/{k}.abc.png"/><span>{v}</span>' for k, v in notes)}
<p>Conseils de dégustation</p><p>Accords mets</p>{"".join(f'<img alt="{p}" src="/m/p.png"/><span>{p}</span>' for p in pairings)}
<p>Température de dégustation</p><img alt="{temperature}" src="/m/t.png"/><span>{temperature}</span>
<p>Pour les épi'curieux...</p><p>Texte long inventé.</p>
<p>Données techniques</p><dl>{"".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in techniques)}</dl>
<footer><img alt="Logo" src="/logo.svg"/></footer></body></html>"""


def tile(href, title, line, volume="Bouteille de 0.33 L", image=IMAGE):
    src = f'srcSet="/_next/image?url={image.replace(":", "%3A").replace("/", "%2F")}&amp;w=32&amp;q=75 32w"' if image else ""
    return f"""<li><div data-testid="product-wrapper"><a href="{href}"><img alt="{title}" {src}/></a>
<p data-testid="product-title">{title}</p><p data-testid="product-description">{line}</p><span>9,90 €</span><span>{volume}</span></div></li>"""


def search_page() -> str:
    return "<html><body><ul>" + "".join([
        tile("/eshop/biere/valfroid-triple-33-cl", "Valfroid Triple 33 cl", "Blonde - Triple - alc. 8.5 % vol. - Brasserie de Valfroid - Belgique"),
        tile("/eshop/spiritueux/liqueur-d-essai-20", "Liqueur d'essai 20%", "Liqueurs - alc. 20 % vol. - Belgique", "Bouteille de 0.7 L", ""),
        tile("/eshop/rhum/rhum-d-essai-50", "Rhum d'essai 50%", "Blanc - Rhum - alc. 50 % vol. - Confidentielle - Martinique", "Bouteille de 1 L"),
        tile("/eshop/verres/verre-valfroid", "Verre Valfroid", "Verre - Belgique"),
        tile("/eshop/coffrets/coffret-valfroid", "Coffret Valfroid", ""),
        tile("/eshop/biere/valfroid-triple-33-cl", "Valfroid Triple (doublon)", "Blonde - alc. 8.5 % vol. - Belgique"),
    ]) + "</ul></body></html>"


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(vandb, "DELAY", 0)
    vandb._cache.clear()
    vandb._search_cache.clear()
    vandb._thumb_cache.clear()


def test_check_url():
    assert vandb.check_url("https://vandb.fr/eshop/biere/valfroid-triple-33-cl/?ref=x#top") == URL
    for bad in ("http://www.vandb.fr/eshop/biere/x", "https://exemple.invalid/eshop/biere/x", "https://www.vandb.fr/biere/blonde",
                "https://www.vandb.fr/eshop/verres/verre-x", "https://u:p@www.vandb.fr/eshop/biere/x"):
        with pytest.raises(vandb.VandbError):
            vandb.check_url(bad)


def test_clean_name():
    assert vandb.clean_name("Valfroid Triple 33 cl") == ("Valfroid Triple", "")
    assert vandb.clean_name("Kilnaver 10 Ans 46%") == ("Kilnaver 10 ans", "")
    assert vandb.clean_name("Valfroid 0,0 % 33 cl") == ("Valfroid 0,0 %", "")
    assert vandb.clean_name("Les Terres d'Essai 2021 - Domaine Imaginaire", 2021) == ("Les Terres d'Essai", "Domaine Imaginaire")


def test_beer_page():
    found = vandb.from_html(product_page(), URL)
    fields = found["fields"]
    assert (fields["type"], fields["name"], fields["producer"], fields["country"], fields["abv"]) == ("beer", "Valfroid Triple", "Brasserie de Valfroid", "Belgique", 8.5)
    assert fields["details"] == {
        "beer_color": "blond", "style": "tripel", "ibu": 32, "pairings": ["Fromage", "Volaille"], "serving_temp": "6-8 °C",
        "description": "Une triple inventée pour l'essai.", "source_url": URL,
    }
    assert found["bottle"] == {"volume_ml": 330} and found["photo_url"] == IMAGE and found["barcode"] is None
    assert found["origin"]["ibu"]["source"] == "vandb" and "source_url" not in found["origin"]


def test_whisky_page():
    page = product_page(
        name="Kilnaver 10 Ans 46%",
        cards=[("Type", "Single Malt"), ("% d'alcool", "alc. 46 % vol."), ("Contenance", "70 cl"), ("Distillerie", "Kilnaver"), ("Provenance", "Ecosse")],
        techniques=[("Embouteillage", "Indépendant"), ("Fût", "Chêne Américain"), ("Nombre d'année", "10 ans")],
        pairings=(),
    )
    fields = vandb.from_html(page, WHISKY_URL)["fields"]
    assert (fields["type"], fields["name"], fields["country"]) == ("whisky", "Kilnaver 10 ans", "Écosse")
    details = fields["details"]
    assert (details["category"], details["bottler"], details["age"], details["cask"]) == ("single_malt", "independent", 10, "Chêne Américain")
    assert details["nose"] == "Épices douces" and details["palate"] == "Ronde, finale sèche" and "serving_temp" not in details
    assert "non_chill_filtered" not in details
    page = page.replace("Une triple invent", "Non filtré à froid et sans colorant. Une triple invent")
    details = vandb.from_html(page, WHISKY_URL)["fields"]["details"]
    assert details["non_chill_filtered"] is True and details["natural_color"] is True


def test_wine_page():
    page = product_page(
        name="Les Terres d'Essai 2021 - Domaine Imaginaire",
        cards=[("Couleur - Appellation", "Rouge - Côtes Fictives AOP"), ("% d'alcool", "alc. 13.5 % vol."), ("Contenance", "0.75 L"), ("Provenance", "France")],
        techniques=[("Millésime", "2021"), ("Cépage", "Syrah, Grenache"), ("À consommer", "8 ans")],
    )
    fields = vandb.from_html(page, WINE_URL)["fields"]
    assert (fields["type"], fields["name"], fields["producer"], fields["vintage"]) == ("wine", "Les Terres d'Essai", "Domaine Imaginaire", 2021)
    details = fields["details"]
    assert (details["color"], details["appellation"], details["grapes"], details["drink_until"]) == ("red", "Côtes Fictives AOP", ["Syrah", "Grenache"], 2029)
    assert details["tasting_note"] == "Œil : Dorée, mousse fine\nNez : Épices douces\nBouche : Ronde, finale sèche"


def test_unreadable():
    for page in ("<html>pas une fiche</html>", product_page(cards=[])):
        with pytest.raises(vandb.VandbError) as error:
            vandb.from_html(page, URL)
        assert error.value.code == "vandb_unreadable"


def test_read_cached(monkeypatch):
    calls = []
    monkeypatch.setattr(importer, "fetch", lambda url, *a, **k: calls.append(url) or (url, "text/html", product_page().encode()))
    assert vandb.read(URL)["fields"]["name"] == "Valfroid Triple"
    assert vandb.read(URL + "?x=1")["fields"]["name"] == "Valfroid Triple" and calls == [URL]

    def missing(url, *a, **k):
        raise importer.ImportFailed("http", "absente", 404)

    monkeypatch.setattr(importer, "fetch", missing)
    with pytest.raises(vandb.VandbError) as error:
        vandb.read("https://www.vandb.fr/eshop/biere/absente")
    assert error.value.code == "vandb_not_found"


def test_search(monkeypatch):
    calls = []
    monkeypatch.setattr(importer, "fetch", lambda url, *a, **k: calls.append(url) or (url, "text/html", search_page().encode()))
    results = vandb.search("valfroid triple")
    assert calls == ["https://www.vandb.fr/recherche?q=valfroid%20triple"]
    # Boissons seulement (ni verre ni coffret), sans doublon ; producteur tenu secret laissé vide.
    assert [(r["name"], r["type"]) for r in results] == [("Valfroid Triple", "beer"), ("Liqueur d'essai", "other_spirit"), ("Rhum d'essai", "rum")]
    beer = results[0]
    assert (beer["producer"], beer["family"], beer["country"], beer["abv"], beer["volume_ml"], beer["url"], beer["image"]) == (
        "Brasserie de Valfroid", "Blonde - Triple", "Belgique", 8.5, 330, URL, IMAGE)
    assert results[1]["producer"] == "" and results[1]["image"] == "" and results[2]["producer"] == "" and results[2]["volume_ml"] == 1000
    assert vandb.search("Valfroid  Triple") == results and len(calls) == 1
    assert vandb.search("v") == []

    def down(url, *a, **k):
        raise importer.ImportFailed("unreachable", "injoignable")

    monkeypatch.setattr(importer, "fetch", down)
    with pytest.raises(vandb.VandbError) as error:
        vandb.search("autre")
    assert error.value.code == "vandb_unavailable" and error.value.status == 503


def test_find_puts_type_first(monkeypatch):
    monkeypatch.setattr(vandb, "search", lambda term: [{"name": "A", "type": "rum"}, {"name": "B", "type": "beer"}] if term == "Valfroid" else [])
    found = vandb.find(producer="", name="Valfroid", kind="beer")
    assert found["query"] == "Valfroid" and [r["name"] for r in found["results"]] == ["B", "A"]


def test_thumbnail(monkeypatch):
    source = io.BytesIO()
    Image.new("RGB", (400, 600), (90, 30, 30)).save(source, "PNG")
    monkeypatch.setattr(importer, "fetch", lambda url, *a, **k: (url, "image/png", source.getvalue()))
    with Image.open(io.BytesIO(vandb.thumbnail(IMAGE))) as image:
        assert image.format == "JPEG" and max(image.size) == sources.THUMB_SIDE
    for bad in ("https://s3.eu-central-1.amazonaws.com/autre/a.png", "https://www.vandb.fr/_next/image?url=x"):
        with pytest.raises(vandb.VandbError):
            vandb.thumbnail(bad)


def test_update_proposals():
    found = vandb.from_html(product_page(), URL)
    item = {
        "type": "beer", "name": "Valfroid Triple", "producer": "Brasserie de Valfroid", "country": None, "region": None, "vintage": None,
        "abv": 8.5, "subtype": "", "photo_id": None, "details": {"ibu": 30}, "provenance": {"ibu": {"source": "untappd"}},
    }
    result = vandb.changes(item, found)
    statuses = {c["field"]: c["status"] for c in result["changes"]}
    assert statuses["country"] == "new" and statuses["ibu"] == "edited" and "abv" in result["same"]
    data, origin = vandb.updated_values(item, found, ["country", "pairings"])
    assert data["country"] == "Belgique" and data["details"]["pairings"] == ["Fromage", "Volaille"] and origin["country"]["source"] == "vandb"
