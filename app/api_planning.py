"""API du planning des repas : la semaine du foyer, les repas, les réglages de la personne."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from . import planning, planning_shopping
from .auth import current_user_id, module_user, refuse
from .db import get_db
from .planning import PlanningError

router = APIRouter(prefix="/api/planning", dependencies=[Depends(module_user("planning"))])

Moment = Literal[planning.MOMENTS]  # type: ignore[valid-type]
DAY = Query(default=None, max_length=10)
# Un même objet Query servi à deux paramètres d'une route les lie au même nom : « day » lisait
# « start ». Chaque paramètre a donc le sien.
START = Query(default=None, max_length=10)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class MealIn(Strict):
    household_id: int
    day: str = Field(max_length=10)
    moment: Moment
    recipe_id: int | None = None
    label: str = Field(default="", max_length=planning.LABEL_MAX)
    servings: int | None = Field(default=None, ge=1, le=100)


class MealChange(Strict):
    servings: int | None = Field(default=None, ge=1, le=100)
    label: str | None = Field(default=None, max_length=planning.LABEL_MAX)


class MoveIn(Strict):
    day: str = Field(max_length=10)
    moment: Moment


class CookedIn(Strict):
    day: str = Field(max_length=10)


class SettingsIn(Strict):
    moments: list[Moment] = Field(min_length=1, max_length=len(planning.MOMENTS))


def _run(action):
    try:
        return action()
    except PlanningError as error:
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
def week(household: int | None = None, start: str | None = START, day: str | None = DAY,
         user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """La semaine qui contient `start` (par défaut celle d'aujourd'hui, `day`)."""
    today = _date(day)
    return _run(lambda: planning.week(conn, user_id, household, _date(start) if start else today, today))


@router.get("/shopping")
def shopping(household: int | None = None, start: str | None = START, day: str | None = DAY,
             from_moment: Moment | None = None, skip: str | None = Query(default=None, max_length=500),
             user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Courses de la semaine qui contient `start` : repas à venir, à partir de `from_moment`
    aujourd'hui, sauf les repas `skip` (identifiants séparés par des virgules)."""
    today = _date(day)
    try:
        skipped = [int(part) for part in skip.split(",") if part.strip()] if skip else []
    except ValueError:
        refuse("skip_invalid", 422)
    return _run(lambda: planning_shopping.shopping(conn, user_id, household, _date(start) if start else today, today, from_moment, skipped))


@router.get("/ideas")
def ideas(day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return planning.ideas(conn, user_id, _date(day))


@router.get("/settings")
def get_settings(user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return planning.settings(conn, user_id)


@router.put("/settings")
def put_settings(body: SettingsIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: planning.update_settings(conn, user_id, body.moments))


@router.post("/meals", status_code=201)
def add_meal(body: MealIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: planning.add(conn, user_id, body.household_id, body.day, body.moment, body.recipe_id, body.label, body.servings))


@router.get("/meals/{meal_id}")
def get_meal(meal_id: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: planning.meal(conn, meal_id, user_id))


@router.patch("/meals/{meal_id}")
def update_meal(meal_id: int, body: MealChange, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    changes = {k: getattr(body, k) for k in body.model_fields_set}
    return _run(lambda: planning.update(conn, meal_id, user_id, changes))


@router.post("/meals/{meal_id}/move")
def move_meal(meal_id: int, body: MoveIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: planning.move(conn, meal_id, user_id, body.day, body.moment))


@router.delete("/meals/{meal_id}", status_code=204)
def delete_meal(meal_id: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> Response:
    _run(lambda: planning.remove(conn, meal_id, user_id))
    return Response(status_code=204)


@router.post("/meals/{meal_id}/cooked")
def mark_cooked(meal_id: int, body: CookedIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: planning.mark_cooked(conn, meal_id, user_id, body.day))


@router.delete("/meals/{meal_id}/cooked")
def unmark_cooked(meal_id: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: planning.unmark_cooked(conn, meal_id, user_id))
