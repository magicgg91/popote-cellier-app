"""Lecture d'une fiche de La Maison du Whisky : pages d'exemple réduites au strict nécessaire
(faits publics d'une fiche produit ; description et notes de dégustation inventées ; ni prix,
ni avis), sans appel réseau."""

import json

import pytest

from app import cellar, importer, lmdw, sources


def page(product: dict | None = None, ld: dict | None = None) -> str:
    parts = ["<html><head>"]
    if ld is not None:
        parts.append(f'<script type="application/ld+json">{json.dumps({"@context": "https://schema.org/", "@type": "Product", **ld})}</script>')
    parts.append("</head><body>")
    if product is not None:
        data = {"props": {"pageProps": {"productFromServer": product}}}
        parts.append(f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script>')
    parts.append("</body></html>")
    return "".join(parts)


def select(label: str) -> list[dict]:
    return [{"__typename": "LmdwProductSelect", "label": label}]


PORT_CHARLOTTE = page(
    {
        "ean": "5055807409940", "name": "PORT CHARLOTTE 10 ans", "volume": "0.7", "distillery": "BRUICHLADDICH", "strength": 50,
        "origin_country": select("ecosse"), "origin_region": select("islay"), "merchant": select("embouteilleur officiel"),
        "tourbe": select("Très tourbé"), "vintage": None, "age": select("10 ans"),
        "m3_category": select("whisky"), "m3_family": select("single malt whisky"),
        "lmdw_complex_brand": {"name": "PORT CHARLOTTE"},
        # Textes inventés pour l'essai (la mise en forme imite celle du site).
        "short_description": {"html": "<strong>WHISKY D'ESSAI</strong> : Un texte inventé.<br><br>\n<strong>PROFIL</strong> : Fumé, <a href=\"https://www.whisky.fr/verre.html\">verre</a> &amp; iode.<br>"},
        "descriptionHTML": {"html": ""},
        "nose": "fumée de feu de camp,   puis du citron", "palate": "<p>sel et poivre</p>", "overall": "longue et sèche",
    },
    {"name": "PORT CHARLOTTE 10 ans", "brand": {"@type": "Brand", "name": "PORT CHARLOTTE"}, "gtin13": "5055807409940",
     "image": {"@type": "ImageObject", "contentUrl": "https://cdn.example.invalid/55141.webp"}},
)
URL = "https://www.whisky.fr/port-charlotte-10-ans-1.html"


def test_check_url():
    assert lmdw.check_url(URL + "?utm=x#avis") == URL
    assert lmdw.check_url("https://whisky.fr/en/hendrick-s-1623.html") == "https://www.whisky.fr/en/hendrick-s-1623.html"
    for bad in ("http://www.whisky.fr/a.html", "https://www.whisky.fr/catalogsearch/result?q=x", "https://evil.example/a.html",
                "https://www.whisky.fr.evil.example/a.html", "https://user@www.whisky.fr/a.html", "https://www.whisky.fr:8443/a.html", ""):
        with pytest.raises(lmdw.LmdwError) as error:
            lmdw.check_url(bad)
        assert error.value.code == "lmdw_url_invalid"


def test_whisky_page():
    found = lmdw.from_html(PORT_CHARLOTTE, URL)
    assert found["fields"] == {
        "type": "whisky", "name": "Port Charlotte 10 ans", "producer": "Bruichladdich", "country": "Écosse", "region": "Islay", "abv": 50.0,
        "details": {
            "age": 10, "category": "single_malt", "bottler": "official", "peat": "peated", "source_url": URL,
            "description": "Whisky d'essai : Un texte inventé.\n\nProfil : Fumé, verre & iode.",
            "nose": "Fumée de feu de camp, puis du citron", "palate": "Sel et poivre", "finish": "Longue et sèche",
        },
    }
    assert found["bottle"] == {"volume_ml": 700}
    assert found["barcode"] == "5055807409940"
    assert found["photo_url"] == "https://cdn.example.invalid/55141.webp"
    # Chaque champ repris porte sa provenance ; l'adresse de la fiche n'est pas un champ lu.
    assert set(found["origin"]) == {"name", "producer", "country", "region", "abv", "age", "category", "bottler", "peat",
                                    "description", "nose", "palate", "finish"}
    assert found["origin"]["name"] == {"source": "lmdw", "method": "read", "confidence": "high", "reader": ""}


def test_long_texts_are_cut():
    found = lmdw.from_html(page({"name": "ESSAI", "nose": "mot " * 400, "short_description": {"html": "phrase " * 600}}), URL)
    details = found["fields"]["details"]
    assert len(details["nose"]) <= lmdw.NOTE_MAX and details["nose"].endswith("…")
    assert len(details["description"]) <= lmdw.DESCRIPTION_MAX and details["description"].startswith("Phrase")
    cellar.clean_details("whisky", details)


@pytest.mark.parametrize(("text", "flags"), [
    ("Ni coloré, ni filtré à froid", {"non_chill_filtered", "natural_color"}),
    ("Non-filtré, sans ajout de colorant", {"non_chill_filtered", "natural_color"}),
    ("Sans filtration à froid", {"non_chill_filtered"}),
    ("Couleur naturelle, pas de caramel", {"natural_color"}),
    ("Filtré à froid, coloré au caramel", set()),
])
def test_spirit_flags(text, flags):
    assert set(lmdw.spirit_flags(text)) == flags


def test_flags_from_description():
    product = {"name": "ESSAI", "m3_category": select("whisky"), "short_description": {"html": "Tourbé.<br>Ni coloré, ni filtré à froid"}}
    details = lmdw.from_html(page(product), URL)["fields"]["details"]
    assert details["non_chill_filtered"] is True and details["natural_color"] is True


def test_rum_gin_and_other_pages():
    rum = lmdw.from_html(page({
        "name": "DIPLOMATICO 12 years Reserva Exclusiva", "distillery": "DISTILERIAS UNIDAS", "strength": 40, "volume": "0.7",
        "origin_country": select("venezuela"), "age": select("12 ans"), "m3_category": select("rhum"), "m3_family": select("rhum traditionnel"),
    }), "u")
    assert rum["fields"]["type"] == "rum" and rum["fields"]["details"]["category"] == "traditional"
    assert rum["fields"]["name"] == "Diplomatico 12 years Reserva Exclusiva" and rum["fields"]["producer"] == "Distilerias Unidas"
    gin = lmdw.from_html(page({
        "name": "HENDRICK'S", "distillery": "GIRVAN", "strength": 41.4, "origin_country": select("scotland"),
        "m3_category": select("gin"), "m3_family": select("london dry gin"),
    }), "u")
    assert gin["fields"]["name"] == "Hendrick's" and gin["fields"]["country"] == "Écosse"
    assert gin["fields"]["details"]["style"] == "london_dry"
    calvados = lmdw.from_html(page({"name": "CHRISTIAN DROUIN VSOP Pays d'Auge", "m3_category": select("calvados")}), "u")
    assert calvados["fields"]["type"] == "other_spirit" and calvados["fields"]["subtype"] == "Calvados"
    assert calvados["fields"]["name"] == "Christian Drouin VSOP Pays d'Auge"


def test_json_ld_only_and_unreadable():
    found = lmdw.from_html(page(ld={"name": "GIN D'ESSAI", "brand": {"name": "MAISON INVENTÉE"}, "gtin13": "123"}), "u")
    # Sans données de page : nom et marque seulement ; un code-barres mal formé est ignoré.
    assert found["fields"]["name"] == "Gin D'Essai" and found["fields"]["producer"] == "Maison Inventée"
    assert found["barcode"] is None
    with pytest.raises(lmdw.LmdwError) as error:
        lmdw.from_html("<html><body>Rien</body></html>", "u")
    assert error.value.code == "lmdw_unreadable"


def test_read_is_polite(monkeypatch):
    calls, sleeps = [], []
    monkeypatch.setattr(lmdw, "_cache", type(lmdw._cache)())
    monkeypatch.setattr(lmdw, "_last", 0.0)
    monkeypatch.setattr(lmdw.time, "sleep", lambda s: sleeps.append(s))

    def fetch(url, max_bytes, accept="", user_agent=""):
        calls.append((url, user_agent))
        if "inconnue" in url:
            raise importer.ImportFailed("not_found", "absente", status=404)
        return url, "text/html", PORT_CHARLOTTE.encode()

    monkeypatch.setattr(importer, "fetch", fetch)
    first = lmdw.read(URL + "?ref=x")
    again = lmdw.read(URL)
    # Une seule lecture (cache), avec un User-Agent qui nomme l'appli.
    assert len(calls) == 1 and calls[0][0] == URL and "PopoteCellier" in calls[0][1]
    assert first == again
    again["fields"]["name"] = "modifié"
    assert lmdw.read(URL)["fields"]["name"] == "Port Charlotte 10 ans"
    # La lecture suivante attend que deux secondes soient passées depuis la précédente.
    with pytest.raises(lmdw.LmdwError) as error:
        lmdw.read("https://www.whisky.fr/inconnue.html")
    assert error.value.code == "lmdw_not_found"
    assert sleeps and 0 < sleeps[0] <= lmdw.DELAY


# --- Recherche par le nom (réponses de l'API du site inventées, réduites aux champs lus).

def entry(name, url_key, volume="0.7", strength=46, family="single malt whisky", brand="KILNAVER", rewrites=None, image=True, category="whisky"):
    return {
        "name": name, "url_key": url_key, "url_rewrites": [{"url": u} for u in (rewrites or [f"{url_key}.html"])],
        "brand": [{"label": brand}], "m3_category": [{"label": category}], "m3_family": [{"label": family}],
        "volume": volume, "strength": strength,
        "image": {"url": f"https://cdn.prod2.whisky.fr/media/catalog/product/{url_key}.jpg"} if image else None,
    }


def answer(*items) -> bytes:
    return json.dumps({"data": {"products": {"items": list(items)}}}).encode()


@pytest.fixture
def quiet(monkeypatch):
    monkeypatch.setattr(lmdw, "_search_cache", type(lmdw._search_cache)())
    monkeypatch.setattr(lmdw, "_thumb_cache", type(lmdw._thumb_cache)())
    monkeypatch.setattr(lmdw.time, "sleep", lambda s: None)


def test_search_results(monkeypatch, quiet):
    calls = []

    def fetch(url, max_bytes, accept="", user_agent=""):
        calls.append((url, accept, user_agent))
        return url, "application/json", answer(
            entry("KILNAVER 10 ans Mignonnette", "kilnaver-10-ans-mignonnette", volume="0.05"),
            entry("KILNAVER 10 ans", "kilnaver-10-ans", rewrites=["selections/kilnaver-10-ans.html", "kilnaver-10-ans.html"]),
            entry("WHISKY REVUE NUMERO 12", "revue-12", volume="0", strength=0, family="magazine", brand="WHISKY REVUE"),
            entry("KILNAVER Gin des Brumes", "kilnaver-gin", strength=43.3, family="distilled gin", image=False, category="gin"),
            {"name": "sans adresse", "volume": "0.7", "strength": 40},
        )

    monkeypatch.setattr(importer, "fetch", fetch)
    results = lmdw.search("kilnaver  10")
    # Une seule requête, vers l'API du site, avec le texte cherché et un User-Agent qui nomme l'appli.
    assert len(calls) == 1 and calls[0][0].startswith(lmdw.SEARCH_URL + "?") and "kilnaver+10" in calls[0][0]
    assert calls[0][1] == "application/json" and "PopoteCellier" in calls[0][2]
    # Magazine et entrée sans adresse écartés ; la mignonnette passe après les bouteilles.
    assert [r["name"] for r in results] == ["Kilnaver 10 ans", "Kilnaver Gin des Brumes", "Kilnaver 10 ans Mignonnette"]
    first = results[0]
    assert first == {
        "name": "Kilnaver 10 ans", "producer": "Kilnaver", "type": "whisky", "family": "Single malt whisky", "volume_ml": 700, "abv": 46.0,
        "url": "https://www.whisky.fr/kilnaver-10-ans.html", "image": "https://cdn.prod2.whisky.fr/media/catalog/product/kilnaver-10-ans.jpg",
    }
    assert results[1]["type"] == "gin" and results[1]["image"] == ""
    # Cache : la même recherche (casse et accents ignorés) ne rappelle pas le site.
    assert lmdw.search("Kilnaver 10") == results and len(calls) == 1
    assert lmdw.search("k") == []


def test_search_errors(monkeypatch, quiet):
    monkeypatch.setattr(importer, "fetch", lambda *a, **k: (a[0], "text/html", b"<html>"))
    with pytest.raises(lmdw.LmdwError) as error:
        lmdw.search("kilnaver")
    assert error.value.code == "lmdw_search_unreadable" and error.value.status == 502

    def down(*a, **k):
        raise importer.ImportFailed("timeout", "lent")

    monkeypatch.setattr(importer, "fetch", down)
    with pytest.raises(lmdw.LmdwError) as error:
        lmdw.search("kilnaver gin")
    assert error.value.code == "lmdw_unavailable" and error.value.status == 503


def test_search_terms_and_fallback(monkeypatch, quiet):
    assert lmdw.search_terms("Kilnaver", "Gin des Brumes") == ["Kilnaver Gin des Brumes", "Kilnaver", "Gin des Brumes"]
    assert lmdw.search_terms("Kilnaver", "KILNAVER 10 ans") == ["KILNAVER 10 ans", "Kilnaver"]
    assert lmdw.search_terms("", "Kilnaver") == ["Kilnaver"] and lmdw.search_terms("", "") == []
    tried = []

    def search(term):
        tried.append(term)
        return [{"name": "Kilnaver 10 ans"}] if term == "Kilnaver" else []

    monkeypatch.setattr(lmdw, "search", search)
    # Rien pour « marque + nom » (un slogan lu sur l'étiquette) : la marque seule trouve.
    assert lmdw.find(producer="Kilnaver", name="Distillé sur une île brumeuse") == {"query": "Kilnaver", "results": [{"name": "Kilnaver 10 ans"}]}
    assert tried == ["Kilnaver Distillé sur une île brumeuse", "Kilnaver"]
    # Le type connu passe en premier, sans changer l'ordre du reste.
    monkeypatch.setattr(lmdw, "search", lambda term: [{"name": "A", "type": "whisky"}, {"name": "B", "type": "gin"}, {"name": "C", "type": "whisky"}])
    assert [r["name"] for r in lmdw.find(query="kilnaver", kind="gin")["results"]] == ["B", "A", "C"]
    monkeypatch.setattr(lmdw, "search", search)
    # Un texte tapé est cherché tel quel, sans repli.
    tried.clear()
    assert lmdw.find(query="  inconnu  au bataillon ") == {"query": "inconnu au bataillon", "results": []}
    assert tried == ["inconnu au bataillon"]


def test_thumbnail(monkeypatch, quiet):
    import io

    from PIL import Image

    source = io.BytesIO()
    Image.new("RGB", (600, 900), (120, 60, 30)).save(source, "PNG")
    calls = []
    monkeypatch.setattr(importer, "fetch", lambda url, *a, **k: calls.append(url) or (url, "image/png", source.getvalue()))
    url = "https://cdn.prod2.whisky.fr/media/catalog/product/kilnaver-10-ans.jpg"
    data = lmdw.thumbnail(url)
    with Image.open(io.BytesIO(data)) as image:
        assert image.format == "JPEG" and max(image.size) == sources.THUMB_SIDE
    assert lmdw.thumbnail(url) == data and calls == [url]
    for bad in ("http://cdn.prod2.whisky.fr/media/a.jpg", "https://example.invalid/media/a.jpg", "https://cdn.prod2.whisky.fr/autre/a.jpg"):
        with pytest.raises(lmdw.LmdwError):
            lmdw.thumbnail(bad)
    monkeypatch.setattr(importer, "fetch", lambda url, *a, **k: (url, "image/png", b"pas une image"))
    with pytest.raises(lmdw.LmdwError) as error:
        lmdw.thumbnail("https://cdn.prod2.whisky.fr/media/catalog/product/abime.jpg")
    assert error.value.code == "lmdw_image_invalid"
