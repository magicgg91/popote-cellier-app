"""API JSON de la personne connectée : profil, préférences, modules."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from . import accounts, changelog, updates, users
from .api_admin import admin_id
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


class ChangelogMark(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seen: StrictInt | None = Field(default=None, ge=0)
    dismissed: StrictInt | None = Field(default=None, ge=0)


@router.get("/changelog")
def changelog_entries(user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Réglages › À propos › Quoi de neuf : le journal de cette version, sans les lignes admin pour les autres."""
    admin = bool(accounts.get(conn, user_id)["is_admin"])
    entries = changelog.installed()
    return {"entries": changelog.entries_for(entries, admin), "installed": changelog.latest(entries), **changelog.state(conn, user_id, admin)}


@router.post("/me/changelog")
def changelog_mark(body: ChangelogMark, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Page ouverte (seen) ou bandeau fermé (dismissed) ; vaut pour tous les appareils du compte."""
    changelog.mark(conn, user_id, seen=body.seen, dismissed=body.dismissed)
    return changelog.state(conn, user_id, bool(accounts.get(conn, user_id)["is_admin"]))


@router.get("/changelog/next")
def changelog_next(request: Request, _: int = Depends(admin_id)) -> dict:
    """Admin : ce qu'apporte la prochaine version publiée (réponse gardée une heure)."""
    return updates.next_release(request.app.state.settings.update_check)


@router.post("/changelog/next")
def changelog_next_now(request: Request, _: int = Depends(admin_id)) -> dict:
    """« Vérifier maintenant » : au plus une fois par minute."""
    return updates.next_release(request.app.state.settings.update_check, force=True)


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
