# Reprise de Jini complet (branche `feat/jini-complet`, 19 décembre 2026)

À lire par tout agent qui reprend ce travail **sans contexte**, après `CLAUDE.md`. Ce document dit ce qui est fait, ce qui ne l'est pas, et par quoi commencer. Le pourquoi est dans les ADR-0046 (cœur), ADR-0047 (interface, photo, signature) et ADR-0048 (modèles, paie), au statut **proposé**.

## 1. À savoir en premier

- Cette branche réunit `feat/coeur-final` (PR #108) et `feat/refonte-interface` (PR #136). **Elle les remplace** ; les deux branches d'origine sont intactes. Le porteur ferme lui-même les PR #108 et #136.
- Consigne du porteur : **l'interface est celle de la refonte, partout**. Les fonctions viennent de l'autre branche, habillées de ce design.
- Spec : issue #137. Tickets : #138 à #146. Une seule PR, pour ménager les minutes de GitHub Actions.
- **Bases locales** : la suite des migrations a été refaite (0035 à 0040). Une base créée avec l'une des deux branches d'origine doit être recréée : `docker compose --env-file .env.example down -v`.

Choix faits en réunissant :

| Sujet | Retenu |
|---|---|
| Interface, salle d'envoi, salle de signature | refonte |
| Gravure des signatures | refonte (`signatures/stamp.py`) ; types contrôlés, champs de l'émetteur, « pour tous » et relances repris du cœur |
| Modèles | Word modifiables (`documents/engine.py`), validés par le Président ; les trois actes du cœur y sont portés (`documents/registers.py`) |
| Inscription, registre des décisions, cession, réglages, jeu de démonstration | fonctions du cœur, écrans refaits |

## 2. Ce que le porteur a validé pour l'interface (ne pas y revenir)

- Accueil avec de grands cercles ; autres pages avec une lumière douce en haut (bleu léger à gauche, touche de jaune, bleu, puis vert). **Pas de dessin, pas de photo, pas d'image générée** : plusieurs essais ont été refusés.
- Pages légères : une ligne par élément, le détail au clic, une création dans une fenêtre.
- Organigramme : la personne en haut, des traits qui descendent, une branche par pôle, la **même couleur sur une même ligne**.
- Réglages par catégorie, avec une recherche dans la barre latérale ; recherche aussi dans le menu principal.
- Icônes bien différentes pour fichiers envoyés, compte et annuaire.
- Textes courts, en français simple, sans tiret long.

### Pièces réutilisables (`frontend/src`)

| Fichier | Rôle |
|---|---|
| `components/PageHeader.tsx` | titre, aide, phrase, bouton, lumière de fond |
| `components/Records.tsx` | `RecordRow` (ligne), `RecordSheet` (volet de détail), `Row` (ligne qui ouvre une fenêtre) |
| `components/CircuitActions.tsx`, `DeedButton.tsx`, `DocumentReady.tsx`, `Gate.tsx` | gestes d'un circuit, acte créé, document prêt, page sans session |
| `components/NewItem.tsx`, `Dialog.tsx`, `ReasonForm.tsx` | fenêtre de création, volet, geste avec pourquoi |
| `components/KeyFigure.tsx`, `FlowChart.tsx`, `CapitalCharts.tsx`, `Meter.tsx` | chiffres clés et graphiques |
| `components/FileDrop.tsx`, `Receipts.tsx` | dépôt de fichiers, justificatifs |
| `components/Shell.tsx`, `menu.ts`, `search.ts`, `SearchBox.tsx` | menu, recherche |
| `components/OrgChart.tsx`, `Avatar.tsx`, `PhotoForm.tsx` | personnes |
| `signing/` | salle d'envoi, salle de signature, pages PDF, signature dessinée |
| `readyDocument.ts` | passer un document créé vers Signatures ou Documents, par l'ancre de l'adresse |
| `index.css`, `dialog.css`, `people.css`, `signing.css` | couleurs et mesures en variables, en tête d'`index.css` |

Une page nouvelle se déclare dans `App.tsx`, `menu.ts` (avec sa permission) et `search.ts`.

## 3. Où se trouve quoi

- **Inscription par lien** : `people/signup_routes.py` ; `pages/Signup.tsx`, `components/PeopleForms.tsx` (annuaire).
- **Décisions** : forme, motifs, participants, lien (`components/DecisionDetails.tsx`, repliés pour garder un formulaire court) ; procès-verbal depuis la fiche (`components/DeedButton.tsx`).
- **Capital** : `components/CapitalRegister.tsx` (actionnaires, registre, signalements en fiches), `components/TransferForm.tsx` (cession).
- **Circuits** : `components/CircuitActions.tsx` (valider, refuser, s'opposer) sert au capital, aux statuts et aux dividendes.
- **Signature** : `signatures/convert.py` (mise en PDF), `stamp.py` (gravure), `jobs.py` (relances, expiration, reprise du scellement) ; `frontend/src/signing/`, `signatureFields.ts`.
- **Modèles** (`jini/documents`) : `engine.py` n'accepte que `{{ champ }}` et la boucle `lignes`. **Ne pas élargir cette liste sans analyse des menaces.** `builtin.py` : les neuf modèles de départ.
- **Paie** (`jini/payroll`, `policies/payroll.py`) : `workbook.py` est le **seul fichier à changer** quand le vrai format du comptable sera connu.
- **Pages sans session** (connexion, inscription, signature, vérification) : `components/Gate.tsx`.
- **Jeu de démonstration** : `demo/seed.py`, un compte par rôle, daté par rapport au jour courant ; `tests/db/test_demo_seed.py` vérifie que chaque étape passe par l'API réelle. Commande : `docker compose --env-file .env.example --profile demo run --build --rm demo-seed`.

## 4. Ce qui n'est pas fini

### Interface
- `BootstrapReview.tsx` (une seule fois, au démarrage) : encore simple.
- Recettes et Budgets : pas de graphique dans le temps.

### Fonctions de la SPEC absentes des deux branches
- **Partenaires** (§6.I, lot 9) : rien.
- **Relevé bancaire et rapprochement** (§6.C, lot 7) : rien ; format BGFI [À DÉFINIR].
- **Trésorerie à 3 mois, postes budgétés, export comptable** (§6.C, lot 7) : rien.
- **Cession complète** (§6.H) : préemption, agrément, sortie conjointe ou forcée, formalités. La PR #108 ne fait que la cession libre.
- **Actions assignées sur un document** (§6.H : `procedure`, `information`) : rien.
- **Consultations** (§6.K) : attend les nouveaux statuts.
- **Objectifs par pôle, droits de vote** : reportés par le porteur.
- **Paie** (§6.J) : masse salariale par pôle et lien avec le budget, copie des fiches au départ, dépôt d'un lot de PDF, accusé de réception [À DÉFINIR].
- **Application mobile** : phase 2.

### Avant un usage réel
- Audit de sécurité par un agent distinct (SPEC §10.6) ; relecture juridique des modèles et de la signature.
- VPS, staging, production (tickets #26, #70).

## 5. État des contrôles au 19 décembre 2026

| Contrôle | Résultat |
|---|---|
| Suite du serveur (PostgreSQL 16 local, migrations dans les deux sens) | verte, 5 tests ignorés |
| Navigateur, API simulée, ordinateur et téléphone | 168 passés |
| ruff, mypy, oxlint, prettier, typage, build, Bandit, `npm audit` | verts |
| Pile complète dans la CI : connexion et passkey avec le vrai Zitadel, fichiers, parcours (194 tests) | verts |
| Jeu de démonstration sur la pile réelle (14 étapes, dont une vraie conversion Word en PDF) | vert |
| Sauvegarde et restauration, ZAP, Trivy sur la configuration | verts |
| Trivy sur les images | **échoue** : quatre binaires Go de tiers sans version corrigée (`zitadel` 4.20.5, `gotenberg`, `pdfcpu`, `mailpit`) |

Nos propres images sont corrigées (`PATCHED_ON` dans chaque Dockerfile : changer la date pour reprendre les correctifs). Pour les quatre binaires, le porteur doit décider d'une exception datée, comme dans l'ADR-0013 (`.trivy/zitadel.yaml`, expirée le 9 décembre). Failles : `net/http`, `x/net`, `compress` (CVE-2026-97044, 97047 à 97050, 97053, 78661, 116591).

Essayer en local : commandes de la section « Commandes » de `CLAUDE.md`.

## 6. Questions en attente du porteur

0. Exception Trivy datée pour les quatre binaires de tiers (§5), sans quoi « Passage complet » reste rouge.
1. L'API appelle Gotenberg directement, alors que la SPEC §12 le réserve au worker : garder ainsi ? La SPEC n'a pas été modifiée.
2. Format du fichier du comptable, une fois connu.
3. Durée de conservation d'une photo retirée et des documents créés depuis un modèle.
4. Les trois actes remplis par Jini sont des bases à faire relire par un juriste avant usage.
