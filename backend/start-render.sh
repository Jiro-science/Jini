#!/bin/sh
# Render demo only: the API consumes pre-provisioned, least-privilege Zitadel credentials.
# The Org Owner bootstrap PAT must never be mounted into this public-facing service.
set -eu

# Appliquer les migrations avec le rôle dédié avant d’exposer l’API.
alembic upgrade head

exec uvicorn jini.main:app --host 0.0.0.0 --port 8000 --no-server-header \
  --no-access-log --proxy-headers --forwarded-allow-ips "*"
