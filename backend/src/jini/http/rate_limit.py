"""Limitation de débit applicative des routes sensibles (SPEC §10.5).

Usage : `@router.post(..., dependencies=[Depends(RateLimit(maximum=5, window_seconds=60))])`.
Compteur par client (adresse IP vue par l'API) sur une fenêtre glissante, en mémoire.

Limites assumées : la mémoire est propre au processus (un seul processus uvicorn aujourd'hui) ;
avec plusieurs processus, déplacer les compteurs dans PostgreSQL. Cloudflare limite aussi en
amont. L'adresse IP n'est jamais journalisée ici (donnée personnelle).
"""

import time
from collections import deque
from collections.abc import Callable

from fastapi import HTTPException, Request

MAX_KEYS = 10_000


class RateLimit:
    def __init__(
        self,
        maximum: int,
        window_seconds: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if maximum < 1 or window_seconds < 1:
            raise ValueError("maximum et window_seconds doivent être positifs")
        self.maximum = maximum
        self.window = window_seconds
        self.clock = clock
        self._calls: dict[str, deque[float]] = {}

    async def __call__(self, request: Request) -> None:
        self.hit(request.client.host if request.client else "inconnu")

    def hit(self, client: str) -> None:
        """Compte un appel ; 429 au-delà. Une route peut compter par personne."""
        now = self.clock()
        calls = self._calls.setdefault(client, deque())
        while calls and calls[0] <= now - self.window:
            calls.popleft()
        if len(calls) >= self.maximum:
            wait = max(1, int(calls[0] + self.window - now + 0.999))
            raise HTTPException(
                status_code=429,
                detail="Trop de requêtes. Réessayez plus tard.",
                headers={"Retry-After": str(wait)},
            )
        calls.append(now)
        if len(self._calls) > MAX_KEYS:
            self._prune(now)

    def _prune(self, now: float) -> None:
        """Mémoire bornée : retire les clients sans appel dans la fenêtre, puis les plus anciens."""
        stale = [c for c, a in self._calls.items() if not a or a[-1] <= now - self.window]
        for client in stale:
            del self._calls[client]
        while len(self._calls) > MAX_KEYS:
            del self._calls[next(iter(self._calls))]
