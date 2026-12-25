"""Une demande de lecture (GET) ne relit pas deux fois la même règle (#247).

Droits, circuits et réglages servent plusieurs fois pour une seule page : ils y étaient relus à
chaque fois. Ici, ce qui a été lu sert jusqu'à la fin de **cette** demande, jamais à la suivante ni
à une autre personne.

Garde-fous :
- jamais pour une écriture : valider, payer ou signer relit toujours la base ;
- la première écriture, validation ou annulation de la transaction oublie tout ;
- le direct (flux, worker) ouvre ses propres sessions, donc relit toujours.
"""

from collections.abc import Callable, Hashable
from datetime import datetime, timedelta
from typing import Any, cast

from sqlalchemy import event
from sqlalchemy.orm import ORMExecuteState, Session

_KEY = "jini.reading"
# Une demande est un seul instant : chaque étape lit l'heure, à quelques millisecondes d'écart.
SAME_INSTANT = timedelta(seconds=2)


def begin(db: Session) -> None:
    """La session ne sert qu'à lire : ce qu'elle a lu peut resservir."""
    db.info[_KEY] = {}


def _forget(db: Session, *_: object) -> None:
    if _KEY in db.info:
        db.info[_KEY] = {}


def _on_execute(state: ORMExecuteState) -> None:
    if not state.is_select:
        _forget(state.session)


event.listen(Session, "after_flush", _forget)
event.listen(Session, "after_commit", _forget)
event.listen(Session, "after_rollback", _forget)
event.listen(Session, "do_orm_execute", _on_execute)


def once[T](db: Session, key: Hashable, load: Callable[[], T], at: datetime | None = None) -> T:
    """`load()`, ou ce qu'il a déjà rendu pendant cette demande de lecture. Rendre une valeur que
    personne ne modifie."""
    known: dict[Hashable, tuple[datetime | None, Any]] | None = db.info.get(_KEY)
    if known is None:
        return load()
    if key in known:
        since, value = known[key]
        if at == since or (at and since and abs(at - since) <= SAME_INSTANT):
            return cast(T, value)
    value = load()
    # Relu : `load` a pu écrire, donc tout faire oublier.
    db.info[_KEY][key] = (at, value)
    return value
