#!/bin/sh
# Render demo only: the API consumes pre-provisioned, least-privilege Zitadel credentials.
# The Org Owner bootstrap PAT must never be mounted into this public-facing service.
# Prérequis : rôles et schéma créés une fois par deploy/render-postgres-init.sql.
set -eu

# Appliquer les migrations avec le rôle dédié avant d'exposer l'API ; un échec arrête le
# démarrage (le déploiement reste alors sur la version précédente).
echo "Migrations : début"
alembic upgrade head
echo "Migrations : terminées ($(alembic current 2>/dev/null | tail -n 1))"

# Le processus de l'API ne garde pas le secret du migrateur (rôle propriétaire du schéma).
unset JINI_DB_MIGRATOR_PASSWORD

exec uvicorn jini.main:app --host 0.0.0.0 --port 8000 --no-server-header \
  --no-access-log --proxy-headers --forwarded-allow-ips "*"
