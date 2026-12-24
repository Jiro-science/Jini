# Messagerie façon WhatsApp et corrections sur téléphone

Décisions du porteur, 24 décembre 2026. Quatre maquettes, à reproduire fidèlement, dans [`docs/agents/maquettes-messagerie/`](maquettes-messagerie/) :
`messagerie.png`, `barre.png`, `depense.png`, `corrections.png`.

Elles **remplacent**, pour ce qu'elles montrent, les anciennes maquettes du même dossier : la zone d'écriture (`20` à `24`), les réponses rangées et les sujets avec titre des canaux (`04`, `06`, `25`). Les autres anciennes maquettes restent valables.

## Mode de travail : autonomie complète

Le porteur est absent. **Tout faire en autonomie, sans attendre de réponse**, sous le mandat en cours (ADR-0005, REPRISE §1) :

- **Ne pas poser de question en cours de route.** Pour tout point ambigu, prendre le choix le plus prudent et le plus proche des maquettes, l'écrire dans la PR (section « Choix pris sans le porteur ») et dans #83, puis continuer.
- **Une ou deux PR au maximum** :
  - **PR 1, messagerie** : points 7, 1, 2, 3, 4 et 5, téléphone et ordinateur (point 11) (bug du menu, bulles, canaux simples, bandeaux, barre d'écriture, trombone). Elle reprend aussi ce document et les maquettes (branche `docs/maquettes-messagerie`, sans PR à part).
  - **PR 2, formulaires et fluidité** : points 6, 8, 9 et 12, téléphone et ordinateur (point 11). Si tout tient dans une seule PR sans la rendre ingérable, une seule PR.
- Chaque PR en brouillon, tout vérifié en local avant de la marquer prête, **fusionnée par toi** quand « Passage complet » est vert, avec les captures (clair, sombre, ordinateur, téléphone) dans la description pour que le porteur les regarde à son retour. Chaque étape notée dans #83.
- **Ne pas relancer la CI sans raison** : grouper les commits, pousser peu souvent.
- **Garde-fous qui priment sur tout** : `CLAUDE.md` (sécurité, rien ne s'efface, permissions, tests). Si un point de ce document entre en conflit avec `CLAUDE.md` ou la SPEC sur une règle métier, appliquer la règle existante, ne pas implémenter ce point, et le noter pour le porteur. Ne rien faire d'irréversible (pas de migration destructive, rien sur la démo Render au-delà du déploiement habituel de la branche de démo, aucune suppression de données).
- **Démo Render** : la mettre à jour après chaque fusion, comme d'habitude, pour que le porteur puisse essayer à son retour.

### Décisions par défaut (pour ne pas avoir à demander)

- Couleur de mes bulles : vert doux de Jini (`--ok-doux` en clair, `--primaire-doux` en sombre, ou une nuance proche si le contraste du texte est insuffisant ; contraste minimum 4,5:1).
- Couleur des noms dans un groupe : choisie de façon stable à partir de l'identifiant de la personne parmi les teintes `--hue-*` lisibles dans les deux thèmes.
- Bandeau : texte de 280 caractères au plus ; sans date de fin ; retiré par son auteur ou un propriétaire.
- « Depuis Jini » : liste des documents du coffre-fort visibles par l'auteur, avec recherche par nom ; le message porte un lien vers le document, pas une copie du fichier ; chaque lecteur voit le document seulement s'il en a lui-même le droit.
- Mémoire des pages : seulement en mémoire vive, durée de fraîcheur 60 secondes avant mise à jour en fond.
- Ancien contenu des canaux (réponses rangées, sujets) : affiché comme décrit au point 2, sans migration.
- Si une maquette et le code existant divergent sur un détail visuel non décrit ici, suivre la maquette.

## 0. Règles pour tout ce travail

- **Garder le design de Jini.** On prend à WhatsApp sa façon de fonctionner, pas son apparence. Couleurs : uniquement les variables de `index.css` (`--primaire`, `--surface`, `--surface-douce`, `--ligne`, `--texte`, `--discret`, `--attente`, `--attente-doux`…) et les teintes `--hue-*` de `controls.css`, en clair comme en sombre (`prefers-color-scheme`). Aucune couleur codée en dur hors de ces variables, sauf si tu en ajoutes une nouvelle aux deux thèmes.
- **Réutiliser les composants existants** : `components/Dialog.tsx` (avec la bande de couleur de `FORMULAIRES.md`, règle 9), `components/Icon.tsx`, `components/FileDrop.tsx`, `messaging/Composer.tsx`, `messaging/Editor.tsx`, `messaging/MessageItem.tsx`, `messaging/Poll.tsx`. Modifier plutôt que dupliquer.
- **Captures** de chaque écran touché, **à l'ordinateur et au téléphone, en thème clair et en thème sombre**, dans la description de la PR.
- **Aucune donnée supprimée ni transformée** en base. Si une migration est nécessaire, elle ajoute seulement, et elle est testée dans les deux sens.
- Analyse des menaces dans la PR, tests de permissions, guide utilisateur (`guide/content.py`) mis à jour, espaces insécables avant « ? ! : ; » (contrôlées par `npm run lint`).
- À inclure dans le **prochain contrôle de sécurité** (nouveaux points d'entrée : bandeaux, envoi depuis le coffre-fort).

## 1. Bulles partout (maquette `messagerie.png`)

S'applique aux conversations à deux, aux groupes **et aux canaux**.

- **Mes messages** : bulle à droite, fond vert clair (clair : proche de `--ok-doux` ; sombre : vert foncé, proche de `--primaire-doux`). **Messages des autres** : bulle à gauche, fond `--surface`. Chacun voit ses propres messages à droite.
- **Fond de la discussion** légèrement différent du fond des bulles (clair : gris très doux ; sombre : plus foncé que `--fond`), pour que chaque bulle se détache.
- **Une série** : plusieurs messages de la même personne à la suite forment une série. Seule la première bulle a le coin du haut moins arrondi (côté auteur) et un espace au-dessus ; les suivantes sont collées (3 px d'écart).
- **L'heure** dans la bulle, en bas à droite, petite, couleur `--discret`. Pour mes messages, l'indicateur de lecture existant (✓✓, « Vu ») à côté de l'heure.
- **Dans un groupe ou un canal** : le nom de l'auteur en couleur en haut de sa **première** bulle de la série (couleur stable par personne, choisie parmi les `--hue-*`). Pas d'avatar à côté de chaque message.
- **Réponse citée** : dans la bulle, au-dessus du texte, un encadré avec barre verte à gauche, nom de l'auteur cité en vert, extrait sur deux lignes au plus. Toucher l'encadré fait défiler jusqu'au message cité et le met en évidence un instant.
- **Réactions** : petite pastille posée sur le bord bas de la bulle (emoji + nombre).
- **Pièces jointes, photos, sondages, fichiers** : à l'intérieur de la bulle.
- **Menu d'un message** (répondre, réagir, épingler, modifier, transférer…) : appui long sur téléphone, survol avec le bouton « … » à l'ordinateur. Glisser une bulle vers la droite sur téléphone = Répondre.
- Séparateurs de jour (« Aujourd'hui », « Hier », date) gardés, centrés.

**Tests** : test navigateur qui vérifie qu'un message envoyé par l'utilisateur est à droite avec la classe « mien », et celui d'un autre à gauche ; nom affiché seulement sur la première bulle d'une série dans un groupe.

## 2. Canaux en discussion simple

- Plus de réponses rangées sous un message, plus de « 1 réponse · Masquer », plus de zone « Répondre à… » dans la discussion, plus de sujets avec titre. **Une seule zone d'écriture, toujours en bas.**
- On répond en citant (point 1), comme dans les conversations.
- **Données existantes** : `messages.thread_id` et `messages.title` restent en base, sans migration destructive. À l'affichage :
  - une ancienne réponse (`thread_id` non nul) s'affiche dans la discussion, à sa place chronologique, avec le message d'origine cité ;
  - un ancien sujet (`title` non nul) s'affiche comme un message normal, son titre en gras sur la première ligne.
- Le serveur n'accepte plus de nouvelle réponse rangée ni de nouveau titre (refus clair), mais lit toujours les anciens.
- **SPEC §6.L** mise à jour, et un **ADR** qui remplace les réponses sous le message et les sujets avec titre (ADR-0054 étape F5), en expliquant pourquoi : le porteur s'y est perdu en essai réel.

**Tests** : un canal contenant d'anciennes réponses et un ancien sujet s'affiche sans rien perdre ; envoi d'une réponse rangée refusé.

## 3. Bandeaux

- **Ce que c'est** : une information générale (« Réunion vendredi à 10 h »). Elle s'appuie sur les **messages épinglés existants** (`pinned_at`, `pinned_by`) : un bandeau est un message épinglé mis en avant. Pas de deuxième système parallèle.
- **Affichage** :
  - dans la discussion, sur toute la largeur, fond `--attente-doux`, barre `--attente` à gauche, icône mégaphone, avec « Bandeau de [nom], [heure] » en petit ;
  - en haut de la conversation, sous les onglets, une ligne avec l'icône et le début du texte. La toucher ouvre le bandeau en entier ; ✕ ou « Retirer » pour ceux qui en ont le droit.
- **Un seul bandeau à la fois** par conversation : en publier un nouveau remplace l'ancien (l'ancien reste dans la discussion et dans « Épinglés »).
- **Qui publie** : dans un canal, seulement les propriétaires de l'équipe ou du canal (propriétaires déduits compris, SPEC §6.L) ; dans un groupe, tous les membres. Pas dans une conversation à deux.
- **Notification** : un bandeau notifie les membres comme une mention.

**Tests** : permissions (non-propriétaire d'un canal refusé, membre d'un groupe accepté, conversation à deux refusée), remplacement d'un bandeau, affichage en haut.

## 4. Barre d'écriture façon WhatsApp (maquette `barre.png`)

- **Au repos** : une seule bulle arrondie pour écrire (« Écrire à Paul », « Écrire dans Général »), avec **le trombone et l'appareil photo à l'intérieur, à droite**. À côté, **un bouton rond** d'envoi vert. Rien d'autre visible.
- **Pendant qu'on écrit** (champ actif ou texte saisi), une ligne de petites pastilles apparaît **au-dessus** de la bulle :
  - « Aa Mise en forme » (ouvre les outils de `Editor.tsx` existants),
  - « @ Mention »,
  - la priorité (« ! Normal », qui ouvre le choix Normal, Important, Urgent existant).
- **Réponse en cours** : au-dessus des pastilles, l'encadré du message cité, avec ✕ pour annuler.
- **Le bouton « + » actuel disparaît** : son contenu passe dans le trombone (point 5).
- L'appareil photo de la barre ouvre directement la caméra (même chose que le premier choix du trombone).
- La bulle grandit avec le texte jusqu'à 5 lignes, puis défile.
- Entrée garde le comportement réglé dans les préférences du compte (envoyer ou aller à la ligne).

**Tests** : pastilles invisibles au repos, visibles en écrivant ; ✕ annule la réponse ; envoi au clavier et au bouton.

## 5. Le trombone (maquette `barre.png`, 3e écran)

- Ouvre un **panneau qui monte du bas** (style des fenêtres de Jini, bande de couleur en haut), titre « Joindre », sous-titre « Photo, PDF, Word ou Excel, 20 Mo au plus », et **six choix** en grille de 3 × 2 :
  1. **Appareil photo** : `<input type="file" accept="image/*" capture="environment">`, ouvre directement la caméra ;
  2. **Photos** : `accept="image/jpeg,image/png,image/heic"`, ouvre directement la galerie ;
  3. **Document** (du téléphone) : `accept` = PDF, DOCX, XLSX de la liste blanche ;
  4. **Depuis Jini** : choisir un document déjà dans le coffre-fort. **Contrôle de périmètre obligatoire** : seuls les documents que l'utilisateur a le droit de voir (`policies/vault.py`, `may_see`) sont proposés, et le serveur revérifie à l'envoi ; un participant qui n'a pas le droit de voir le document ne doit pas pouvoir l'ouvrir par la messagerie (afficher alors « Document réservé »).
  5. **Sondage** : ouvre la création de sondage existante (`Poll.tsx`) ;
  6. **Bandeau** : affiché seulement à ceux qui ont le droit (point 3).
- Chaque choix a son icône dans un rond de couleur douce (teintes `--hue-*`), comme sur la maquette. « Annuler » en bas.
- **Garder la liste blanche** et toutes les vérifications actuelles (type réel, taille, nom régénéré).

**Tests** : les six choix ; « Bandeau » absent pour un non-propriétaire ; « Depuis Jini » ne liste pas un document hors périmètre (test serveur aussi).

## 6. Nouvelle dépense sur téléphone (maquette `depense.png`)

- **Le clavier ne s'ouvre pas tout seul** à l'ouverture (pas de mise au point automatique sur téléphone ; à l'ordinateur, elle peut rester).
- **Cadre « Joindre le justificatif »** : garder le titre et « Photo, PDF ou document, 20 Mo au plus », et mettre **directement dedans trois boutons** : Appareil photo, Photos, Document (mêmes `accept` qu'au point 5). Icône et libellé **centrés** dans chaque bouton, même quand le libellé passe sur deux lignes. Plus de passage par le gestionnaire de fichiers.
- **Reçu joint** : le cadre devient « Justificatif » avec un aperçu (miniature pour une image, icône pour un PDF), le nom du fichier, la taille, une coche, et deux liens : « Remplacer », « Retirer ».
- **Quand on touche le montant** : le clavier numérique s'ouvre, le champ du montant reste visible en haut, avec la conversion en euros, et **« Continuer » se place juste au-dessus du clavier**. Utiliser `visualViewport` pour suivre la hauteur du clavier, et `scrollIntoView` sur le champ actif. Le reste du formulaire peut être masqué tant que le clavier est ouvert.
- **Appliquer la même règle à tous les formulaires** : aucun champ actif ni bouton principal caché par le clavier.

**Tests navigateur sur téléphone** (projet `telephone`) : pas de focus à l'ouverture ; après focus du montant avec un clavier simulé (viewport réduit), le champ et « Continuer » sont visibles ; reçu joint affiché avec Remplacer et Retirer.

## 7. Bug du menu dans la Messagerie (maquette `corrections.png`)

- **Constat** : sur téléphone, le menu (bouton « Menu » de la barre du bas) ouvert **depuis la Messagerie** s'affiche sans style : liens soulignés, icônes empilées au-dessus des noms. Depuis les autres pages, il est normal.
- **Pistes** : une feuille de style chargée seulement par certaines pages, l'état « nav-wait » de `components/Shell.tsx`, ou une règle de `messaging.css` qui écrase celles du menu (`.sidebar nav` dans `index.css`).
- **Corriger à la cause**, sans dupliquer les styles du menu.
- **Test navigateur permanent** : ouvrir le menu depuis la Messagerie sur téléphone et vérifier qu'il a le même rendu que depuis l'Accueil (tuiles, pas de soulignement).

## 8. Fluidité entre les pages

- **Constat** : à chaque changement de page, un écran « Chargement… » s'affiche (par exemple `pages/Messaging.tsx`, ligne « Chargement… »).
- **À faire** :
  - garder en mémoire les données déjà chargées par page et les **afficher tout de suite** au retour, puis les mettre à jour en fond (sans bibliothèque nouvelle si quelques lignes suffisent ; sinon justifier la dépendance dans la PR) ;
  - **précharger le code** des pages du menu après l'affichage de la première page ;
  - si une page n'a encore rien, afficher **la forme de la page en gris** (titre, lignes grises) au lieu d'un texte ;
  - ne jamais montrer d'écran vide entre deux pages : l'ancienne reste affichée jusqu'à ce que la nouvelle soit prête, ou la forme grise apparaît immédiatement.
- **Données sensibles** : la mémoire est en mémoire vive seulement (pas de `localStorage`), vidée à la déconnexion et au changement de compte. Ajouter un test : après déconnexion, rien de l'ancien compte ne s'affiche.
- **Dans le rapport**, distinguer ce qui vient de la lenteur de l'offre gratuite de Render (serveur qui se réveille) et ce qui vient de Jini, avec des mesures avant et après.

## 9. Bouton « Continuer »

- Il **reste en bas** des formulaires, comme validé.
- Il n'est **jamais caché par le clavier** (voir point 6).

## 11. Ordinateur : adapter aussi

Tout ce qui précède vaut **aussi à l'ordinateur**, pas seulement au téléphone. Sur grand écran :

- **Bulles** (points 1 et 2) : mêmes règles, dans le panneau de la conversation (la liste des conversations reste à gauche, comme aujourd'hui). Largeur d'une bulle : 65 % du panneau au plus, et 640 px au plus, pour que les lignes restent lisibles. Le menu d'un message s'ouvre au survol avec le bouton « … » et au clic droit ; réactions rapides au survol, comme aujourd'hui.
- **Bandeaux** (point 3) : même ligne en haut de la conversation, sous les onglets ; dans le panneau à côté et la fenêtre à part aussi.
- **Barre d'écriture** (point 4) : même bulle et même bouton rond, mais la ligne « Mise en forme », « Mention », priorité **reste visible** dès que le champ est actif (il y a la place). Raccourcis clavier existants gardés (Entrée selon les préférences, Ctrl+B, Ctrl+I…, sauf Maj + Échap, toujours exclu). Glisser-déposer un fichier dans la conversation l'ajoute en pièce jointe.
- **Trombone** (point 5) : à l'ordinateur, un **petit menu qui s'ouvre au-dessus du trombone** (style `components/Popover.tsx`), pas un panneau qui monte du bas, avec les mêmes choix qu'au téléphone, comme WhatsApp sur ordinateur : **Photos, Document, Depuis Jini, Sondage, Bandeau** (propriétaires seulement). Seul **« Appareil photo »** est retiré à l'ordinateur (la caméra ne s'ouvre pas depuis un navigateur d'ordinateur avec `capture`), et l'icône appareil photo de la barre est masquée.
- **Nouvelle dépense** (point 6) : la fenêtre reste centrée ; dans « Joindre le justificatif », **pas de boutons Appareil photo, Photos, Document** : un seul bouton « Choisir un fichier » **et** le glisser-déposer existant (« ou dépose le fichier ici »). Même aperçu une fois joint, avec Remplacer et Retirer.
- **Fluidité** (point 8) : vaut pour toutes les pages, à l'ordinateur comme au téléphone.
- **Quand passer d'un affichage à l'autre** : utiliser la même détection que le reste de Jini (`components/usePhone.ts`), pas une détection à part.
- **Largeurs à vérifier** : 1440 px, 1280 px et 1024 px, en plus du téléphone, en clair et en sombre ; captures dans la PR.
- **Tests navigateur** : le projet `ordinateur` couvre les mêmes parcours que `telephone` pour la messagerie (bulles, citation, bandeau, menu du trombone à cinq choix, sans « Appareil photo »).

## 12. Même façon de joindre un fichier partout

Le cadre « Joindre » de Nouvelle dépense (point 6 au téléphone, point 11 à l'ordinateur) devient **le modèle unique** pour tous les endroits de Jini où l'on joint un fichier. Le faire **dans le composant commun** (`components/FileDrop.tsx`, et `components/PhotoForm.tsx` pour les photos), pas écran par écran.

- **Téléphone** : trois boutons centrés dans le cadre, Appareil photo, Photos, Document, avec seulement ceux qui ont un sens pour cet écran (par exemple : une photo de profil n'a pas « Document » ; un modèle `.docx` ou un classeur `.xlsx` n'a que « Document »). Le composant reçoit la liste des types acceptés et en déduit les boutons à montrer.
- **Ordinateur** : un seul bouton « Choisir un fichier » et le glisser-déposer.
- **Une fois joint** : aperçu (miniature ou icône), nom, taille, coche, « Remplacer » et « Retirer ». Pour un envoi de plusieurs fichiers, une ligne par fichier.
- **Toutes les vérifications actuelles restent** (liste blanche propre à chaque écran, type réel, taille, nom régénéré). Le composant ne fait que l'affichage ; chaque écran garde son `accept` et le serveur garde ses contrôles.

Écrans concernés, à vérifier un par un (téléphone et ordinateur, clair et sombre) : `pages/Expenses.tsx` et `components/Receipts.tsx` (justificatifs), `pages/Revenues.tsx`, `pages/Assets.tsx`, `pages/Capital.tsx`, `pages/Vault.tsx`, `pages/Files.tsx`, `pages/Payroll.tsx` (fiches et classeur), `pages/Templates.tsx` (modèles `.docx`), `signing/SendRoom.tsx` (document à signer), `pages/Account.tsx` et `components/PhotoForm.tsx` (photo de profil), `messaging/NewConversation.tsx` et `messaging/TeamSettings.tsx` (logo d'équipe). La messagerie (`messaging/Composer.tsx`) suit le trombone des points 5 et 11.

**Même règle pour le clavier partout** (point 6) : aucun formulaire de Jini n'ouvre le clavier tout seul au téléphone, et le champ actif comme le bouton principal restent visibles au-dessus du clavier. À vérifier sur tous les formulaires qui s'ouvrent dans une fenêtre (`components/Dialog.tsx`).

**Tests** : tests du composant (boutons selon les types acceptés, téléphone et ordinateur) et un test navigateur par famille d'écran (justificatif, document du coffre-fort, photo de profil, document à signer).

Ce point va dans la **PR 2**.

## 10. Ordre et rapport final

PR 1 :
1. Bug du menu (7), seul et rapide.
2. Bulles et canaux simples (1, 2).
3. Barre d'écriture et trombone (4, 5), puis bandeaux (3).
4. Adaptation ordinateur de tout cela (11).

PR 2 :
5. Composant commun pour joindre un fichier, Nouvelle dépense puis tous les autres écrans, et clavier (6, 9, 12), téléphone et ordinateur (11).
6. Fluidité (8).

Chaque point est fait **au téléphone et à l'ordinateur, en clair et en sombre**. En cas de doute entre deux points, le plus précis l'emporte : le point 11 (ordinateur) précise les points 1 à 6, le point 12 étend le point 6 à tout Jini.

**Rapport final dans #83, en français simple** : ce qui est fait, les liens des PR et leurs captures, les choix pris sans le porteur, et les éventuelles questions, toutes ensemble, pour son retour.
