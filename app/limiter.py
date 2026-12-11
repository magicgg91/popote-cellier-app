"""Limite des tentatives de connexion, contre les essais au hasard.

Cinq échecs en quinze minutes pour une même clé (identifiant ou adresse IP)
bloquent cette clé quinze minutes, même avec le bon mot de passe ensuite.
Compteurs en mémoire : un redémarrage les remet à zéro.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterable

MAX_FAILURES = 5
WINDOW = 15 * 60
BLOCK = 15 * 60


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

    def blocked(self, keys: Iterable[str]) -> bool:
        with self._lock:
            now = self._now()
            for key in keys:
                self._clean(key, now)
                if key in self._blocked:
                    return True
            return False

    def fail(self, keys: Iterable[str]) -> None:
        with self._lock:
            now = self._now()
            for key in keys:
                self._clean(key, now)
                failures = self._failures.setdefault(key, [])
                failures.append(now)
                if len(failures) >= MAX_FAILURES and key not in self._blocked:
                    self._blocked[key] = now + BLOCK
            # Mémoire bornée : on oublie les clés les plus anciennes.
            if len(self._failures) > 10_000:
                for key in list(self._failures)[:5_000]:
                    self._failures.pop(key, None)

    def reset(self, keys: Iterable[str]) -> None:
        with self._lock:
            for key in keys:
                self._failures.pop(key, None)
                self._blocked.pop(key, None)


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
            if len(self._hits) > 10_000:
                for old in list(self._hits)[:5_000]:
                    self._hits.pop(old, None)
            return allowed
