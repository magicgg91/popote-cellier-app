"""Sites où chercher et lire la fiche d'une bouteille : La Maison du Whisky (whisky.fr), Untappd, Whiskies du Monde et V and B.

Chaque module de site offre la même interface : `SOURCE`, `check_url`, `find`, `read`,
`thumbnail`, `changes` et `updated_values`. Ce module les rassemble : quels sites pour quel type
de bouteille, et quel site reconnaît une adresse collée."""

from __future__ import annotations

import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, TimeoutError

from . import cellar, lmdw, sources, untappd, vandb, wdm

# Ordre de préférence quand une bouteille est sur plusieurs sites : le site spécialisé d'abord.
SITES = {"untappd": untappd, "lmdw": lmdw, "wdm": wdm, "vandb": vandb}
LABELS = {"untappd": "Untappd", "lmdw": "La Maison du Whisky", "wdm": "Whiskies du Monde", "vandb": "V and B"}


def for_type(kind: str) -> list[str]:
    """Sites d'un type de bouteille, le site spécialisé d'abord ; tous pour un type inconnu."""
    if kind == "wine":
        return ["vandb"]
    if kind == "beer":
        return ["untappd", "vandb"]
    if kind:
        return ["lmdw", "wdm", "vandb"]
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


# --- Recherche sur plusieurs sites à la fois, et fiches fusionnées.

SEARCH_WAIT = 30
# Champs pris d'abord sur V and B (textes en français, conseils de service) ; les autres d'abord
# sur le site spécialisé (Untappd pour une bière, La Maison du Whisky pour un spiritueux).
VANDB_FIRST = ("description", "pairings", "serving_temp", "drink_until", "nose", "palate", "finish", "tasting_note")
DETAILS = {"wine": cellar.WINE_DETAILS, "beer": cellar.BEER_DETAILS}


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", lmdw._fold(text)).strip()


def _same(a: dict, b: dict) -> bool:
    """Même bouteille vue sur deux sites : même nom, producteur compatible, même degré à 0,5 près."""
    if a["type"] != b["type"] and "beer" in (a["type"], b["type"]) or _key(a["name"]) != _key(b["name"]):
        return False
    pa, pb = _key(a.get("producer") or ""), _key(b.get("producer") or "")
    if pa and pb and pa not in pb and pb not in pa:
        return False
    return a.get("abv") is None or b.get("abv") is None or abs(a["abv"] - b["abv"]) <= 0.5


def _run(calls: dict) -> dict:
    """Appels aux sites en parallèle : {site: résultat ou SourceError}."""
    out: dict = {}
    with ThreadPoolExecutor(max_workers=max(1, len(calls))) as pool:
        futures = {name: pool.submit(call) for name, call in calls.items()}
        for name, future in futures.items():
            try:
                out[name] = future.result(timeout=SEARCH_WAIT)
            except sources.SourceError as error:
                out[name] = error
            except TimeoutError:
                out[name] = sources.SourceError(f"{name}_unavailable", 503)
    return out


def lookup(query: str = "", producer: str = "", name: str = "", kind: str = "", names: list[str] | None = None) -> dict:
    """Cherche sur les sites demandés (ceux du type par défaut), en parallèle ; chaque site répond
    ou échoue seul. Une bouteille vue sur plusieurs sites n'est qu'un résultat, avec ses fiches."""
    names = [n for n in (names or for_type(kind)) if n in SITES]
    answers = _run({n: (lambda site=SITES[n]: site.find(query=query, producer=producer, name=name, kind=kind)) for n in names})
    groups: list[dict] = []
    errors, used = {}, ""
    for site_name in names:
        answer = answers[site_name]
        if isinstance(answer, sources.SourceError):
            errors[site_name] = answer.code
            continue
        used = used or (answer["query"] if answer["results"] else "")
        for result in answer["results"]:
            entry = {"site": site_name, "url": result["url"], "image": result.get("image") or ""}
            volume = result.get("volume_ml")
            # Une autre contenance de la même bouteille, sur le même site, rejoint sa ligne.
            group = next((g for g in groups if _same(g, result) and (
                all(s["site"] != site_name for s in g["sources"]) or (volume and volume not in g["volumes"]))), None)
            if group is None:
                groups.append({**result, "sources": [entry], "volumes": [volume] if volume else []})
                continue
            if volume and volume not in group["volumes"]:
                group["volumes"] = sorted([*group["volumes"], volume])
            if any(s["site"] == site_name for s in group["sources"]):
                continue
            group["sources"].append(entry)
            for key in ("producer", "family", "country", "abv", "ibu", "volume_ml"):
                if group.get(key) in (None, ""):
                    group[key] = result.get(key)
    for group in groups:
        group.pop("url", None)
        image = next((s for s in group["sources"] if s["image"]), None)
        group["image"], group["image_site"] = (image["image"], image["site"]) if image else ("", "")
    if not groups and errors and len(errors) == len(names):
        first = next(iter(errors))
        raise sources.SourceError(errors[first], 503 if errors[first].endswith("_unavailable") else 502)
    return {"query": used or " ".join(query.split()) or " ".join(f"{producer} {name}".split()), "results": groups, "errors": errors}


def _empty(value) -> bool:
    return value is None or value == "" or value == [] or value == {}


def read_many(urls: list[str]) -> dict:
    """Lit les fiches d'une même bouteille sur plusieurs sites et les fusionne.

    Le site spécialisé donne le type, le nom, le producteur, le style… ; V and B d'abord pour les
    textes et conseils ; le degré le plus fréquent. Chaque champ garde la provenance de la fiche
    d'où vient sa valeur ; une autre valeur trouvée ailleurs est rendue dans `alternatives`."""
    named = []
    for url in urls:
        site_name = of_url(url)
        if site_name is None:
            raise sources.SourceError("lookup_url_invalid")
        if all(site_name != n for n, _ in named):
            named.append((site_name, url))
    named.sort(key=lambda pair: list(SITES).index(pair[0]))
    answers = _run({n: (lambda site=SITES[n], url=url: site.read(url)) for n, url in named})
    found = [(n, answers[n]) for n, _ in named if not isinstance(answers[n], sources.SourceError)]
    if not found:
        error = answers[named[0][0]]
        raise error
    primary_name, primary = found[0]
    if len(found) == 1:
        return {**primary, "sources": [{"site": primary_name, "url": primary["url"]}], "alternatives": {}}
    kind = primary["fields"]["type"]
    allowed = set(DETAILS.get(kind, cellar.SPIRIT_DETAILS))
    fields: dict = {"type": kind, "details": {}}
    origin: dict = {}
    alternatives: dict = {}
    keys = list(dict.fromkeys(k for _, f in found for k in f["fields"] if k not in ("type", "details")))
    detail_keys = list(dict.fromkeys(k for _, f in found for k in f["fields"].get("details", {}) if k in allowed and k != "source_url"))

    def values(key: str, detail: bool) -> list[tuple[str, object]]:
        out = []
        for site_name, f in found:
            if site_name != primary_name and f["fields"]["type"] != kind and key in ("subtype", "category", "style", "color"):
                continue
            value = (f["fields"].get("details", {}) if detail else f["fields"]).get(key)
            if not _empty(value):
                out.append((site_name, value))
        if key in VANDB_FIRST:
            out.sort(key=lambda pair: pair[0] != "vandb")
        if key == "abv" and out:
            counts = Counter(v for _, v in out)
            best = max(counts.values())
            out.sort(key=lambda pair: counts[pair[1]] != best)
        return out

    for key, detail in [(k, False) for k in keys] + [(k, True) for k in detail_keys]:
        candidates = values(key, detail)
        if not candidates:
            continue
        site_name, value = candidates[0]
        (fields["details"] if detail else fields)[key] = value
        origin[key] = next(f["origin"].get(key) for n, f in found if n == site_name) or {"source": SITES[site_name].SOURCE, "method": "read", "confidence": "high", "reader": ""}
        others = []
        for other_site, other in candidates[1:]:
            if other != value and all(o["value"] != other for o in others):
                others.append({"value": other, "source": SITES[other_site].SOURCE})
        if others:
            alternatives[key] = others
    fields["details"]["source_url"] = primary["url"]
    bottle = dict(primary["bottle"])
    for _, f in found[1:]:
        for key, value in f["bottle"].items():
            bottle.setdefault(key, value)
    photo = next(((n, f["photo_url"]) for n, f in found if f["photo_url"]), (None, None))
    return {
        "fields": fields, "origin": origin, "bottle": bottle, "barcode": next((f["barcode"] for _, f in found if f["barcode"]), None),
        "photo_url": photo[1], "photo_site": photo[0], "url": primary["url"],
        "sources": [{"site": n, "url": f["url"]} for n, f in found], "alternatives": alternatives,
    }
