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

## 2. État au 18 novembre 2026

### Livré (fusionné dans `main`)
- **Lot 1, socle** : identité Zitadel (passkeys, `amr`, seconde passkey, réauthentification), permissions centralisées, audit chaîné, ancrage hors du serveur (ADR-0025), fichiers (ADR-0026), sauvegardes chiffrées (ADR-0027), initialisation confirmée (ADR-0022), annuaire et pôles.
- **CI allégée** (ADR-0028) et **protection de `main`** (ADR-0005).
- **Lot 2a, capital** : registre et circuit §5.2 (#85), vérification des lignes et signalements (#87), import Excel (#89), « À faire pour moi » et notifications (#90), registre des décisions minimal (#91), graphiques du capital (#92). Document de reprise (#94).
- **Lot 3, dépenses** (#93) : circuit §5.3, saisie sur téléphone, seuil de double validation 1 000 000 XAF, rappels de justificatif J+3 / J+7 (ADR-0031), tâches « À faire pour moi ».
- **Recettes mensuelles** (#95) : saisie par la finance, corrections liées. RG-02 : le fondateur a ses droits dès le départ (ADR-0030). Tickets #84, #86, #88 et #22 fermés.
- **Délais et visibilité** (#96, ADR-0032) : signalements rappelés à 7 jours, remontés au registre des décisions à 14 jours ; 30 jours pour signaler un investissement ; l'associé extérieur voit les totaux des dépenses approuvées et le détail au-dessus de 5 000 000 XAF (sans auteur, justificatif ni RIB).

### Livré par #98 (fusionnée le 17/11)
CI après fusion (ADR-0033), import du classeur avec paramètres (ADR-0035), paiement des dépenses et moyen de remboursement RIB / mobile money (ADR-0034).

### Livré par #99 (fusionnée le 18/11)
Dépenses à venir, engagements récurrents (0022), budgets mensuels (0023), prêts associés et tiers (0024), programmes et levées (0025), fiche par actionnaire, `--founder` du compte de démonstration, ADR-0036.

### Livré par #100 (fusionnée le 18/11)
Paramètres statutaires (circuit 5.5, aucune valeur imposée), dividendes paramétrés, export Excel chiffré, interface sobre (blanc dominant, couleurs secondaires en accents), ADR-0037.

### Livré par #101 (fusionnée le 18/11)
Réglages courants en données (page Réglages), méthode d'intérêts des prêts, valorisation des apports en nature, délai d'opposition statutaire (ADR-0038).

### Livré par #102 (fusionnée le 18/11)
Clôture calendaire, rapport mensuel, décisions qui nomment et qui lèvent, invitation d'un actionnaire, départ (#24), cessions libres (ADR-0039).

### Livré par #103 (fusionnée le 18/11) : lots 4 et 5 (ADR-0040)
- `jini/assets`, `policies/assets.py`, page `/patrimoine` ; réglage `asset_managers` (choix) ; achat lié à sa dépense (`expenses.routes.create_expense`).
- Objectifs : `jini/objectives`, `policies/objectives.py`, page `/objectifs`.
- Fin d'une qualité par décision (`end_capacity`). Migration 0029.

Les PR Dependabot #73 et #74 (Zitadel 4.20.3) ne sont pas dans le cœur : ne pas les fusionner sans les tester sur la pile locale.

### Livré par #104 (fusionnée le 18/11)
Guide filtré et notice (#23, ADR-0041), décisions ancrées et annoncées (#18), passe d'attaque sur toutes les routes (#27), coffre-fort (ADR-0042). Migrations 0030 et 0031.

### Livré par #105 (fusionnée le 18/11) : ADR-0043
Circuits de validation réglables (dépenses, capital ; défauts = SPEC ; visa `endorsed`), public par document au coffre-fort, adresse dédiée de la notice (`privacy_contact_email`). Migration 0032.

### Branche en cours : `feat/droits-roles`, pas encore poussée (arrêt demandé par le porteur le 18/11)
Commits locaux, tests verts :
- `17630cd` : document **personnel** du coffre-fort (`concerns_user_id`, catégorie `employment_contract`). Il est vu par la personne concernée, son public et qui l'a ajouté ; **pas d'office par les fondateurs**.
- `3024f1c` : document **sensible** (`sensitive`, pré-coché selon la catégorie). Il n'est jamais ouvert à « tout le monde » ni à « tous les employés ».
- Migration 0033, testée dans les deux sens.

Non commité au moment de l'arrêt (à reprendre) :
- `docs/security/2026-11-18-revue-confidentialite.md` : revue qui voit quoi. Ses « points à trancher » sont **tranchés** (voir plus bas) : mettre le document à jour.
- `frontend/public/taxipay-logo.png` et `taxipay-icon.png` : logo et icône TaxiPay recadrés depuis `C:\Users\jiroa\Documents\Montée en puissance\Site_web_taxipay\app\static\images\Logo_TaxiPay_transparent_background.png`. Ils ne sont pas encore utilisés dans l'interface.

**Décisions du porteur du 18/11, à appliquer sur cette branche :**
1. **Capital** : garder les noms et le nombre d'actions visibles des associés (comme aujourd'hui).
2. **Dépenses** : les fondateurs gardent le détail complet (comme aujourd'hui).
3. **Objectifs** :
   - l'objectif global (titre, statut, avancement) est visible de tous ; **les détails non** (déclinaisons, pourquoi, historique : direction, fondateurs, porteur) ;
   - **ne pas développer les objectifs par pôle pour l'instant** (« je ne vois pas encore à quoi ça va ressembler ») : masquer les pôles concernés dans l'interface ; la modification revient au porteur et à la direction.
4. **Graphes et indicateurs visuels** là où c'est cohérent, partout dans Jini, sans perdre la lisibilité (charger le skill dataviz ; jetons `--serie-*`).
5. **Identité TaxiPay** :
   - logo dans la barre du haut (`.brand` dans `App.tsx`, `index.css`) ; icône d'onglet à la place de `public/favicon.svg` (celui de Vite) ;
   - couleurs du site taxipay-gabon.ga **sans abuser** (`static/CSS/base.css` : vert #009E60, bleu #3A75C4, jaune #FFD700) ;
   - le **blanc reste la couleur primaire** ; proposition : vert TaxiPay pour la marque et « en vigueur », bleu du site pour les actions, orange et rouge inchangés (lisibilité).
6. **Droits des rôles en données** (annoncé au porteur, pas commencé) :
   - les permissions de chaque rôle deviennent réglables, pour formaliser un rôle futur (directeur général) sans code ;
   - un changement passe par une **décision du registre confirmée par un fondateur**, jamais par le Président seul ;
   - garde-fous fixes : l'administrateur technique sans droit métier ; passkey pour les rôles sensibles ; les droits du circuit des décisions ne se retirent pas.
   - **Piste technique** : charger les ajustements dans `roles_of` (`identity/permissions.py`, champ ajouté à `Roles`) pour que `permissions_for` les applique sans changer ses appelants ; nouvelle table en ajout seul alimentée par l'effet de la décision (`decisions/routes.py`, `_apply`). Dans `policies/decisions.py`, une décision qui change des droits exige toujours la confirmation d'un fondateur.
7. **Circuit des nominations réglable** par le même mécanisme (décision confirmée par les fondateurs).

Reste avant l'unique push : appliquer 3 à 7, mettre à jour la revue, l'ADR (0044), la SPEC (avec ces décisions explicites), le registre et le guide ; puis suite backend complète, Bandit, Semgrep, Playwright lié ; un push, PR prête, fusion quand « Passage complet » est vert.

### Prochaines étapes après cette PR
1. Suite du lot 6 : moteur de documents (docxtpl, Gotenberg, filigrane « PROVISOIRE »), puis signature maison, puis cession complète. Chaque nouvelle dépendance est justifiée dans la PR.
2. Étendre les circuits réglables à chaque nouveau circuit (signature, cession), avec les valeurs de la SPEC par défaut.
3. Plus tard : rattacher les promesses et prêts gardés par l'import (`capital_import_lines`) aux programmes et aux prêts. **Droits de vote : hors du cœur**, à reprendre avec les nouveaux statuts.

**Principes du porteur à respecter partout** :
- les infos personnelles restent personnelles : d'abord la personne concernée et le strict nécessaire, jamais un rôle qui voit tout par défaut ;
- les documents sensibles ne sont jamais ouverts à tous ;
- beaucoup de réglages, avec des défauts sensés, sans rendre Jini long ou pénible ;
- de grosses PR groupées, un seul push.

### Questions en attente du porteur (ne rien supposer)
**Décidé le 17/11 (ADR-0032), codé dans la PR des délais** : visibilité des dépenses pour les associés extérieurs à partir de 5 000 000 XAF ; signalements : rappel à 7 jours, remontée au registre des décisions à 14 jours ; investissements : 30 jours pour signaler.

**Classeur Excel réel « COMPTA » : décidé le 17/11 (ADR-0035), codé** : valeur d'une action, prix par phase, nature des charges fixes et date saisis à l'import ; division non exacte = ligne bloquée sans arrondi ; excédent versé = choix ligne par ligne avec pourquoi (souscription complémentaire, compte courant, prêt, don, erreur à rembourser, autre) ; promesses (Feuil3) et prêts (Feuil4) gardés hors du registre ; Feuil5 ignorée. **Ne jamais recopier un nom réel** des captures : tester avec des noms inventés. Piège : l'outil Write convertit ` ` en vrai caractère ; écrire `chr(0xA0)`.

**Moyen de remboursement : décidé le 17/11 (ADR-0034)** : saisi par l'employé, RIB ou Airtel Money / Moov Money.

**Valorisation des apports en nature : paramétrée** (ADR-0038). **Le porteur ne sait pas encore** : format du relevé BGFI ; règle « pas de paiement sans saisie » (pas encore discutée avec la direction).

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
