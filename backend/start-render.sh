#!/bin/sh
# Render demo only: provision the external Zitadel instance at each container start.
set -eu

mkdir -p /tmp/jini/oidc /tmp/jini/zitadel
python -m jini.identity.zitadel_config

exec uvicorn jini.main:app --host 0.0.0.0 --port 8000 --no-server-header \
  --no-access-log --proxy-headers --forwarded-allow-ips "*"
