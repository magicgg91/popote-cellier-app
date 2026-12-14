"""Sites des fiches de bouteilles : lequel pour quel type, lequel reconnaît une adresse."""

import pytest

from app import sites, sources


def test_for_type():
    assert sites.for_type("wine") == ["vandb"]
    assert sites.for_type("beer") == ["untappd", "vandb"]
    assert sites.for_type("rum") == ["lmdw", "wdm", "vandb"]
    assert sites.for_type("") == ["untappd", "lmdw", "wdm", "vandb"]


def test_of_url():
    assert sites.of_url("https://www.whisky.fr/kilnaver-10-ans.html") == "lmdw"
    assert sites.of_url("https://untappd.com/b/valfroid-triple/424242") == "untappd"
    assert sites.of_url("https://www.vandb.fr/eshop/biere/valfroid-triple-33-cl") == "vandb"
    assert sites.of_url("https://www.whiskiesdumonde.fr/fr/whiskies/kilnaver/kilnaver-12-ans") == "wdm"
    assert sites.of_url("https://exemple.invalid/x") is None and sites.of_url("") is None


def _result(site, name, producer, abv, kind="beer", image=""):
    return {"type": kind, "name": name, "producer": producer, "abv": abv, "url": f"https://{site}.example/{name}", "image": image}


def _patch_find(monkeypatch, answers):
    for site, answer in answers.items():
        def find(query="", producer="", name="", kind="", answer=answer):
            if isinstance(answer, Exception):
                raise answer
            return {"query": query, "results": answer}
        monkeypatch.setattr(sites.SITES[site], "find", find)


def test_lookup_groups_same_bottle(monkeypatch):
    """Une bouteille vue sur deux sites n'est qu'un résultat, avec ses deux fiches ; l'image vient
    de la première fiche qui en a une."""
    _patch_find(monkeypatch, {
        "untappd": [_result("untappd", "Valfroid Triple", "Brasserie de Valfroid", 8.5), _result("untappd", "Valfroid Blanche", "Brasserie de Valfroid", 5.0)],
        "vandb": [_result("vandb", "Valfroid  triple", "Valfroid", 8.4, image="https://img/v.png")],
    })
    found = sites.lookup("valfroid", kind="beer")
    assert found["query"] == "valfroid" and found["errors"] == {}
    first, second = found["results"]
    assert [s["site"] for s in first["sources"]] == ["untappd", "vandb"]
    assert (first["image"], first["image_site"]) == ("https://img/v.png", "vandb") and "url" not in first
    assert [s["site"] for s in second["sources"]] == ["untappd"]


def test_lookup_joins_volumes(monkeypatch):
    """La 33 cl et la 75 cl d'une même bouteille sur un site ne font qu'une ligne ; la même
    contenance deux fois reste deux lignes."""
    big = {**_result("vandb", "Valfroid Triple", "Valfroid", 8.5), "volume_ml": 750, "url": "https://vandb.example/75"}
    small = {**_result("vandb", "Valfroid Triple", "Valfroid", 8.5), "volume_ml": 330, "url": "https://vandb.example/33"}
    _patch_find(monkeypatch, {
        "untappd": [_result("untappd", "Valfroid Triple", "Brasserie de Valfroid", 8.5)],
        "vandb": [big, small, {**small, "url": "https://vandb.example/33-bis"}],
    })
    first, second = sites.lookup("valfroid", kind="beer")["results"]
    assert first["volumes"] == [330, 750] and [s["url"] for s in first["sources"]] == ["https://untappd.example/Valfroid Triple", "https://vandb.example/75"]
    assert second["volumes"] == [330]


def test_lookup_tolerates_failing_site(monkeypatch):
    """Un site en panne n'empêche pas les autres de répondre ; tous en panne : l'erreur du premier."""
    _patch_find(monkeypatch, {
        "untappd": sources.SourceError("untappd_unavailable", 503),
        "vandb": [_result("vandb", "Valfroid Triple", "Valfroid", 8.5)],
    })
    found = sites.lookup("valfroid", kind="beer")
    assert found["errors"] == {"untappd": "untappd_unavailable"} and len(found["results"]) == 1
    _patch_find(monkeypatch, {"untappd": sources.SourceError("untappd_unavailable", 503), "vandb": sources.SourceError("vandb_unavailable", 503)})
    with pytest.raises(sources.SourceError) as error:
        sites.lookup("valfroid", kind="beer")
    assert error.value.code == "untappd_unavailable" and error.value.status == 503


def test_lookup_chosen_sites(monkeypatch):
    """Sites choisis : seuls ceux-là sont interrogés."""
    _patch_find(monkeypatch, {"untappd": AssertionError("pas interrogé"), "vandb": [_result("vandb", "Valfroid Triple", "Valfroid", 8.5)]})
    assert len(sites.lookup("valfroid", kind="beer", names=["vandb"])["results"]) == 1


def _fiche(site, fields, details, photo="", barcode=None, bottle=None):
    source = sites.SITES[site].SOURCE
    origin = {k: {"source": source, "method": "read", "confidence": "high", "reader": ""} for k in [*fields, *details]}
    return {
        "fields": {"type": "beer", **fields, "details": details}, "origin": origin, "bottle": bottle or {}, "barcode": barcode,
        "photo_url": photo, "url": f"https://{site}.example/fiche",
    }


def _patch_read(monkeypatch, fiches):
    monkeypatch.setattr(sites, "of_url", lambda url: url.split("//")[1].split(".")[0])
    for name, fiche in fiches.items():
        def read(url, fiche=fiche):
            if isinstance(fiche, Exception):
                raise fiche
            return fiche
        monkeypatch.setattr(sites.SITES[name], "read", read)


def test_read_many_merges(monkeypatch):
    """Le site spécialisé d'abord, V and B d'abord pour les textes ; le degré le plus fréquent ;
    chaque champ garde la provenance de sa fiche, les autres valeurs vont dans `alternatives`."""
    _patch_read(monkeypatch, {
        "untappd": _fiche("untappd", {"name": "Valfroid Triple", "producer": "Brasserie de Valfroid", "abv": 8.5}, {"style": "Tripel", "description": "Brewed in the hills."}),
        "vandb": _fiche("vandb", {"name": "Valfroid Triple", "producer": "Valfroid", "abv": 8.5}, {"style": "Blonde - Triple", "description": "Une triple des collines.", "serving_temp": "6-8 °C"}, photo="https://img/v.png", bottle={"volume_ml": 330}),
    })
    found = sites.read_many(["https://vandb.example/fiche", "https://untappd.example/fiche"])
    fields, origin = found["fields"], found["origin"]
    assert (fields["producer"], fields["details"]["style"]) == ("Brasserie de Valfroid", "Tripel")
    assert origin["style"]["source"] == "untappd" and origin["description"]["source"] == "vandb"
    assert fields["details"]["description"] == "Une triple des collines." and fields["details"]["serving_temp"] == "6-8 °C"
    assert fields["details"]["source_url"] == "https://untappd.example/fiche" and found["url"] == "https://untappd.example/fiche"
    assert found["alternatives"]["style"] == [{"value": "Blonde - Triple", "source": "vandb"}]
    assert found["alternatives"]["description"] == [{"value": "Brewed in the hills.", "source": "untappd"}]
    assert "abv" not in found["alternatives"] and found["bottle"] == {"volume_ml": 330}
    assert (found["photo_url"], found["photo_site"]) == ("https://img/v.png", "vandb")
    assert [s["site"] for s in found["sources"]] == ["untappd", "vandb"]


def test_read_many_single_and_failures(monkeypatch):
    """Une seule fiche lisible : elle telle quelle ; aucune : l'erreur de la première ; adresse
    d'aucun site : refusée."""
    _patch_read(monkeypatch, {
        "untappd": sources.SourceError("untappd_unavailable", 503),
        "vandb": _fiche("vandb", {"name": "Valfroid Triple", "abv": 8.5}, {"style": "Blonde"}),
    })
    found = sites.read_many(["https://untappd.example/fiche", "https://vandb.example/fiche"])
    assert found["fields"]["details"] == {"style": "Blonde"} and found["alternatives"] == {}
    assert found["sources"] == [{"site": "vandb", "url": "https://vandb.example/fiche"}]
    with pytest.raises(sources.SourceError) as error:
        sites.read_many(["https://untappd.example/fiche"])
    assert error.value.code == "untappd_unavailable"
    monkeypatch.setattr(sites, "of_url", lambda url: None)
    with pytest.raises(sources.SourceError) as error:
        sites.read_many(["https://ailleurs.example/x"])
    assert error.value.code == "lookup_url_invalid"
