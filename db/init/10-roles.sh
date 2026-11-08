#!/bin/sh
# Exécuté une seule fois par l'image PostgreSQL, à la création du volume de données.
# Crée les deux rôles de Jini (SPEC §10.4) :
#   - jini_migrator : possède le schéma « jini », exécute les migrations ;
#   - jini_app      : rôle de l'API, lecture/insertion/mise à jour, AUCUN droit DELETE ni DDL.
# Les mots de passe viennent de l'environnement du conteneur, jamais du dépôt.
set -eu

: "${JINI_DB_MIGRATOR_PASSWORD:?JINI_DB_MIGRATOR_PASSWORD manquant}"
: "${JINI_DB_APP_PASSWORD:?JINI_DB_APP_PASSWORD manquant}"

psql -v ON_ERROR_STOP=1 \
  --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v dbname="$POSTGRES_DB" \
  -v migrator_pw="$JINI_DB_MIGRATOR_PASSWORD" \
  -v app_pw="$JINI_DB_APP_PASSWORD" <<'SQL'
CREATE ROLE jini_migrator LOGIN PASSWORD :'migrator_pw';
CREATE ROLE jini_app LOGIN PASSWORD :'app_pw';

REVOKE ALL ON DATABASE :"dbname" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"dbname" TO jini_migrator, jini_app;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

CREATE SCHEMA jini AUTHORIZATION jini_migrator;
GRANT USAGE ON SCHEMA jini TO jini_app;
ALTER ROLE jini_migrator SET search_path = jini;
ALTER ROLE jini_app SET search_path = jini;

-- Toute table créée par les migrations est accessible à l'API sans DELETE ni TRUNCATE.
ALTER DEFAULT PRIVILEGES FOR ROLE jini_migrator IN SCHEMA jini
  GRANT SELECT, INSERT, UPDATE ON TABLES TO jini_app;
ALTER DEFAULT PRIVILEGES FOR ROLE jini_migrator IN SCHEMA jini
  GRANT USAGE, SELECT ON SEQUENCES TO jini_app;
SQL
