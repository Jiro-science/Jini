# Migration vers PostgreSQL 18, et procédure à refaire avec de vraies données

Le porteur a décidé le 9 novembre 2026 de migrer de PostgreSQL 17 vers 18 **avant le lot 2** (#41) : tant qu'aucune donnée réelle n'existe, une migration ratée ne coûte rien (complète ADR-0006 et ADR-0007).

## Décision

- **Version** : `postgres:18.6-alpine3.24`, figée par empreinte, dans l'image maison `db` (ADR-0006). L'image officielle contient toujours un `gosu` vulnérable (26 failles, dont 1 CRITICAL), donc l'image maison est gardée.
- **Méthode de migration : export puis import** (`pg_dump` / `pg_restore`), pas `pg_upgrade`. C'est plus simple et plus sûr pour notre volume de données, sans les deux versions côte à côte. L'ancienne base reste intacte pour le retour arrière.
- **Un volume par version majeure** (`db-data-pg18`) : l'ancien volume n'est jamais réécrit, ce qui garantit le retour arrière. Il n'est supprimé qu'après validation.
- La base de **Zitadel** suit le même chemin (même grappe, base `zitadel`, rôle `zitadel`).

## Les deux pièges de l'image 18

1. **Nouvel emplacement des données** : `PGDATA` passe de `/var/lib/postgresql/data` à `/var/lib/postgresql/18/docker`, et le volume se monte désormais sur **`/var/lib/postgresql`**. Monter l'ancien volume au nouvel endroit ne relirait pas la base (l'image refuse de démarrer). D'où le nouveau volume monté sur `/var/lib/postgresql` (`compose.yaml`).
2. **Sommes de contrôle des données activées par défaut** à l'`initdb` (désactivées dans notre base 17). Avec `pg_upgrade`, l'ancienne et la nouvelle grappe doivent avoir le même réglage : il faudrait initialiser la 18 avec `--no-data-checksums`. Avec l'export/import, la nouvelle grappe est neuve : **les sommes de contrôle sont activées**, ce qui est un gain (détection de corruption silencieuse sur disque).

## Procédure (exécutée en local le 9 novembre 2026 ; à refaire telle quelle sur le staging puis la production)

Prérequis : fenêtre d'interruption annoncée, `.env` de l'environnement, accès au coffre de secours (clé maîtresse de Zitadel, ADR-0012).

1. **Relevé avant** (ancienne version en service) : `SELECT version()`, `SHOW data_checksums`, nombre de lignes par table de `jini` et nombre d'événements de Zitadel (`eventstore.events2`), empreinte MD5 des comptes :
   ```sql
   SELECT md5(string_agg(idp_subject || ':' || status, ',' ORDER BY idp_subject)) FROM jini.users;
   ```
   Après le ticket #13, ajouter la vérification des chaînes d'intégrité.
2. **Sauvegarde des deux bases**, copiée hors du serveur avant d'aller plus loin :
   ```sh
   for b in jini zitadel; do
     docker compose ... exec -T db pg_dump -U jini_owner -d $b --format=custom > $b.dump
   done
   docker compose ... exec -T db pg_dumpall -U jini_owner --globals-only --no-role-passwords > globals.sql
   ```
   Vérifier que chaque sauvegarde se relit : `pg_restore --list <fichier>`.
3. **Arrêt de la pile sans supprimer les volumes** : `docker compose ... down`, **jamais** `down -v`.
4. **Nouvelle version** : image `db` sur la 18, volume `db-data-pg18` monté sur `/var/lib/postgresql`. Démarrer la base seule (`up -d --wait db`). L'initialisation recrée les rôles (mots de passe du `.env`), le schéma `jini` et la base `zitadel`. Contrôler : `SHOW server_version` (18.x), `SHOW data_checksums` (on), `SHOW data_directory` (`/var/lib/postgresql/18/docker`), processus sous `postgres`.
5. **Restauration** :
   ```sh
   for b in jini zitadel; do
     docker compose ... exec -T db pg_restore -U jini_owner -d $b --clean --if-exists --exit-on-error < $b.dump
   done
   ```
6. **Relevé après**, identique à l'étape 1 :
   - nombres de lignes, empreinte des comptes et événements de Zitadel égaux ;
   - propriétaires des tables (`jini_migrator`, `zitadel`) conservés ;
   - droits conservés : `jini_app` sans DELETE, `jini_purge` limité à SELECT et DELETE sur ses tables, privilèges par défaut.
7. **Démarrage complet** (`up -d --wait`), puis les vérifications suivantes :
   - `zitadel-config` passe sans erreur ;
   - une connexion réelle aboutit avec un compte existant, ses seconds facteurs compris (preuve que les données chiffrées par la clé maîtresse sont intactes) ;
   - les tests de rôles passent.
8. **Validation, puis seulement nettoyage** : l'ancien volume est supprimé à la main (`docker volume rm <projet>_db-data`) après une période d'observation décidée par le porteur.

**Retour arrière** (à tout moment avant l'étape 8) : remettre l'image et le volume précédents dans `compose.yaml` (ou déployer la version précédente), puis `up -d`. L'ancien volume n'a jamais été modifié.

**Limite** : `deploy.sh` ne fait pas de montée de version majeure. Son retour arrière automatique suppose que la base reste dans la même version majeure. Une montée majeure suit donc cette procédure à la main, sur le staging d'abord.

## Résultats de l'exécution locale

| Contrôle | 17.11 (avant) | 18.6 (après) |
|---|---|---|
| `data_checksums` | off | **on** |
| `users`, `sessions`, `login_requests` | 2, 1, 1 | 2, 1, 1 |
| Révision Alembic | 0003 | 0003 |
| Événements Zitadel | 1 025 | 1 025 |
| Propriétaires et droits | — | identiques |
| Seconds facteurs | — | TOTP : connexion réelle réussie (compte `e2e`) ; U2F : facteur toujours enregistré (compte `demo`) |
| Tests backend et Playwright | — | verts |

**Sauvegarde et restauration sur la 18** :
- sauvegarde des deux bases en service ;
- restauration dans une instance 18 jetable, initialisée avec la même image et les mêmes scripts (comme une reconstruction) ;
- nombres de lignes, événements de Zitadel et empreinte MD5 des comptes **identiques**, sommes de contrôle actives.

## Conséquences

- **Développeurs** : la pile locale démarre sur un volume vide. Pour garder ses données, suivre la procédure ci-dessus. Sinon, `down -v` puis redémarrer.
- `deploy.sh` sauvegarde désormais **les deux bases** (`jini` et `zitadel`) avant chaque déploiement : une mise à jour de Zitadel migre aussi sa base.
- Le test complet de sauvegarde chiffrée et de restauration (bucket, chaînes d'intégrité) reste au ticket #25.
