# Jini — état du déploiement de démonstration Render

> Document de passation — 21 décembre 2026  
> Périmètre : branche `test/render-demo` uniquement. Ne pas extrapoler cet état à `main` ou à la production.

## 1. Objectif de la branche

Disposer d'une démonstration Jini accessible publiquement pour que des personnes puissent tester l'application avec plusieurs profils représentatifs de l'organisation.

La démo doit :
- servir le frontend et l'API depuis Render ;
- utiliser une base PostgreSQL Render dédiée à la démo, distincte des données locales et de toute production ;
- appliquer les migrations avant que l'API soit considérée opérationnelle ;
- contenir des données métier cohérentes et suffisamment variées pour explorer les écrans et les droits ;
- proposer des comptes de démonstration authentifiés via Zitadel ;
- permettre de tester les différences de visibilité et d'actions entre les rôles ;
- ne jamais exposer de secrets, de jetons d'administration ou de données personnelles réelles.

## 2. Ressources identifiées

| Élément | Valeur |
|---|---|
| Dépôt | `Jiro-science/Jini` |
| Branche de travail | `test/render-demo` |
| Service Render | `jini-demo-api` |
| URL | https://jini-demo-api.onrender.com |
| Contrôle de santé | `/api/health` |
| Base PostgreSQL Render | `jini-render-demo-probe` |
| Base de données | `jini_render_demo_probe` |
| Schéma applicatif attendu | `jini` |
| Fournisseur d'identité | Zitadel |
| Domaine de connexion utilisé dans le seed local | `jini.localhost` (à adapter pour la démo hébergée) |

Les identifiants techniques, mots de passe, PAT, secrets OIDC et chaînes de connexion ne doivent pas être copiés dans cette documentation ni dans Git.

## 3. État observé

### Déploiement Render

- Deux anciens déploiements bloqués ont été annulés par l'utilisateur.
- Un nouveau déploiement a ensuite été déclenché sur `test/render-demo`.
- Commit déployé : `00968e5b0888ec7c5fb4e0253d2cb4a2d0f71894` — « Run database migrations before starting Render API ».
- Le build a abouti et l'application a redémarré.
- Le contrôle de santé a répondu HTTP 200.
- Cela confirme que le processus API démarre et répond au health check ; cela ne confirme pas que le schéma métier est initialisé.

### Base de données

Une vérification PostgreSQL effectuée après ce déploiement a listé les tables des schémas applicatifs : aucune table n'était présente. La base était donc toujours vide du point de vue des tables applicatives.

**Conclusion : le déploiement de l'API est distinct de l'initialisation réussie de la base.** Ne pas annoncer la démo comme prête tant que les migrations et le seed n'ont pas été vérifiés directement dans PostgreSQL.

### Migration ajoutée au démarrage

Le fichier `backend/start-render.sh` sur la branche contient actuellement :

```sh
#!/bin/sh
set -eu

alembic upgrade head

exec uvicorn jini.main:app --host 0.0.0.0 --port 8000 \
  --no-server-header --no-access-log --proxy-headers --forwarded-allow-ips "*"
```

Le script lance donc Alembic avant Uvicorn. Toutefois, l'observation de la base après le déploiement n'a pas montré les tables attendues. Il reste à établir pourquoi la migration n'a pas produit le schéma attendu : vérifier les logs de démarrage complets, la configuration DB effectivement chargée, l'URL de connexion du rôle migrateur, le schéma cible et la révision Alembic.

Le fichier d'environnement Alembic récupéré est `backend/src/jini/migrations/env.py`. Il :
- importe les modèles via `jini.db.models.Base` ;
- récupère le schéma depuis `jini.db.base.SCHEMA` ;
- utilise `get_settings().migrator_database_url()` en mode normal ;
- configure la table de version dans le schéma applicatif et active `include_schemas=True`.

À vérifier : le schéma `jini` existe-t-il et le rôle migrateur a-t-il les droits nécessaires pour le créer et y créer les tables ? Vérifier également que la configuration pointe vers la bonne base Render et non vers une autre URL.

### Séparation des privilèges

Le service dispose de variables de configuration pour le rôle applicatif et le rôle de migration. Le script de démarrage actuel lance la migration puis exécute Uvicorn dans le même environnement de processus.

Point de sécurité à traiter : éviter que le processus API conserve les identifiants du rôle migrateur. Préférer une commande de pré-déploiement ou un job ponctuel de migration isolé. Si une solution transitoire consiste à retirer les variables de migration avant le lancement d'Uvicorn, vérifier que la configuration de l'application n'en dépend pas et que les secrets ne sont jamais journalisés.

### Cause identifiée et correction (21 décembre 2026, soir)

Les migrations supposent que le schéma `jini` et les rôles `jini_migrator`, `jini_app` et `jini_purge` existent déjà : la migration `0001` retire par exemple des droits à `jini_app`. En local, `db/init/10-roles.sh` les crée au premier démarrage du volume ; **Render Postgres n'exécute pas ce script**. Sur la base Render, la migration ne pouvait donc rien créer.

Correction :
- `deploy/render-postgres-init.sql` reproduit la partie Jini de `10-roles.sh` : rôles, schéma possédé par le migrateur, privilèges par défaut sans DELETE pour l'API. Le script refuse une base dont le nom ne contient pas `demo` et peut être relancé sans risque.
- **Testé** sur un PostgreSQL 18 jetable, avec un compte initial propriétaire de la base, `CREATEROLE`, sans droits de superutilisateur (comme chez Render). Le script tourne deux fois sans erreur, puis `alembic upgrade head` avec `jini_migrator` crée 101 tables à la révision `0041` (head). `jini_app` n'a pas accès à `alembic_version`, comme attendu.
- **Non testé sur Render** : il reste à vérifier que le compte initial Render a bien `CREATEROLE` (voir `deploy/render-postgres-capabilities.sql`).
- `backend/start-render.sh` journalise le début et la fin des migrations et la révision atteinte. Il retire ensuite `JINI_DB_MIGRATOR_PASSWORD` de l'environnement avant de lancer Uvicorn : le processus de l'API ne garde plus le secret du migrateur.

Procédure, une seule fois, depuis le poste du porteur :

1. Choisir trois mots de passe forts et les garder dans l'environnement du poste : `JINI_DB_MIGRATOR_PASSWORD`, `JINI_DB_APP_PASSWORD`, `JINI_DB_PURGE_PASSWORD`.
2. Lancer `psql "<URL externe de la base>" -v migrator_pw="$JINI_DB_MIGRATOR_PASSWORD" -v app_pw="$JINI_DB_APP_PASSWORD" -v purge_pw="$JINI_DB_PURGE_PASSWORD" -f deploy/render-postgres-init.sql`. Le script se termine en listant les trois rôles et le propriétaire du schéma.
3. Dans les variables du service `jini-demo-api` : `JINI_DB_HOST` (hôte interne de la base), `JINI_DB_NAME=jini_render_demo_probe`, `JINI_DB_SSLMODE=require`, `JINI_DB_MIGRATOR_PASSWORD`, `JINI_DB_APP_PASSWORD`. Les utilisateurs par défaut (`jini_migrator`, `jini_app`) conviennent.
4. Redéployer, puis chercher dans les journaux `Migrations : terminées (0041 (head))` avant de considérer la base comme migrée.

### Déploiement `d154326` (21 décembre 2026, 21 h 40) : migrations vérifiées

- Le déploiement automatique est **désactivé** sur le service : il faut lancer chaque déploiement à la main (*Manual Deploy* puis *Deploy latest commit*). La commande Docker n'est pas surchargée : `start-render.sh` est bien la commande de démarrage.
- Les variables de base sont toutes présentes (`JINI_DB_*`, dont `JINI_DB_SSLMODE`). Le journal du déploiement affiche `Migrations : début`, puis `Migrations : terminées (0041 (head))` : **la base est migrée**. Le script `deploy/render-postgres-init.sql` n'a donc pas été nécessaire sur cette base.
- En ligne : `/` répond 200 avec la CSP, HSTS et `X-Frame-Options: DENY` ; `/api/auth/login` redirige vers Zitadel Cloud (`jini-demo-l4q0qv.eu1.zitadel.cloud`) avec PKCE et le bon callback.
- **Zitadel Cloud, organisation de la démo (réglé le 21/12/2026 depuis la console, avec la session du porteur)** :
  - Apparence publiée : logo et icône TaxiPay, vert `#05824e`, fond blanc, texte `#16263b`, thème clair seul, sans filigrane. Vérifié sur la page de connexion de la démo.
  - Politique de connexion propre à l'organisation : copie à l'identique de celle de l'instance, avec en plus la « Default Redirect URI » `https://jini-demo-api.onrender.com/account?passkey=added` (correctif passkey #176).
  - Modifiée le 22/12/2026, avec l'accord du porteur : connexion par mot de passe seul (voir « Connexion des testeurs » ci-dessous).

### Dix profils et données de démonstration (ADR-0050, ADR-0051)

`backend/start-render.sh` lance `python -m jini.demo.remote` en arrière-plan de l'API :

- `JINI_DEMO_ACCOUNTS=true` : crée dans Zitadel les dix comptes (`president`, `fondatrice`, `fondateur`, `finance`, `admin`, `chef-pole`, `rh`, `salarie`, `commercial`, `associe`) avec le compte de service de l'API, puis les comptes Jini, fiches, pôles, fonctions et qualités.
- `JINI_DEMO_DATA=true` : en plus, remplit Jini avec le même jeu qu'en local (capital, dépenses, recettes, paie, signatures…), au nom des personnes fictives (ADR-0051).
- `JINI_DEMO_PASSWORD` (au moins 12 caractères, saisi par le porteur, jamais versionné) : mot de passe commun des dix comptes.

**Activer les deux interrupteurs en même temps.** Le jeu complet ne tourne que si ses pôles n'existent pas encore : si les comptes seuls ont été importés avant, il ne se lance plus.

Connexion des testeurs (porteur, 22/12/2026 : « sur mot de passe seulement sur la démo », la passkey est trop compliquée sur téléphone) : identifiant (`president`, `finance`…) et mot de passe commun, **sans second facteur ni passkey**. Côté Jini, sur la démo seulement (`passkeys_waived`) : aucun rôle n'exige de passkey, et une connexion par mot de passe récente suffit pour les actions sensibles (signer, valider). Côté Zitadel, la politique de connexion de l'organisation de la démo n'impose plus de second facteur et n'autorise plus la connexion par passkey. Rien de cela ne vaut hors de la démo.

**Pourquoi pas de passkey sur la démo.** Une passkey reste sur l'appareil qui l'a créée. Le porteur a créé la sienne sur son PC (Windows, Edge), puis a voulu se connecter depuis son téléphone. Le téléphone n'avait pas cette passkey : Zitadel affichait « No passkeys available », puis la demandait comme second facteur (« Vérification à deux facteurs », « La vérification de la clé d'accès a été annulée »), et la connexion restait bloquée. Les testeurs de la démo changent souvent d'appareil et partagent les mêmes comptes : la passkey n'y apporte que des blocages. En production, la règle reste une passkey par personne (ADR-0050), avec la possibilité d'en ajouter une sur chaque nouvel appareil.

Réglages Zitadel de l'organisation de la démo (console, *Paramètres* > *Comportement de connexion et sécurité*, 22/12/2026) :

- « Connexion par mot de passe » (rubrique *Clé d'accès*) : **Non autorisé** ; c'est la connexion par passkey sans mot de passe ;
- « Imposer l'authentification multifacteur à tous les utilisateurs » : **décoché** ;
- seconds facteurs autorisés : **aucun** (TOTP et clé U2F retirés) ;
- « Vérification d'initialisation multifactorielle » : **0 heure**, ce qui supprime l'invitation à configurer un second facteur après le mot de passe.

Ces réglages ne suffisent pas pour un compte qui a déjà enregistré une passkey ou une clé U2F : Zitadel continue de la demander. Le 22/12/2026, ces facteurs ont été retirés des comptes `president`, `associe`, `admin`, `finance` et `fondateur` (*Utilisateurs* > compte > *Mot de passe et sécurité*). Si un testeur reste bloqué après le mot de passe, vérifier cette page pour son compte et retirer ce qui y figure. La console ne permet pas de fermer les sessions ouvertes, mais ce n'est pas nécessaire : à chaque connexion, Zitadel relit les facteurs du compte. Sur l'appareil bloqué, il suffit de rouvrir la démo dans un nouvel onglet ou en navigation privée.

Contrôle dans le journal Render : `demo.accounts : 10 créés…` puis `demo.data : N étapes faites, 0 non faites`.

Réinitialiser la base de démo (après un jeu partiel) : l'opération est destructive et demande la confirmation du porteur. Recréer la base Render de démo, puis redéployer : les migrations et le jeu repartent de zéro. Les comptes Zitadel déjà créés sont retrouvés par leur identifiant.

### Politique de connexion Zitadel (fusion de `main`, correctif passkey #176)

Depuis #176, `zitadel_config` règle dans la politique de connexion l'adresse de retour par défaut, pour que « Continuer » ramène dans Jini après l'ajout d'une passkey. Le PAT d'organisation de la démo n'a pas les droits d'instance : la démo pose donc `JINI_ZITADEL_CONFIGURE_POLICIES=false`, et l'administrateur règle à la main, dans la politique de connexion de la console Zitadel, la « Default Redirect URI » à l'adresse de retour des passkeys (`passkey_return_url` dans `jini/identity/oidc.py`, sur le domaine Render). En local, la valeur par défaut (`true`) garde le comportement de `main`.

### Apparence de la page de connexion Zitadel

`zitadel_config` applique à l'organisation la politique d'apparence de Jini : vert `#05824e` pour les actions, fond blanc, texte `#16263b`, thème clair seul, sans filigrane Zitadel, logo TaxiPay. Ce réglage passe par l'API de gestion de l'organisation : le PAT de l'organisation suffit. **Vérifié en local** : la page Login v2 affiche le logo TaxiPay sur une carte blanche, avec un champ bordé de vert.

Pour la démo Render, `zitadel-config` n'est pas déployé. Lancer une fois, depuis le dépôt sur le poste du porteur (dans `backend/`) :

```sh
JINI_ZITADEL_API_URL=https://<domaine Zitadel> JINI_AUTH_HOST=<domaine Zitadel> \
JINI_ZITADEL_PAT_FILE=<fichier du PAT d'organisation, hors du dépôt> \
JINI_ZITADEL_LOGO_FILE=../frontend/public/taxipay-logo.png \
uv run python -m jini.identity.zitadel_config --branding
```

Cette commande ne touche ni aux secrets OIDC ni aux jetons. Elle peut être relancée sans risque : rien n'est republié si l'apparence est déjà en place. À défaut, faire le même réglage à la main dans la console Zitadel, rubrique Organisation puis Apparence.

## 4. Modifications déjà faites sur la branche

Les changements suivants ont été apportés à `test/render-demo` :

- `frontend/src/pages/SignIn.tsx` : page de connexion rebrandée, avec le logo TaxiPay, le titre « Bienvenue dans Jini », et un appel vers `/api/auth/login`.
- `frontend/src/index.css` : styles associés à la page de connexion.
- `frontend/index.html` : versionnement de l'URL du favicon avec `?v=2`.
- `backend/start-render.sh` : migrations avant l'API, puis retrait du secret du migrateur.
- `backend/src/jini/http/frontend.py` : sert l'interface compilée et pose les en-têtes de sécurité de `proxy/Caddyfile` (CSP, HSTS, interdiction des cadres, cache). Sans cela, les pages web sortaient sans en-tête de sécurité sur Render, faute de Caddy.
- `deploy/render-postgres-init.sql` : rôles et schéma de Jini sur Render Postgres.

Le commit de migration cité plus haut est le dernier commit identifié lors du contrôle du déploiement. Vérifier l'historique de la branche avant de réappliquer des modifications.

## 5. Données de démonstration et profils prévus

Le dépôt contient déjà un jeu de données local dans `backend/src/jini/demo/seed.py`. Il prévoit dix identités de démonstration :

| Identifiant logique | Nom de démonstration | Profil |
|---|---|---|
| `president` | Arnaud Mintsa Ella | Président, fondateur |
| `fondatrice` | Clarisse Ondo Mezui | Directrice générale, fondatrice |
| `fondateur` | Serge Nzoghe Bibang | Fondateur (sans fonction) |
| `finance` | Rachelle Moussavou | Responsable finance |
| `admin` | Kévin Boussougou | Administrateur technique |
| `chef-pole` | Prisca Abogo Nzé | Cheffe du pôle Opérations |
| `rh` | Ghislain Mbadinga | Ressources humaines |
| `salarie` | Yannick Koumba | Salarié, pôle Opérations |
| `commercial` | Nadège Mouele | Salariée, pôle Commercial |
| `associe` | Hortense Mabika | Associée extérieure |

Le seed local utilise un mot de passe commun fourni par la variable `JINI_DEMO_PASSWORD`. Ne pas reprendre automatiquement la valeur d'exemple du fichier `.env.example` pour la démo publique. Les mots de passe de démonstration hébergés doivent être définis de manière sûre, communiqués séparément et idéalement renouvelables.

### Contenu métier créé par le seed existant

Le script local prévoit notamment :
- départements et affectations ;
- programme de capital, phases de financement, associés/actionnaires et mouvements de capital ;
- dépenses, catégories, actifs/véhicules et justificatifs ;
- coûts récurrents et revenus historiques/actuels ;
- contrats de travail, éléments de paie et bulletins ;
- signatures et décisions ;
- fichiers d'espace documentaire ;
- objectifs et événements d'audit.

Le seed est conçu pour être ré-exécuté avec certaines vérifications, mais il n'est pas garanti atomique : une exécution interrompue peut laisser des données partielles. Le marqueur `already_seeded` se base notamment sur l'existence du département « Opérations ». Si le seed est considéré déjà exécuté, il ne reconstruit pas tout le jeu de données ; l'option `--revenues` a un comportement plus limité.

## 6. Pourquoi le seed local ne doit pas être lancé tel quel sur Render

Le script `backend/src/jini/demo/seed.py` refuse explicitement les environnements autres que `local`. C'est une protection à conserver tant qu'un mécanisme dédié à la démo hébergée n'a pas été conçu et testé.

Le seed local :
- crée des identités Zitadel avec le domaine `jini.localhost` ;
- utilise une configuration et des hypothèses de développement local ;
- fabrique des sessions de test avec des attributs MFA/passkey pour exécuter des actions métier ;
- dépend d'une API joignable via une URL par défaut de réseau local/Docker ;
- peut écrire directement dans la base pour certaines données historiques.

**Ne pas désactiver simplement le garde-fou `environment == local`, ne pas activer `JINI_LOCAL_TEST_ACCOUNTS` sur le service public et ne pas réutiliser le mécanisme de sessions synthétiques en production ou sur une démo publique.**

## 7. Plan de travail recommandé

### A. Stabiliser le schéma PostgreSQL

- [ ] Confirmer que le service utilise bien la base `jini_render_demo_probe`.
- [ ] Vérifier sans afficher les secrets quelle variable fournit l'URL du rôle applicatif et quelle variable fournit celle du rôle migrateur.
- [ ] Vérifier l'existence du schéma `jini`, les propriétaires et les privilèges.
- [ ] Lire les logs de démarrage du déploiement contenant `00968e5` et retrouver la sortie Alembic.
- [ ] Exécuter/valider `alembic current` et `alembic heads` avec la configuration Render appropriée.
- [ ] Appliquer les migrations avec le rôle migrateur, dans une étape dédiée.
- [ ] Contrôler dans PostgreSQL la présence de `alembic_version` et des tables applicatives attendues.
- [ ] Vérifier que l'API utilise ensuite le rôle applicatif à privilèges limités.
- [ ] Ajouter un contrôle de démarrage/monitoring qui rende visible une base non migrée.

### B. Concevoir un seed hébergé sûr

- [ ] Définir un mode explicitement réservé à la démo Render, distinct de `local` et de `production`, ou un outil de seed one-shot avec garde-fous explicites.
- [ ] Exiger une base dédiée/allowlistée et refuser toute exécution si la cible n'est pas la base de démo attendue.
- [ ] Rendre le seed idempotent et reprendre proprement après une exécution partielle.
- [ ] Prévoir un mode `dry-run` et un rapport de ce qui sera créé.
- [ ] Éviter les sessions synthétiques et utiliser les vrais flux d'authentification/autorisations.
- [ ] Adapter l'URL de l'API, le domaine des utilisateurs et les URLs de callback au domaine hébergé.
- [ ] Documenter une procédure de remise à zéro de la base, avec confirmation explicite et sans risque pour une autre base.
- [ ] Exécuter le seed une seule fois après migrations, puis vérifier les comptes et les données par des requêtes de contrôle.

### C. Préparer Zitadel et les comptes

- [ ] Vérifier que le projet Zitadel `Jini` et l'application OIDC `Jini web` utilisent les URLs Render exactes.
- [ ] Vérifier le callback OIDC et l'URL de post-déconnexion.
- [ ] Vérifier le domaine de login et les politiques MFA/passkeys applicables.
- [ ] Créer les dix utilisateurs de démonstration dans le bon projet/organisation Zitadel.
- [ ] Lier chaque sujet Zitadel à son utilisateur Jini et à ses fonctions/rôles.
- [ ] Définir une stratégie de mots de passe distincts ou un mot de passe temporaire commun, sans le committer dans Git.
- [ ] Tester réellement la connexion et la déconnexion pour chaque profil.
- [ ] Vérifier les autorisations côté API, pas seulement l'affichage du frontend.

### D. Vérifier le parcours de démonstration

- [ ] Président : gouvernance, décisions, capital et vue d'ensemble.
- [ ] Fondatrice / fondateur : fonctions et droits correspondants.
- [ ] Finance : dépenses, revenus, actifs et données financières autorisées.
- [ ] Administrateur technique : administration technique, sans privilèges excessifs sur les données métier.
- [ ] Cheffe de pôle : données et opérations de son pôle.
- [ ] RH : contrats et paie.
- [ ] Salarié : accès limité à ses informations et aux espaces autorisés.
- [ ] Commercial : activité et données commerciales.
- [ ] Associé extérieur : consultation limitée aux informations qui lui sont destinées.
- [ ] Vérifier les refus d'accès et les tentatives d'accès croisé entre profils.
- [ ] Vérifier que les fichiers et justificatifs sont réellement accessibles et que les URLs ne sont pas publiques par erreur.

## 8. Critères pour déclarer la démo prête

Ne déclarer la démo prête que lorsque tous ces points sont vrais :

1. Le déploiement Render est en état `live`.
2. `https://jini-demo-api.onrender.com/api/health` répond correctement.
3. Les migrations sont appliquées et la version Alembic est cohérente avec la branche.
4. Les tables et données attendues sont visibles dans la base dédiée.
5. Les dix comptes existent dans Zitadel et sont liés à leurs profils Jini.
6. La connexion réelle fonctionne pour chacun des profils.
7. Les permissions sont testées positivement et négativement.
8. Aucun secret de migration ou jeton d'administration n'est accessible au processus API ou au dépôt.
9. La procédure de réinitialisation et de renouvellement des identifiants est documentée.

## 9. Liens utiles

- Application : https://jini-demo-api.onrender.com
- Santé API : https://jini-demo-api.onrender.com/api/health
- Service Render : https://dashboard.render.com/web/srv-dckl5kd9el5s73d3nl6g
- PostgreSQL Render : https://dashboard.render.com/d/dpg-dckholt9el5s73cpe2ag-a
- Dépôt : https://github.com/Jiro-science/Jini/tree/test/render-demo

## 10. Règles de reprise

- Travailler d'abord sur `test/render-demo`.
- Ne pas fusionner vers `main` tant que les critères de validation ne sont pas atteints.
- Ne jamais coller de mot de passe, PAT, secret OIDC ou URL PostgreSQL complète dans un commit, un ticket ou une conversation.
- Avant toute opération destructive sur PostgreSQL, vérifier explicitement l'identifiant de la base cible et faire confirmer la réinitialisation.
- Après chaque changement de configuration ou de code, attendre la fin du déploiement puis contrôler les logs, le health check et la base.
- Distinguer systématiquement « build réussi », « service démarré », « migrations appliquées », « seed exécuté » et « profils testés » : ce sont cinq états différents.


## 11. Journal chronologique des opérations et vérifications

Cette section est volontairement factuelle. Elle reprend les opérations dont le résultat est identifiable dans l'historique de travail. Une action évoquée mais dont le résultat final n'a pas été vérifié est signalée comme telle.

### 11.1 Préparation de la branche et du service Render

- Une branche dédiée `test/render-demo` a été utilisée pour isoler les adaptations de démonstration.
- Le service Render `jini-demo-api` a été créé/configuré pour déployer le backend depuis le dépôt GitHub.
- Le répertoire racine du service est `backend`.
- Le runtime utilisé est Docker, avec le Dockerfile `backend/Dockerfile`.
- La région configurée est Frankfurt et le plan observé est Free.
- Le health check Render est configuré sur `/api/health`.
- Le service utilise le dépôt `Jiro-science/Jini` et la branche `test/render-demo`.
- Le service possède une URL publique Render. L'URL utilisée pour les tests est https://jini-demo-api.onrender.com.

### 11.2 Déploiements et essais

- Plusieurs tentatives de déploiement ont été faites pendant la configuration.
- Deux déploiements précédents étaient bloqués/en attente ; l'utilisateur les a annulés afin de repartir sur un déploiement propre.
- Un déploiement ultérieur a construit et publié l'image Docker.
- Le déploiement associé au commit `00968e5b0888ec7c5fb4e0253d2cb4a2d0f71894` a été suivi.
- Le build a terminé et le service a répondu au contrôle de santé avec HTTP 200.
- Ce test valide uniquement la disponibilité du processus HTTP et du endpoint de santé. Il ne valide ni les migrations, ni la connexion OIDC, ni le seed, ni les permissions métier.
- Les journaux consultés à ce moment-là montraient surtout les étapes de build ; la sortie de démarrage d'Alembic n'a pas été retrouvée dans les extraits consultés. Cela reste une limite de l'inspection, pas une preuve absolue que la commande n'a jamais été appelée.

### 11.3 Création et contrôle PostgreSQL

- Une instance PostgreSQL Render dédiée à la démo a été identifiée sous le nom `jini-render-demo-probe`.
- La base logique est `jini_render_demo_probe`.
- Le rôle DB associé est `jini_render_demo_probe_user`.
- Les identifiants complets et la chaîne de connexion ont été volontairement omis de cette documentation.
- Une requête de lecture sur `pg_catalog.pg_tables`, excluant les schémas système, a été exécutée.
- Résultat observé : aucune table applicative listée.
- Une vérification ciblée du schéma `jini` a également renvoyé une liste vide.
- Conclusion au moment du contrôle : la base dédiée existait et était joignable par l'outil d'inspection, mais le schéma/tables Jini attendus n'étaient pas visibles.
- Aucune écriture SQL directe n'a été effectuée par l'assistant : l'outil PostgreSQL disponible dans cette session est en lecture seule.

### 11.4 Variables et identifiants de service

- Les variables d'environnement du service Render ont été consultées pendant le paramétrage.
- Des variables distinctes existent pour la connexion applicative et la connexion de migration ; les valeurs sensibles ne sont pas reproduites ici.
- Le rôle de migration est destiné à appliquer le DDL/Alembic ; le rôle applicatif doit rester limité aux opérations nécessaires au runtime.
- Les identifiants de migration ne doivent pas être disponibles au processus Uvicorn après l'initialisation.
- La liste exacte des variables et leur état final doivent être revérifiés dans Render au moment de la reprise, car elles ont été modifiées pendant les étapes de configuration.

### 11.5 Zitadel — configuration et décisions prises

- Un tenant/instance Zitadel hébergé a été utilisé pour la démo, avec une console accessible sur le sous-domaine Render/Zitadel dédié.
- Le projet nommé `Jini` et l'application web `Jini web` ont été utilisés dans les échanges de configuration.
- La configuration s'appuie sur un client OIDC et un compte de service/API.
- Les fichiers de secrets OIDC et de jeton de service sont montés via des répertoires/fichiers dédiés plutôt que de placer leurs contenus dans le code.
- Le compte machine API `jini-api` et le rôle `ORG_USER_MANAGER` ont été identifiés dans la configuration du dépôt.
- Un PAT de bootstrap/administration a été créé dans la console Zitadel pour les opérations d'administration nécessaires. Le PAT d'administration ne doit pas être monté dans le service web public.
- Le choix de sécurité retenu est de séparer les identifiants de bootstrap, les identifiants du service API et les identifiants OIDC.
- Les échanges ont couvert la création d'un service account, la génération d'un PAT, la sélection des rôles et le placement de fichiers/valeurs dans les secrets Render.
- Les fichiers de secrets ont été configurés en tant que fichiers montés dans Render pour les valeurs qui doivent être consommées comme fichiers (identifiants client, secret client, token de service).
- L'utilisateur a confirmé plusieurs étapes de création/configuration des fichiers et variables.
- La configuration exacte des redirect URI, logout URI, politiques MFA, domaine utilisateur et le succès d'un vrai parcours OIDC doivent encore être revérifiés. Aucun login de bout en bout pour les dix profils n'a été validé à ce stade.

### 11.6 Resend et Cloudflare — décisions et état de configuration

- L'adresse envisagée pour les alertes de démonstration est `alertes@taxipay-gabon.ga` (une variante `alerte@` a aussi été mentionnée dans les échanges ; vérifier l'adresse finale retenue).
- Resend a été connecté pour préparer l'envoi d'emails.
- Le paramétrage du domaine a rencontré un blocage Cloudflare : le message affiché indiquait que Cloudflare ne pouvait pas appliquer les nouveaux enregistrements DNS Resend parce que l'URL n'était pas vérifiée.
- Les serveurs DNS autoritaires du domaine `taxipay-gabon.ga` ont été contrôlés avec `Resolve-DnsName`. Le résultat affiché était :
  - `cartman.ns.cloudflare.com`
  - `mia.ns.cloudflare.com`
- Cela confirme que Cloudflare est le fournisseur DNS autoritaire du domaine à ce moment-là.
- Le statut final de vérification du domaine Resend et de chaque enregistrement DNS n'a pas été confirmé par un test final documenté ici. Ne pas considérer l'envoi email comme validé tant qu'un email réel de test n'a pas été reçu.

### 11.7 Interface de connexion et identité visuelle

- L'objectif demandé était d'avoir le logo visible dans l'en-tête/la page de connexion, notamment lorsque l'utilisateur arrive sur la page.
- Le frontend de la branche a été modifié pour utiliser l'identité visuelle TaxiPay/Jini sur la page de connexion.
- Le favicon a été versionné avec le paramètre `v=2` pour contourner un éventuel cache navigateur.
- Les fichiers touchés sont listés dans la section 4.
- L'affichage réel sur plusieurs navigateurs/appareils et le parcours de connexion complet restent à revalider.

## 12. Choix techniques et raisons

| Choix | Motif / contrainte | Conséquence |
|---|---|---|
| Branche dédiée `test/render-demo` | Isoler les changements de démonstration | Ne pas confondre avec la production ; ne pas fusionner trop tôt |
| Render pour héberger l'API | Obtenir une URL publique de test et un déploiement lié au dépôt | Vérifier le cycle build, start, logs et health check |
| PostgreSQL Render séparé | Isoler les données de démonstration | Les migrations et le seed doivent cibler exclusivement cette base |
| Zitadel pour l'identité | Réutiliser l'authentification OIDC et les rôles existants | Les utilisateurs de démo doivent être de vrais comptes Zitadel liés aux comptes Jini |
| Secrets montés en fichiers | Éviter les secrets intégrés au dépôt et faciliter la lecture par l'application | Contrôler chemins, permissions et disponibilité au runtime |
| Séparer compte de service et PAT de bootstrap | Réduire les privilèges du service exposé | Le PAT d'administration ne doit jamais être donné à l'API publique |
| Refuser le seed local hors environnement local | Empêcher l'utilisation d'un mécanisme de test sur un serveur exposé | Construire un seed spécifique à la démo plutôt que supprimer la protection |
| Vérifier PostgreSQL directement | Un HTTP 200 ne garantit pas les tables ni les données | La readiness de la démo doit inclure migrations et données |
| Garder dix profils distincts | Montrer les rôles et permissions réels de Jini | Tester les accès autorisés et interdits pour chaque rôle |

## 13. Tests effectués : matrice de preuve

| Test / vérification | Résultat observé | Ce que cela prouve | Ce que cela ne prouve pas |
|---|---|---|---|
| Build Docker Render | Build terminé / image publiée | Le code et l'image ont pu être construits | Que le service fonctionne complètement |
| Endpoint `/api/health` | HTTP 200 | L'API répond au health check | Que la DB est migrée ou peuplée |
| Liste des tables PostgreSQL | Aucune table applicative retournée | Base accessible à l'inspection, schéma applicatif absent au moment du test | La cause précise de l'absence |
| Liste des tables du schéma `jini` | Liste vide | Aucune table visible dans ce schéma | Que la configuration de l'API pointe forcément vers cette même base |
| Inspection logs | Build visible ; sortie Alembic non retrouvée dans les extraits | L'extrait consulté ne montre pas la migration | Que le script n'a jamais été lancé |
| Vérification DNS NS | Deux nameservers Cloudflare retournés | Cloudflare est autoritaire pour le domaine à ce moment-là | Que les enregistrements Resend sont tous validés |
| Parcours OIDC complet | Pas de résultat concluant consigné | Aucun succès de login de bout en bout n'est établi | Le bon fonctionnement de l'authentification |
| Seed des dix comptes | Non exécuté sur Render | Aucun profil n'est confirmé comme créé dans la démo | Que le seed local fonctionne mal en local |
| Tests d'autorisations | Non exécutés sur Render | Aucun résultat de permission hébergée n'est établi | La conformité des rôles en environnement distant |
| Email réel via Resend | Non confirmé | Le paramétrage a été commencé | La délivrabilité effective |

## 14. Points à reprendre en priorité

Ordre recommandé pour la personne qui reprend le chantier :

1. **Faire l'inventaire exact de Render** : service, branche, commit live, commande de démarrage, variables présentes (noms uniquement dans les notes), fichiers secrets montés, base réellement attachée.
2. **Résoudre la migration** : lire le Dockerfile et la commande de démarrage effective Render ; vérifier le chemin `start-render.sh`, les migrations Alembic présentes, les variables DB et les droits du rôle migrateur.
3. **Appliquer et prouver les migrations** : obtenir une version Alembic courante et les tables attendues dans la base dédiée.
4. **Réduire les privilèges runtime** : faire en sorte que Uvicorn ne possède pas le secret du rôle migrateur ni le PAT Zitadel de bootstrap.
5. **Valider OIDC avec un compte pilote** avant de créer les dix comptes.
6. **Concevoir un seed hébergé sûr** puis créer les dix identités et leurs données métier.
7. **Tester les permissions** avec chaque profil et consigner les cas autorisés/refusés.
8. **Valider Resend** par un email réel si les notifications sont incluses dans le périmètre de la démo.

## 15. Limites de cette passation

Ce document rassemble les informations disponibles dans l'historique de travail et les contrôles consignés, mais ne constitue pas un export complet de chaque écran Render/Zitadel ni de chaque commande PowerShell exécutée par l'utilisateur.

Pour éviter de transformer des suppositions en faits :
- les opérations confirmées sont formulées comme telles ;
- les contrôles sans résultat concluant sont indiqués comme non validés ;
- les détails secrets sont volontairement exclus ;
- les éléments qui peuvent avoir changé depuis les contrôles doivent être revérifiés dans les consoles concernées.

La prochaine personne qui reprend le travail doit donc commencer par comparer l'état réel des consoles avec cette documentation, puis actualiser ce journal après chaque nouveau test.

## Fichiers R2 : point d'accès européen (21/12/2026)

Les buckets `jini-files` et `jini-anchors` sont créés sous la juridiction **EU** de R2. Ils ne
répondent qu'au point d'accès `https://<compte>.eu.r2.cloudflarestorage.com` ; l'adresse sans
`.eu` renvoie `AccessDenied` sur `PutObject`, même avec une clé valide. `JINI_FILES_S3_ENDPOINT`
et `JINI_ANCHOR_S3_ENDPOINT` portent donc l'adresse `.eu`. Clé R2 : « Object Read & Write »,
limitée aux buckets de la démo.

Après correction et remise à zéro (jeton `remise-2026-12-21-b`) : `demo.data : 15 étapes faites,
1 non faite`. L'étape restante, le procès-verbal produit depuis un modèle, exige le service de
conversion (`conversion_unavailable`, 503), absent de la démo Render : écart accepté.

## Messagerie sur la démo (23/12/2026)

La branche reprend `main` : messagerie complète (étapes A à F) et corrections du contrôle de sécurité. `main` n'est jamais modifiée par la démo.

**À faire par le porteur, dans cet ordre**, sur le service `jini-demo-api` (*Environment*, puis *Save only* : un redéploiement de l'ancienne version userait le mot de remise à zéro) :
1. `JINI_MESSAGE_KEYS` : `1:` suivi d'un secret long, produit par `openssl rand -hex 32`. **Obligatoire : sans elle, l'API refuse de démarrer.** La garder : la changer rend les messages illisibles.
2. `JINI_DEMO_RESET` : un mot nouveau d'au moins 8 caractères (ex. `messagerie-2312`). La base est vidée **une fois** pour ce mot, puis remplie à neuf, équipes et messages compris (accord du porteur, 23/12/2026). Les comptes de connexion restent.
3. Vérifier que `JINI_DEMO_ACCOUNTS` et `JINI_DEMO_DATA` valent `true`.
4. *Manual Deploy*, puis *Deploy latest commit*.

**Ce que fait le démarrage** : `jini.demo.renumber` remet d'accord une base d'avant (la migration propre à la démo portait le numéro `0041`, pris depuis par `main` ; elle porte `0053`), puis la remise à zéro, les migrations, les comptes et le jeu de données.

**Différences avec une vraie installation**
- Pas de worker : `jini.demo.jobs` fait seulement les envois prévus, les rappels et la reprise des équipes sans propriétaire. Sur l'offre gratuite, le service s'endort sans visite : un envoi prévu part alors au réveil suivant ; après une heure de retard, il attend la décision de son auteur.
- Pas de conversion en PDF : le procès-verbal d'exemple n'est pas créé.
- Notifications sur téléphone seulement si `JINI_PUSH_VAPID_PRIVATE_KEY` est posée (facultatif).
