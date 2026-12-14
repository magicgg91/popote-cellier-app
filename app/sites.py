"""Sites où chercher et lire la fiche d'une bouteille : whisky.fr, Untappd et V and B.

Chaque module de site offre la même interface : `SOURCE`, `check_url`, `find`, `read`,
`thumbnail`, `changes` et `updated_values`. Ce module les rassemble : quels sites pour quel type
de bouteille, et quel site reconnaît une adresse collée."""

from __future__ import annotations

from . import lmdw, sources, untappd, vandb

SITES = {"untappd": untappd, "lmdw": lmdw, "vandb": vandb}
LABELS = {"untappd": "Untappd", "lmdw": "whisky.fr", "vandb": "V and B"}


def for_type(kind: str) -> list[str]:
    """Sites d'un type de bouteille, le site spécialisé d'abord ; tous pour un type inconnu."""
    if kind == "wine":
        return ["vandb"]
    if kind == "beer":
        return ["untappd", "vandb"]
    if kind:
        return ["lmdw", "vandb"]
    return list(SITES)


def of_url(url: str) -> str | None:
    """Site dont l'adresse est celle d'une fiche ; None sinon."""
    for name, site in SITES.items():
        try:
            site.check_url(url)
        except sources.SourceError:
            continue
        return name
    return None
