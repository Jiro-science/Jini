# Reprise du projet par un agent ou une session sans contexte

Ce document suffit pour reprendre Jini en autonomie. Il complète `CLAUDE.md` (règles non négociables) sans le répéter : **lire `CLAUDE.md` d'abord**, puis ce fichier. État écrit le 17 novembre 2026 ; l'état vivant est dans l'**issue #83** (journal) et dans `gh pr list`.

> **23 décembre 2026 : état pour un agent frais.** Fusionnés depuis : #182 (#26 staging préparé, à faire par le porteur avec `deploy/STAGING.md`), #184 (passe red team corrigée, rapport `docs/security/2026-12-23-attaque-red-team.md`), #186 (mises à jour Dependabot regroupées). Tri d'entretien fait : #132 et #123 fermés, 14 PR Dependabot fermées.
> **Reste, dans l'ordre** (porteur, 22/12/2026) :
> 1. Zitadel 4.23.1 : fait (PR #196, ADR-0013).
> 2. #180 (F5, conversion en PDF) : fait (PR #197).
> 3. **Messagerie interne** (#185, ADR-0053, SPEC §6.L) : cadrée avec le porteur, avant la mise en service, en cinq étapes, une PR chacune : A #191 (**faite**, PR #198 : module `backend/src/jini/messaging`, page `frontend/src/pages/Messaging.tsx`, parcours réel à deux personnes `npm run test:e2e:live` après `demo-seed`), B #192 (**faite**, PR #199 : cartes dans `messaging/cards.py`, le reste dans `messaging/comfort.py`), C #193 (**faite**, PR #200 : `messaging/threads.py`, `polls.py`, `poll_routes.py`), D #194 (**faite**, PR #201 : `messaging/tabs.py`, page `messaging/Tabs.tsx`), E #195 (code **fait**, PR #202 : `messaging/later.py`, `later_routes.py`, `delivery.py`, envoi par le worker) ; appels et calendrier dans une autre version. Contrôle de sécurité **fait** (`docs/security/2026-12-22-audit-messagerie.md` : 0 critique, 0 élevée, corrections dans la PR `security/messaging-audit`) ; décisions du porteur inscrites dans l'ADR-0053 et codées (migration 0048). Second contrôle par un agent distinct **fait et corrigé** (même rapport, N1 à N11, PR #203) ; #195 se ferme à sa fusion. Puis le staging (#26).
> 4. **Étape F de la messagerie** ([`MESSAGERIE-F.md`](MESSAGERIE-F.md), ADR-0054), en deux PR (demande du porteur) : F0 #207 et F1 #208 (**faites**, PR #211, migration 0049, `frontend/src/messaging/display.ts`), F2 #209 et F3 #210 (**faites**, PR #212, migrations 0050 et 0051 ; `messaging/ownership.py`, `team_routes.py`, `activity.py`, `profile_routes.py` ; interface `Talks`, `Teams`, `Activity`, `Replies`). Nouveau contrôle de sécurité **fait et corrigé** (`docs/security/2026-12-23-audit-messagerie-etape-f.md`, migration 0052). **F4** #218 (points 14 à 16 : sondages, `Editor.tsx` et `markup.ts` pour la mise en forme, `Menu.tsx`, sans migration) **faite**. **F5** #222 (point 17 : canaux mixtes, `topics.py`, `Topics.tsx`, `Replies.tsx`, migration 0053) **faite**. F4 et F5 : à relire au prochain contrôle de sécurité. **PR #227 fusionnée** (`feat/commitments-corrections`) : #213 (ADR-0055), correction d'une dépense déjà payée (`policies/expense_corrections.py`, migration 0054), « est en train d'écrire » hors canaux, bugs de la simulation . **Interface harmonisée** (#228, #225, #205 : [`INTERFACE.md`](INTERFACE.md), [`FORMULAIRES.md`](FORMULAIRES.md)), une seule PR (`feat/interface-harmonisation`) : socle dans `components/` (`Fields`, `Steps`, `Period`, `Filters`, `Records`), préférences de la messagerie dans le compte, migrations 0055 et 0056. Dans la même PR : #231, équipes manuelles ou automatiques (ADR-0056, migration 0057, `policies/messaging.py`, `messaging/ownership.py`, interface `TeamRule.tsx`). **PR #234 fusionnée**, démo Render à jour. **En cours** : essais complets sur la démo en ligne ; premier lot de corrections (`fix/demo-round-2`) : montant valant zéro franc refusé (`AmountTooSmallError`), corrections d'une recette jamais sous zéro (RG-45, `policies/revenues.py`), mouvement de capital sans date future et au montant exact quand le prix est rempli (RG-46, RG-47, `policies/capital.py`), texte obligatoire jamais fait d'espaces (`jini/entries.py`, `EntryModel` pour toute saisie), vote d'un sondage immédiat et retirable (migration 0058), dates d'avant 2000 refusées (`jini/dates.py`, `EntryDate` pour toute date saisie), défauts d'interface. Second lot (`fix/last-defects`) : date du jour à l'heure de Libreville partout (`local_day`), mois de paie à douze mois d'avance au plus (depuis : de janvier 2025 à douze mois d'avance, biens depuis le 1er janvier 2025, nouveau délai de 3 jours après la levée d'une opposition avec `ObjectionPeriod`, catégorie gardée par une correction de recette : ADR-0057, RG-48, `feat/decided-rules`), personnes déjà placées par la règle d'une équipe retirées du choix (`rule_covers`), organigramme jamais coupé, derniers défauts d'interface. Troisième lot (PR #238) : valeurs extrêmes et gestes simultanés, chaque route essayée d'office (`test_extreme_inputs.py`, `test_simultaneous_calls.py`), au nom de douze profils (`test_every_profile.py`), à des dates pièges (`test_calendar.py`) et avec un nombre de requêtes borné (`test_query_counts.py`) ; file d'attente des requêtes devant la base (`request_slot`, `test_burst.py`), doublon refusé par la base rendu en 409 (`already_done_handler`), verrou `one_at_a_time` à prendre avant tout contrôle, actions déjà engagées dans une cession en cours impossibles à céder deux fois. Contrôle de sécurité par un agent distinct **fait et corrigé** (`docs/security/2026-12-24-audit-essais-et-equipes.md`, `test_audit_december_24.py`) : une route `async` ne touche jamais la base sur le fil principal (`run_in_threadpool`), et attend la personne sans garder sa place (`without_slot`). Dix réponses du porteur appliquées (`feat/owner-decisions`, ADR-0058, RG-50 à RG-54, migration 0059) ; textes affichés : une espace insécable (U+00A0) avant « ? ! : ; », corrigée par `node typography.mjs --fix` (dans `frontend/`) et contrôlée des deux côtés. Affichage de données géantes (PR #241), mille demandes au même instant (`test_thousand_calls.py`), limites par personne et glissé pour répondre au téléphone (`messaging/touch.ts`) : ADR-0059, à inclure dans le prochain contrôle de sécurité. **À rappeler au porteur à la fin des essais** : la démo Render a des sessions longues (`JINI_SESSION_IDLE_MINUTES`, `JINI_SESSION_MAX_HOURS`), à remettre à 30 minutes et 12 heures. Ensuite : le staging (#26, par le porteur). La démo suit la branche `test/render-demo`, jamais fusionnée vers `main`. #230 (captures d'écran) : plus tard.
> 4 bis. **Bulles, canaux simples, bandeaux** (#242, [`MESSAGERIE-BULLES.md`](MESSAGERIE-BULLES.md), ADR-0060, migration 0060) : PR 1, messagerie (`banner_routes.py`, `bubbles.css`, `Attach.tsx`, `Banner.tsx`, `FromVault.tsx` ; `topics.py`, `Topics.tsx` et `Replies.tsx` retirés) **faite** ; PR 2, « Nouvelle dépense », fluidité et choix des fichiers partout (ADR-0061 : `navigation.ts`, `memory.ts`, `session.ts`, `FileDrop.tsx`, `keyboard.ts`) **faite**. Une page écrit `show(() => lire(), afficher)` ; une initialisation d'état ne modifie jamais l'adresse. Tests navigateur : viser la version construite (`vite build` puis `vite preview`), plus rapide et plus proche du réel.
> 4 ter. **Simplification du quotidien** (#243, [`SIMPLIFICATION.md`](SIMPLIFICATION.md), ADR-0062, sans migration) : **faite** (`signin.ts`, `identity.ts`, `Reconnect.tsx`, `SessionEnd.tsx`, `DecideExpense.tsx`, `ExpenseSelection.tsx`, `Accounts.tsx`, `KeptTeams.tsx` ; `people/support_routes.py`, `messaging/admin_routes.py`).
> 4 quater. **Réponses du porteur, canaux comme un groupe WhatsApp, fluidité** (#247, ADR-0063 et ADR-0064, migration 0061) : **fait** (`messaging/receipts.py`, `db/reading.py` ; `preload.ts`, `pages.ts`, `start.tsx`, `messaging/steady.ts` ; budget `frontend/perf`, lancé par `npm run build && npm run perf`). Un nouvel écran se déclare dans `pages.ts`, et ses lectures dans `preload.ts`. Suite : connexion sur tous les appareils de confiance, PR à part.
> 4 quinquies. **Un appareil de plus** (ADR-0065) : « Ajouter un appareil » dans « Mon compte » (`AddDevice.tsx`), aide sur la page de connexion ; Zitadel enregistre toujours. En attente du porteur : le lien à code unique, qui demanderait `ORG_OWNER` au compte de service.
> 4 sexies. **Demandes de dépense** (#249, ADR-0066, migration 0062) : **fait** (`expense_requests/`, `policies/expense_requests.py`, `demo/requests.py` ; `expenseRequests.ts`, `components/requests/`). Premier écran de « Nouvelle dépense » : `PaidOrAsk` dans `Expenses.tsx`. Un versement est une dépense avec `request_id` ; les statuts se calculent.
> 4 septies. **Organigramme en pyramide** (exemple du porteur, 25/12/2026) : `OrgChart.tsx` et `people.css`. Direction en haut, **tous les pôles sur une seule ligne**, l'équipe sous chacun (côte à côte jusqu'à trois, en liste au-delà). Quand la place manque, la pyramide entière est réduite et « Agrandir » la rend à sa taille ; ne jamais l'empiler sur plusieurs rangées.
> 4 octies. **Retours du porteur sur téléphone** (26/12/2026, ADR-0067, sans migration) : **faits**. Règles 10 à 13 de [`FORMULAIRES.md`](FORMULAIRES.md) (`toast.ts`, `Toast.tsx`, `useMissing.ts`, `uploads.ts`), canal créé seulement dans son équipe, document lu à chaque étape avec les signatures déjà posées (`service.so_far`). Le porteur reviendra critiquer la page d'une demande de dépense.
> 5. Python 3.15 (PR #109, avec #42) : peut attendre.
>
> **Décisions du porteur à respecter** :
> - le garde-fou « un fondateur n'inscrit que la présidence et les droits » reste fixe, jamais un paramètre ;
> - le dernier test de sécurité se fait en production avant les vraies données, sans déni de service ni rien qui fasse couper le serveur (#183) ;
> - la branche `test/render-demo` sert seulement à la démo Render, jamais de PR vers `main` ;
> - #168 trésorerie reportée.
>
> **Poste du porteur** : mémoire faible. Ne pas lancer en même temps la pile Docker, Vite et la suite backend complète, et arrêter chaque processus lancé (un Vite oublié verrouille `node_modules`).
>
> **22 décembre 2026 (soir) : prêt pour le staging.** Fusionnés : #177 (première version), #178 et #179 (déblocage d'un compte en une fois, masse salariale détaillée, choix du porteur), #181 (corrections de l'audit de sécurité, rapport dans `docs/security/`). #26 est préparé : le porteur suit `deploy/STAGING.md`. Reste : #180 (F5, Gotenberg), puis le tri d'entretien (Dependabot, #132, #50, #34, #43, #42, #75, #123).
>
> **20 décembre 2026 : lire d'abord [`VERSION-1.md`](VERSION-1.md)** (première version, spec #166). La refonte est livrée (PR #161).
>
> **19 décembre 2026 : [`REFONTE.md`](REFONTE.md).** La branche `feat/jini-complet` réunit `feat/coeur-final` (PR #108) et `feat/refonte-interface` (PR #136) et remplace ces deux PR. L'état du §2 ci-dessous s'arrête au 18 novembre.

## 1. Le mandat en cours

- **Développement en autonomie**, accordé par le porteur le 17 novembre 2026, **jusqu'à ce qu'il écrive « plus de PR »**. L'agent développe, se relit, ouvre les PR, attend la CI et **fusionne lui-même** quand « Passage complet » est vert (exception à « seul le porteur fusionne », ADR-0005).
- **Ce document se tient à jour à chaque avancée** (demande du porteur, 17 novembre 2026) : à chaque fusion, nouvelle PR, décision ou question du porteur, mettre à jour le §2 (état, pile, prochaines étapes, questions) dans la PR qui fait avancer les choses, ou dans une petite PR `docs/` si rien d'autre n'est en cours. Il doit toujours permettre une reprise sans contexte.
- **Journal : issue #83.** Un commentaire court par étape (PR ouverte, fusionnée, question en attente, décision du porteur). Quand le porteur écrit **« résumé »**, faire la synthèse de #83 depuis le dernier résumé.
- **Priorité : le cœur de Jini** (ADR-0021) : transparence du capital pour les actionnaires, puis **dépenses**, patrimoine, objectifs, et la **signature en dernier**. Un ticket qui ne rapproche pas du cœur attend.
- **Vitesse sans erreur** : avancer en parallèle de la CI (on code la suite pendant qu'une PR tourne), rester critique, économiser les jetons (sorties filtrées, `pytest -q --tb=short`, `tail`).
- **Si la limite de jetons est atteinte**, reprendre quand elle se réinitialise, à partir de #83 et de ce document.
- **Une règle absente ou [À DÉFINIR] est une question pour le porteur** : la noter dans #83 comme « question en attente », appliquer en attendant le choix le plus prudent **sans l'inscrire dans la SPEC**, et le dire dans la PR. Seule une réponse explicite du porteur change la SPEC (puis un ADR).
- **Les questions au porteur sont regroupées en un seul message par PR**, à la fin, chacune avec le choix prudent déjà appliqué. Pas de question au fil de l'eau, sauf décision irréversible (#243).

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

### Livré par #106 (fusionnée le 18/11) : ADR-0044
Confidentialité (documents personnels et sensibles), objectifs (global visible, détails réservés, sans pôles), jauges, logo et couleurs TaxiPay, droits des rôles par décision confirmée par un fondateur, valeurs des statuts et du pacte du 28/10/2025 en suggestions. Migration 0033.

### Branche en cours : `feat/signature` (ADR-0045)
- **Cession d'actions libre** : sans suggestion d'agrément ni d'inaliénabilité (porteur : « mets libre actuellement »).
- **Signature électronique** :
  - règle `policies/signatures.py` ;
  - tables en ajout seul (migration 0034) ;
  - routes internes et externes (lien personnel, code par mail), vérification publique `/api/verify/{code}` ;
  - certificat de preuve PDF (`signatures/certificate.py`, sans dépendance) ;
  - scellement PAdES (`signatures/seal.py`, pyHanko), horodatage RFC 3161 réglable ;
  - copies aux signataires ;
  - pages `/signatures`, `/signer/<jeton>`, `/verifier` ;
  - limites réglables (`signature_otp_minutes`, `signature_otp_attempts`, `signature_max_days`).
- **Valeur juridique** : à confirmer par un avocat avant tout usage réel (dit au porteur).
- **Champs à remplir** (porteur, 18/11 : « déposer des documents, les remplir et les signer ») :
  - fait et commité : la règle (`valid_field`, `check_values` : texte, date, case à cocher, mention à recopier), les tables `signature_fields` et `signature_field_values` (dans la migration 0034), les routes (champs définis par signataire à l'envoi ; `values` à la signature, interne et externe), la page « Informations saisies » gravée avant le scellement (`certificate.append_page`) et les valeurs reprises dans le certificat ;
  - **reste à faire avant le push** :
    1. un test d'intégration du parcours avec champs dans `tests/db/test_signatures.py`, qui vérifie que le PDF scellé a une page de plus ;
    2. l'interface : définir les champs par signataire dans `SendForm` (`Signatures.tsx`), et les remplir dans `Item` (signature interne) et dans `ExternalSign.tsx`, avec les types `my_fields` et `fields` ;
    3. le spec e2e ;
    4. la suite complète, Bandit, Semgrep, Playwright lié, puis un push et une PR prête.
- **Ensuite** : le placement des champs sur la page avec un aperçu du PDF, puis les modèles remplis par Jini (moteur de documents).

### Livré par #107 (fusionnée le 18/11) : signature électronique (ADR-0045)

### Branche en cours : `feat/coeur-final` (ADR-0046), en cours de push
Cœur de Jini terminé côté développement (porteur, 18/11) :
- inscription par lien (#19) ;
- registre des décisions complet (#17) ;
- « pas de paiement sans justificatif » réglable ;
- signature : suivi (relances, expiration, reprise du scellement) et signature dessinée ;
- modèles remplis par Jini avec filigrane PROVISOIRE ;
- cession d'actions de bout en bout.

Migrations 0035 à 0039.

Ensuite : **s'arrêter** pour le récapitulatif et le design de l'interface avec le porteur.

### Prochaines étapes après cette PR
1. **Suite du lot 6** après la signature : Moteur de documents (docxtpl, Gotenberg, filigrane « PROVISOIRE »), puis signature maison (SPEC §6.H : réauthentification ou code par mail, consentement horodaté, empreinte chaînée et ancrée, scellement pyHanko, horodatage RFC 3161, certificat de preuve, copies aux signataires, code de vérification), puis cession complète. La valeur juridique doit être relue par un avocat (D8, [PROVISOIRE]) : le dire au porteur sans rien promettre. Chaque nouvelle dépendance est justifiée dans la PR.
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
   Leçons du 22/12/2026 : un nom de contrainte de plus de 63 caractères est tronqué par PostgreSQL et casse `test_models_match_migrations` (raccourcir la colonne) ; un historique s'ordonne par un numéro d'inscription (`Identity`), pas par la date (l'horloge des tests est figée) ; dans les tests, la date du jour se prend avec `jini.dates.local_day` (heure de Libreville), comme le serveur ; côté interface, `formatDay` ne prend qu'une date (`AAAA-MM-JJ`) : couper un horodatage avec `.slice(0, 10)`.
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
