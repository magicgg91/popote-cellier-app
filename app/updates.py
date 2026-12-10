"""Version en service et vérification d'une mise à jour, comme la page À propos de Listo.

Le commit et le dépôt sont inscrits dans l'image à sa construction (POPOTE_COMMIT,
POPOTE_SOURCE ; voir le Dockerfile). Le serveur compare ce commit à la branche
principale par l'API publique de GitHub, sans rien envoyer d'autre, et garde la
réponse quelques heures pour toute l'instance. POPOTE_UPDATE_CHECK=off coupe la
vérification.
"""

from __future__ import annotations

import logging
import os
import re
import threading
from datetime import datetime, timedelta, timezone

import httpx

from . import __version__

log = logging.getLogger("popote")

# Dépôt du projet ; une image construite depuis un autre dépôt (un fork) donne le sien.
DEFAULT_SOURCE = "magicgg91/popote-cellier-app"
BRANCH = "main"
API = "https://api.github.com"
TIMEOUT = 5.0
# Une réponse sert 6 heures ; « Vérifier » la redemande, au plus une fois par minute.
MAX_AGE = timedelta(hours=6)
MIN_INTERVAL = timedelta(minutes=1)

_SHA = re.compile(r"^[0-9a-f]{7,40}$")
_REPO = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")

transport: httpx.BaseTransport | None = None
_lock = threading.Lock()
_cache: dict = {}


def now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def commit(env: dict[str, str] | None = None) -> str:
    """Commit de l'image, vide hors image (développement)."""
    value = (os.environ if env is None else env).get("POPOTE_COMMIT", "").strip().lower()
    return value if _SHA.match(value) else ""


def source(env: dict[str, str] | None = None) -> str:
    value = (os.environ if env is None else env).get("POPOTE_SOURCE", "").strip()
    return value if _REPO.match(value) else DEFAULT_SOURCE


def about(env: dict[str, str] | None = None) -> dict:
    """Ce que montre la page À propos, sans appel réseau."""
    sha, repo = commit(env), source(env)
    return {
        "name": "Popote & Cellier",
        "version": sha[:7] if sha else __version__,
        "commit": sha,
        "commit_url": f"https://github.com/{repo}/commit/{sha}" if sha else "",
        "author": repo.split("/")[0],
        "author_url": f"https://github.com/{repo.split('/')[0]}",
        "project_url": f"https://github.com/{repo}",
        "license": "Apache-2.0",
    }


def _ask(repo: str, sha: str) -> dict:
    """Compare le commit en service à la branche principale."""
    url = f"{API}/repos/{repo}/compare/{sha}...{BRANCH}"
    headers = {"Accept": "application/vnd.github+json", "User-Agent": f"PopoteCellier/{__version__}"}
    try:
        with httpx.Client(timeout=TIMEOUT, follow_redirects=False, transport=transport, headers=headers) as client:
            response = client.get(url)
        if response.status_code != 200:
            log.info("Vérification des mises à jour : GitHub répond %s", response.status_code)
            return {"status": "unknown"}
        data = response.json()
        behind = int(data.get("ahead_by") or 0)
        state = data.get("status")
    except (httpx.HTTPError, ValueError, TypeError) as error:
        log.info("Vérification des mises à jour impossible : %s", error)
        return {"status": "unknown"}
    if state == "identical" or (state == "behind" and behind == 0):
        return {"status": "up_to_date"}
    if state in ("ahead", "diverged") and behind > 0:
        return {"status": "available", "behind": behind, "compare_url": f"https://github.com/{repo}/compare/{sha}...{BRANCH}"}
    return {"status": "unknown"}


def check(enabled: bool, force: bool = False, env: dict[str, str] | None = None) -> dict:
    """État de la mise à jour : up_to_date, available, unknown, disabled ou dev.

    La réponse gardée sert tant qu'elle a moins de MAX_AGE ; force la redemande,
    au plus une fois par MIN_INTERVAL.
    """
    if not enabled:
        return {"status": "disabled"}
    sha, repo = commit(env), source(env)
    if not sha:
        return {"status": "dev"}
    key = (repo, sha)
    with _lock:
        cached = _cache.get(key)
        moment = now()
        if cached:
            age = moment - cached["at"]
            if age < (MIN_INTERVAL if force else MAX_AGE):
                return {**cached["result"], "checked_at": _iso(cached["at"])}
        result = _ask(repo, sha)
        _cache.clear()
        _cache[key] = {"at": moment, "result": result}
        return {**result, "checked_at": _iso(moment)}


def forget() -> None:
    """Vide la réponse gardée (tests)."""
    with _lock:
        _cache.clear()
