"""Sites où chercher et lire la fiche d'une bouteille (whisky.fr, Untappd) : erreur commune et
mise à jour d'une fiche déjà enregistrée. La fiche du site est relue, chaque champ comparé,
et la personne choisit ce qu'elle reprend ; une saisie de sa main n'est jamais remplacée d'office."""

from __future__ import annotations

import io

from PIL import Image, UnidentifiedImageError

THUMB_SIDE = 160


class SourceError(Exception):
    """Lecture impossible, expliquée par un code (traduit dans l'interface) et un statut HTTP."""

    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.code = code
        self.status = status



COLUMNS = ("name", "subtype", "producer", "country", "region", "vintage", "abv")


def _empty(value) -> bool:
    return value is None or value == "" or value == []


def _candidates(item: dict, found: dict) -> dict:
    """Valeurs du site comparables à la fiche : {champ: (valeur du site, valeur actuelle)}."""
    fields = found["fields"]
    same_type = fields.get("type") == item["type"]
    result = {}
    for key in COLUMNS:
        if key in fields and (same_type or key != "subtype"):
            result[key] = (fields[key], item.get(key))
    for key, value in (fields.get("details") or {}).items():
        # Une catégorie ou un style n'a de sens que pour le même type de spiritueux.
        if key == "source_url" or (not same_type and key in ("category", "style")):
            continue
        result[key] = (value, item["details"].get(key))
    return result


def changes(item: dict, found: dict, source: str) -> dict:
    """Champs qui diffèrent, chacun avec son état : « new » (champ vide), « changed » (valeur lue
    sur le site et laissée telle quelle : le site a changé), « edited » (saisie de la personne
    ou d'une autre source, à ne pas remplacer d'office) ; et la liste des champs identiques."""
    result, same = [], []
    for key, (value, current) in _candidates(item, found).items():
        if value == current:
            same.append(key)
            continue
        if _empty(current):
            status = "new"
        elif (item["provenance"].get(key) or {}).get("source") == source:
            status = "changed"
        else:
            status = "edited"
        result.append({"field": key, "value": value, "current": None if _empty(current) else current, "status": status})
    return {"changes": result, "same": same}


def updated_values(item: dict, found: dict, fields: list[str], source: str) -> tuple[dict, dict]:
    """Données complètes de la fiche avec les champs choisis repris du site, et leur provenance.
    Un champ qui n'est pas (ou plus) proposé est refusé."""
    candidates = _candidates(item, found)
    proposed = {c["field"] for c in changes(item, found, source)["changes"]}
    if any(f not in proposed for f in fields):
        raise SourceError(f"{source}_fields_invalid", 422)
    data = {key: item.get(key) for key in COLUMNS}
    data.update(type=item["type"], details=dict(item["details"]), photo_id=item.get("photo_id"))
    entry = {"source": source, "method": "read", "confidence": "high", "reader": ""}
    for key in fields:
        if key in COLUMNS:
            data[key] = candidates[key][0]
        else:
            data["details"][key] = candidates[key][0]
    return data, {key: dict(entry) for key in fields}


def thumbnail_jpeg(content: bytes) -> bytes:
    """Miniature JPEG d'une image téléchargée ; ValueError si ce n'est pas une image raisonnable."""
    try:
        with Image.open(io.BytesIO(content)) as image:
            if image.width * image.height > 40_000_000:
                raise ValueError("image trop grande")
            image = image.convert("RGB")
            image.thumbnail((THUMB_SIDE, THUMB_SIDE), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            image.save(out, "JPEG", quality=80)
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as error:
        raise ValueError("image illisible") from error
    return out.getvalue()
