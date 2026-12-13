"""Limite des tentatives de connexion, contre les essais au hasard.

Chaque tentative est réservée avant la vérification, dans la même section
critique que le contrôle : des requêtes parallèles ne passent pas entre les
deux. Une tentative réussie est ensuite oubliée (`release`) ou remet la clé à
zéro (`reset`).

Deux sortes de clés :
- clé bloquante (`try_acquire(limits=…)`) : à `limite` échecs en quinze minutes,
  la clé est bloquée quinze minutes, même avec le bon mot de passe ensuite.
  On s'en sert pour la paire (compte, adresse IP) et pour l'adresse IP seule :
  un tiers ne peut pas verrouiller le compte de quelqu'un d'autre ;
- clé ralentie (`try_acquire(slow=…)`) : au-delà de `SLOW_AFTER` échecs, chaque
  essai attend un délai qui double à chaque échec (au plus `SLOW_MAX`). Pour le
  compte seul, contre des essais venus de nombreuses adresses.

Compteurs en mémoire : un redémarrage les remet à zéro.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterable, Mapping

MAX_FAILURES = 5
IP_FAILURES = 20
WINDOW = 15 * 60
BLOCK = 15 * 60
SLOW_AFTER = 10
SLOW_MAX = 5 * 60
MAX_KEYS = 10_000


class Limiter:
    def __init__(self, now: Callable[[], float] = time.monotonic):
        self._now = now
        self._lock = threading.Lock()
        self._failures: dict[str, list[float]] = {}
        self._blocked: dict[str, float] = {}

    def _clean(self, key: str, now: float) -> None:
        if self._blocked.get(key, now + 1) <= now:
            del self._blocked[key]
            self._failures.pop(key, None)
        recent = [t for t in self._failures.get(key, []) if t > now - WINDOW]
        if recent:
            self._failures[key] = recent
        else:
            self._failures.pop(key, None)

    def _slowed(self, key: str, now: float) -> bool:
        failures = self._failures.get(key, [])
        extra = len(failures) - SLOW_AFTER
        if extra < 0:
            return False
        return now - failures[-1] < min(2**extra, SLOW_MAX)

    def try_acquire(self, limits: Mapping[str, int] | Iterable[str] = (), slow: Iterable[str] = ()) -> bool:
        """Réserve une tentative ; False si une clé est bloquée ou ralentie (rien n'est compté)."""
        if not isinstance(limits, Mapping):
            limits = {key: MAX_FAILURES for key in limits}
        slow = list(slow)
        with self._lock:
            now = self._now()
            for key in [*limits, *slow]:
                self._clean(key, now)
            if any(key in self._blocked for key in limits) or any(self._slowed(key, now) for key in slow):
                return False
            for key in [*limits, *slow]:
                self._failures.setdefault(key, []).append(now)
            for key, limit in limits.items():
                if len(self._failures[key]) >= limit:
                    self._blocked[key] = now + BLOCK
            self._trim()
            return True

    def _trim(self) -> None:
        # Mémoire bornée : on oublie les clés les plus anciennes.
        if len(self._failures) > MAX_KEYS:
            for key in list(self._failures)[: MAX_KEYS // 2]:
                self._failures.pop(key, None)

    def release(self, keys: Iterable[str]) -> None:
        """Tentative réussie : elle ne compte plus comme un échec (le reste est gardé)."""
        with self._lock:
            for key in keys:
                failures = self._failures.get(key)
                if not failures:
                    continue
                at = failures.pop()
                if not failures:
                    self._failures.pop(key, None)
                # Blocage posé par cette tentative même : il tombe avec elle.
                if self._blocked.get(key) == at + BLOCK:
                    self._blocked.pop(key, None)

    def reset(self, keys: Iterable[str]) -> None:
        with self._lock:
            for key in keys:
                self._failures.pop(key, None)
                self._blocked.pop(key, None)

    def blocked(self, keys: Iterable[str]) -> bool:
        """Lecture seule (tests et affichage) : une des clés est-elle bloquée ?"""
        with self._lock:
            now = self._now()
            for key in keys:
                self._clean(key, now)
                if key in self._blocked:
                    return True
            return False


def login_keys(username: str, ip: str) -> tuple[dict[str, int], list[str]]:
    """Clés d'une connexion : paire (compte, IP) et IP bloquantes, compte seul ralenti."""
    return {f"pair:{username}|{ip}": MAX_FAILURES, f"ip:{ip}": IP_FAILURES}, [f"u:{username}"]


class Throttle:
    """Débit des pages publiques : au plus `limit` requêtes par `window` secondes pour une clé."""

    def __init__(self, limit: int = 120, window: float = 60, now: Callable[[], float] = time.monotonic):
        self.limit = limit
        self.window = window
        self._now = now
        self._lock = threading.Lock()
        self._hits: dict[str, list[float]] = {}

    def allow(self, key: str) -> bool:
        with self._lock:
            now = self._now()
            recent = [t for t in self._hits.get(key, []) if t > now - self.window]
            allowed = len(recent) < self.limit
            if allowed:
                recent.append(now)
            self._hits[key] = recent
            # Mémoire bornée : on oublie les clés les plus anciennes.
            if len(self._hits) > MAX_KEYS:
                for old in list(self._hits)[: MAX_KEYS // 2]:
                    self._hits.pop(old, None)
            return allowed
