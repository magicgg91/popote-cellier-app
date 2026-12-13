"""Appels sortants vers une adresse choisie par une personne (service d'IA, serveur Listo, page
importée) : seulement des sites publics, sauf les noms que l'administrateur autorise.

Le nom est résolu une seule fois, chaque adresse obtenue est vérifiée, puis la connexion part
vers cette adresse-là (le nom reste celui du certificat TLS et de l'en-tête Host) : un nom qui
change de réponse entre la vérification et la connexion (« DNS rebinding ») ne passe pas.
"""

from __future__ import annotations

import ipaddress
import re
import socket
import sqlite3
import time

import httpx

SETTING_KEY = "local_hosts"
MAX_HOSTS = 20
HOST = re.compile(r"^(?=.{1,253}$)[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$")
# Préfixes IPv6 qui portent une adresse IPv4 : on juge l'adresse IPv4 qu'ils contiennent.
NAT64 = (ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("64:ff9b:1::/48"))
# Noms du réseau local que l'administrateur autorise (Administration › Réglages). Un seul
# processus sert l'application : la liste est gardée en mémoire et relue à chaque changement.
_local_hosts: frozenset[str] = frozenset()


class Blocked(httpx.TransportError):
    """Adresse refusée (réseau local, nom introuvable) ou réponse trop lourde. Erreur de transport
    pour httpx : un appelant qui traite déjà « injoignable » la traite sans rien changer."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def is_public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Adresse joignable sur Internet (ni locale, ni privée, ni réservée)."""
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return is_public(ip.ipv4_mapped)
        if any(ip in network for network in NAT64):
            return is_public(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
        if ip.sixtofour is not None:
            return is_public(ip.sixtofour)
        if ip.teredo is not None:
            return False
    return ip.is_global


def _resolve(host: str, port: int) -> list[str]:
    try:
        return [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    except (socket.gaierror, UnicodeError) as error:
        raise Blocked("unknown_host") from error


def addresses(host: str, port: int, allowed: frozenset[str] | None = None, resolve=None) -> list[str]:
    """Adresses de `host`, toutes publiques ; sinon Blocked. Un nom autorisé passe tel quel."""
    allowed = local_hosts() if allowed is None else allowed
    found = (resolve or _resolve)(host, port)
    if not found:
        raise Blocked("unknown_host")
    if host.lower().rstrip(".") in allowed:
        return found
    for address in found:
        if not is_public(ipaddress.ip_address(address.split("%")[0])):
            raise Blocked("private")
    return found


class GuardedTransport(httpx.BaseTransport):
    """Transport qui vérifie l'adresse de chaque requête, puis s'y connecte (pin=True)."""

    def __init__(self, inner: httpx.BaseTransport | None = None, allowed: frozenset[str] | None = None, resolve=None, pin: bool | None = None) -> None:
        self.inner = inner or httpx.HTTPTransport()
        self.allowed = allowed
        self.resolve = resolve
        # Avec un faux serveur de test, on vérifie sans réécrire l'adresse (le faux serveur lit le nom).
        self.pin = inner is None if pin is None else pin

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        port = request.url.port or (443 if request.url.scheme == "https" else 80)
        found = addresses(host, port, self.allowed, self.resolve)
        if self.pin:
            try:
                ipaddress.ip_address(host)
            except ValueError:
                request.url = request.url.copy_with(host=found[0].split("%")[0])
                request.extensions = {**request.extensions, "sni_hostname": host}
        return self.inner.handle_request(request)

    def close(self) -> None:
        self.inner.close()


def client(inner: httpx.BaseTransport | None = None, allowed: frozenset[str] | None = None, **kwargs) -> httpx.Client:
    """Client httpx qui ne suit pas les redirections (chacune serait à revérifier) et passe par la garde."""
    return httpx.Client(transport=GuardedTransport(inner, allowed), follow_redirects=False, **kwargs)


def read_limited(response: httpx.Response, max_bytes: int, deadline: float) -> bytes:
    """Corps d'une réponse en flux : au plus max_bytes, et pas après l'échéance (time.monotonic())."""
    content = bytearray()
    for chunk in response.iter_bytes():
        content += chunk
        if len(content) > max_bytes:
            raise Blocked("too_big")
        if time.monotonic() > deadline:
            raise httpx.ReadTimeout("délai total dépassé")
    return bytes(content)


# --- Noms du réseau local autorisés


def local_hosts() -> frozenset[str]:
    return _local_hosts


def clean_hosts(values: list[str]) -> list[str]:
    """Noms d'hôte (sans schéma ni port), en minuscules ; sinon ValueError."""
    hosts: list[str] = []
    for value in values:
        host = value.strip().lower().rstrip(".")
        if not host:
            continue
        if not HOST.match(host):
            raise ValueError(host)
        if host not in hosts:
            hosts.append(host)
    if len(hosts) > MAX_HOSTS:
        raise ValueError("too_many")
    return hosts


def load(conn: sqlite3.Connection) -> list[str]:
    global _local_hosts
    row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (SETTING_KEY,)).fetchone()
    hosts = [host for host in (row["value"] if row else "").split() if host]
    _local_hosts = frozenset(hosts)
    return hosts


def save(conn: sqlite3.Connection, values: list[str]) -> list[str]:
    hosts = clean_hosts(values)
    conn.execute(
        "INSERT INTO app_settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        (SETTING_KEY, " ".join(hosts)),
    )
    load(conn)
    return hosts
