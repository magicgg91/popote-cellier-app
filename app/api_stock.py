"""API du stock : stock du foyer affiché, produits, lots, emplacements."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from . import importer, openfoodfacts, photos, stock, stock_equivalences, stock_quick, stock_recipe, users
from .auth import current_user_id, module_user, refuse
from .db import get_db
from .stock import StockError

router = APIRouter(prefix="/api/stock", dependencies=[Depends(module_user("stock"))])
# Ce qui relie le stock aux recettes demande aussi le module Recettes.
RECIPES = [Depends(module_user("recipes"))]


class EquivalenceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    unit: str = Field(max_length=20)
    quantity: float


class LotIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quantity: float
    purchased_on: str | None = None
    use_by: str | None = None
    best_before: str | None = None


class ProductIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=500)
    brand: str = Field(default="", max_length=500)
    category: str = "other"
    unit: str = ""
    location_id: int | None = None
    threshold: float | None = None
    usual: bool = False
    barcode: str | None = Field(default=None, max_length=20)
    photo_id: str | None = Field(default=None, max_length=64)


class NewProductIn(ProductIn):
    household_id: int
    lots: list[LotIn] = Field(default_factory=list, max_length=50)
    # Confiance des champs lus sur Open Food Facts, envoyée à la création seulement.
    origin: dict[Literal[stock.PROVENANCE_FIELDS], Literal[stock.CONFIDENCES]] = Field(default_factory=dict)  # type: ignore[valid-type]


class LocationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=200)


class NewLocationIn(LocationIn):
    household_id: int


def _run(action):
    try:
        return action()
    except StockError as error:
        refuse(error.code, error.status)


def _day(day: str | None) -> date:
    """Jour de l'appareil (les dates « bientôt » en dépendent), sinon le jour UTC."""
    if day:
        try:
            return date.fromisoformat(day)
        except ValueError:
            refuse("date_invalid", 422)
    return datetime.now(timezone.utc).date()


def _product_fields(body: ProductIn) -> dict:
    return body.model_dump(include={"name", "brand", "category", "unit", "location_id", "threshold", "usual", "barcode", "photo_id"})


@router.get("")
def overview(
    request: Request, household: int | None = None, day: str | None = Query(default=None, max_length=10),
    user_id: int = Depends(current_user_id), conn=Depends(get_db),
) -> dict:
    language = users.language(conn, user_id, request.headers.get("accept-language", ""))
    return _run(lambda: stock.overview(conn, user_id, household, _day(day), language))


@router.get("/search")
def search(
    q: str = Query(default="", max_length=200), limit: int = Query(default=5, ge=1, le=50),
    day: str | None = Query(default=None, max_length=10), user_id: int = Depends(current_user_id), conn=Depends(get_db),
) -> dict:
    return _run(lambda: stock.search(conn, user_id, q, _day(day), limit))


@router.get("/products/{product_id}")
def get_product(product_id: int, day: str | None = Query(default=None, max_length=10), user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: stock.product(conn, product_id, user_id, _day(day)))


@router.post("/products", status_code=201)
def create_product(body: NewProductIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    product_id = _run(lambda: stock.create_product(conn, user_id, body.household_id, _product_fields(body), [lot.model_dump() for lot in body.lots], body.origin))
    return stock.product(conn, product_id, user_id, _day(None))


@router.put("/products/{product_id}")
def update_product(product_id: int, body: ProductIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    _run(lambda: stock.update_product(conn, product_id, user_id, _product_fields(body)))
    return stock.product(conn, product_id, user_id, _day(None))


@router.delete("/products/{product_id}", status_code=204)
def delete_product(product_id: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> None:
    _run(lambda: stock.delete_product(conn, product_id, user_id))


@router.post("/products/{product_id}/lots", status_code=201)
def add_lot(product_id: int, body: LotIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    _run(lambda: stock.add_lot(conn, product_id, user_id, body.model_dump()))
    return stock.product(conn, product_id, user_id, _day(None))


@router.put("/lots/{lot_id}")
def update_lot(lot_id: int, body: LotIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    product_id = _run(lambda: stock.update_lot(conn, lot_id, user_id, body.model_dump()))
    return stock.product(conn, product_id, user_id, _day(None))


@router.delete("/lots/{lot_id}")
def delete_lot(lot_id: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    product_id = _run(lambda: stock.delete_lot(conn, lot_id, user_id))
    return stock.product(conn, product_id, user_id, _day(None))


# --- Équivalences d'un produit (« 1 tasse = 120 g ») : la fiche du produit est renvoyée.


@router.post("/products/{product_id}/equivalences", status_code=201)
def add_equivalence(product_id: int, body: EquivalenceIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    _run(lambda: stock_equivalences.save(conn, user_id, product_id, body.unit, body.quantity))
    return stock.product(conn, product_id, user_id, _day(None))


@router.put("/equivalences/{equivalence_id}")
def update_equivalence(equivalence_id: int, body: EquivalenceIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    product_id = _run(lambda: stock_equivalences.update(conn, user_id, equivalence_id, body.unit, body.quantity))
    return stock.product(conn, product_id, user_id, _day(None))


@router.delete("/equivalences/{equivalence_id}")
def delete_equivalence(equivalence_id: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    product_id = _run(lambda: stock_equivalences.delete(conn, user_id, equivalence_id))
    return stock.product(conn, product_id, user_id, _day(None))


# --- Code-barres : produit déjà en stock, sinon brouillon lu sur Open Food Facts.


@router.get("/barcode/{code}")
def barcode(code: str, household: int, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    _run(lambda: stock.require(conn, household, user_id, write=True))
    if not openfoodfacts.valid_barcode(code):
        refuse("barcode_invalid", 422)
    known = stock.find_by_barcode(conn, household, code)
    if known is not None:
        return {"barcode": code, "product_id": known}
    try:
        found = openfoodfacts.lookup(code, users.language(conn, user_id, request.headers.get("accept-language", "")))
    except openfoodfacts.Unavailable:
        return {"barcode": code, "product_id": None, "found": False, "unavailable": True}
    if found is None:
        return {"barcode": code, "product_id": None, "found": False}
    fields, origin = found["fields"], found["provenance"]
    photo_url = fields.pop("photo_url", None)
    fields["photo_id"] = None
    if photo_url:
        # La photo est gardée tout de suite ; sans produit enregistré, elle part avec les photos orphelines.
        try:
            _, _, content = importer.fetch(photo_url, photos.MAX_BYTES, accept="image/avif,image/webp,image/*;q=0.8", user_agent=openfoodfacts.USER_AGENT)
            fields["photo_id"] = photos.store(conn, request.app.state.settings.data_dir, content, user_id)["id"]
            origin["photo"] = "high"
        except (importer.ImportFailed, photos.InvalidImage):
            pass
    return {"barcode": code, "product_id": None, "found": True, "fields": fields, "origin": origin}


# --- Saisie rapide : aperçu sans rien écrire, puis ajout de la liste relue.


class QuickTextIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    household_id: int
    text: str = Field(max_length=stock_quick.MAX_TEXT)


class QuickItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: int | None = None
    name: str = Field(default="", max_length=500)
    quantity: float
    unit: str = ""
    location_id: int | None = None


class QuickAddIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    household_id: int
    items: list[QuickItemIn] = Field(max_length=stock_quick.MAX_ITEMS)


@router.post("/quick/preview")
def quick_preview(body: QuickTextIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: stock_quick.preview(conn, user_id, body.household_id, body.text))


@router.post("/quick")
def quick_add(
    body: QuickAddIn, day: str | None = Query(default=None, max_length=10), user_id: int = Depends(current_user_id), conn=Depends(get_db),
) -> dict:
    today = _day(day).isoformat()
    return _run(lambda: stock_quick.apply(conn, user_id, body.household_id, [item.model_dump() for item in body.items], today))


# --- Recette et stock : ce qui manque, associations retenues, retrait après cuisson.


class LinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    household_id: int
    ingredient: str = Field(max_length=500)
    # Absent ou nul : l'ingrédient n'est pas suivi dans le stock.
    product_id: int | None = None


class DeductItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: int
    quantity: float
    # Équivalence à retenir pour le produit (« 1 tasse = 120 g »).
    remember: EquivalenceIn | None = None


class DeductIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    household_id: int
    recipe_id: int | None = None
    items: list[DeductItemIn] = Field(max_length=200)


@router.get("/recipe/{recipe_id}", dependencies=RECIPES)
def recipe_check(
    recipe_id: int, household: int | None = None, servings: int | None = Query(default=None, ge=1, le=100),
    day: str | None = Query(default=None, max_length=10), user_id: int = Depends(current_user_id), conn=Depends(get_db),
) -> dict:
    return _run(lambda: stock_recipe.check(conn, user_id, recipe_id, household, servings, _day(day)))


@router.get("/suggestions", dependencies=RECIPES)
def suggestions(
    household: int | None = None, day: str | None = Query(default=None, max_length=10),
    user_id: int = Depends(current_user_id), conn=Depends(get_db),
) -> dict:
    """« Avec mon stock » : recettes faisables ou presque avec le stock du foyer."""
    return _run(lambda: stock_recipe.suggest(conn, user_id, household, _day(day)))


@router.put("/links", status_code=204, dependencies=RECIPES)
def remember_link(body: LinkIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> None:
    _run(lambda: stock_recipe.remember(conn, user_id, body.household_id, body.ingredient, body.product_id))


@router.delete("/links", status_code=204, dependencies=RECIPES)
def forget_link(household: int, ingredient: str = Query(max_length=500), user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> None:
    _run(lambda: stock_recipe.forget(conn, user_id, household, ingredient))


@router.post("/deduct", dependencies=RECIPES)
def deduct(body: DeductIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: stock_recipe.deduct(conn, user_id, body.household_id, [item.model_dump() for item in body.items], body.recipe_id))


# --- Emplacements : chaque réponse renvoie la liste à jour du foyer.


@router.get("/locations")
def list_locations(request: Request, household: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    access = _run(lambda: stock.require(conn, household, user_id))
    if access == "write":
        stock.ensure_locations(conn, household, users.language(conn, user_id, request.headers.get("accept-language", "")))
    return {"locations": stock.locations(conn, household), "access": access}


@router.post("/locations", status_code=201)
def add_location(body: NewLocationIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    _run(lambda: stock.add_location(conn, body.household_id, user_id, body.name))
    return {"locations": stock.locations(conn, body.household_id), "access": "write"}


@router.patch("/locations/{location_id}")
def rename_location(location_id: int, body: LocationIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    household_id = _run(lambda: stock.rename_location(conn, location_id, user_id, body.name))
    return {"locations": stock.locations(conn, household_id), "access": "write"}


@router.delete("/locations/{location_id}")
def delete_location(location_id: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    household_id = _run(lambda: stock.delete_location(conn, location_id, user_id))
    return {"locations": stock.locations(conn, household_id), "access": "write"}
