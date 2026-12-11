"""API des repas partagés : mes repas, un repas, ses comptes invités, les réponses et qui apporte quoi."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from . import meals, planning_shopping
from .auth import current_user_id, module_user, refuse
from .db import get_db
from .meals import MealError

router = APIRouter(prefix="/api/meals", dependencies=[Depends(module_user("meals"))])
DAY = Query(default=None, max_length=10)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NeedIn(Strict):
    id: int | None = None
    kind: Literal["aperitif", "starter", "main", "dessert", "drinks", "custom"]
    label: str = Field(default="", max_length=meals.NEED_LABEL_MAX)
    wanted: int = Field(default=0, ge=0, le=meals.WANTED_MAX)


class MealIn(Strict):
    household_id: int
    title: str = Field(max_length=meals.TITLE_MAX)
    day: str = Field(max_length=10)
    time: str = Field(default="", max_length=5)
    place: str = Field(default="", max_length=meals.PLACE_MAX)
    note: str = Field(default="", max_length=meals.NOTE_MAX)
    host_name: str = Field(default="", max_length=meals.HOST_MAX)
    show_responses: bool = True
    needs: list[NeedIn] | None = Field(default=None, max_length=meals.NEEDS_MAX)


class MealChange(Strict):
    title: str | None = Field(default=None, max_length=meals.TITLE_MAX)
    day: str | None = Field(default=None, max_length=10)
    time: str | None = Field(default=None, max_length=5)
    place: str | None = Field(default=None, max_length=meals.PLACE_MAX)
    note: str | None = Field(default=None, max_length=meals.NOTE_MAX)
    host_name: str | None = Field(default=None, max_length=meals.HOST_MAX)
    show_responses: bool | None = None
    cancelled: bool | None = None
    needs: list[NeedIn] | None = Field(default=None, max_length=meals.NEEDS_MAX)


class GuestIn(Strict):
    user_id: int


class AnswerIn(Strict):
    name: str = Field(max_length=meals.NAME_MAX)
    status: Literal["yes", "maybe", "no"]
    people: int = Field(default=1, ge=1, le=meals.PEOPLE_MAX)
    note: str = Field(default="", max_length=meals.WORD_MAX)


class ContributionIn(Strict):
    need_id: int | None = None
    text: str = Field(max_length=meals.CONTRIBUTION_MAX)
    people: int | None = Field(default=None, ge=1, le=meals.FOR_MAX)
    origin: Literal["made", "bought", "any"] = "any"
    recipe_url: str = Field(default="", max_length=meals.URL_MAX)
    # Raccourcis : une recette du livre (portions), une bouteille de la cave (nombre).
    recipe_id: int | None = None
    servings: int | None = Field(default=None, ge=1, le=meals.FOR_MAX)
    cellar_item: int | None = None
    bottles: int | None = Field(default=None, ge=1, le=meals.BOTTLES_MAX)


def _run(action):
    try:
        return action()
    except MealError as error:
        refuse(error.code, error.status)


def _date(value: str | None) -> date:
    """Jour de l'appareil, sinon le jour UTC."""
    if value:
        try:
            return date.fromisoformat(value)
        except ValueError:
            refuse("date_invalid", 422)
    return datetime.now(timezone.utc).date()


@router.get("")
def my_meals(day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return meals.listing(conn, user_id, _date(day))


@router.post("", status_code=201)
def create_meal(body: MealIn, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    fields = body.model_dump(exclude={"household_id"})
    if body.needs is None:
        fields.pop("needs")
    return _run(lambda: meals.create(conn, user_id, body.household_id, fields, _date(day)))


@router.get("/{meal_id}")
def get_meal(meal_id: int, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: meals.detail(conn, meal_id, user_id, _date(day)))


@router.patch("/{meal_id}")
def update_meal(meal_id: int, body: MealChange, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    dumped = body.model_dump()
    changes = {key: dumped[key] for key in body.model_fields_set if dumped[key] is not None}
    return _run(lambda: meals.update(conn, meal_id, user_id, changes, _date(day)))


@router.delete("/{meal_id}", status_code=204)
def delete_meal(meal_id: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> Response:
    _run(lambda: meals.remove(conn, meal_id, user_id))
    return Response(status_code=204)


@router.get("/{meal_id}/accounts")
def invitable_accounts(meal_id: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return {"accounts": _run(lambda: meals.candidates(conn, meal_id, user_id))}


@router.post("/{meal_id}/guests")
def add_guest(meal_id: int, body: GuestIn, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: meals.add_guest(conn, meal_id, user_id, body.user_id, _date(day)))


@router.delete("/{meal_id}/guests/{guest_id}")
def remove_guest(meal_id: int, guest_id: int, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: meals.remove_guest(conn, meal_id, user_id, guest_id, _date(day)))


@router.put("/{meal_id}/response")
def answer(meal_id: int, body: AnswerIn, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: meals.respond(conn, meal_id, user_id, body.model_dump(), _date(day)))


@router.delete("/{meal_id}/response")
def withdraw(meal_id: int, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: meals.withdraw(conn, meal_id, user_id, _date(day)))


@router.delete("/{meal_id}/responses/{response_id}")
def remove_response(meal_id: int, response_id: int, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: meals.remove_response(conn, meal_id, user_id, response_id, _date(day)))


@router.post("/{meal_id}/contributions", status_code=201)
def add_contribution(meal_id: int, body: ContributionIn, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: meals.add_contribution(conn, meal_id, user_id, body.model_dump(), _date(day)))


@router.patch("/{meal_id}/contributions/{contribution_id}")
def update_contribution(meal_id: int, contribution_id: int, body: ContributionIn, day: str | None = DAY,
                        user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    values = body.model_dump(exclude={"recipe_id", "cellar_item"}, exclude_unset=False)
    if "servings" not in body.model_fields_set:
        values.pop("servings")
    if "bottles" not in body.model_fields_set:
        values.pop("bottles")
    return _run(lambda: meals.update_contribution(conn, meal_id, user_id, contribution_id, values, _date(day)))


@router.delete("/{meal_id}/contributions/{contribution_id}")
def remove_contribution(meal_id: int, contribution_id: int, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: meals.remove_contribution(conn, meal_id, user_id, contribution_id, _date(day)))


@router.get("/{meal_id}/shopping")
def shopping(meal_id: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Courses du repas : les recettes que nous apportons, face au stock (rien n'est retiré)."""
    return _run(lambda: planning_shopping.for_shared_meal(conn, user_id, meal_id))
