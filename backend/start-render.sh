#!/bin/sh
# Render demo only: the API consumes pre-provisioned, least-privilege Zitadel credentials.
# The Org Owner bootstrap PAT must never be mounted into this public-facing service.
# Prérequis : rôles et schéma créés une fois par deploy/render-postgres-init.sql.
set -eu

# Render : appliquer les migrations avec le rôle dédié avant d'exposer l'API ; un échec arrête
# le démarrage (le déploiement reste alors sur la version précédente). En local, le service
# `migrate` s'en charge et l'API ne reçoit pas le secret du migrateur : rien à faire ici.
# Base d'avant la reprise de `main` : la migration propre à la démo y porte un ancien numéro.
if [ -n "${JINI_DB_MIGRATOR_PASSWORD:-}" ]; then
  python -m jini.demo.renumber
fi

# Démo Render : remise à zéro une fois par jeton JINI_DEMO_RESET (jini.demo.reset, ADR-0051).
if [ -n "${JINI_DEMO_RESET:-}" ] && [ -n "${JINI_DB_MIGRATOR_PASSWORD:-}" ] \
  && python -m jini.demo.reset check; then
  python -m jini.demo.reset empty
  alembic downgrade base
  alembic upgrade head
  python -m jini.demo.reset mark
fi

if [ -n "${JINI_DB_MIGRATOR_PASSWORD:-}" ]; then
  echo "Migrations : début"
  alembic upgrade head
  echo "Migrations : terminées ($(alembic current 2>/dev/null | tail -n 1))"
  # Le processus de l'API ne garde pas le secret du migrateur (rôle propriétaire du schéma).
  unset JINI_DB_MIGRATOR_PASSWORD
else
  echo "Migrations : ignorées (JINI_DB_MIGRATOR_PASSWORD absent)"
fi

# Démo Render (ADR-0050, ADR-0051) : dix comptes fictifs si JINI_DEMO_ACCOUNTS=true, et le jeu
# complet du local si JINI_DEMO_DATA=true. En arrière-plan : le jeu complet passe par l'API, qui
# démarre juste après. Idempotent ; un échec est journalisé sans arrêter l'API. Le mot de passe
# de démonstration ne reste pas dans l'environnement de l'API.
if [ "${JINI_DEMO_ACCOUNTS:-false}" = "true" ]; then
  (python -m jini.demo.remote || echo "Démonstration : échec (voir le journal)") &
fi
unset JINI_DEMO_PASSWORD

# Le service `worker` n'est pas déployé sur la démo : envois prévus, rappels et propriétaires de la
# messagerie tournent ici, avec le seul rôle applicatif.
if [ "${JINI_DEMO_ACCOUNTS:-false}" = "true" ]; then
  python -m jini.demo.jobs &
fi

exec uvicorn jini.main:app --host 0.0.0.0 --port 8000 --no-server-header \
  --no-access-log --timeout-graceful-shutdown 5 --proxy-headers --forwarded-allow-ips "*"
