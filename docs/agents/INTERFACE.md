# Harmonisation de l'interface : décisions du porteur (23 décembre 2026)

Ce document rassemble ce que le porteur a validé, page par page, pendant la revue de l'interface du 23 décembre 2026. Les maquettes sont dans `docs/agents/maquettes-interface/`. Les maquettes de `maquettes-formulaires/` ont été refaites avec la fine bande du haut (règle 15). Ticket : #228. Il complète `FORMULAIRES.md` (standard des formulaires, PR #226, ticket #225) et le ticket #205 (animations discrètes).

**Pour l'agent** : avant de coder, vérifie chaque point contre l'état actuel du code, la SPEC et les ADR. Un point qui contredit la SPEC est une question pour le porteur, pas une décision. Les maquettes ont été faites en injectant du CSS dans la démo : elles montrent l'intention, pas le code à recopier. Les chiffres des maquettes viennent de la démo et doivent venir de la base.

## 1. Règles générales (valent partout)

1. **Menu principal regroupé en quatre parties** : *Au quotidien* (Accueil, Messagerie, Dépenses, Signatures), *Argent et capital* (Capital, Finances), *L'entreprise* (Documents, Vie de l'entreprise, Annuaire et pôles, Réglages), *Moi* (Fiches de paie, Mode d'emploi, Mon compte).
2. **Le bloc « Moi » reste fixé en bas** et toujours visible. C'est une rangée compacte de trois icônes avec leur nom en dessous. Le milieu du menu défile, avec un léger fondu en bas quand il y a une suite.
3. **Correction d'un défaut** : quand le sous-menu Capital ou Finances était ouvert, la partie *L'entreprise* disparaissait. Désormais, un seul sous-menu est ouvert à la fois, ses entrées sont compactes (une ligne chacune, 14 px), et tout tient sur un écran de 900 px de haut. Sur un écran plus petit, le milieu défile.
4. **Icônes du menu en couleur douce** : chaque rubrique a une couleur, posée sur un fond très pâle de la même teinte (environ 8 % d'opacité), avec l'icône dans la couleur à 80 %. L'entrée active passe en couleur pleine. Les sous-menus n'ont pas d'icône. Couleurs : Accueil `#1f3a5a`, Messagerie `#0891b2`, Dépenses `#05824e`, Signatures `#7a4fc4`, Capital `#c2410c`, Finances `#2f6fb3`, Documents `#d08a16`, Vie de l'entreprise `#16827f`, Annuaire et pôles `#4f46e5`, Réglages `#5b6b7c`, Fiches de paie `#db2777`, Mode d'emploi et Mon compte en gris `#8a96a3`. **La même couleur sert au même sujet partout** : menu principal, menu de la messagerie, Réglages.
5. **Un clic sur sa photo ou son nom, en haut à droite**, ouvre un petit menu : nom et rôle, Mon compte, Mes fiches de paie, Mode d'emploi, Se déconnecter (en rouge).
6. **Initiales identiques partout** (« AM », pas « A » en haut et « AM » dans la page). Une photo, quand il y en a une, remplace les initiales partout.
7. **Un seul sélecteur de mois dans tout Jini** : « ‹ Décembre 2026 › », avec des flèches pour le mois précédent ou suivant et un clic sur le mois pour en choisir un autre. Le champ `<input type="month">` du navigateur disparaît : il s'affiche en anglais (« December 2026 »). Pages concernées : Budgets, Paie, Masse salariale, Rapport mensuel.
8. **Choix de période « Tous les mois / Un seul mois »** sur toutes les pages avec un graphique par mois (Recettes, Dépenses, Budgets, Rapport mensuel). L'option choisie est sur fond vert avec le texte en blanc, et son petit rond est blanc avec un centre vert. Le sélecteur de mois n'apparaît qu'avec « Un seul mois ».
   - *Tous les mois* : trois chiffres clés (total, moyenne, mois le plus haut), la courbe mois par mois, puis l'historique de tous les mois.
   - *Un seul mois* : le total du mois, la comparaison avec le mois précédent, le nombre de lignes, **une courbe jour par jour sur ce seul mois**, puis l'historique de ce mois seulement. Recettes : saisies une fois par mois, elles montrent la **répartition par type** à la place de la courbe (porteur, 23/12/2026).
   - La courbe garde le style actuel (aire et ligne) : bleu pour les Dépenses, vert pour les Recettes. Pas de barres.
9. **Les dates s'écrivent en toutes lettres** : « 20 décembre 2026 », pas « 20 déc. 2026 ». **L'année figure toujours.**
10. **Les montants suivent le format de Jini** : « 12 000 XAF », jamais « 12000 FCFA ». Le texte d'une décision de la démo est à corriger (`backend/src/jini/demo/seed.py`).
11. **Recherche et filtres en pastilles, avec leur nombre**, au-dessus des listes : Documents, Objectifs, Engagements, Annuaire, Patrimoine, Décisions, Partenaires, Paie, Registre du capital. On remplace les listes déroulantes de filtre par ces pastilles.
12. **Une date a toujours un intitulé** : « Prochaine échéance », « Acquis le », « Accordé le », « Mis à jour le ».
13. **Variations à l'accueil** : sous les chiffres de Recettes et de Dépenses du mois, une pastille « ▼ 19 % par rapport à novembre ». Elle est rouge pour une baisse des recettes et verte pour une baisse des dépenses.
14. **Beaucoup de pôles** : aucune liste de pôles n'est écrite en dur. Au-delà de 5 pastilles de pôle, les autres vont dans un bouton « N autres pôles ▾ », qui ouvre une liste avec une recherche. Les tableaux sont triés du plus consommé au moins consommé ; au-delà de 8 lignes, un bouton « Afficher les N autres ». Une courbe n'a jamais une ligne par pôle : soit l'ensemble, soit le pôle choisi.
15. **Fenêtres (formulaires, création, modification)** : elles suivent `FORMULAIRES.md`. Elles reçoivent en plus **une fine bande en haut** de 3 px, vert puis jaune puis bleu, avec des couleurs fondues (`linear-gradient(90deg, #05824e, #12a463 30%, #f5c518 50%, #3b82c4 70%, #2f6fb3)`) et une très légère lueur. Avec les animations (#205), un reflet discret la traverse à l'ouverture.
16. **Animations** : voir le ticket #205. Sur ordinateur : un léger éclairage au survol des lignes, cartes et boutons ; les menus et les fenêtres s'ouvrent en glissant ; les courbes se dessinent à l'arrivée et suivent la souris. Sur téléphone : un bouton s'enfonce quand on appuie, les fenêtres montent du bas. Tout est court et discret, et respecte `prefers-reduced-motion`.

## 2. Page par page (ordinateur)

| Page | Ce qui change | Maquette |
|---|---|---|
| Accueil | Menu final, pastilles de variation, dates en toutes lettres. | `01-accueil.png` |
| Menu (sous-menu ouvert) | Correction du défaut, « Moi » compact et fixé. | `02-menu-sous-menu-ouvert.png`, `03-menu-petit-ecran.png` |
| Dépenses | Choix de période ; sur un seul mois, courbe jour par jour et historique du mois. | `10-depenses-tous-les-mois.png`, `11-depenses-un-mois.png` |
| Recettes | Le tableau des mois disparaît (il répétait le graphique) ; choix de période ; recherche et filtres sur les écritures. | `12-recettes-tous-les-mois.png`, `13-recettes-un-mois.png` |
| Budgets des pôles | Sélecteur de mois de Jini ; choix de période ; pastilles de pôle (la courbe et les chiffres suivent le pôle choisi, sa ligne est mise en avant dans le tableau) ; courbe cumulée face au budget en pointillé ; état en étiquette ; lien « Fixer » pour un pôle sans budget. | `14` à `17` |
| Rapport mensuel | Choix de période. *Tous les mois* = rapport global sur les mois clôturés : totaux, meilleur mois, mois le plus dépensier, solde moyen. *Un seul mois* = rapport du mois, avec une courbe cumulée jour par jour des recettes et des dépenses. | `18-rapport-global.png`, `19-rapport-un-mois.png` |
| Documents | Recherche, pastilles par catégorie avec leur nombre, filtre « Bientôt échus », icône de document. | `20-documents.png` |
| Signatures | L'étiquette « À signer » reste, avec un bouton **« Lire et signer »** ; « 0 signature sur 2 » s'affiche sous l'expéditeur, avec une barre. | `21-signatures.png` |
| Mon compte | Deux colonnes sans trou ; un petit appareil photo sur l'avatar (le bouton devient « Changer la photo » quand il y en a une) ; la phrase devient « Une connexion que vous ne reconnaissez pas ? Prévenez tout de suite l'administrateur technique. » | `22-mon-compte.png`, `23-menu-photo.png` |
| Objectifs | Recherche et filtres par statut ; la priorité devient une étiquette, avec 4 niveaux (basse, moyenne, haute, urgente) ; sous la barre, **« 2 étapes sur 3 atteintes »** (l'interface dit « étapes », la SPEC « déclinaisons » : aligner le glossaire). | `24-objectifs.png` |
| Engagements récurrents | Recherche et filtres ; « Prochaine échéance » ; étiquette « Montant à venir » quand le montant manque. | `25-engagements.png` |
| Annuaire | Pastilles par pôle avec leur nombre ; « Tout le monde » trié par ordre alphabétique ; mêmes couleurs de pastille que l'organigramme. | `26-annuaire.png` |
| Patrimoine | Valeur totale, nombre de biens, dernière acquisition ; recherche et filtres ; « Acquis le ». | `27-patrimoine.png` |
| Décisions | Recherche et filtres ; dates avec l'année ; montants au format XAF. | `28-decisions.png` |
| Partenaires | Recherche et filtres par étape ; « Terminé » en gris (pas en rouge) ; date en toutes lettres avec un intitulé. | `29-partenaires.png` |
| Prêts | Trois chiffres : reste à rembourser, déjà remboursé (%), montant prêté. | `30-prets.png` |
| Paie | Sélecteur de mois de Jini ; recherche et filtres sur la liste. | `31-paie.png` |
| Registre du capital | Pastilles d'état au lieu des listes déroulantes ; tri en lien discret ; les quatre boutons du bas vont dans « Plus d'actions ▾ » en haut ; dates en toutes lettres. **Validé (porteur, 23/12/2026)** : fusionner « Inviter un associé » et « Inscrire un associé » en un bouton « Ajouter un associé » qui demande d'abord, avec deux cartes, si la personne a déjà un compte Jini. | `32-registre.png` |
| Paramètres statutaires | « 0 paramètre défini sur 30 » avec une barre ; paramètres rangés en groupes repliables (Actions et cessions 11, Décisions et votes 8, Capital et libération 4, Réserves et dividendes 3, Président 2, Pacte d'associés 2) ; recherche et filtres. Répartition des 30 clés acceptée (porteur, 23/12/2026). | `33-parametres-statutaires.png` |
| Réglages | Façon paramètres d'un téléphone ou d'un ordinateur : à gauche, les sujets en 4 familles avec des icônes pleines de couleur (Argent ; Documents et signature ; Organisation ; Règles et données), et une flèche ↗ pour un sujet qui ouvre une autre page. À droite, les réglages en petits groupes : titre court, explication de quelques mots, valeur et flèche. Les oui/non deviennent des interrupteurs (« Pas de paiement sans justificatif : Non » devient « Exiger un justificatif pour payer », interrupteur coupé). « Valeur de départ » sous chaque ligne disparaît : un résumé en haut, et une étiquette « Modifié » sur un réglage changé. Modification sur place selon le standard des formulaires, avec un lien « Revenir à la valeur d'origine ». | `34-reglages.png`, `35-reglages-modifier.png` |

Pages laissées telles quelles, avec seulement les règles générales : Capital (tableau de bord), Dividendes, Programmes et levées, Modèles, Ma fiche d'associé, Masse salariale (sélecteur de mois).

## 3. Messagerie

| Sujet | Décision | Maquette |
|---|---|---|
| Menu de gauche | Mêmes icônes douces et même ordre en trois groupes que le menu principal. | `40` à `45` |
| En-tête de la liste, comme sur Teams | À droite de « Messagerie », deux icônes : **« … »** (Tout marquer comme lu, Réduire toutes les sections, Préférences de la messagerie) et **crayon ▾** (Nouveau message, Nouvelle équipe, chacun avec une petite explication ; **« Nouveau canal » retiré d'ici** par le porteur le 26/12/2026 : un canal se crée seulement depuis son équipe). Le triangle des messages signalés disparaît de l'en-tête. | `40-menu-nouveau.png`, `41-menu-trois-points.png` |
| Sections repliables | *Vues rapides* (Messages signalés, avec leur pastille), *Favoris*, *Conversations*. | `40` |
| Couleurs d'équipe et raccourci (porteur, 23/12/2026) | **7 couleurs d'équipe, comme sur la maquette** : vert, orange clair, bleu, violet, orange, bleu-vert, bleu nuit. La contrainte `color_known` (`messaging/models.py`) n'en accepte que 5 : il faut une migration qui **élargit** la liste (ajout de deux valeurs, sans toucher aux données). Le retour arrière doit traiter les équipes qui auraient pris une nouvelle couleur (par exemple en les remettant sur la couleur par défaut) : le signaler dans la PR. **Pas de raccourci Maj + Échap** pour « Tout marquer comme lu », parce que Chrome l'utilise sous Windows. | `41`, `44` |
| Fenêtres de création | Standard des formulaires, avec la fine bande et, en haut, le choix **Message / Équipe** (fond vert pour l'option choisie ; « Nouveau canal » s'ouvre depuis l'équipe, déjà fixée : porteur, 26/12/2026). Nouveau message : ligne « À » avec les personnes choisies, liste avec nom et fonction et « Ajouter », nom du groupe facultatif ; plus de case « Créer un groupe » (plusieurs personnes = un groupe) ; bouton « Créer le groupe » ou « Écrire à … ». Nouveau canal : nom avec # en premier, « Qui peut le lire » en deux cartes, et « Ce choix ne pourra plus changer ». Nouvelle équipe : nom en premier avec un aperçu du logo (appareil photo pour une image), couleur en ronds, membres, et « Vous en serez propriétaire ». | `42` à `44` |
| Favoris et préférences (validés, porteur, 23/12/2026) | **Favoris** : une conversation épinglée. **Préférences de la messagerie**, personnelles et **gardées dans le compte** : elles suivent la personne sur tous ses appareils. Entrée s'adapte à l'appareil : au téléphone, elle va à la ligne et le bouton envoie ; sur ordinateur, elle envoie, sauf si la personne a choisi autre chose. Aussi : densité aérée ou compacte, ouvrir au dernier message lu ou au plus récent, aperçu, heure, sections repliées. Des colonnes de `messaging_preferences` (déjà une ligne par personne, migration 0056), et une ligne au registre des traitements. | `45-preferences.png` |

## 4. Téléphone

Le téléphone découle de l'ordinateur : mêmes décisions, adaptées au petit écran. Le porteur laisse l'agent juger de la lisibilité. Règles :

1. **Un tableau qui ne tient pas devient une liste de cartes** (par exemple les Budgets : nom du pôle, pourcentage, barre, « 3 422 000 XAF sur 6 000 000 XAF », état).
2. **Une rangée de filtres trop longue devient une ligne qu'on fait glisser.**
3. Le choix de période et le sélecteur de mois prennent toute la largeur, assez grands pour le pouce.
4. Les trois chiffres clés : deux côte à côte, le troisième sur toute la largeur. Pour les Dépenses, le porteur a validé la disposition actuelle : « En attente » et « À payer » côte à côte, « Payées ce mois-ci » sur toute la largeur.
5. Les formulaires se font en étapes (voir `FORMULAIRES.md`) et les fenêtres montent du bas.
6. La barre du bas reste : Accueil, Messages, Capital, Dépenses, Menu. Le menu ouvert reprend les quatre parties et les icônes douces.

Maquettes : `50-telephone-depenses`, `51-telephone-recettes`, `52-telephone-budgets`, `53-telephone-accueil`, `54-telephone-menu`, `55-telephone-signatures`, `56-telephone-documents`, `57-telephone-mon-compte`, `58-telephone-messagerie`, `59-telephone-reglages`. Les écrans non dessinés suivent les mêmes règles.

## 5. Défauts relevés à corriger

- Sur téléphone, le chevron de la carte de chiffres des Dépenses chevauche le texte.
- Une dépense « Payée » apparaît dans « À traiter » (Recharges Airtel).
- Le menu qui cachait *L'entreprise* (corrigé par la règle 3).
- Les sélecteurs de mois en anglais (règle 7).

## 6. Définition de « terminé » pour ce chantier

Comme pour tout le reste (CLAUDE.md) : mêmes données envoyées aux mêmes routes, aucune permission ni aucun périmètre affaibli, accessibilité (contraste, focus visible, libellés), tests Playwright des parcours touchés, guide utilisateur mis à jour, et une PR par lot cohérent.

## 7. Réponses du porteur (23 décembre 2026)

- Préférences de la messagerie : dans le compte (et non par appareil, première réponse remplacée).
- « Inviter un associé » et « Inscrire un associé » : un seul bouton « Ajouter un associé ».
- « Pourquoi » reste demandé partout où l'argent bouge (RG-18).
- Équipes manuelles ou automatiques (#231) et captures d'écran (#230) : d'autres lots.
