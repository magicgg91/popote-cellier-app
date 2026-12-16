"""Nom de navigateur envoyé aux sites de recettes (recherche, import par lien, photos).

Par défaut, Popote se présente sous son propre nom (importer.USER_AGENT). L'administrateur peut le
remplacer par le nom d'un navigateur, par exemple le sien : la lecture part alors avec les en-têtes
qu'envoie ce navigateur quand on ouvre une page, cohérents avec son nom (version, système). Le
réglage vit dans app_settings ; il est relu au démarrage et à chaque enregistrement.

Limite volontaire : rien de plus que ces en-têtes (pas d'empreinte de chiffrement imitée, pas de
captcha). Un site protégé par un pare-feu anti-robots peut refuser quand même.
"""

import re
import sqlite3

SETTING_KEY = "browser_user_agent"
MIN_LENGTH = 8
MAX_LENGTH = 200
# Caractères imprimables simples : le nom part tel quel dans un en-tête HTTP.
_PRINTABLE = re.compile(r"^[\x20-\x7e]+$")

_custom: str | None = None


def valid(value: object) -> bool:
    return (
        isinstance(value, str)
        and MIN_LENGTH <= len(value) <= MAX_LENGTH
        and bool(_PRINTABLE.match(value))
        and value == value.strip()
    )


def load(conn: sqlite3.Connection) -> str | None:
    """Relit le nom choisi ; une valeur abîmée en base est ignorée (nom par défaut)."""
    global _custom
    row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (SETTING_KEY,)).fetchone()
    value = row["value"] if row else None
    _custom = value if valid(value) else None
    return _custom


def save(conn: sqlite3.Connection, value: str) -> str | None:
    """Enregistre le nom ; vide : retour au nom par défaut. ValueError si le nom n'est pas valable."""
    value = value.strip()
    if not value:
        conn.execute("DELETE FROM app_settings WHERE key = ?", (SETTING_KEY,))
    elif not valid(value):
        raise ValueError(value)
    else:
        conn.execute(
            "INSERT INTO app_settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (SETTING_KEY, value),
        )
    return load(conn)


def custom() -> str | None:
    return _custom


def _platform(user_agent: str) -> str:
    if "Android" in user_agent:
        return "Android"
    if "Windows" in user_agent:
        return "Windows"
    if "Macintosh" in user_agent or "Mac OS X" in user_agent:
        return "macOS"
    if "CrOS" in user_agent:
        return "Chrome OS"
    if "Linux" in user_agent:
        return "Linux"
    return "Unknown"


def client_hints(user_agent: str) -> dict[str, str]:
    """En-têtes sec-ch-ua d'un Chrome ou d'un Edge, tirés de son nom ; rien pour les autres navigateurs
    (Firefox, Safari et Chrome sur iPhone ne les envoient pas)."""
    if "CriOS/" in user_agent or "EdgiOS/" in user_agent:
        return {}
    edge = re.search(r"\bEdg(?:A)?/(\d+)", user_agent)
    chrome = re.search(r"\bChrome/(\d+)", user_agent)
    if not chrome:
        return {}
    version = chrome.group(1)
    brands = [f'"Microsoft Edge";v="{edge.group(1)}"'] if edge else []
    brands += [f'"Chromium";v="{version}"']
    if not edge:
        brands.append(f'"Google Chrome";v="{version}"')
    brands.append('"Not_A Brand";v="24"')
    return {
        "sec-ch-ua": ", ".join(brands),
        "sec-ch-ua-mobile": "?1" if "Mobile" in user_agent else "?0",
        "sec-ch-ua-platform": f'"{_platform(user_agent)}"',
    }


def headers(user_agent: str, accept: str) -> dict[str, str]:
    """Les en-têtes d'un navigateur qui ouvre une page (ou affiche une image), dans son ordre."""
    image = accept.startswith("image/")
    result = dict(client_hints(user_agent))
    if not image:
        result["upgrade-insecure-requests"] = "1"
    result["user-agent"] = user_agent
    result["accept"] = accept if image else "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8"
    result["sec-fetch-site"] = "cross-site" if image else "none"
    result["sec-fetch-mode"] = "no-cors" if image else "navigate"
    if not image:
        result["sec-fetch-user"] = "?1"
    result["sec-fetch-dest"] = "image" if image else "document"
    result["accept-encoding"] = "gzip, deflate"
    result["accept-language"] = "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7"
    return result
