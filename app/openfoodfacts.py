"""Lecture d'un produit sur Open Food Facts par son code-barres.

Base libre et collaborative, en lecture publique : seul le code-barres est
envoyé. Le résultat est un brouillon de fiche que la personne relit avant
d'enregistrer ; chaque champ lu porte sa provenance et son niveau de confiance.
"""

from __future__ import annotations

import json
import re

from . import __version__, importer

API = "https://world.openfoodfacts.org/api/v2/product/{code}.json"
FIELDS = "brands,quantity,product_quantity,product_quantity_unit,image_front_url"
# Langues de l'interface : le nom est pris dans celle de la personne, sinon le nom
# principal du produit, sinon le français.
LANGUAGES = ("fr", "en")
# Open Food Facts demande que chaque application se nomme.
USER_AGENT = f"PopoteCellier/{__version__} (+https://github.com/magicgg91/popote-cellier-app)"
SOURCE = "openfoodfacts"
MAX_BYTES = 512 * 1024

_QUANTITY = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*(g|gr|kg|ml|cl|l|lt|litres?)\s*$", re.IGNORECASE)
_UNITS = {"g": "g", "gr": "g", "kg": "kg", "ml": "ml", "cl": "cl", "l": "l", "lt": "l", "litre": "l", "litres": "l"}


class Unavailable(Exception):
    """Open Food Facts n'a pas répondu (réseau, délai, erreur du service)."""


def valid_barcode(code: str) -> bool:
    """Code EAN-8, UPC-A, EAN-13 ou GTIN-14, clé de contrôle comprise."""
    if not code.isascii() or not code.isdigit() or len(code) not in (8, 12, 13, 14):
        return False
    digits = [int(c) for c in reversed(code[:-1])]
    total = sum(d * (3 if i % 2 == 0 else 1) for i, d in enumerate(digits))
    return (10 - total % 10) % 10 == int(code[-1])


def package(product: dict) -> tuple[float, str] | None:
    """Quantité du paquet (« 500 g », « 1,5 L ») ; rien pour un lot (« 6 x 125 g »)."""
    match = _QUANTITY.match(str(product.get("quantity") or ""))
    if match:
        return float(match.group(1).replace(",", ".")), _UNITS[match.group(2).lower()]
    amount, unit = product.get("product_quantity"), str(product.get("product_quantity_unit") or "").lower()
    try:
        amount = float(amount)
    except (TypeError, ValueError):
        return None
    return (amount, unit) if amount > 0 and unit in ("g", "ml") else None


def _name_keys(language: str) -> list[str]:
    """Champs du nom, dans l'ordre de préférence pour cette langue."""
    language = language if language in LANGUAGES else "fr"
    keys = [f"product_name_{language}", "product_name", "product_name_fr", f"generic_name_{language}", "generic_name", "generic_name_fr"]
    return list(dict.fromkeys(keys))


def lookup(code: str, language: str = "fr") -> dict | None:
    """Brouillon de fiche, ou None si le produit n'est pas dans la base.
    language : langue de la personne, pour le nom du produit."""
    try:
        _, _, content = importer.fetch(
            API.format(code=code) + "?fields=" + ",".join([*_name_keys(language), FIELDS]), MAX_BYTES, accept="application/json", user_agent=USER_AGENT,
        )
    except importer.ImportFailed as error:
        # La v2 répond 404 quand le code est inconnu.
        if error.status == 404:
            return None
        raise Unavailable(str(error)) from error
    try:
        data = json.loads(content)
    except ValueError as error:
        raise Unavailable("réponse illisible") from error
    product = data.get("product") if isinstance(data, dict) and data.get("status") == 1 else None
    if not isinstance(product, dict):
        return None
    return draft(product, language)


def draft(product: dict, language: str = "fr") -> dict:
    """Champs utiles et leur provenance ; un champ absent reste vide."""
    fields: dict = {}
    provenance: dict = {}
    name = next((str(product.get(k) or "").strip() for k in _name_keys(language) if str(product.get(k) or "").strip()), "")
    if name:
        fields["name"] = " ".join(name.split())[:120]
        provenance["name"] = "high"
    brand = str(product.get("brands") or "").split(",")[0].strip()
    if brand:
        fields["brand"] = brand[:80]
        provenance["brand"] = "high"
    size = package(product)
    if size:
        fields["unit"], fields["quantity"] = size[1], size[0]
        # Déduit du texte « quantité » de la base : à vérifier.
        provenance["unit"] = "medium"
    image = str(product.get("image_front_url") or "")
    if image.startswith("https://"):
        fields["photo_url"] = image
    return {"fields": fields, "provenance": provenance}
