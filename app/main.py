"""Point d'entrée : application FastAPI qui sert l'API et les pages."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from . import __version__
from .config import Settings
from .db import connect, migrate

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
log = logging.getLogger("popote")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        conn = connect(settings.db_path)
        applied = migrate(conn)
        if applied:
            log.info("Migrations appliquées : %s", applied)
        app.state.db = conn
        yield
        conn.close()

    app = FastAPI(title="Popote & Cellier", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.settings = settings

    @app.get("/api/health")
    def health() -> dict[str, str]:
        app.state.db.execute("SELECT 1")
        return {"status": "ok", "version": __version__}

    # Les pages statiques en dernier : l'API reste prioritaire.
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app


app = create_app()
