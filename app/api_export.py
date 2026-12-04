"""Route d'export : téléchargement d'une archive ZIP (JSON et photos)."""

from __future__ import annotations

import tempfile
from collections.abc import Iterator
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from . import export, users
from .auth import current_user_id
from .db import get_db

router = APIRouter(prefix="/api")
CHUNK = 1024 * 1024


def _stream(file) -> Iterator[bytes]:
    try:
        while chunk := file.read(CHUNK):
            yield chunk
    finally:
        file.close()


# Route synchrone : la lecture des photos et l'écriture de l'archive se font à part.
@router.get("/export")
def download(
    request: Request,
    scope: Literal["me", "family"] = "me",
    user_id: int = Depends(current_user_id),
    conn=Depends(get_db),
) -> StreamingResponse:
    family = scope == "family"
    if family and not users.profile(conn, user_id)["user"]["is_admin"]:
        raise HTTPException(status_code=403, detail="Réservé aux administrateurs")
    data_dir = request.app.state.settings.data_dir
    data = export.snapshot(conn, data_dir, user_id, family)
    # Archive préparée en mémoire, ou sur disque au-delà de 16 Mo.
    file = tempfile.SpooledTemporaryFile(max_size=16 * 1024 * 1024)
    try:
        export.write_archive(data, data_dir, file)
        size = file.tell()
        file.seek(0)
    except BaseException:
        file.close()
        raise
    name = f"popote-export{'-famille' if family else ''}-{date.today().isoformat()}.zip"
    return StreamingResponse(
        _stream(file),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Content-Length": str(size),
            "Cache-Control": "no-store",
        },
    )
