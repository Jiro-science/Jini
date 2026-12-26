# Standard des formulaires : décisions du porteur du 23/12/2026

Le porteur a validé un nouveau style pour **tous les formulaires de Jini** (« là où l'on renseigne quelque chose ») : plus doux, plus beau, plus rapide à remplir. Ce document est écrit pour l'agent qui le réalise, sans autre contexte. Il ne change **aucune règle métier** : mêmes champs, mêmes validations, mêmes circuits, mêmes routes. Seule la présentation change.

En cas de doute sur un champ, une règle ou une phrase affichée, la SPEC et le code font foi ; une règle absente reste une question pour le porteur (CLAUDE.md, règle métier 1).

## Maquettes

Dossier [`maquettes-formulaires/`](maquettes-formulaires/). Ce sont des références d'organisation et de style, pas des captures au pixel près ; le style réel de Jini (couleurs, police, composants) l'emporte, et les données sont fictives.

| Image | Montre |
|---|---|
| `00-avant.png` | Le formulaire « Nouvelle dépense » actuel, pour comparer |
| `01-depense-ordinateur.png` | « Nouvelle dépense » sur ordinateur : un seul écran, montant en vedette (validé) |
| `02-depense-telephone-etapes.png` | « Nouvelle dépense » sur téléphone : trois étapes, clavier à chiffres (validé) |
| `03-engagement.png` | « Nouvel engagement » dans le même standard |
| `04-coffre-fort.png` | « Ajouter un document » au coffre-fort dans le même standard |
| `05-objectif.png` | « Nouvel objectif » dans le même standard |

Les phrases du bas des maquettes 03 à 05 sont des exemples : n'afficher que des phrases **vraies** dans le code (voir la règle 6).

## Les règles du standard

1. **Le champ le plus important d'abord, en grand.** Le montant (dépense, recette, engagement, prêt…), l'intitulé (objectif, décision…) ou le fichier (coffre-fort, modèle…). Le curseur y est à l'ouverture. Un montant affiche son titre (« Montant payé »), un curseur visible, la devise à côté (XAF / EUR), et l'équivalent au taux fixe (655,957) calculé comme ailleurs dans Jini, sans nouvelle règle.
2. **Des champs doux** : titre du champ en petit **dans** la case, coins arrondis, bordure claire, fond blanc, et un **halo vert léger** sur le champ actif (à la place du cadre épais). Survol : bordure un peu plus foncée. Les valeurs restent des variables CSS communes à tout Jini.
3. **Les choix courts en pastilles cliquables** (moins de huit choix : catégorie, type, priorité, périodicité). Les longues listes (personnes, pôles) restent des listes déroulantes, au même style doux.
4. **Deux ou trois choix importants en cartes expliquées** d'une ligne (« Payée par : L'entreprise / Moi », « Qui le voit »).
5. **Le facultatif derrière un « + »** (« + Ajouter une date limite de paiement (facultatif) »), pour garder le formulaire court. Une valeur déjà remplie (modification) s'affiche ouverte.
6. **En bas, une phrase qui dit ce qui va se passer**, et un bouton qui dit ce qu'il fait (« Enregistrer la dépense », « Ajouter au coffre-fort », « Créer l'objectif »). La phrase vient du serveur ou de règles déjà connues (par exemple le prochain valideur, s'il est déjà donné par l'API) ; **jamais de règle recalculée dans le frontend**, et pas de phrase si l'information n'existe pas.
7. **Sur téléphone**, un long formulaire passe **en étapes** (barre de progression, « Retour » / « Continuer », boutons en bas à portée du pouce), comme la dépense : 1. justificatif et montant, 2. détails, 3. vérifier et envoyer. Un formulaire court reste sur un écran. Clavier adapté (`inputmode="decimal"` pour un montant).
8. **Dates** : pastilles « Aujourd'hui, 23 déc. », « Hier », « Autre date… » quand la date est presque toujours récente (dépense, recette) ; sinon un champ date au même style. Format français affiché.
9. **Une fine bande en haut de chaque fenêtre** (ajout du porteur, 23/12/2026) : 3 px, vert, jaune puis bleu fondus l'un dans l'autre, avec une très légère lueur ; voir `INTERFACE.md`, règle 15. Les maquettes ci-dessus ont été refaites avec cette bande.
10. **Dire ce qui manque** (porteur, 26/12/2026) : jamais de bouton grisé muet. Le bouton reste actif ; s'il manque quelque chose, « Il manque : Nom de l'équipe. » s'affiche à côté (`useMissing`, et `missing` de `FormFoot` pour ce que les champs ne disent pas eux-mêmes). Sur téléphone, un champ refusé dans une étape repliée y ramène.
11. **Dire que c'est fait** (porteur, 26/12/2026) : la fenêtre se ferme, puis un message (« Votre dépense est bien enregistrée. ») reste cinq secondes, ou jusqu'à ce qu'on le ferme (`say` dans `toast.ts`, `done` de `NewItem`).
12. **Un fichier** est lu dès qu'il est choisi (`FileDrop`), et un envoi qui échoue se dit (`uploads.ts`) : rien ne s'arrête en silence. « Remplacer » ouvre tout de suite le choix ; l'ancien fichier reste si on annule.
13. **Le clavier du téléphone** ne s'ouvre que si l'on touche un champ (`focusField`, jamais `focus()`).

## Exigences

- **Mêmes données envoyées** qu'aujourd'hui : aucun changement d'API ni de règle. Les tests existants qui vérifient ce qui part au serveur doivent rester verts sans être affaiblis.
- **Accessibilité** : chaque champ garde son `label` associé ; pastilles et cartes sont de vrais groupes de choix (boutons radio ou cases, au clavier, avec leur nom pour le lecteur d'écran) ; focus toujours visible ; contraste suffisant pour repérer un champ ; textes d'erreur sous le champ concerné.
- **Animations** : courtes et discrètes (issue #205), coupées avec `prefers-reduced-motion`.
- **Erreurs et états** : message d'erreur clair sous le champ, bouton désactivé pendant l'envoi, confirmation visible après.
- **Tests Playwright** mis à jour pour les parcours touchés, sur ordinateur et téléphone, dont la dépense sur téléphone (parcours critique).
- Captures avant et après dans chaque PR.

## Ordre conseillé

1. Les styles communs (règle 2) et les composants réutilisables : champ avec titre intégré, champ montant, groupe de pastilles, cartes de choix, « + facultatif », pied de formulaire, étapes pour téléphone.
2. « Nouvelle dépense » (ordinateur et téléphone), qui sert de modèle.
3. Les autres formulaires, par lots, avec la liste ci-dessous.

## Les formulaires à reprendre (relevé du 23/12/2026, fichiers contenant un `<form>`)

À revérifier sur `main` à jour : il peut y en avoir d'autres (champs hors `<form>`, messagerie, mode d'emploi…).

- [ ] `components/AssetSheet.tsx`
- [ ] `components/Circuits.tsx`
- [ ] `components/PayoutMethod.tsx`
- [ ] `components/PeopleForms.tsx`
- [ ] `components/ReasonForm.tsx`
- [ ] `components/RegisterExport.tsx`
- [ ] `components/SearchBox.tsx`
- [ ] `components/Settle.tsx`
- [ ] `components/TransferForm.tsx`
- [ ] `components/WorkbookPreview.tsx`
- [ ] `pages/Assets.tsx`
- [ ] `pages/BootstrapReview.tsx`
- [ ] `pages/Budgets.tsx`
- [ ] `pages/Capital.tsx`
- [ ] `pages/Commitments.tsx`
- [ ] `pages/Decisions.tsx`
- [ ] `pages/Departments.tsx`
- [ ] `pages/Dividends.tsx`
- [ ] `pages/Expenses.tsx`
- [ ] `pages/FactorResets.tsx`
- [ ] `pages/Loans.tsx`
- [ ] `pages/Objectives.tsx`
- [ ] `pages/Partners.tsx`
- [ ] `pages/Payroll.tsx`
- [ ] `pages/Programs.tsx`
- [ ] `pages/Revenues.tsx`
- [ ] `pages/Settings.tsx`
- [ ] `pages/Signup.tsx`
- [ ] `pages/Statutes.tsx`
- [ ] `pages/Templates.tsx`
- [ ] `pages/Vault.tsx`
- [ ] `pages/Verify.tsx`
