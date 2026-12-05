"""Lecture d'une fiche de La Maison du Whisky : pages d'exemple réduites au strict nécessaire
(faits publics d'une fiche produit ; description et notes de dégustation inventées ; ni prix,
ni avis), sans appel réseau."""

import json

import pytest

from app import cellar, importer, lmdw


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
