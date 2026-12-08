"""API des statistiques : une route par module (cave, recettes), chacune soumise à son module."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query

from . import stats
from .api_cellar import DAY, _day
from .auth import current_user_id, module_user, refuse
from .cellar import CellarError
from .db import get_db

cellar_router = APIRouter(prefix="/api/stats", dependencies=[Depends(module_user("cellar"))])
recipes_router = APIRouter(prefix="/api/stats", dependencies=[Depends(module_user("recipes"))])

Period = Literal[stats.PERIODS]  # type: ignore[valid-type]


def _run(action):
    try:
        return action()
    except (CellarError, stats.StatsError) as error:
        refuse(error.code, error.status)


@cellar_router.get("/cellar")
def cellar_stats(
    household: int | None = None,
    period: Period = "12m",
    type: str | None = Query(default=None, max_length=20),
    day: str | None = DAY,
    user_id: int = Depends(current_user_id),
    conn=Depends(get_db),
) -> dict:
    return _run(lambda: stats.cellar_stats(conn, user_id, household, period, type or None, _day(day)))


@recipes_router.get("/recipes")
def recipe_stats(
    scope: Literal[stats.SCOPES] = "me",  # type: ignore[valid-type]
    period: Period = "12m",
    day: str | None = DAY,
    user_id: int = Depends(current_user_id),
    conn=Depends(get_db),
) -> dict:
    return _run(lambda: stats.recipe_stats(conn, user_id, scope, period, _day(day)))
