"""API JSON de la personne connectée : profil, préférences, modules."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from . import __version__, users
from .auth import current_user_id
from .db import get_db

router = APIRouter(prefix="/api")


class SettingsChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    theme: Literal["light", "dark", "auto"] | None = None
    accent: str | None = None
    language: str | None = None
    onboarded: bool | None = None


class ModuleChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


@router.get("/me")
def me(user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return users.profile(conn, user_id)


@router.get("/about")
def about(request: Request, user_id: int = Depends(current_user_id)) -> dict:
    """Réglages › À propos : version de l'application et empreinte des pages servies."""
    return {"name": "Popote & Cellier", "version": __version__, "build": request.app.state.build, "license": "Apache-2.0"}


@router.patch("/me/settings")
def change_settings(change: SettingsChange, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    try:
        users.update_settings(conn, user_id, change.model_dump(exclude_none=True))
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return users.profile(conn, user_id)


@router.put("/me/modules/{module}")
def change_module(module: str, change: ModuleChange, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    try:
        users.set_module(conn, user_id, module, change.enabled)
    except KeyError as error:
        raise HTTPException(status_code=404, detail="Module inconnu") from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail={"code": "module_forbidden"}) from error
    return users.profile(conn, user_id)
