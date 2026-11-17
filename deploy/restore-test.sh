#!/bin/sh
# Essai complet de sauvegarde et de restauration (#25, ADR-0027), sur la pile lancée (local, CI).
#
# 1. clé « age » jetable (jamais celle d'un vrai environnement) ;
# 2. ancrage, puis sauvegarde chiffrée des bases et des ancrages ;
# 3. nouvelle entrée du journal et nouvel ancrage APRÈS la sauvegarde (reconnu comme postérieur
#    à l'état restauré, pas comme un écart) ;
# 4. restauration dans des bases neuves suffixées « _restored » (superutilisateur), avec
#    contrôle des empreintes et du nombre de lignes de chaque table ;
# 5. contrôle d'intégrité de la base restaurée : chaînes recalculées et comparées aux ancrages ;
# 6. suppression des bases d'essai.
# Usage (racine du dépôt) : sh deploy/restore-test.sh   (ENV_FILE=.env pour d'autres valeurs)
set -eu

ENV_FILE="${ENV_FILE:-.env.example}"
set -a
. "./$ENV_FILE"
set +a
compose() { docker compose --env-file "$ENV_FILE" "$@"; }
drop_test_databases() {
  for database in jini_restored zitadel_restored; do
    compose exec -T db dropdb -U jini_owner --if-exists "$database" >/dev/null 2>&1 || true
  done
}
work=$(mktemp -d)
trap 'rm -rf "$work"; drop_test_databases' EXIT
drop_test_databases

echo "1. Clé jetable"
compose --profile backup run --rm --no-deps -T --entrypoint age-keygen backup \
  >"$work/identity.txt" 2>/dev/null
recipient=$(sed -n 's/^# public key: //p' "$work/identity.txt")
[ -n "$recipient" ] || { echo "Clé publique introuvable" >&2; exit 1; }

echo "2. Ancrage puis sauvegarde"
compose exec -T worker python -m jini.integrity.anchoring
key=$(compose --profile backup run --rm --no-deps -T \
  -e JINI_BACKUP_AGE_RECIPIENT="$recipient" backup backup | tail -n 1)
echo "   sauvegarde : $key"

echo "3. Nouvelle entrée du journal, puis ancrage, après la sauvegarde"
compose exec -T worker python -m jini.retention >/dev/null
compose exec -T worker python -m jini.integrity.anchoring

echo "4. Restauration dans jini_restored et zitadel_restored"
compose --profile backup run --rm --no-deps -T \
  -e PGUSER=jini_owner -e PGPASSWORD="$POSTGRES_PASSWORD" -e PGDATABASE=postgres \
  backup restore --key "$key" <"$work/identity.txt"

echo "5. Contrôle d'intégrité de la base restaurée"
report=$(compose run --rm --no-deps -T -e JINI_DB_NAME=jini_restored worker \
  python -m jini.integrity.check)
echo "   $report"
case "$report" in
  *'"problems": []'*) ;;
  *) echo "Écart d'intégrité après restauration" >&2; exit 1 ;;
esac
case "$report" in
  *'"anchored_after_this_state": 0'*)
    echo "L'ancrage postérieur à la sauvegarde n'a pas été reconnu" >&2; exit 1 ;;
esac

echo "Restauration complète vérifiée."
