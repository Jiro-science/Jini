# CLAUDE.md : Jini

Jini est l'outil interne de gestion de TaxiPay (SAS gabonaise, devise XAF) : capital, finances, engagements, patrimoine, coffre-fort, objectifs et décisions, signature, partenaires, paie, consultations. But : transparence et traçabilité vérifiable, sans ingérence.

## Démarrage de session (avant de proposer quoi que ce soit)
1. Lire ce fichier `CLAUDE.md`.
   **Reprise sans contexte** (nouvelle session, nouvel agent, mandat d'autonomie en cours) : lire aussitôt **`docs/agents/REPRISE.md`**, puis le journal de l'issue #83.
2. Lire **`SPECIFICATION.md`**, le seul document de référence, qui fait foi : au moins les sections du lot en cours (voir « Lot en cours » et SPEC §13). L'issue #3 n'en est que le résumé ; les tickets de lot en découlent.
3. Lire les ADR de `docs/adr/`.
4. Faire le point : état Git (`git status`, `git log`), PR ouvertes et leur CI (`gh pr list`, `gh pr checks`), tickets ouverts (`gh issue list`).
5. Seulement ensuite, proposer la suite. Tout écart entre les tickets et la SPEC est signalé au porteur : la SPEC fait foi.

## Où chercher
- **`SPECIFICATION.md`** : ce qu'il faut construire. À lire avant toute tâche fonctionnelle : rôles et matrice (§3), règles transverses (§4), **circuits de validation** (§5), modules (§6), paramètres statutaires et réglages (§7), modèle de données (§8), règles RG-xx (§9), sécurité (§10), conformité (§11), architecture (§12), lots (§13), points ouverts (§15).
- **`GLOSSARY.md`** : le vocabulaire du projet, à employer dans le code, les tickets, les tests et l'interface.
- **`docs/DECISIONS.md`** (cadrage, D1 à D52, figé) et **`docs/adr/`** (décisions suivantes) : le pourquoi de chaque choix. À lire avant de changer une règle, un circuit ou un choix technique ; une nouvelle décision devient un ADR.
- **`docs/REGISTRE_TRAITEMENTS.md`** : à mettre à jour dès qu'une donnée personnelle apparaît.
- **`docs/security/`** : rapports des passes d'attaque et des audits de sécurité par agent.

## Lot en cours
**Première version livrée** (PR #177 : #167, #169, #170, une passkey suffit) ; #168 trésorerie reportée par le porteur. **Avant la mise en service, fait** : #70 déblocage d'un compte (PR #178, #179, ADR-0052), audit de sécurité par un agent distinct corrigé (PR #181, `docs/security/`, F5 reportée en #180), #26 staging préparé (`deploy/STAGING.md`, à faire par le porteur). Passe red team corrigée (PR #184), tri d'entretien fait (PR #186). **Ensuite** (porteur, 22/12/2026) : Zitadel 4.23.1 (PR #196) et #180 (PR #197) faits ; la **messagerie interne** (#185, ADR-0053 et ADR-0054, SPEC §6.L) : étapes A à E (#191 à #195) et leur contrôle de sécurité faits (PR #203) ; **étape F faite**, décisions dans `docs/agents/MESSAGERIE-F.md` : F0 et F1 (#207, #208, PR #211), F2 et F3 (#209, #210, PR #212), nouveau contrôle de sécurité corrigé (`docs/security/2026-12-23-audit-messagerie-etape-f.md`) ; **F4** (#218 : sondages, mise en forme, zone d'écriture) et **F5** (#222 : canaux mixtes, sujets avec titre) faites, à inclure dans le prochain contrôle de sécurité ; #213, correction d'une dépense payée et bugs de la simulation faits (PR #227, ADR-0055) ; harmonisation de l'interface (#228, #225, #205 ; `docs/agents/INTERFACE.md`, `docs/agents/FORMULAIRES.md`) et #231, équipes manuelles ou automatiques (ADR-0056, migration 0057) faits (PR #234), à inclure dans le prochain contrôle de sécurité ; démo Render à jour ; essais complets sur la démo en ligne et corrections faits (PR #235 à #238, RG-45 à RG-49, ADR-0057) ; **contrôle de sécurité fait et corrigé** (`docs/security/2026-12-24-audit-essais-et-equipes.md`) ; dix réponses du porteur appliquées (ADR-0058, RG-50 à RG-54, migration 0059 : dépense annulée par son auteur, correction liée d'un dividende, noms de canaux ; espaces insécables contrôlées par `npm run lint` et `tests/test_typography.py`)  ; mille demandes au même instant, limites par personne, glissé pour répondre (ADR-0059), à inclure dans le prochain contrôle de sécurité ; **bulles, canaux simples et bandeaux** (#242, `docs/agents/MESSAGERIE-BULLES.md`, ADR-0060, RG-55, migration 0060 : ADR-0061 : les deux PR faites, la seconde porte sur « Nouvelle dépense », la fluidité et le choix des fichiers), à inclure dans le prochain contrôle de sécurité ; **simplification du quotidien** (#243, `docs/agents/SIMPLIFICATION.md`, ADR-0062, RG-56 et RG-57, sans migration) faite, à inclure dans le prochain contrôle de sécurité ; **réponses du porteur, canaux comme un groupe WhatsApp et fluidité** (#247, ADR-0063 et ADR-0064, RG-58 à RG-60, migration 0061) faits, à inclure dans le prochain contrôle de sécurité ; **un appareil de plus** (ADR-0065, « Ajouter un appareil » dans « Mon compte », sans migration) fait, à inclure dans le prochain contrôle de sécurité ; **demandes de dépense** (#249, ADR-0066, RG-61 à RG-68, migration 0062) faites, à inclure dans le prochain contrôle de sécurité ; **retours du porteur sur téléphone** (ADR-0067, sans migration : message de confirmation, ce qui manque, fichiers, signatures déjà posées visibles à chaque étape) faits, à inclure dans le prochain contrôle de sécurité ; **ensuite** le staging (#26, par le porteur) ; Python 3.15 (#109, #42) attend. Détail : `docs/agents/REPRISE.md`. Lire **`docs/agents/VERSION-1.md`**. Mettre à jour cette ligne à chaque lot. Pas de VPS avant la fin (ADR-0021) : tout se teste en local avec Docker Compose, le déploiement est préparé mais désactivé.

**Cœur de Jini** (ADR-0021) : transparence du capital pour les actionnaires, puis dépenses, patrimoine, objectifs, et la signature en dernier. Le VPS, le déploiement et la première mise en service réelle viennent à la fin, au moment choisi par le porteur ; d'ici là, il teste en local. Un ticket qui ne rapproche pas du cœur est reporté ou réduit au strict nécessaire.

## Règles métier non négociables
1. **Une règle absente ou marquée [À DÉFINIR] est une question pour le porteur**, posée avant d'implémenter. La SPEC et le journal des décisions ne changent qu'avec sa validation explicite.
2. **Rien ne s'efface** : corrections par écritures liées avec « pourquoi » ; DELETE refusé par la base.
3. **Circuits de validation** : tous dans le module `policies`, testés par tableaux de cas. Personne ne valide sa propre opération ; personne d'éligible → blocage et alerte, jamais de validation automatique.
4. **Intégrité** : audit, registre du capital, validations et signatures sont en ajout seul et chaînés (SHA-256), avec uniquement des UUID dans les entrées ; le rôle applicatif n'a ni UPDATE ni DELETE sur ces tables.
5. **Montants en `NUMERIC`** ; montant d'origine + XAF ; EUR au taux fixe 655,957.
6. **Aucun calcul de cotisation ni d'impôt** sur les salaires.
7. **Règles statutaires = paramètres** (valeurs en données, mécanismes dans `policies`).

## Sécurité dès la conception (non négociable)
La sécurité s'écrit avec la première ligne de chaque fonctionnalité ; les tests d'intrusion vérifient, ils ne rattrapent pas.
1. **Avant de coder un module** : courte analyse des menaces (qui pourrait voir ou modifier ce qu'il ne doit pas ?), notée dans la PR.
2. **Authentification déléguée à Zitadel (OIDC)** et à des bibliothèques éprouvées. Le code de Jini ne stocke ni mot de passe ni secret de second facteur, ne fabrique ni jeton ni cryptographie.
3. **Refus par défaut** : chaque route déclare sa permission via la dépendance centralisée ; une route sans déclaration est bloquée, un test le vérifie.
4. **Contrôle de périmètre** (IDOR/BOLA) sur toute ressource lue ou modifiée : son pôle, ses dépenses, ses lignes, ses fiches.
5. **Réponses filtrées** : `response_model` explicites par rôle ; seul ce qui est autorisé est sérialisé (salaires, fiches de paie, RIB).
6. **Rôles sensibles** (fondateur, Président, finance, admin technique) : passkey exigée, vérifiée via `amr`. **Actions sensibles** : authentification récente avec second facteur.
7. **Tests de permissions et de périmètre écrits en même temps que le code**, dont l'accès non authentifié.
8. **Secrets** : uniquement en variables d'environnement ; `.env.example` sans valeur réelle est le seul fichier d'environnement versionné. Un `.env` réel n'est jamais lu, affiché, modifié ni commité ; aucun secret dans le code, Git, les images, les logs ou les erreurs.
9. SQL via l'ORM ou paramétré ; erreurs génériques côté client, détails dans les logs internes ; en-têtes de sécurité, CSRF, CORS fermé, limitation de débit.
10. **Fichiers** : liste blanche (PDF, JPG, PNG, HEIC, DOCX, XLSX), type réel vérifié, taille maximale, nom régénéré, stockage privé, lien temporaire.
11. **Logs** sans jetons ni données personnelles inutiles ; horodatages UTC.
12. **Dépendances** : chacune justifiée dans la PR, maintenue, passée à l'analyse de vulnérabilités ; quelques lignes de code valent mieux qu'une dépendance.
13. Référence : **OWASP ASVS niveau 2**, Top 10, API Security Top 10. Chaque faille trouvée devient un test permanent.
14. **Audit de sécurité par un agent auditeur distinct** (nouvelle session, sans le contexte de développement) avant chaque mise en service réelle et avant l'usage réel de la signature et des cessions ; l'usage réel attend la correction des failles critiques et élevées (SPEC §10.6).
15. **Tests d'intrusion uniquement sur le local ou le staging.** La production n'est jamais attaquée sans l'accord explicite du porteur.

## Conformité légale dès la conception (non négociable)
- **Données personnelles** (loi gabonaise 001/2011 modifiée en 2023, niveau RGPD) : pour chaque nouvelle donnée, indiquer finalité, accès et durée de conservation, et mettre à jour `docs/REGISTRE_TRAITEMENTS.md` **dans la même PR**. Minimiser.
- **Droit des sociétés** (OHADA, statuts, pacte) : les règles statutaires restent des paramètres.
- **Comptabilité et paie** : conservation des pièces ; aucun calcul de cotisation ni d'impôt.
- **Documents juridiques** : l'outil remplit des modèles versionnés ; filigrane « PROVISOIRE » tant qu'un modèle n'est pas validé.
- **Question juridique non tranchée** : la signaler dans la PR et dans les points ouverts de la SPEC, puis demander ; ne jamais supposer la réponse.

## Git et GitHub (non négociable)
- **Tout passe par une Pull Request avec CI verte** ; `main` ne reçoit jamais de commit ni de push direct. `main` est protégée par GitHub (Pro, ADR-0005 complété, ADR-0028) : PR obligatoire, contrôle « Passage complet » exigé, branche à jour avant fusion, ni push direct ni push forcé, règle appliquée aux administrateurs. En plus, un hook pre-push refuse tout push vers `main`, et les paramètres Claude Code du projet interdisent le push vers `main`, le push forcé et `gh pr merge`.
- **Seul le porteur fusionne les PR**, après avoir vérifié la CI : ouvrir la PR, attendre la CI, puis lui laisser la fusion. **Exception en cours (ADR-0005, 17 novembre 2026)** : pendant le développement en autonomie, jusqu'à ce que le porteur écrive « plus de PR », Claude fusionne lui-même, après sa revue et avec « Passage complet » vert, et note chaque étape dans l'issue #83.
- **Économiser les minutes de GitHub Actions** (ADR-0028) : ouvrir chaque PR **en brouillon** (`gh pr create --draft`) ; à chaque push, seuls les jobs rapides tournent. La marquer « prête à relire » (`gh pr ready`) une fois terminée et vérifiée en local, ce qui lance le passage complet. Grouper les commits avant de pousser, et ne pas relancer la CI sans raison. Une PR ne se fusionne que si « Passage complet » est vert.
- Une branche par tâche : `feat/`, `fix/`, `chore/`, `docs/`, `security/` ; commits petits, Conventional Commits (`feat(capital): ajoute le registre des mouvements`).
- Historique respecté : jamais de `git push --force` sur une branche partagée, jamais de réécriture de `main`.
- Hooks pre-commit (détection de secrets incluse) toujours exécutés : jamais de `--no-verify`.
- Jamais commités : fichiers générés, secrets, dumps de base, données réelles.
- **Ajouter les fichiers un par un** (`git add <chemin>`), après avoir relu `git status` : jamais `git add -A`, `git add .`, `git add -u`, `git add --all` ni `git commit -a`. Un ajout global a déjà failli embarquer un secret local. Les paramètres Claude Code du projet interdisent ces commandes.
- Un test, une règle de lint ou une étape de CI en échec se corrige à la cause ; ils ne sont jamais affaiblis ni désactivés.
- Description de PR : objectif, changements, analyse des menaces, tests ajoutés, migrations, points juridiques, points à vérifier.

## Base de données
- Toute modification de schéma : migration Alembic revue dans la PR, non destructive par défaut ; une suppression ou transformation de données exige une validation explicite et un plan de retour arrière.
- **Chaque migration reste compatible avec la version précédente du code** (le retour arrière la relance sans migrer) : ajouter d'abord, retirer ou renommer dans une livraison ultérieure (`deploy/README.md`).
- Aucune commande sur la base de production sans demande explicite.

## Définition de « terminé »
- Analyse des menaces dans la PR.
- Tests unitaires et d'intégration verts, **dont permissions, périmètre, accès non authentifié, circuits (tableaux de cas)** et cas limites.
- Tests navigateur Playwright des parcours critiques touchés (connexion avec passkey, dépense sur téléphone, validation de capital, signature).
- Chaque nouvelle migration testée dans les deux sens (appliquer puis annuler).
- Passe d'attaque faite sur les nouveaux points d'entrée ; chaque faille trouvée devenue un test.
- Actions sensibles auditées (chaînées ou ancrées selon la SPEC §8.1 et §10.4).
- Section du guide utilisateur écrite (filtrée par permission).
- Registre des traitements à jour ; points juridiques signalés.
- Formatage, linting, typage, analyses de sécurité et CI au vert.

## Méthode
- **Langue avec le porteur** : réfléchir en anglais, lui répondre toujours en français (messages, questions, récapitulatifs, descriptions de PR).
- Lire les fichiers concernés avant de modifier ; changements ciblés ; signaler une incohérence au porteur plutôt que la contourner.
- Lancer les tests après chaque modification significative ; annoncer « testé », « lancé » ou « déployé » seulement après l'avoir fait.
- Demander confirmation avant toute opération destructive ou sensible : suppression de fichiers ou de données, migration destructive, infrastructure (DNS, Cloudflare, serveur), déploiement en production.
- **Code en anglais** : modules, classes, fonctions, variables, paramètres, noms des tests, tables, colonnes, routes, clés JSON et de journal, variables d'environnement, valeurs stockées, selon la correspondance de `GLOSSARY.md` (termes standards du droit des sociétés et de la finance). **Commentaires, docstrings et textes affichés en français.** Saisie minimale : pré-remplir tout ce qui peut l'être.

## Commandes
Prérequis : Docker, uv, Node 22, pre-commit (`uv tool install pre-commit` puis `pre-commit install`).
- **Pile locale** : `docker compose --env-file .env.example up --build -d --wait`, puis le compte de démonstration `docker compose --env-file .env.example --profile demo run --build --rm demo-account`, puis http://127.0.0.1:8080 ; arrêt : `docker compose --env-file .env.example down`. Pour des valeurs locales, copier `.env.example` en `.env` (jamais versionné).
- **Connexion en local** (Zitadel, ADR-0012) : page de connexion sur http://auth.localhost:8080 ; `demo-account` crée le compte `demo` (mot de passe `JINI_DEMO_PASSWORD`), qui enregistre un TOTP à sa première connexion. Le compte de démonstration est refusé hors local et CI.
- **Jeu de démonstration** (local seulement) : `docker compose --env-file .env.example --profile demo run --build --rm demo-seed` crée un compte par rôle (mot de passe `JINI_DEMO_PASSWORD`) et des données fictives ; la commande affiche la liste des comptes. `JINI_LOCAL_TEST_ACCOUNTS=true` dispense ces comptes de passkey, en local seulement.
- **Backend** (dans `backend/`) : `uv sync`, `uv run ruff format .`, `uv run ruff check .`, `uv run mypy`, `uv run pytest`. Ajouter une dépendance : `uv add <paquet>` (justifiée dans la PR).
- **Frontend** (dans `frontend/`) : `npm ci`, `npm run dev` (proxy `/api` vers 127.0.0.1:8000), `npm run format`, `npm run lint`, `npm run typecheck`, `npm run build`.
- **Tests navigateur** (dans `frontend/`, pile locale lancée) : `npx playwright install chromium` une fois, puis `npm run test:e2e`.
- **Tous les contrôles** : `pre-commit run --all-files` (dont gitleaks sur les fichiers suivis).
- **Sécurité** (workflow « CI » : gitleaks, Bandit et Semgrep à chaque push, le reste au passage complet et chaque lundi, ADR-0028) : gitleaks sur tout l'historique, Bandit, Semgrep, pip-audit, npm audit, Trivy (images et configuration), ZAP passif sur la pile. En local : `uvx bandit==1.9.4 -r backend/src`, `PYTHONUTF8=1 uvx semgrep==1.184.0 scan --config p/default --config p/owasp-top-ten --config p/dockerfile --error --metrics off`, `npm audit --json > audit.json; python ../.github/npm-audit.py audit.json` (dans `frontend/`, exceptions nominatives et datées dans `.github/npm-audit-exceptions.json`). Une alerte se corrige à la cause ; une exception exige une justification écrite dans la PR.
- **Base de test** : `docker compose -f compose.yaml -f compose.test.yaml --env-file .env.example up -d --wait db-test mailpit storage-test` (base jetable `jini_test` sur 127.0.0.1:55433, jamais la base de la pile ; un garde-fou refuse toute autre base, #57), puis dans `backend/` : charger `.env.example` (`set -a; . ../.env.example; set +a`) et `JINI_DB_HOST=127.0.0.1 JINI_DB_PORT=55433 JINI_DB_NAME=jini_test uv run pytest`. Sans base, les tests de base sont ignorés en local ; en CI (`JINI_REQUIRE_DB=1`) ils sont obligatoires.
- **Migrations** (dans `backend/`, rôle des migrations) : `uv run alembic revision -m "<sujet>"` puis écrire `upgrade` et `downgrade` ; `uv run alembic upgrade head`. Dans la pile, le service `migrate` les applique avant l'API. Toute table créée hérite des droits du rôle applicatif sans DELETE ; une table en ajout seul retire aussi UPDATE dans sa migration.
- **Initialisation** (une seule fois, ADR-0022) : modèle fictif `docs/bootstrap.example.toml` ; le vrai fichier n'est jamais versionné. Prévisualiser : `docker compose --env-file .env.example run --rm -v <dossier>:/bootstrap:ro api python -m jini.bootstrap /bootstrap/<fichier.toml>`, puis la même commande avec `--execute`. Les droits attendent la confirmation du Président et d'un fondateur.
- **Vérifier les chaînes d'intégrité** (journal d'audit, ADR-0016) : `docker compose --env-file .env.example exec api python -m jini.audit.verify` (code de sortie 1 si une chaîne est cassée).
- **Ancrage hors du serveur** (ADR-0025) : le worker ancre chaque jour, et chaque minute s'il y a une demande d'ancrage immédiat (`request_anchor` dans la transaction de l'événement). Bucket verrouillé : RustFS en local (`storage`, créé par `storage-config`), R2 sur un serveur. Vérification hors du serveur : `python -m jini.integrity.export > chaines.jsonl` (dans un conteneur de l'API, de préférence sur une sauvegarde restaurée), puis sur le poste d'un fondateur `python jini/integrity/offline.py chaines.jsonl --anchor audit:<n°>:<empreinte>` ou `--anchors-dir <ancrages>`.
- **Sauvegarde et restauration** (ADR-0027) : service `backup` (profil `backup`), clé publique « age » dans `JINI_BACKUP_AGE_RECIPIENT`. Essai complet (pile lancée, clé jetable) : `sh deploy/restore-test.sh`. Reconstruction d'un serveur : `deploy/RECONSTRUCTION.md`.
- **Mails** : en local, tout part dans Mailpit (rien ne sort vers internet) ; interface sur http://127.0.0.1:58025 avec `compose.test.yaml`. Un mail se compose **uniquement** avec un modèle typé de `jini.mail.templates` (ADR-0008) : ses variables sont des types de `jini.mail.variables` au format strict validé (empreinte, code à 6 chiffres, chemin interne, pièce jointe PDF vérifiée…), jamais du texte libre. Nouveau mail = nouveau modèle, avec ses tests de refus.
- **Réinitialiser la base locale** (supprime les données locales, recrée les rôles) : `docker compose --env-file .env.example down -v`.

## Agent skills

### Issue tracker

Tickets dans les GitHub Issues de `Jiro-science/Jini`, via la CLI `gh`. See `docs/agents/issue-tracker.md`.

### Triage labels

Les cinq labels par défaut : `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context : `GLOSSARY.md` à la racine et ADR dans `docs/adr/` (`docs/DECISIONS.md` reste l'historique figé du cadrage). See `docs/agents/domain.md`.
