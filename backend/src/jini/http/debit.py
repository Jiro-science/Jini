"""Limitation de débit applicative des routes sensibles (SPEC §10.5).

Usage : `@router.post(..., dependencies=[Depends(LimiteDebit(maximum=5, fenetre_secondes=60))])`.
Compteur par client (adresse IP vue par l'API) sur une fenêtre glissante, en mémoire.

Limites assumées : la mémoire est propre au processus (un seul processus uvicorn aujourd'hui) ;
avec plusieurs processus, déplacer les compteurs dans PostgreSQL. Cloudflare limite aussi en
amont. L'adresse IP n'est jamais journalisée ici (donnée personnelle).
"""

import time
from collections import deque
from collections.abc import Callable

from fastapi import HTTPException, Request

CLES_MAX = 10_000


class LimiteDebit:
    def __init__(
        self,
        maximum: int,
        fenetre_secondes: int,
        horloge: Callable[[], float] = time.monotonic,
    ) -> None:
        if maximum < 1 or fenetre_secondes < 1:
            raise ValueError("maximum et fenetre_secondes doivent être positifs")
        self.maximum = maximum
        self.fenetre = fenetre_secondes
        self.horloge = horloge
        self._appels: dict[str, deque[float]] = {}

    async def __call__(self, requete: Request) -> None:
        client = requete.client.host if requete.client else "inconnu"
        maintenant = self.horloge()
        appels = self._appels.setdefault(client, deque())
        while appels and appels[0] <= maintenant - self.fenetre:
            appels.popleft()
        if len(appels) >= self.maximum:
            attente = max(1, int(appels[0] + self.fenetre - maintenant + 0.999))
            raise HTTPException(
                status_code=429,
                detail="Trop de requêtes. Réessayez plus tard.",
                headers={"Retry-After": str(attente)},
            )
        appels.append(maintenant)
        if len(self._appels) > CLES_MAX:
            self._purger(maintenant)

    def _purger(self, maintenant: float) -> None:
        """Mémoire bornée : retire les clients sans appel dans la fenêtre, puis les plus anciens."""
        perimes = [
            c for c, a in self._appels.items() if not a or a[-1] <= maintenant - self.fenetre
        ]
        for client in perimes:
            del self._appels[client]
        while len(self._appels) > CLES_MAX:
            del self._appels[next(iter(self._appels))]
