"""API JSON de la personne connectée : profil, préférences, modules."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from . import updates, users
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
    """Réglages › À propos : version (commit de l'image), liens vers le projet, empreinte des pages."""
    return {**updates.about(), "build": request.app.state.build}


@router.get("/about/update")
def update_state(request: Request, user_id: int = Depends(current_user_id)) -> dict:
    """Mise à jour disponible ? Réponse gardée quelques heures pour toute l'instance."""
    return updates.check(request.app.state.settings.update_check)


@router.post("/about/update")
def update_check_now(request: Request, user_id: int = Depends(current_user_id)) -> dict:
    """« Vérifier » : redemande à GitHub (au plus une fois par minute)."""
    return updates.check(request.app.state.settings.update_check, force=True)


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
