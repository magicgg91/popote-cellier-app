"""API des foyers : mes foyers, demandes pour entrer, personnes et accès."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from . import equipment, households
from .auth import current_user_id, refuse
from .db import get_db
from .households import HouseholdError

router = APIRouter(prefix="/api/households")
Level = Literal["none", "read", "write"]
EquipmentKey = Literal[equipment.KEYS]  # type: ignore[valid-type]


class NameIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=200)


class AccessIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stock: Level
    cellar: Level
    # None : toute la cave ; sinon les types visibles.
    cellar_types: list[str] | None = Field(default=None, max_length=10)
    # None : tous les emplacements ; sinon les emplacements de la cave visibles.
    cellar_places: list[int] | None = Field(default=None, max_length=200)


class AcceptIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    access: AccessIn


class MemberChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    access: AccessIn | None = None
    coowner: bool | None = None


class EquipmentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # None : rien de déclaré, le foyer est censé tout avoir.
    equipment: list[EquipmentKey] | None = Field(max_length=len(equipment.KEYS))


class AutoTranslateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    on: bool


class OwnerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: int


def _run(action):
    try:
        return action()
    except HouseholdError as error:
        refuse(error.code, error.status)


@router.get("")
def list_households(user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return households.overview(conn, user_id)


@router.post("", status_code=201)
def create_household(body: NameIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    household_id = _run(lambda: households.create(conn, user_id, body.name))
    return households.detail(conn, household_id, user_id)


@router.get("/{household_id}")
def get_household(household_id: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: households.detail(conn, household_id, user_id))


@router.patch("/{household_id}")
def rename_household(household_id: int, body: NameIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    _run(lambda: households.rename(conn, household_id, user_id, body.name))
    return households.detail(conn, household_id, user_id)


@router.put("/{household_id}/equipment")
def set_equipment(household_id: int, body: EquipmentIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Équipement de la cuisine du foyer : ceux qui gèrent le foyer seulement."""
    _run(lambda: households.set_equipment(conn, household_id, user_id, body.equipment))
    return households.detail(conn, household_id, user_id)


@router.put("/{household_id}/auto-translate")
def set_auto_translate(household_id: int, body: AutoTranslateIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    _run(lambda: households.set_auto_translate(conn, household_id, user_id, body.on))
    return households.detail(conn, household_id, user_id)


@router.delete("/{household_id}", status_code=204)
def delete_household(household_id: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> None:
    _run(lambda: households.delete(conn, household_id, user_id))


# --- Demandes : la personne demande ou annule ; le foyer accepte ou refuse.


@router.post("/{household_id}/request")
def ask_to_join(household_id: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    _run(lambda: households.request_join(conn, household_id, user_id))
    return households.overview(conn, user_id)


@router.delete("/{household_id}/request")
def cancel_request(household_id: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    households.cancel_request(conn, household_id, user_id)
    return households.overview(conn, user_id)


@router.post("/{household_id}/requests/{person}/accept")
def accept_request(household_id: int, person: int, body: AcceptIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    _run(lambda: households.accept(conn, household_id, user_id, person, body.access.model_dump()))
    return households.detail(conn, household_id, user_id)


@router.delete("/{household_id}/requests/{person}")
def refuse_request(household_id: int, person: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    _run(lambda: households.refuse(conn, household_id, user_id, person))
    return households.detail(conn, household_id, user_id)


# --- Personnes du foyer


@router.patch("/{household_id}/members/{person}")
def change_member(
    household_id: int, person: int, body: MemberChange, user_id: int = Depends(current_user_id), conn=Depends(get_db)
) -> dict:
    value = body.access.model_dump() if body.access else None
    _run(lambda: households.update_member(conn, household_id, user_id, person, value, body.coowner))
    return households.detail(conn, household_id, user_id)


@router.delete("/{household_id}/members/{person}")
def remove_member(household_id: int, person: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Retire une personne ; sur soi-même : quitter le foyer (renvoie alors la liste des foyers)."""
    _run(lambda: households.remove_member(conn, household_id, user_id, person))
    if person == user_id:
        return households.overview(conn, user_id)
    return households.detail(conn, household_id, user_id)


@router.post("/{household_id}/owner")
def give_ownership(household_id: int, body: OwnerIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    _run(lambda: households.transfer(conn, household_id, user_id, body.user_id))
    return households.detail(conn, household_id, user_id)
