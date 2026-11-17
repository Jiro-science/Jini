# Reprise du projet par un agent ou une session sans contexte

Ce document suffit pour reprendre Jini en autonomie. Il complète `CLAUDE.md` (règles non négociables) sans le répéter : **lire `CLAUDE.md` d'abord**, puis ce fichier. État écrit le 17 novembre 2026 ; l'état vivant est dans l'**issue #83** (journal) et dans `gh pr list`.

## 1. Le mandat en cours

- **Développement en autonomie**, accordé par le porteur le 17 novembre 2026, **jusqu'à ce qu'il écrive « plus de PR »**. L'agent développe, se relit, ouvre les PR, attend la CI et **fusionne lui-même** quand « Passage complet » est vert (exception à « seul le porteur fusionne », ADR-0005).
- **Ce document se tient à jour à chaque avancée** (demande du porteur, 17 novembre 2026) : à chaque fusion, nouvelle PR, décision ou question du porteur, mettre à jour le §2 (état, pile, prochaines étapes, questions) dans la PR qui fait avancer les choses, ou dans une petite PR `docs/` si rien d'autre n'est en cours. Il doit toujours permettre une reprise sans contexte.
- **Journal : issue #83.** Un commentaire court par étape (PR ouverte, fusionnée, question en attente, décision du porteur). Quand le porteur écrit **« résumé »**, faire la synthèse de #83 depuis le dernier résumé.
- **Priorité : le cœur de Jini** (ADR-0021) : transparence du capital pour les actionnaires, puis **dépenses**, patrimoine, objectifs, et la **signature en dernier**. Un ticket qui ne rapproche pas du cœur attend.
- **Vitesse sans erreur** : avancer en parallèle de la CI (on code la suite pendant qu'une PR tourne), rester critique, économiser les jetons (sorties filtrées, `pytest -q --tb=short`, `tail`).
- **Si la limite de jetons est atteinte**, reprendre quand elle se réinitialise, à partir de #83 et de ce document.
- **Une règle absente ou [À DÉFINIR] est une question pour le porteur** : la noter dans #83 comme « question en attente », appliquer en attendant le choix le plus prudent **sans l'inscrire dans la SPEC**, et le dire dans la PR. Seule une réponse explicite du porteur change la SPEC (puis un ADR).

## 2. État au 17 novembre 2026

### Livré (fusionné dans `main`)
- **Lot 1, socle** : identité Zitadel (passkeys, `amr`, seconde passkey, réauthentification), permissions centralisées, audit chaîné, ancrage hors du serveur (ADR-0025), fichiers (ADR-0026), sauvegardes chiffrées (ADR-0027), initialisation confirmée (ADR-0022), annuaire et pôles.
- **CI allégée** (ADR-0028) et **protection de `main`** (ADR-0005).
- **Lot 2a, capital** : registre et circuit §5.2 (#85), vérification des lignes et signalements (#87), import Excel (#89), « À faire pour moi » et notifications (#90), registre des décisions minimal (#91), graphiques du capital (#92). Document de reprise (#94).
- **Lot 3, dépenses** (#93) : circuit §5.3, saisie sur téléphone, seuil de double validation 1 000 000 XAF, rappels de justificatif J+3 / J+7 (ADR-0031), tâches « À faire pour moi ».
- **Recettes mensuelles** (#95) : saisie par la finance, corrections liées. RG-02 : le fondateur a ses droits dès le départ (ADR-0030). Tickets #84, #86, #88 et #22 fermés.

### Pile de PR en cours (à fusionner dans l'ordre)
| PR | Branche | Base | Contenu |
|---|---|---|---|
| #96 | `feat/delais-et-visibilite` | `main` | Délais des signalements (7 et 14 jours), fenêtre de 30 jours, vue des dépenses pour l'associé extérieur (ADR-0032). |

Les PR Dependabot #73 et #74 (Zitadel 4.20.3) ne sont pas dans le cœur : ne pas les fusionner sans les tester sur la pile locale.

### Prochaines étapes
1. Finir la pile : #96 (procédure §4).
2. **Import robuste du classeur Excel réel** (demande du porteur) : lecture de toutes les feuilles, tableaux décalés, en-têtes sur deux lignes, montants « 2,386,000 FCFA », lignes TOTAL pour contrôler, aperçu obligatoire ; le rangement de chaque feuille attend les réponses du porteur (§ questions). Tester avec un faux classeur aux noms inventés, **jamais avec les captures ni les noms réels**.
3. **Lot 3, dépenses, suite** (SPEC §6.C) : paiement et rapprochement par la finance, RIB de l'employé (finance seule, registre des traitements), dépenses à venir, engagements récurrents, budgets par pôle, clôture calendaire, graphiques.
4. **Capital, tranches 2b à 2d** (SPEC §13) : corrections, paramètres statutaires (§7.1), droits de vote, programmes, levées et prix, fiche par actionnaire, export chiffré, prêts, dividendes.
5. Puis patrimoine (lot 4), objectifs, signature.
6. Restes de 2a : #23 (guide et notice), #18 (effets des décisions sur les rôles). Lot 1 : #27 (passe d'attaque).

### Questions en attente du porteur (ne rien supposer)
**Décidé le 17/11 (ADR-0032), codé dans la PR des délais** : visibilité des dépenses pour les associés extérieurs à partir de 5 000 000 XAF ; signalements : rappel à 7 jours, remontée au registre des décisions à 14 jours ; investissements : 30 jours pour signaler.

**Excel du registre** : le fichier réel a **plusieurs feuilles** :
- capital social, avec une colonne « cofondateur ou investisseur » et les noms ;
- investissement dans les applications, lié au capital social ;
- charges fixes (le loyer mensuel d'alors).

L'import actuel ne lit que la première feuille et attend une ligne par mouvement avec une colonne « type » : il faut l'adapter. Pour cela, il faut les titres exacts des colonnes de chaque feuille, et savoir ce qu'est l'« investissement dans les applications » (prêt d'associé, apport, programme d'investissement ?).

**Classeur Excel réel « COMPTA » (réponses du porteur du 17/11, à appliquer à l'import)** :
- Feuil1 « Capital social » : COFONDATEUR, MONTANT A APPORTER, MONTANT APPORTE, DETTE. Souscrit et libéré par cofondateur. **Encore inconnu : la valeur d'une action** (pas de nombre d'actions dans la feuille) ; à redemander.
- Feuil2 « Charges fixes » : versements mensuels des cofondateurs (par mois : MA à apporter, MS versé, DETTE). Selon le porteur, **« je crois un don »** : réponse incertaine, à faire confirmer avant d'importer.
- Feuil3 « Investissement application » : cofondateurs puis investisseurs ; PHASE 1, 2, 3, SOMME TOTALE, ACTIONS. **Ce sont des promesses, pas des actions émises** ; la colonne ACTIONS est un **pourcentage**. Règle voulue : **un prix de l'action est fixé pour chaque phase, au moment de la phase, et le nombre d'actions promises se calcule à partir de l'apport de chacun (apport ÷ prix)**. À modéliser comme promesses (programme ou levée par phase avec son prix de référence, SPEC §6.B), jamais au registre tant qu'une augmentation de capital ne les émet pas.
- Feuil4 « Dette de l'entreprise » : BAILLEURS, DETTE, INTERET MENSUEL, DETTE A REMBOURSER, STATUT → prêts à l'entreprise (module des prêts, capital 2d).
- Feuil5 : **sans importance**, à ignorer.
- Les captures du porteur contenaient des noms lisibles malgré le flou : **ne jamais recopier un nom réel** ; tester avec des noms inventés.

**Lecture robuste déjà écrite** (branche `feat/import-classeur`) : `backend/src/jini/capital/workbook.py` (`read_tables`, `parse_amount`, `Table.check_totals`), testée par `tests/test_workbook.py` sur un faux classeur de même structure (24 tests). Reste à faire : brancher cette lecture sur un aperçu (feuille par feuille, problèmes visibles), puis ranger chaque feuille selon les réponses ci-dessus. Piège : l'outil Write convertit ` ` en vrai caractère ; écrire `chr(0xA0)`.

**Le porteur ne sait pas encore** : valorisation des apports en nature ; format du relevé BGFI ; règle « pas de paiement sans saisie » (pas encore discutée avec la direction).

**Autres points ouverts** (SPEC §7 et §15) :
- Durée de conservation des sauvegardes (registre des traitements, [À DÉFINIR]).
- Paramètres statutaires [À DÉFINIR] du §7.1 (cession, agrément, préemption, sortie conjointe, réserve légale).

### Échéance
- **24 novembre 2026, 08:00 UTC** : une routine cloud (`trig_018NPR2Y4BLdJd4zyrUWPeXq`) publie dans une issue le bilan réel des minutes GitHub Actions et l'estimation mensuelle. La relayer au porteur.

## 3. Démarrer une session

```sh
git status && git log --oneline -5
gh pr list && gh issue view 83 --comments | tail -40
```

- **Base de test** (jetable, 127.0.0.1:55433) :
  `docker compose -f compose.yaml -f compose.test.yaml --env-file .env.example up -d --wait db-test mailpit storage-test`
- **Tests backend** (dans `backend/`) :
  `set -a; . ../.env.example; set +a; JINI_DB_HOST=127.0.0.1 JINI_DB_PORT=55433 JINI_DB_NAME=jini_test uv run pytest -q --tb=short`
  Si la base de test est sur une migration d'une autre branche, `uv run alembic downgrade <rév>` avec les mêmes variables ; en dernier recours, `docker compose -f compose.yaml -f compose.test.yaml --env-file .env.example down -v` sur **cette base de test seulement**.
- **Tests navigateur simulés** (dans `frontend/`, sans la pile) : lancer `npx vite --port 5179 --strictPort` en arrière-plan, puis `JINI_BASE_URL=http://localhost:5179 npx playwright test e2e/<fichier>.spec.ts`. Projets « ordinateur » et « téléphone ». Pour voir le rendu : `JINI_SCREENSHOTS=<dossier>` dans les specs qui le prévoient, puis regarder les captures.
- **Analyses locales avant de marquer une PR prête** (à la racine) :
  `PYTHONUTF8=1 uvx semgrep==1.184.0 scan --config p/default --config p/owasp-top-ten --config p/dockerfile --error --metrics off -q` et `uvx bandit==1.9.4 -q -r backend/src`.

## 4. Procédure d'une PR, de bout en bout

1. Branche depuis `origin/main` (`git fetch` d'abord), ou depuis la branche précédente pour une PR empilée.
2. Code + tests (policies par tableaux de cas, base, permissions, périmètre, non authentifié, e2e) ; `ruff format`, `ruff check`, `mypy`, `npm run format`, `npm run lint`, `npm run typecheck`.
3. Migration : `alembic revision --autogenerate` produit aussi du bruit sur les clés étrangères existantes (schéma) : **ne garder que les tables du changement**. Écrire les `REVOKE` **en entier** (jamais en f-string : Semgrep bloque). Tester `downgrade` puis `upgrade`.
4. `git add <chemin>` fichier par fichier, commit Conventional Commits en anglais pour le type, texte en français, ligne `Co-Authored-By`.
5. `gh pr create --draft` ; écrire la description avec l'outil d'écriture de fichier, la vérifier, puis `--body-file`. **Ne jamais générer la description par un script dont l'échec viderait le fichier** (une description a déjà été effacée ainsi). Sections : objectif, changements, analyse des menaces, tests, migrations, registre des traitements, points juridiques, points à vérifier.
6. Prête : analyses locales, puis **`gh pr ready N` AVANT le dernier push** (sinon le passage complet ne part pas, ou part deux fois). Pour relancer : `gh pr ready N --undo` puis `gh pr ready N`.
7. Surveiller en arrière-plan : `sleep 45; gh pr checks N --watch --interval 60; gh pr view N --json mergeStateStatus`.
8. Vert et `CLEAN` : fusionner **depuis un checkout de `main`** (les paramètres du projet sont lus depuis la copie de travail) :
   `git fetch -q origin && git checkout -q --detach origin/main && gh pr merge N --merge`
9. PR suivante de la pile : `gh pr edit M --base main`, `git merge origin/main` dans sa branche, analyses, `gh pr ready M`, push, surveiller.
10. Fermer les tickets livrés (`gh issue close`), commenter #83.

## 5. Pièges connus

- `SELECT … FOR UPDATE` est impossible sur les tables en ajout seul (pas d'UPDATE) : utiliser `pg_advisory_xact_lock(hashtextextended(:key, 0))`.
- Une permission par route ; une nouvelle page lisible par un rôle qui ne saisit pas exige sa propre permission de lecture (ex. `expenses.read` pour les fondateurs).
- `CurrentSession` ne porte pas les permissions : les recalculer avec `effective_permissions(roles_of(...), session.amr, session.passkey_count)`.
- Un pôle ou une fonction issus de l'initialisation ne comptent qu'une fois l'initialisation confirmée (`confirmed_runs`).
- Mails : uniquement des modèles typés de `jini.mail.templates`, jamais de donnée métier (ni montant, ni nom) ; utiliser `jini.capital.notify.notify`.
- Sur téléphone, un tableau large doit être dans `.table-wrap` (sinon il intercepte les clics).
- Couleurs des graphiques : jetons `--serie-1` et `--serie-2` de `index.css`, validés en clair et en sombre.
- Commandes bash complexes : les découper ; préférer l'outil d'écriture de fichier aux heredocs longs.
- Windows : `PYTHONUTF8=1` pour tout script Python qui écrit du texte avec emoji ou accents.
- Économie de CI (ADR-0028) : PR en brouillon pendant le travail, grouper les commits, ne pas relancer sans raison. Ne pas fusionner la branche `add-claude-github-actions-…` (elle consommerait des minutes).

## 6. Fin du mandat

Quand le porteur écrit **« plus de PR »** : ne plus fusionner soi-même ; ouvrir les PR, attendre la CI, et lui laisser la fusion (règle normale de `CLAUDE.md`). Faire un dernier résumé à partir de #83.
