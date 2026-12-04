"""API du stock : stock du foyer affiché, produits, lots, emplacements."""

from __future__ import annotations

from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from . import stock
from .auth import current_user_id, refuse
from .db import get_db
from .stock import StockError

router = APIRouter(prefix="/api/stock")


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


class NewProductIn(ProductIn):
    household_id: int
    lots: list[LotIn] = Field(default_factory=list, max_length=50)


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
    return body.model_dump(include={"name", "brand", "category", "unit", "location_id", "threshold", "usual"})


@router.get("")
def overview(
    household: int | None = None, day: str | None = Query(default=None, max_length=10),
    user_id: int = Depends(current_user_id), conn=Depends(get_db),
) -> dict:
    return _run(lambda: stock.overview(conn, user_id, household, _day(day)))


@router.get("/products/{product_id}")
def get_product(product_id: int, day: str | None = Query(default=None, max_length=10), user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: stock.product(conn, product_id, user_id, _day(day)))


@router.post("/products", status_code=201)
def create_product(body: NewProductIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    product_id = _run(lambda: stock.create_product(conn, user_id, body.household_id, _product_fields(body), [lot.model_dump() for lot in body.lots]))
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


# --- Emplacements : chaque réponse renvoie la liste à jour du foyer.


@router.get("/locations")
def list_locations(household: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    access = _run(lambda: stock.require(conn, household, user_id))
    if access == "write":
        stock.ensure_locations(conn, household)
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
