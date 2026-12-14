"""Sites des fiches de bouteilles : lequel pour quel type, lequel reconnaît une adresse."""

from app import sites


def test_for_type():
    assert sites.for_type("wine") == ["vandb"]
    assert sites.for_type("beer") == ["untappd", "vandb"]
    assert sites.for_type("rum") == ["lmdw", "vandb"]
    assert sites.for_type("") == ["untappd", "lmdw", "vandb"]


def test_of_url():
    assert sites.of_url("https://www.whisky.fr/kilnaver-10-ans.html") == "lmdw"
    assert sites.of_url("https://untappd.com/b/valfroid-triple/424242") == "untappd"
    assert sites.of_url("https://www.vandb.fr/eshop/biere/valfroid-triple-33-cl") == "vandb"
    assert sites.of_url("https://exemple.invalid/x") is None and sites.of_url("") is None
