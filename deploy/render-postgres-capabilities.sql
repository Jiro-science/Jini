-- Diagnostic non destructif des capacités du compte initial Render Postgres.
-- Exécuter avec le compte initial de l'instance de DÉMO uniquement.
-- Ce script ne crée aucun rôle, aucune base et ne modifie aucun privilège.
\set ON_ERROR_STOP on

SELECT
    current_user AS connected_as,
    current_database() AS connected_database,
    current_setting('server_version') AS postgres_version,
    r.rolsuper AS is_superuser,
    r.rolcreatedb AS can_create_database,
    r.rolcreaterole AS can_create_roles,
    r.rolinherit AS inherits_role_privileges
FROM pg_roles AS r
WHERE r.rolname = current_user;

SELECT
    rolname,
    rolsuper,
    rolcreatedb,
    rolcreaterole,
    rolcanlogin,
    rolinherit
FROM pg_roles
WHERE rolname IN (
    current_user,
    'pg_read_all_data',
    'jini_migrator',
    'jini_app',
    'jini_purge',
    'jini_backup',
    'zitadel'
)
ORDER BY rolname;

SELECT
    has_database_privilege(current_user, current_database(), 'CONNECT') AS can_connect,
    has_database_privilege(current_user, current_database(), 'CREATE') AS can_create_schema,
    has_database_privilege(current_user, current_database(), 'TEMP') AS can_create_temp;

SELECT
    nspname AS schema_name,
    has_schema_privilege(current_user, nspname, 'USAGE') AS can_use,
    has_schema_privilege(current_user, nspname, 'CREATE') AS can_create
FROM pg_namespace
WHERE nspname NOT LIKE 'pg_%'
  AND nspname <> 'information_schema'
ORDER BY nspname;

SELECT
    pg_has_role(current_user, 'pg_read_all_data', 'MEMBER') AS member_of_pg_read_all_data;
