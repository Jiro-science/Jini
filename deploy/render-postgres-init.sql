-- Initialisation des rôles et du schéma de Jini sur Render Postgres (démo uniquement).
--
-- Équivalent de db/init/10-roles.sh, que Render Postgres n'exécute pas : sans ce script,
-- la première migration échoue (schéma « jini » et rôle « jini_app » absents).
-- À lancer UNE fois, par un humain, avec le compte initial de l'instance de DÉMO, depuis son
-- poste (connexion externe), jamais depuis un service Render :
--
--   psql "<URL externe de la base de démo>" \
--     -v migrator_pw="$JINI_DB_MIGRATOR_PASSWORD" \
--     -v app_pw="$JINI_DB_APP_PASSWORD" \
--     -v purge_pw="$JINI_DB_PURGE_PASSWORD" \
--     -f deploy/render-postgres-init.sql
--
-- Les mots de passe viennent de l'environnement du poste, jamais du dépôt ni de l'historique.
-- Ré-exécutable : un rôle ou un schéma déjà présent est laissé tel quel (son mot de passe
-- n'est pas changé). Ne crée ni la base Zitadel (Zitadel est hébergé à part pour la démo) ni le
-- rôle de sauvegarde (pg_read_all_data n'est pas garanti sur Render).
\set ON_ERROR_STOP on

-- Garde-fou : refuse de tourner sur une base qui n'est pas celle de la démo Render.
SELECT current_database() LIKE '%demo%' AS is_demo_database \gset
\if :is_demo_database
\else
  \echo 'Refus : la base cible ne porte pas « demo » dans son nom.'
  \quit 1
\endif

BEGIN;

SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', name, pw)
FROM (VALUES ('jini_migrator', :'migrator_pw'),
             ('jini_app', :'app_pw'),
             ('jini_purge', :'purge_pw')) AS roles(name, pw)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = name)
\gexec

-- PostgreSQL 16+ : le créateur d'un rôle n'en est pas membre ; il le devient pour pouvoir
-- donner le schéma au migrateur et régler ses privilèges par défaut.
GRANT jini_migrator TO CURRENT_USER;

SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database()) \gexec
SELECT format('GRANT CONNECT ON DATABASE %I TO jini_migrator, jini_app, jini_purge',
              current_database()) \gexec
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

CREATE SCHEMA IF NOT EXISTS jini AUTHORIZATION jini_migrator;
GRANT USAGE ON SCHEMA jini TO jini_app, jini_purge;
ALTER ROLE jini_migrator SET search_path = jini;
ALTER ROLE jini_app SET search_path = jini;
ALTER ROLE jini_purge SET search_path = jini;

-- Toute table créée par les migrations est accessible à l'API sans DELETE ni TRUNCATE.
ALTER DEFAULT PRIVILEGES FOR ROLE jini_migrator IN SCHEMA jini
  GRANT SELECT, INSERT, UPDATE ON TABLES TO jini_app;
ALTER DEFAULT PRIVILEGES FOR ROLE jini_migrator IN SCHEMA jini
  GRANT USAGE, SELECT ON SEQUENCES TO jini_app;

-- Le compte initial n'a plus besoin d'agir comme migrateur.
REVOKE jini_migrator FROM CURRENT_USER;

COMMIT;

-- Contrôle : rôles, propriétaire du schéma et privilèges par défaut.
SELECT rolname, rolcanlogin FROM pg_roles
WHERE rolname IN ('jini_migrator', 'jini_app', 'jini_purge') ORDER BY rolname;
SELECT nspname, pg_get_userbyid(nspowner) AS owner FROM pg_namespace WHERE nspname = 'jini';
