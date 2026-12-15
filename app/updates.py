"""Version en service et vérification d'une mise à jour, comme la page À propos de Listo.

Le commit et le dépôt sont inscrits dans l'image à sa construction (POPOTE_COMMIT,
POPOTE_SOURCE ; voir le Dockerfile). Le serveur compare ce commit à la branche
principale par l'API publique de GitHub, sans rien envoyer d'autre, et garde la
réponse quelques heures pour toute l'instance. POPOTE_UPDATE_CHECK=off coupe la
vérification.

Pour l'administrateur, Quoi de neuf montre aussi ce qu'apporte la dernière image
publiée et pas encore installée : son journal (web/changelog.json) est lu sur
GitHub, au plus une fois par heure.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
from datetime import UTC, datetime, timedelta

import httpx

from . import __version__, changelog

log = logging.getLogger("popote")

# Dépôt du projet ; une image construite depuis un autre dépôt (un fork) donne le sien.
DEFAULT_SOURCE = "magicgg91/popote-cellier-app"
BRANCH = "main"
API = "https://api.github.com"
TIMEOUT = 5.0
# Une réponse sert 6 heures ; « Vérifier » la redemande, au plus une fois par minute.
MAX_AGE = timedelta(hours=6)
MIN_INTERVAL = timedelta(minutes=1)
# Version à venir (admin) : réponse gardée une heure ; journal distant de 512 Kio au plus.
NEXT_MAX_AGE = timedelta(hours=1)
NEXT_MAX_BYTES = 512 * 1024
NEXT_MAX_ENTRIES = 10
# Workflow qui publie l'image : son dernier passage réussi sur main est la version disponible.
IMAGE_WORKFLOW = "docker.yml"

_SHA = re.compile(r"^[0-9a-f]{7,40}$")
_REPO = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")

transport: httpx.BaseTransport | None = None
_lock = threading.Lock()
_cache: dict = {}
_next_cache: dict = {}


def now() -> datetime:
    return datetime.now(UTC)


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


def _get(client: httpx.Client, url: str, accept: str = "application/vnd.github+json") -> bytes | None:
    """Corps d'une réponse 200, au plus NEXT_MAX_BYTES ; None sinon."""
    with client.stream("GET", url, headers={"Accept": accept}) as response:
        if response.status_code != 200:
            log.info("Version à venir : GitHub répond %s", response.status_code)
            return None
        body = b""
        for chunk in response.iter_bytes():
            body += chunk
            if len(body) > NEXT_MAX_BYTES:
                log.info("Version à venir : réponse trop grande")
                return None
        return body


def _ask_next(repo: str, sha: str, installed: set[int]) -> dict:
    """Entrées du journal de la dernière image publiée qui ne sont pas encore installées."""
    headers = {"User-Agent": f"PopoteCellier/{__version__}"}
    try:
        with httpx.Client(timeout=TIMEOUT, follow_redirects=False, transport=transport, headers=headers) as client:
            runs = _get(client, f"{API}/repos/{repo}/actions/workflows/{IMAGE_WORKFLOW}/runs?branch={BRANCH}&status=success&event=push&per_page=1")
            if runs is None:
                return {"status": "unknown"}
            found = json.loads(runs).get("workflow_runs") or []
            head = str(found[0].get("head_sha") or "").lower() if found else ""
            if not _SHA.match(head):
                return {"status": "unknown"}
            if head == sha:
                return {"status": "none"}
            compared = _get(client, f"{API}/repos/{repo}/compare/{sha}...{head}")
            if compared is None:
                return {"status": "unknown"}
            data = json.loads(compared)
            if data.get("status") != "ahead" or not int(data.get("ahead_by") or 0):
                return {"status": "none"}
            raw = _get(client, f"{API}/repos/{repo}/contents/web/changelog.json?ref={head}", "application/vnd.github.raw")
            if raw is None:
                return {"status": "unknown"}
    except (httpx.HTTPError, ValueError, TypeError, AttributeError) as error:
        log.info("Version à venir : vérification impossible : %s", error)
        return {"status": "unknown"}
    try:
        entries = changelog.clean_changelog(json.loads(raw))
    except ValueError as error:
        # Journal distant abîmé : rien à montrer, sans erreur.
        log.info("Version à venir : journal refusé : %s", error)
        return {"status": "none"}
    newer = [entry for entry in entries if entry["version"] not in installed][:NEXT_MAX_ENTRIES]
    return {"status": "available", "entries": newer} if newer else {"status": "none"}


def upcoming(enabled: bool, env: dict[str, str] | None = None) -> dict:
    """Admin : ce qu'apporte la dernière image publiée, pas encore installée.

    status : available (avec entries), none, unknown, disabled ou dev. Réponse gardée
    NEXT_MAX_AGE pour toute l'instance ; une panne donne « unknown » jusque-là.
    """
    if not enabled:
        return {"status": "disabled", "entries": []}
    sha, repo = commit(env), source(env)
    if not sha:
        return {"status": "dev", "entries": []}
    installed = {entry["version"] for entry in changelog.installed()}
    key = (repo, sha, max(installed, default=0))
    with _lock:
        cached = _next_cache.get(key)
        moment = now()
        if cached and moment - cached["at"] < NEXT_MAX_AGE:
            return {"entries": [], **cached["result"]}
        result = _ask_next(repo, sha, installed)
        _next_cache.clear()
        _next_cache[key] = {"at": moment, "result": result}
        return {"entries": [], **result}


def forget() -> None:
    """Vide les réponses gardées (tests)."""
    with _lock:
        _cache.clear()
        _next_cache.clear()
