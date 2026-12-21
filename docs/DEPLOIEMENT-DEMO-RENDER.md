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

## 4. Modifications déjà faites sur la branche

Les changements suivants ont été apportés à `test/render-demo` :

- `frontend/src/pages/SignIn.tsx` : page de connexion rebrandée, avec le logo TaxiPay, le titre « Bienvenue dans Jini », et un appel vers `/api/auth/login`.
- `frontend/src/index.css` : styles associés à la page de connexion.
- `frontend/index.html` : versionnement de l'URL du favicon avec `?v=2`.
- `backend/start-render.sh` : tentative d'exécuter `alembic upgrade head` avant de lancer l'API.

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
