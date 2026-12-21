#!/bin/sh
# Exécuté une seule fois par l'image PostgreSQL, à la création du volume de données.
# Crée les rôles de Jini (SPEC §10.4, ADR-0010) :
#   - jini_migrator : possède le schéma « jini », exécute les migrations ;
#   - jini_app      : rôle de l'API, lecture/insertion/mise à jour, AUCUN droit DELETE ni DDL ;
#   - jini_purge    : purge des tables techniques arrivées en fin de conservation ; ses droits
#                     (SELECT et DELETE, table par table) sont donnés par les migrations ;
#   - jini_backup   : sauvegarde (#25), lecture seule de toutes les données (pg_read_all_data),
#                     sur les bases de Jini et de Zitadel ; aucun droit d'écriture.
# Et la base de Zitadel, avec son propre rôle, distinct de ceux de Jini (SPEC §12.1).
# Les mots de passe viennent de l'environnement du conteneur, jamais du dépôt.
set -eu

: "${JINI_DB_MIGRATOR_PASSWORD:?JINI_DB_MIGRATOR_PASSWORD manquant}"
: "${JINI_DB_APP_PASSWORD:?JINI_DB_APP_PASSWORD manquant}"
: "${JINI_DB_PURGE_PASSWORD:?JINI_DB_PURGE_PASSWORD manquant}"
: "${ZITADEL_DB_PASSWORD:?ZITADEL_DB_PASSWORD manquant}"
: "${JINI_DB_BACKUP_PASSWORD:?JINI_DB_BACKUP_PASSWORD manquant}"

psql -v ON_ERROR_STOP=1 \
  --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v dbname="$POSTGRES_DB" \
  -v migrator_pw="$JINI_DB_MIGRATOR_PASSWORD" \
  -v app_pw="$JINI_DB_APP_PASSWORD" \
  -v purge_pw="$JINI_DB_PURGE_PASSWORD" <<'SQL'
CREATE ROLE jini_migrator LOGIN PASSWORD :'migrator_pw';
CREATE ROLE jini_app LOGIN PASSWORD :'app_pw';
CREATE ROLE jini_purge LOGIN PASSWORD :'purge_pw';

REVOKE ALL ON DATABASE :"dbname" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"dbname" TO jini_migrator, jini_app, jini_purge;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

CREATE SCHEMA jini AUTHORIZATION jini_migrator;
GRANT USAGE ON SCHEMA jini TO jini_app, jini_purge;
ALTER ROLE jini_migrator SET search_path = jini;
ALTER ROLE jini_app SET search_path = jini;
ALTER ROLE jini_purge SET search_path = jini;

-- Toute table créée par les migrations est accessible à l'API sans DELETE ni TRUNCATE.
ALTER DEFAULT PRIVILEGES FOR ROLE jini_migrator IN SCHEMA jini
  GRANT SELECT, INSERT, UPDATE ON TABLES TO jini_app;
ALTER DEFAULT PRIVILEGES FOR ROLE jini_migrator IN SCHEMA jini
  GRANT USAGE, SELECT ON SEQUENCES TO jini_app;
SQL

# Job d'import des fixtures : opt-in, séparé de l'API et du migrateur.
# La migration 0041 lui accordera uniquement l'accès aux tables de suivi.
# Ce bloc est optionnel pour ne pas imposer ce secret aux déploiements existants.
if [ -n "${JINI_DB_DEMO_IMPORT_PASSWORD:-}" ]; then
  psql -v ON_ERROR_STOP=1 \\
    --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \\
    -v dbname="$POSTGRES_DB" \\
    -v demo_import_pw="$JINI_DB_DEMO_IMPORT_PASSWORD" <<'SQL'
CREATE ROLE jini_demo_import LOGIN PASSWORD :'demo_import_pw';
GRANT CONNECT ON DATABASE :"dbname" TO jini_demo_import;
GRANT USAGE ON SCHEMA jini TO jini_demo_import;
ALTER ROLE jini_demo_import SET search_path = jini;
SQL
fi

# Base de Zitadel : possédée par son propre rôle (ni superutilisateur, ni accès à la base jini).
psql -v ON_ERROR_STOP=1 \
  --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v zitadel_pw="$ZITADEL_DB_PASSWORD" <<'SQL'
CREATE ROLE zitadel LOGIN PASSWORD :'zitadel_pw';
CREATE DATABASE zitadel OWNER zitadel;
REVOKE ALL ON DATABASE zitadel FROM PUBLIC;
GRANT CONNECT ON DATABASE zitadel TO zitadel;
SQL

# Sauvegarde (#25) : lecture seule, sur les deux bases.
psql -v ON_ERROR_STOP=1   --username "$POSTGRES_USER" --dbname "$POSTGRES_DB"   -v dbname="$POSTGRES_DB"   -v backup_pw="$JINI_DB_BACKUP_PASSWORD" <<'SQL'
CREATE ROLE jini_backup LOGIN PASSWORD :'backup_pw' IN ROLE pg_read_all_data;
GRANT CONNECT ON DATABASE :"dbname" TO jini_backup;
GRANT CONNECT ON DATABASE zitadel TO jini_backup;
SQL

# Base de test jetable (service db-test de compose.test.yaml, #57) : marqueur exigé par le
# garde-fou des tests. Jamais posé sur la base de la pile (variable absente).
if [ "${JINI_TEST_DATABASE:-}" = "1" ]; then
  psql -v ON_ERROR_STOP=1 \
    --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    -v dbname="$POSTGRES_DB" <<'SQL'
ALTER DATABASE :"dbname" SET jini.test_database = 'on';
SQL
fi
