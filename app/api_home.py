"""API de l'accueil : contenu des tuiles et disposition propre à chaque personne."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from . import home
from .auth import current_user_id
from .db import get_db

router = APIRouter(prefix="/api")


class TileIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(max_length=40)
    width: str = Field(max_length=10)
    content: str = Field(default="", max_length=10)


class LayoutIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tiles: list[TileIn] = Field(max_length=50)


def _day(value: str | None) -> date:
    """Date du jour de l'appareil (fuseau de la famille), à un jour près de
    celle du serveur ; sinon la date du serveur."""
    server = date.today()  # fuseau du serveur (variable TZ)
    if value:
        try:
            day = date.fromisoformat(value)
        except ValueError:
            day = None
        if day and abs(day - server) <= timedelta(days=1):
            return day
    return server


def _layout(conn, user_id: int) -> dict:
    return {
        "tiles": home.layout(conn, user_id),
        "catalog": home.catalog(conn, user_id),
        "default": home.DEFAULT_LAYOUT,
    }


@router.get("/home")
def get_home(day: str | None = Query(None, max_length=10), user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return home.home(conn, user_id, _day(day))


@router.get("/me/tiles")
def get_tiles(user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _layout(conn, user_id)


@router.put("/me/tiles")
def put_tiles(body: LayoutIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    try:
        home.save_layout(conn, user_id, [t.model_dump() for t in body.tiles])
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return _layout(conn, user_id)


@router.delete("/me/tiles")
def reset_tiles(user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    home.reset_layout(conn, user_id)
    return _layout(conn, user_id)
