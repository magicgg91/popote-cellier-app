"""Fiches de bières d'Untappd : pages et résultats de recherche inventés, réduits à la structure
utile (aucun texte réel de fiche), sans appel réseau."""

import io
import json

import pytest
from PIL import Image

from app import cellar, importer, sources, untappd

URL = "https://untappd.com/b/brasserie-de-valfroid-valfroid-triple/424242"
LABEL = "https://assets.untappd.com/site/beer_logos_hd/beer-424242_essai.jpeg"
APP_ID = "TESTAPP01"
SEARCH_KEY = "0123456789abcdef0123456789abcdef"


def beer_page(name="Valfroid Triple", brewery="Brasserie de Valfroid", style="Belgian Tripel", abv="8.5% ABV", ibu="32 IBU", keywords=None) -> str:
    keywords = keywords if keywords is not None else f"{name}, {brewery}, {style}, Belgium, Wallonie"
    return f"""<html><head><meta name="keywords" content="{keywords}" /></head><body>
<div class="label image-big" data-image="{LABEL}"><img src="x"></div>
<div class="name"> <h1>{name}</h1>
<p class="brewery"> <a href="/ValfroidEssai">{brewery}</a></p>
<p class="style">{style}</p></div>
<div class="details"><p class="abv"> {abv} </p><p class="ibu"> {ibu} </p></div>
<div class="beer-descrption-read-more"> Texte court inventé. <a href="#" class="read-more track-click">Show More</a></div>
<div class="beer-descrption-read-less" style="display: none;"> Une triple inventée pour l'essai.<br /> Ronde &amp; épicée. <a href="#" class="read-less track-click">Show Less</a></div>
<div class="similar"><div class="name">Autre bière</div><p class="brewery">Autre brasserie</p><p class="style">Stout</p></div>
</body></html>"""


def search_page() -> str:
    config = {"appId": APP_ID, "searchKey": SEARCH_KEY, "indexes": {"beer": {"all": "beer", "exact": "beer_exact"}}, "hitsPerPage": 5}
    return f"<html><script>window.UNTAPPD_SEARCH_CONFIG = {json.dumps(config)};</script></html>"


HITS = {"hits": [
    {"bid": 424242, "beer_slug": "brasserie-de-valfroid-valfroid-triple", "beer_name": "Valfroid Triple", "brewery_name": "Brasserie de Valfroid",
     "beer_style": "Belgian Tripel", "beer_abv": 8.5, "beer_ibu": 32, "beer_label": "https://assets.untappd.com/site/beer_logos/beer-424242.jpeg", "brewery_country": "Belgium"},
    {"bid": 424243, "beer_slug": "brasserie-de-valfroid-valfroid-blonde", "beer_name": "Valfroid Blonde", "brewery_name": "Brasserie de Valfroid",
     "beer_style": "Blonde Ale", "beer_abv": 6, "beer_ibu": 0, "beer_label": "https://ailleurs.example/x.jpeg", "brewery_country": "Belgium"},
    {"bid": "pas un nombre", "beer_slug": "x", "beer_name": "Cassée"},
    {"bid": 424242, "beer_slug": "brasserie-de-valfroid-valfroid-triple", "beer_name": "Valfroid Triple (doublon)"},
]}


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(untappd, "DELAY", 0)
    untappd._cache.clear()
    untappd._search_cache.clear()
    untappd._thumb_cache.clear()
    untappd._config.clear()


def test_check_url():
    assert untappd.check_url(URL + "?ref=x#top") == URL
    assert untappd.check_url("https://www.untappd.com/b/valfroid/12/") == "https://untappd.com/b/valfroid/12"
    for bad in ("http://untappd.com/b/x/1", "https://example.invalid/b/x/1", "https://untappd.com/beer/1", "https://untappd.com/b/x/abc", "https://u:p@untappd.com/b/x/1"):
        with pytest.raises(untappd.UntappdError):
            untappd.check_url(bad)


def test_from_html():
    found = untappd.from_html(beer_page(), URL)
    fields = found["fields"]
    assert fields["type"] == "beer" and fields["name"] == "Valfroid Triple" and fields["producer"] == "Brasserie de Valfroid"
    assert fields["abv"] == 8.5 and fields["country"] == "Belgique" and fields["region"] == "Wallonie"
    # « Belgian Tripel » devient le style Triple de la liste.
    assert fields["details"]["style"] == "tripel" and fields["details"]["ibu"] == 32
    assert fields["details"]["description"] == "Une triple inventée pour l'essai.\nRonde & épicée."
    assert fields["details"]["source_url"] == URL and "vintage" not in fields
    assert found["photo_url"] == LABEL and found["bottle"] == {} and found["barcode"] is None
    assert found["origin"]["name"]["source"] == "untappd" and found["origin"]["ibu"]["source"] == "untappd"
    # Valeurs absentes sur le site : rien d'inventé.
    bare = untappd.from_html(beer_page(abv="N/A ABV", ibu="No Rating IBU", keywords="autre chose"), URL)["fields"]
    assert "abv" not in bare and "ibu" not in bare["details"] and "country" not in bare
    with pytest.raises(untappd.UntappdError) as error:
        untappd.from_html("<html>pas une fiche</html>", URL)
    assert error.value.code == "untappd_unreadable"


def test_read_cached(monkeypatch):
    calls = []
    monkeypatch.setattr(importer, "fetch", lambda url, *a, **k: calls.append(url) or (url, "text/html", beer_page().encode()))
    assert untappd.read(URL)["fields"]["name"] == "Valfroid Triple"
    assert untappd.read(URL + "?x=1")["fields"]["name"] == "Valfroid Triple" and calls == [URL]

    def missing(url, *a, **k):
        raise importer.ImportFailed("http", "absente", 404)

    monkeypatch.setattr(importer, "fetch", missing)
    with pytest.raises(untappd.UntappdError) as error:
        untappd.read("https://untappd.com/b/absente/1")
    assert error.value.code == "untappd_not_found"


def test_search(monkeypatch):
    calls = []

    def fake(url, max_bytes, accept="", user_agent="", extra_headers=None):
        calls.append((url, extra_headers))
        if url.startswith("https://untappd.com/search"):
            return url, "text/html", search_page().encode()
        return url, "application/json", json.dumps(HITS).encode()

    monkeypatch.setattr(importer, "fetch", fake)
    results = untappd.search("valfroid")
    assert [r["name"] for r in results] == ["Valfroid Triple", "Valfroid Blonde"]
    first = results[0]
    assert first["url"] == URL and first["country"] == "Belgique" and first["abv"] == 8.5 and first["ibu"] == 32 and first["family"] == "Belgian Tripel"
    assert first["image"].startswith("https://assets.untappd.com/site/") and results[1]["image"] == "" and results[1]["ibu"] is None
    query_url, headers = calls[1]
    assert query_url.startswith("https://testapp01-dsn.algolia.net/1/indexes/beer?") and "query=valfroid" in query_url
    # La clé part en en-tête, jamais dans l'adresse.
    assert headers == {"X-Algolia-Application-Id": APP_ID, "X-Algolia-API-Key": SEARCH_KEY} and SEARCH_KEY not in query_url
    # Cache : ni la page ni la recherche ne sont relues.
    assert untappd.search("Valfroid") == results and len(calls) == 2
    # Configuration gardée : une autre recherche ne relit pas la page.
    untappd.search("autre")
    assert len(calls) == 3


def test_search_refused_reloads_config(monkeypatch):
    calls = []

    def fake(url, max_bytes, accept="", user_agent="", extra_headers=None):
        calls.append(url)
        if url.startswith("https://untappd.com/search"):
            return url, "text/html", search_page().encode()
        if sum(c.startswith("https://testapp01") for c in calls) == 1:
            raise importer.ImportFailed("refused", "refusé")
        return url, "application/json", json.dumps(HITS).encode()

    monkeypatch.setattr(importer, "fetch", fake)
    assert len(untappd.search("valfroid")) == 2
    assert [c.split("?")[0] for c in calls] == ["https://untappd.com/search", "https://testapp01-dsn.algolia.net/1/indexes/beer"] * 2


def test_search_errors(monkeypatch):
    monkeypatch.setattr(importer, "fetch", lambda url, *a, **k: (url, "text/html", b"<html>sans configuration</html>"))
    with pytest.raises(untappd.UntappdError) as error:
        untappd.search("valfroid")
    assert error.value.code == "untappd_search_unreadable"
    with pytest.raises(untappd.UntappdError):
        untappd.config_from_page('UNTAPPD_SEARCH_CONFIG = {"appId": "../evil", "searchKey": "x"};')

    def down(url, *a, **k):
        raise importer.ImportFailed("unreachable", "injoignable")

    monkeypatch.setattr(importer, "fetch", down)
    with pytest.raises(untappd.UntappdError) as error:
        untappd.search("valfroid")
    assert error.value.code == "untappd_unavailable" and error.value.status == 503
    assert untappd.search("v") == []


def test_find_tries_name_then_brewery(monkeypatch):
    tried = []
    monkeypatch.setattr(untappd, "search", lambda term: tried.append(term) or ([{"name": term}] if term == "Triple" else []))
    assert untappd.find(producer="Brasserie de Valfroid", name="Triple")["query"] == "Triple"
    assert tried == ["Brasserie de Valfroid Triple", "Triple"]


def test_thumbnail(monkeypatch):
    source = io.BytesIO()
    Image.new("RGB", (500, 500), (200, 150, 40)).save(source, "PNG")
    monkeypatch.setattr(importer, "fetch", lambda url, *a, **k: (url, "image/png", source.getvalue()))
    data = untappd.thumbnail(LABEL)
    with Image.open(io.BytesIO(data)) as image:
        assert image.format == "JPEG" and max(image.size) == 160
    for bad in ("https://untappd.com/site/a.jpg", "https://assets.untappd.com/autre/a.jpg"):
        with pytest.raises(untappd.UntappdError):
            untappd.thumbnail(bad)


def test_update_proposals():
    found = untappd.from_html(beer_page(), URL)
    item = {
        "type": "beer", "name": "Valfroid Triple", "producer": "", "country": "Belgique", "region": None, "vintage": None, "abv": 9.0,
        "subtype": "", "photo_id": None, "details": {"style": "Tripel", "source_url": URL}, "provenance": {"abv": {"source": "untappd"}},
    }
    result = untappd.changes(item, found)
    status = {c["field"]: c["status"] for c in result["changes"]}
    assert status == {"producer": "new", "region": "new", "abv": "changed", "style": "edited", "ibu": "new", "description": "new"}
    assert set(result["same"]) == {"name", "country"}
    data, origin = untappd.updated_values(item, found, ["producer", "ibu"])
    assert data["producer"] == "Brasserie de Valfroid" and data["details"]["ibu"] == 32 and origin["ibu"]["source"] == "untappd"
    with pytest.raises(sources.SourceError) as error:
        untappd.updated_values(item, found, ["name"])
    assert error.value.code == "untappd_fields_invalid"


def test_untappd_is_a_source():
    assert "untappd" in cellar.SOURCES
