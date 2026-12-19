# Reprise de la refonte (branche `feat/refonte-interface`, 19 décembre 2026)

À lire par tout agent qui reprend ce travail **sans contexte**, après `CLAUDE.md`. Ce document dit ce qui a été fait, ce qui ne l'est pas, et par quoi commencer. Le pourquoi est dans les ADR-0046 (interface, photo, signature) et ADR-0047 (modèles, paie) de cette branche, au statut **proposé**.

## 1. À savoir en premier : deux branches se recoupent

`feat/refonte-interface` et `feat/coeur-final` (PR #108, ouverte depuis le 18 novembre) partent **toutes les deux** de `main` au commit `6af94ef` (PR #107). La refonte a été faite sans voir la PR #108. **Aucune des deux ne contient l'autre**, et la version finale de Jini demande de les réunir.

| Sujet | `feat/coeur-final` (PR #108) | `feat/refonte-interface` |
|---|---|---|
| Inscription par lien (#19) | oui | non |
| Registre des décisions complet (#17) | oui | non |
| « Pas de paiement sans justificatif » | oui | non |
| Cession de bout en bout | oui (`TransferWizard`) | non |
| Relances, expiration, reprise du scellement | oui (`signatures/jobs.py`) | non |
| Jeu de démonstration par rôle | oui (`jini.demo.seed`) | non |
| Champs pour l'émetteur, montants en lettres, téléphone, adresse | oui | non |
| Placement sur le PDF, signature dessinée | oui (`PdfPlacer`, `SignaturePad`) | oui (`signing/`, `signatures/stamp.py`) |
| Word, Excel et images acceptés à la signature | non | oui (Gotenberg) |
| Modèles | texte, versions validées par une décision, 3 actes | Word (docxtpl), validés par le Président, 6 modèles |
| Paie | non | oui |
| Photo, organigramme, recherche, réglages par catégorie | non | oui |
| Justificatifs visibles (dépenses, biens) | non | oui |
| Interface | première étape, **pas retenue ensuite par le porteur** | celle que le porteur a validée écran par écran |

### Collisions à résoudre

- **Migrations** : `0035` à `0041` dans la PR #108, `0035` à `0037` ici, avec des contenus différents. Renuméroter celles-ci en `0042` à `0044` (`revision`, `down_revision`, nom du fichier, en-tête).
- **ADR** : deux ADR-0046 différents. Renuméroter ceux d'ici en 0047 et 0048, et les renvois dans le code (`grep -rn "ADR-004[67]"`).
- **Module `jini/documents`** : les deux branches le créent, avec des tables différentes (`document_template_versions` là-bas, `template_versions` et `generated_documents` ici) et des routes `/templates` qui se chevauchent.
- **Signature** : deux façons de garder les places et les tracés (colonnes et tables différentes), donc deux gravures concurrentes. Il ne doit en rester qu'une.
- **`pdfjs-dist`** : même version exacte (6.5.438) des deux côtés.
- **31 fichiers en conflit** le 19 décembre (`git merge-tree --write-tree HEAD origin/feat/coeur-final`). **Fichiers touchés des deux côtés** : la liste complète s'obtient avec
  `comm -12 <(git diff --name-only origin/main...origin/feat/coeur-final | sort) <(git diff --name-only origin/main...origin/feat/refonte-interface | sort)`.

### Façon conseillée de les réunir

1. Corriger et fusionner la PR #108 d'abord (son passage complet est en échec, job « Pile complète »).
2. Dans cette branche, `git merge origin/main` (pas de réécriture d'historique).
3. Interface : garder **celle d'ici** (`Shell`, `menu`, `index.css`, `Icon`, `Home`, `Signatures`, `ExternalSign`), puis y rebrancher les écrans propres à la PR #108 : `Signup`, `PeopleAdmin`, le formulaire complet des décisions, `TransferWizard`, ses réglages.
4. Signature, côté serveur : partir du modèle de la PR #108 (plus complet : émetteur, « tous les signataires », types contrôlés, relances) et y ajouter d'ici la conversion (`signatures/convert.py`) et la salle de signature (`frontend/src/signing/`).
5. Modèles : le porteur a demandé des **modèles Word modifiables**, donc garder le moteur d'ici, et y porter l'acte de cession, l'ordre de mouvement et le procès-verbal, dont la cession a besoin. **Question pour le porteur** : qui valide un modèle, le Président (ici) ou une décision du registre (PR #108) ?
6. Relancer toutes les suites, puis les migrations dans les deux sens.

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
| `components/Records.tsx` | `RecordRow` (ligne) et `RecordSheet` (volet de détail) |
| `components/NewItem.tsx`, `Dialog.tsx`, `ReasonForm.tsx` | fenêtre de création, volet, geste avec pourquoi |
| `components/KeyFigure.tsx`, `FlowChart.tsx`, `CapitalCharts.tsx`, `Meter.tsx` | chiffres clés et graphiques |
| `components/FileDrop.tsx`, `Receipts.tsx` | dépôt de fichiers, justificatifs |
| `components/Shell.tsx`, `menu.ts`, `search.ts`, `SearchBox.tsx` | menu, recherche |
| `components/OrgChart.tsx`, `Avatar.tsx`, `PhotoForm.tsx` | personnes |
| `signing/` | salle d'envoi, salle de signature, pages PDF, signature dessinée |
| `readyDocument.ts` | passer un document créé vers Signatures ou Documents, par l'ancre de l'adresse |
| `index.css`, `dialog.css`, `people.css`, `signing.css` | couleurs et mesures en variables, en tête d'`index.css` |

Une page nouvelle se déclare dans `App.tsx`, `menu.ts` (avec sa permission) et `search.ts`.

## 3. Ce qui est fait dans cette branche

- **Interface** : toutes les pages ont le nouveau cadre ; voir §4 pour celles dont le contenu reste à alléger.
- **Photo de profil** : `organisation/photos.py`, migration 0035.
- **Justificatifs** d'une dépense et d'un bien ouvrables par qui voit l'élément.
- **Signature** : `signatures/convert.py` (`POST /api/signatures/prepare/{file_id}`), `signatures/stamp.py` (gravure et filigrane), migration 0036, service `gotenberg` dans `compose.yaml`.
- **Modèles** (`jini/documents`) :
  - `engine.py` : lit les champs et remplit. Seuls `{{ champ }}` et la boucle `lignes` passent ; tout autre code est refusé par lecture de l'arbre Jinja. **Ne pas élargir cette liste sans analyse des menaces.**
  - `builtin.py` : les six modèles de départ, créés en code ; une version chargée prend la place.
  - `routes.py` : liste, téléchargement, nouvelle version, validation, création d'un document. Les valeurs saisies ne sont gardées que dans le PDF.
- **Paie** (`jini/payroll`, `policies/payroll.py`) :
  - `workbook.py` : écrit et lit l'Excel du comptable. **Seul fichier à changer** quand son vrai format sera connu ; `ALIASES` liste les titres de colonnes reconnus.
  - `routes.py` : contrats, éléments du mois, export, contrôle, création des fiches, dépôt d'un PDF, consultation.
  - migration 0037 : six tables en ajout seul (modèles et paie).
  - droits : `payroll.manage` et `templates.use` (Président, finance), `templates.validate` (Président), `payslips.read_own` (tous). `payroll.manage` ne s'accorde à aucun autre rôle (`policies/role_rights.py`).
- **Documentation** : guide, registre des traitements, glossaire, ADR-0046 et 0047.

## 4. Ce qui n'est pas fini

### Interface à alléger encore
- `Capital.tsx` : le registre des mouvements a encore ses champs « Motif » dans la liste ; passer à `RecordRow` et `RecordSheet`.
- `Departments.tsx` : mêmes champs dans la liste.
- `Sheet.tsx`, `Statutes.tsx`, `Dividends.tsx`, `Files.tsx` : nouveau cadre, ancien contenu.
- `SignIn.tsx`, `Verify.tsx`, `BootstrapReview.tsx` : presque nus. La PR #108 a une page de connexion travaillée.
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
- Gotenberg : épingler l'image, essayer une vraie conversion, l'ajouter au déploiement.
- Audit de sécurité par un agent distinct (SPEC §10.6) ; relecture juridique des modèles et de la signature.
- VPS, staging, production (tickets #26, #70).

## 5. État des contrôles au 19 décembre 2026

| Contrôle | Résultat |
|---|---|
| Suite du serveur (PostgreSQL 16 local, migrations comprises) | 1163 passés, 5 ignorés |
| Navigateur, API simulée, ordinateur et téléphone | 154 passés |
| ruff, mypy, oxlint, prettier, typage, build, Bandit | verts |
| Semgrep (CI) | une alerte, déjà sur `main` (règle durcie) : clé du certificat de test en P-256 dans `signatures/seal.py`, passée en P-384 ici |
| `files`, `passkey`, `security`, `sign-in` (specs) | **non lancés** : il faut la pile Docker |
| Conversion par Gotenberg | **simulée** ; rendu des modèles vérifié avec LibreOffice |
| `npm audit` | **échoue** : `vite` (GHSA-p4f5-76q4-ffq7, critique, voir la PR #110) et l'exception `picomatch` expirée le 17 décembre. Déjà le cas sur `main` ; bloquera le passage complet |

Essayer en local : commandes de la section « Commandes » de `CLAUDE.md` ; la pile démarre Gotenberg avec le reste.

## 6. Questions en attente du porteur

1. Réunir les deux branches comme au §1 ?
2. L'API appelle Gotenberg directement, alors que la SPEC §12 le réserve au worker : garder ainsi ? La SPEC n'a pas été modifiée.
3. Qui valide un modèle : le Président, ou une décision du registre ?
4. Format du fichier du comptable, une fois connu.
5. Durée de conservation d'une photo retirée et des documents créés depuis un modèle.
