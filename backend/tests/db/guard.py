"""Garde-fou des tests de base de données (#57).

Les tests créent, migrent, redescendent et vident des tables : ils ne doivent jamais viser une
autre base qu'une base de test jetable. Deux conditions indépendantes, toutes deux exigées :
- le nom de la base se termine par « _test » ;
- la base porte le marqueur `jini.test_database = on`, posé à l'initialisation du seul service
  `db-test` (variable JINI_TEST_DATABASE=1, db/init/10-roles.sh).
Une base de la pile n'a ni ce nom ni ce marqueur : les tests s'arrêtent avec une erreur.
"""

TEST_DATABASE_SUFFIX = "_test"
MARKER_SETTING = "jini.test_database"


class NotATestDatabaseError(RuntimeError):
    pass


def check_test_database(name: str, marker: str | None) -> None:
    if not name.endswith(TEST_DATABASE_SUFFIX):
        raise NotATestDatabaseError(
            f"Base « {name} » refusée : le nom d'une base de test finit par {TEST_DATABASE_SUFFIX}"
        )
    if marker != "on":
        raise NotATestDatabaseError(
            f"Base « {name} » refusée : marqueur {MARKER_SETTING} absent (pas une base db-test)"
        )
