"""API des notifications : liste, lecture, réglages et appareils (notifications du téléphone)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from . import notifications, sessions, users
from .auth import current_user_id, refuse
from .db import get_db
from .notifications import NotificationError

router = APIRouter(prefix="/api/notifications")


class ReadIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Absent : toutes.
    ids: list[int] | None = Field(default=None, max_length=notifications.LIST_LIMIT)


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kinds: dict[str, bool] | None = Field(default=None, max_length=len(notifications.KINDS))
    digest_hour: int | None = None
    timezone: str | None = Field(default=None, max_length=60)


class KeysIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    p256dh: str = Field(max_length=200)
    auth: str = Field(max_length=100)


class SubscriptionIn(BaseModel):
    # Le navigateur ajoute parfois d'autres champs (expirationTime) : ignorés.
    endpoint: str = Field(max_length=1000)
    keys: KeysIn


class EndpointIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    endpoint: str = Field(max_length=1000)


def _run(action):
    try:
        return action()
    except NotificationError as error:
        refuse(error.code, error.status)


@router.get("")
def get_notifications(user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return notifications.listing(conn, user_id)


@router.get("/count")
def get_count(user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return notifications.count(conn, user_id)


@router.post("/read")
def post_read(body: ReadIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return notifications.mark_read(conn, user_id, body.ids)


@router.get("/settings")
def get_settings(request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return {**notifications.settings(conn, user_id), "push_key": notifications.push_key(conn, request.app.state.sealer)}


@router.put("/settings")
def put_settings(body: SettingsIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    result = _run(lambda: notifications.update_settings(conn, user_id, body.kinds, body.digest_hour, body.timezone))
    return {**result, "push_key": notifications.push_key(conn, request.app.state.sealer)}


@router.post("/devices")
def post_device(body: SubscriptionIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    session_id = sessions.key(request.session.get("sid"))
    result = _run(lambda: notifications.subscribe(conn, user_id, body.endpoint, body.keys.p256dh, body.keys.auth, session_id=session_id))
    return {**result, "push_key": notifications.push_key(conn, request.app.state.sealer)}


@router.post("/devices/remove")
def remove_device(body: EndpointIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return {**notifications.unsubscribe(conn, user_id, body.endpoint), "push_key": notifications.push_key(conn, request.app.state.sealer)}


@router.post("/test")
def post_test(request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    language = users.language(conn, user_id, request.headers.get("accept-language", ""))
    app = request.app.state
    return _run(lambda: notifications.send_test(conn, app.sealer, app.settings, user_id, language))
