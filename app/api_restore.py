"""Routes de la restauration (administrateurs seulement) : dépôt de l'archive et aperçu,
restauration confirmée, copies de la base et retour en arrière."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from . import audit, restore
from .api_admin import admin_id
from .auth import client_ip, refuse
from .db import get_db

router = APIRouter(prefix="/api/admin/restore")
# Une archive de famille avec ses photos : jusqu'à 4 Go.
MAX_ARCHIVE = 4 * 1024 * 1024 * 1024


class RestoreIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(max_length=32)
    keep_copy: bool = True
    confirm: bool


class RevertIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: bool


def _fail(error: restore.RestoreError):
    refuse(error.code, error.status)


@router.get("")
def overview(request: Request, user_id: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    data_dir = request.app.state.settings.data_dir
    restore.collect_photo_files(conn, data_dir)
    return {"backups": restore.backups(data_dir)}


@router.post("/upload", status_code=201)
async def upload(request: Request, user_id: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    """Le corps de la requête est l'archive ZIP elle-même ; rien ne change encore."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_ARCHIVE:
        raise HTTPException(status_code=413, detail={"code": "archive_too_large"})
    data_dir = request.app.state.settings.data_dir
    token, path = restore.new_upload(data_dir)
    size = 0
    try:
        with path.open("wb") as out:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_ARCHIVE:
                    raise HTTPException(status_code=413, detail={"code": "archive_too_large"})
                out.write(chunk)
        data = await run_in_threadpool(restore.read, path)
    except restore.RestoreError as error:
        path.unlink(missing_ok=True)
        _fail(error)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return {"token": token, "preview": restore.preview(conn, data, user_id, size)}


@router.delete("/upload/{token}", status_code=204)
def discard(token: str, request: Request, user_id: int = Depends(admin_id)) -> None:
    restore.discard(request.app.state.settings.data_dir, token)


@router.post("")
def run(body: RestoreIn, request: Request, user_id: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    if not body.confirm:
        refuse("confirm_required")
    data_dir = request.app.state.settings.data_dir
    try:
        path = restore.upload_path(data_dir, body.token)
        result = restore.restore(conn, data_dir, path, user_id, keep_copy=body.keep_copy)
    except restore.RestoreError as error:
        _fail(error)
    audit.record(conn, "restore", actor=user_id, ip=client_ip(request))
    return result


@router.post("/backups/{name}/revert")
def revert(name: str, body: RevertIn, request: Request, user_id: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    if not body.confirm:
        refuse("confirm_required")
    data_dir = request.app.state.settings.data_dir
    try:
        restore.revert(conn, data_dir, name)
    except restore.RestoreError as error:
        _fail(error)
    audit.record(conn, "restore_reverted", actor=user_id, ip=client_ip(request), detail=name)
    return {"backups": restore.backups(data_dir)}
