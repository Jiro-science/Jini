# Messagerie, étape F : décisions du porteur du 22/12/2026

Ce document rassemble les décisions du porteur pour la suite de la messagerie (#185, ADR-0053, SPEC §6.L), prises après une revue complète comparée à Teams. Il est écrit pour un agent qui reprend sans contexte.

- **Toutes les décisions sont validées par le porteur**, y compris les réponses du 22/12/2026 à 23 h 31 aux dernières questions (§5). Il ne reste aucune question ouverte : une règle absente reste une question pour le porteur (CLAUDE.md, règle métier 1).
- **Ce document n'est pas la SPEC.** La première tâche est de reporter ces décisions dans la SPEC §6.L et dans un ADR (voir §1). Ensuite, c'est la SPEC qui fait foi.
- Il a été écrit d'après `main` au commit `6cc01cc` (PR #202), avec la PR #203 ouverte (corrections du contrôle de sécurité, branche `security/messaging-audit`). **Avant de commencer, revérifier chaque point de la §2 sur `main` à jour** et signaler au porteur tout écart.

## Maquettes

Le dossier [`maquettes-messagerie/`](maquettes-messagerie/) contient 25 images. Elles servent de **référence pour l'organisation des écrans et les comportements**. Elles ne sont ni au pixel près ni à copier telles quelles :
- le style réel de Jini (composants, couleurs, textes existants) l'emporte ;
- leurs données sont fictives ;
- en cas d'écart entre une image et ce texte, **ce texte l'emporte**.

| Image | Montre | Points |
|---|---|---|
| `01-discussions-conversation-a-deux.png` | Liste des discussions, recherche, filtres, conversation à deux, « Ajouter des personnes » | 1, 2, 7, 8, 10 |
| `02-groupe-sans-nom.png` | Groupe sans nom affiché par les prénoms, @tous, document envoyé | 1, 3, 11 |
| `03-equipes.png` | Onglet Équipes : tuiles, propriétaires, « Créer une équipe », équipes fermées | 4, 6 |
| `04-equipe-canal-et-menu-du-canal.png` | Une équipe ouverte, ses canaux, menu d'un canal (notifications, masquer, fermer), @canal | 3, 5, 6 |
| `05-canal-prive.png` | Canal privé, son propriétaire, bandeau | 5 |
| `06-canal-mixte.png` | Canal mixte : discussion, sujets avec titre en cartes, aperçu des réponses, ligne « a répondu dans », bandeau « Sujets en cours » | 17 |
| `07-nouveau-canal.png` | Créer un canal ouvert ou privé | 5 |
| `08-reglages-equipe.png` | Réglages : logo, nom, propriétaires, associée extérieure, réglages, fermer | 3, 4, 5, 6 |
| `09-onglet-documents-canal-de-pole.png` | Onglet Documents d'un canal de pôle : « Envoyés ici » et « Coffre-fort du pôle » | 11 |
| `10-onglets-budget-et-a-valider.png` | Onglets Budget et À valider, vus par le responsable du pôle | 11 |
| `11-recherche.png` | Recherche : personnes, discussions, messages | 8 |
| `12-activite.png` | Onglet Activité | 9 |
| `13-carte-de-profil.png` | Carte de profil | 10 |
| `14-panneau-a-cote.png` | Affichage « Panneau » à côté de Jini | 7 |
| `15-fenetre-a-part.png` | Affichage « Fenêtre » sur deux écrans | 7 |
| `16-telephone.png` | Téléphone : discussions, une équipe, un canal | 7 |
| `17-sondage-avant-le-vote.png` | Sondage avant mon vote, résultats déjà visibles en gris | 14 |
| `18-sondage-apres-le-vote.png` | Sondage après mon vote, ma réponse en vert et encadrée | 14 |
| `19-sondage-ferme.png` | Sondage fermé | 14 |
| `20-zone-ecriture-au-repos.png` | Zone d'écriture : joindre, @, Aa, +, priorité | 15, 16 |
| `21-zone-ecriture-mise-en-forme.png` | Mise en forme visible directement (gras, italique, liste, citation) | 15 |
| `22-zone-ecriture-priorite.png` | Menu de priorité : Normal, Important, Urgent | 16 |
| `23-zone-ecriture-important.png` | Priorité Important choisie, bandeau avant l'envoi | 16 |
| `24-zone-ecriture-menu-plus.png` | Menu « + » : Sondage, Envoyer plus tard | 16 |
| `25-canal-mixte-sujet-avec-titre.png` | Écrire un sujet avec titre : bouton « Ajouter un titre », puis « Publier » | 17 |

**Ce que les maquettes n'ont pas dessiné, mais qui reste** : « Mon statut », « Enregistrés », « À venir » (envois programmés), les réglages de la messagerie, les signalements, les sondages et l'accès aux conversations quittées (PR #203). Ces entrées gardent leur fonction. Le porteur a choisi leur place :
- **un clic sur sa propre photo**, en haut de la colonne de la messagerie, ouvre un menu avec Mon statut, Enregistrés, À venir, Conversations quittées et Réglages. Le statut en cours reste affiché sous le nom, pour être bien visible ;
- **l'icône des signalements** reste visible à part, avec son compteur, seulement pour ceux qui les traitent, pour ne jamais être ratée.

## 1. Par où commencer

1. Suivre le démarrage de session de `CLAUDE.md` (SPEC, ADR, état Git, PR, tickets).
2. Partir de `main` à jour, **après la fusion de la PR #203**. Ses trois changements d'usage sont validés par le porteur :
   - une personne qui a quitté un groupe relit seulement ce qui s'y est écrit pendant sa présence ;
   - un appareil coupé par « Couper sur tous mes appareils » ne se réactive que par un geste ;
   - une personne à la fois employée et associée extérieure qui perd ses fonctions devient simple associée extérieure dans la messagerie.
3. **Une PR de documentation d'abord** (`docs/...`) :
   - reporter les règles de la §3 dans la SPEC §6.L : conversations, tableau des droits, onglets, étapes. Mettre à jour la ligne « Dernière mise à jour » ;
   - écrire un ADR qui complète l'ADR-0053 (prochain numéro libre, a priori 0054) : équipes ouvertes à tous, propriétaires, canaux privés, associé extérieur invité, fermeture d'un canal ou d'une équipe, fil d'activité déduit, présentation en publications ;
   - ajouter au `GLOSSARY.md` : propriétaire (`owner`), canal privé (`private channel`), fermer / fermé (`close` / `closed`), fil d'activité (`activity`), publication (`post`), masquer un canal (`hide`) ;
   - mettre à jour la ligne « Lot en cours » de `CLAUDE.md` et `docs/agents/REPRISE.md` ;
   - créer les tickets F0 à F3 (§4), liés à #185.
4. Lire les réponses du porteur (§5) et la demande sur les animations (§6) : elles font partie des décisions.
5. Un **nouveau contrôle de sécurité par un agent distinct** se fait **après F3**. F2 et F3 changent en effet qui peut lire quoi. Ce contrôle relit aussi les dernières corrections de la PR #203, qu'aucun troisième agent n'a revues. Le staging vient ensuite.

## 2. Ce qui existe déjà (vérifié dans le code au commit `6cc01cc`)

À ne pas refaire, mais à adapter :
- **Conversation à deux** (`POST /messaging/direct`), une seule par paire. **Groupe** (`POST /messaging/groups`, `GroupIn` : nom obligatoire, de 1 à 100 personnes). Ajout de participants, avec ou sans l'historique (`share_history`), retrait et départ. Renommage par tout participant interne (`may_change_participants`).
- **Équipes** (`message_teams`, `kind` dans `company`, `department`, `shared`) :
  - une équipe par pôle, et une pour toute l'entreprise, créées par Jini, avec des membres automatiques ;
  - les équipes communes (`shared`) sont créées et gérées par la direction (`may_create_team`, `may_change_team`) ;
  - le responsable de pôle ajoute des canaux à son équipe ;
  - le canal « Général » est créé avec l'équipe.
- **Associé seulement extérieur** : il écrit à la direction et aux fondateurs (`may_contact`), et dans les groupes où on l'ajoute. Il ne voit pas les équipes et ne crée pas de groupe.
- **Messages** :
  - mentions de personnes (`Mention`), réponse citée, transfert (`forwarded_from`), épinglage pour tous, « Important », enregistrés, réactions, sondages ;
  - envoi programmé et rappels par le worker, statut, présence sans historique, « Vu » désactivable ;
  - sourdine, épingler une conversation, marquer comme non lu ;
  - signalement au Président.
- **Fils** dans les canaux (étape C). Un fil n'a **aucune règle de lecture à lui**, et le suivre se déduit sans s'enregistrer (ADR-0053). Aujourd'hui, ouvrir un fil remplace la vue du canal par « Fil de discussion » (`Thread.tsx`).
- **Recherche** : le champ « Chercher dans mes messages » fait deux choses :
  - il filtre la liste des conversations par nom (`matches`) ;
  - il cherche dans le texte des messages accessibles (`POST /messaging/search`, en tenant compte de `hidden_until`).
- **Onglets du canal de pôle** (`messaging/tabs.py`) : `budget`, `expenses` (« À valider ») et `documents`, c'est-à-dire le **coffre-fort** du pôle (`VAULT_USE`). Chacun n'apparaît que selon les droits, et un onglet ne donne aucun droit (RG-40).
- **Pièces jointes** chiffrées : un document se télécharge (`attachment`), une image s'affiche (`inline`), sans bouton « Télécharger ». Chaque ouverture est auditée.
- **Notifications** : navigateur et téléphone. Dans un canal, on n'est prévenu que si on est mentionné ou si on nous répond. La **cloche** de Jini (`Shell.tsx`, `task-bell`) compte les **choses à faire**, pas les messages.
- **Annuaire** (route `directory` de `organisation/routes.py`) : nom, fonctions, pôle, photo. Ni e-mail, ni téléphone. Dans la messagerie, seules les initiales s'affichent.
- **Téléphone** : barre du bas avec « Messages ».

## 3. Les décisions, point par point

### Point 1 : un groupe sans nom obligatoire
- Le nom d'un groupe devient **facultatif** (`GroupIn.name` facultatif ; la colonne `name` est nullable, mais une contrainte l'exigeait pour un groupe : migration 0049).
- Sans nom, on affiche les prénoms des participants autres que soi : « Prisca, Yannick, Hortense », puis « et 2 autres » au-delà de trois. On peut le nommer plus tard.
- Dans `NewConversation.tsx`, le nom n'est plus exigé pour créer un groupe.

### Point 2 : ajouter quelqu'un à une conversation à deux
- Comme dans Teams, « Ajouter des personnes » depuis une conversation à deux **crée un nouveau groupe** : les deux personnes, plus les nouvelles. La conversation à deux reste intacte, car il n'y en a qu'une par paire.
- **Historique, décision du porteur : on a le choix.** Celui qui ajoute choisit, comme pour un groupe : « Sans l'historique » (**choisi par défaut**) ou « Avec l'historique de notre conversation ». Teams ne propose pas ce choix depuis une conversation à deux. Le porteur l'a voulu, avec ces garde-fous :
  - l'autre personne de la conversation à deux est prévenue, par une ligne visible de tous en tête du groupe : « Arnaud a partagé l'historique de sa conversation avec Prisca ». C'est aussi un élément de son fil d'activité ;
  - l'historique partagé est en **lecture seule** dans le groupe ; on ne répond pas dedans ;
  - la conversation à deux reste intacte et privée pour la suite : seul ce qui précède le partage est visible ;
  - le mécanisme (lien de lecture vers la conversation à deux bornée à la date du partage, sans copier le texte) est au choix de l'agent, dans `policies`, testé par tableaux de cas, et audité. Il doit respecter les bornes déjà en place (`hidden_until`, retraits, messages supprimés).

### Point 3 : mentionner tout le monde
- **@tous** dans un groupe : prévient tous les participants. Ouvert à tout participant.
- **@canal** dans un canal : prévient tous ceux qui peuvent lire le canal (pour un canal privé, seulement ses membres).
- **@équipe** dans un canal d'une équipe : prévient tous les membres de l'équipe qui peuvent lire ce canal. Dans un canal privé, @équipe n'existe pas, seul @canal existe.
- **Limites** :
  - dans **Toute l'entreprise** et dans les **équipes de pôle**, seuls les propriétaires (§ point 4) utilisent @canal et @équipe ;
  - dans une **équipe commune**, un réglage du propriétaire, « Qui peut écrire @équipe et @canal ? », offre deux choix : « tous les membres » (par défaut) ou « seulement les propriétaires ».
- Ces mentions passent par les mêmes règles que les mentions de personnes : `Mention`, notifications, réglages par canal (point 6), fil d'activité (point 9).
- Pour plus tard, pas maintenant : les étiquettes de Teams (@chauffeurs…).

### Point 4 : des équipes ouvertes à tous, avec des propriétaires
- **Toute personne interne** (fonction en cours ou fondateur) peut créer une équipe. Une personne seulement associée extérieure n'en crée pas.
- **Propriétaires** :
  - le créateur est propriétaire ;
  - un propriétaire nomme d'autres propriétaires parmi les membres, ou leur retire ce rôle ;
  - les propriétaires gèrent le nom, le logo, les membres, les propriétaires, les réglages, et la fermeture des canaux et de l'équipe.
- **Le dernier propriétaire ne peut pas quitter l'équipe** sans en nommer un autre.
- Si le dernier propriétaire **perd l'accès à la messagerie** (plus de fonction ni de qualité de fondateur, compte bloqué ou désactivé), le **Président** devient propriétaire automatiquement. Cette action est auditée, et faite par le worker ou à la prochaine lecture, au choix de l'agent.
- **Équipes de pôle et Toute l'entreprise** (créées par Jini) :
  - leurs membres restent automatiques et ne se changent pas à la main ;
  - propriétaires : le ou les responsables du pôle et la direction pour une équipe de pôle, la direction pour Toute l'entreprise. Ce sont des propriétaires **déduits**, sans enregistrement ;
  - on ne peut ni les fermer, ni les renommer, ni changer leurs membres.
- **Associé extérieur** :
  - il peut être **invité comme membre d'une équipe commune**, s'il a accès à la messagerie ;
  - il ne voit que les équipes où on l'a invité, jamais Toute l'entreprise ni les équipes de pôle ;
  - en privé, il ne peut toujours écrire qu'à la direction et aux fondateurs (`may_contact` inchangé) ;
  - il ne peut pas être propriétaire.

  La SPEC §6.L dit aujourd'hui qu'il « ne voit ni les équipes ni leurs canaux » : la phrase est à changer.
- Avec la décision de la PR #203 : une personne employée et associée extérieure qui perd ses fonctions garde seulement les équipes communes où elle avait été **invitée**. Elle perd les équipes de pôle et ses rôles de propriétaire, et le dernier rôle de propriétaire passe au Président.
- Règles dans `policies/messaging.py`, testées par tableaux de cas : création, membres, propriétaires, fermeture, réglages. Elles remplacent « la direction crée et gère les équipes communes ».

### Point 5 : les canaux privés
- Un canal est **ouvert** (lisible par tous les membres de l'équipe) ou **privé** (lisible seulement par ses membres). Le choix se fait à la création et ne change pas ensuite.
- **Création** : par défaut, tout membre de l'équipe peut créer un canal, ouvert ou privé. Le réglage du propriétaire d'équipe « Qui peut créer des canaux ? » offre deux choix : tous les membres, ou seulement les propriétaires. Dans les équipes de pôle, la règle actuelle reste : seuls les propriétaires (responsable de pôle, direction) créent des canaux.
- Le **créateur d'un canal privé en est propriétaire**. Il invite et retire des personnes, choisies **seulement parmi les membres de l'équipe**. Il peut nommer d'autres propriétaires du canal.
- **Les propriétaires de l'équipe voient le nom** des canaux privés, avec leur nombre de membres et leur propriétaire, dans les réglages. Ils peuvent les **fermer**, mais **ne lisent pas leurs messages** s'ils n'en sont pas membres.
- Si le dernier propriétaire d'un canal privé le quitte, ou quitte l'équipe : le membre le plus ancien du canal devient propriétaire. S'il n'en reste aucun, le canal se ferme.
- **Rien ne doit fuiter vers un non-membre** : ni le nom, ni l'existence, ni les non lus, ni les mentions, ni les notifications (SSE, NOTIFY, Web Push), ni la recherche, ni le fil d'activité, ni l'onglet Documents, ni le compteur du menu, ni « En commun » de la carte de profil. Ce sont les propriétaires d'équipe qui en voient le nom, et seulement dans les réglages. C'est le cœur de l'analyse des menaces de F2.
- Le canal « Général » d'une équipe n'est jamais privé et ne se ferme pas.
- **Retrait de l'équipe** : la personne perd aussi ses canaux privés. La règle de la PR #203 pour un groupe quitté s'applique de la même façon : 30 jours de relecture limitée à sa période de membre, et le signalement.
- **Transparence et conservation** : un message d'un canal privé se signale comme ailleurs, avec le même chiffrement et la même conservation.
- Le bandeau du canal privé rappelle que seuls ses membres le voient. Le rappel existant reste : les questions d'argent se traitent dans Dépenses et Capital.
- **Équipes de pôle, décision du porteur** : canaux privés **autorisés**, mais créés **seulement par les propriétaires**, c'est-à-dire le responsable du pôle et la direction. Raison : on n'a pas choisi d'être dans une équipe de pôle, et des canaux privés ouverts par n'importe qui y créeraient des petits groupes cachés. Pour parler à quelques-uns, chacun peut faire un groupe.

### Point 6 : logo, masquer un canal, notifications par canal, fermer
- **Logo d'une équipe** commune : choisi par un propriétaire. Il suit les règles de fichiers de `CLAUDE.md` :
  - PNG ou JPG, type réel vérifié, taille maximale ;
  - nom régénéré, métadonnées retirées ;
  - stockage privé, lien temporaire.

  Sans logo, on affiche l'initiale sur une couleur choisie dans une petite palette. Les équipes de pôle et Toute l'entreprise gardent l'initiale et une couleur fixe.
- **Masquer un canal pour soi** : le canal disparaît de **ma** liste (une ligne « 1 canal masqué » permet de le réafficher), sans rien changer pour les autres. Un canal masqué ne me notifie plus, sauf si on me mentionne personnellement.
- **Notifications par canal et par groupe**, trois choix :
  - tout ;
  - mentions et réponses seulement (par défaut pour un canal, ce qui est le fonctionnement actuel) ;
  - rien.

  La sourdine actuelle devient le choix « rien ».
- **Fermer, jamais supprimer** :
  - un propriétaire ferme un canal (sauf Général) ou une équipe commune ;
  - le canal ou l'équipe passe en **lecture seule**, reste conservé et lisible par ses membres, et apparaît sous le filtre « Équipes fermées » ;
  - un propriétaire peut le rouvrir ;
  - ces actions sont auditées, sans aucun DELETE.

### Point 7 : trois façons d'afficher la messagerie
- **Plein écran** :
  - le menu de Jini se réduit à une colonne d'icônes : Accueil, Messagerie, puis les modules selon les droits, avec leurs compteurs, et Mon compte ;
  - un bouton **« Quitter »** remet le menu normal ;
  - un clic sur une icône ouvre le module.
- **Panneau** :
  - la messagerie s'ouvre à droite, pendant qu'on navigue dans Jini à gauche ;
  - sa largeur est réglable ;
  - une flèche ramène à la liste, et trois boutons passent en plein écran, en fenêtre, ou ferment ;
  - fermé, il reste l'icône avec le compteur.
- **Fenêtre à part** :
  - la messagerie s'ouvre dans sa propre fenêtre du navigateur, avec la même origine et la même session, sans authentification de plus ;
  - une carte (dépense, document) cliquée dans cette fenêtre s'ouvre dans la fenêtre principale de Jini, ou en ouvre une si elle est fermée ;
  - le bouton **« Remettre dans Jini »** ferme la fenêtre et remet la messagerie dans Jini.
- Un sélecteur **Plein écran / Panneau / Fenêtre** reste visible en haut de la messagerie. Jini **retient le choix** de la personne. Une préférence locale à l'appareil suffit : elle n'est pas personnelle au sens du registre.
- **Téléphone** : un seul affichage, l'actuel, avec la barre du bas. **Petit écran d'ordinateur** : si la place manque, le panneau passe en plein écran.
- **Sécurité** :
  - la CSP reste stricte ;
  - entre fenêtres, seulement la même origine (vérifier l'origine des messages, `noopener` pour les liens externes) ;
  - rien de plus dans l'URL.

  Vérifier aussi dans la fenêtre installée (PWA), que la PR #203 a commencé à traiter.
- C'est de l'interface seulement (F1).

### Point 8 : la recherche
- Une seule barre, « Chercher une personne, une discussion, un message », avec trois parties :
  - **Personnes**, avec le bouton « Écrire » seulement si `may_contact` le permet ;
  - **Discussions** : noms des groupes et des canaux, groupes sans nom par leurs prénoms ;
  - **Messages** : la recherche actuelle.
- Filtres : Tout, Non lus, Mentions, Groupes, Canaux.
- Mêmes bornes que les lectures : `hidden_until`, canaux privés, conversations quittées, accès retirés.

### Point 9 : le fil d'activité
- Un troisième onglet dans la messagerie : **Discussions, Équipes, Activité**, avec un compteur.
- Les événements :
  - on m'a mentionné ;
  - @tous, @canal ou @équipe là où je suis ;
  - on a répondu à mon message ou dans un fil que je suis ;
  - on a réagi à mon message ;
  - on m'a ajouté à un groupe, une équipe ou un canal ;
  - un message a été épinglé ou marqué important dans une conversation où je suis.
- Filtres : Tout, Non lus, Mentions, Réponses, Réactions. Un bouton « Tout marquer comme lu ». Un clic ouvre le message, surligné.
- **Le fil se déduit** des tables existantes (mentions, réponses, réactions, entrées dans une conversation, épinglages), comme le suivi d'un fil dans l'ADR-0053. Il ne crée pas un nouveau journal de données personnelles : seul un repère « lu jusqu'à » par personne s'enregistre. Il est **relu avec les droits à chaque lecture** : un élément d'une conversation que je ne peux plus lire disparaît. La présence n'y figure jamais.
- **Séparé de la cloche** de Jini : la cloche reste « ce que j'ai à faire », l'Activité est « ce qui s'est passé dans la messagerie ».
- **Période, décision du porteur : 30 jours.** Au-delà, rien n'apparaît dans le fil, mais les messages restent dans leurs conversations. Si un enregistrement propre s'avère nécessaire, il est effacé après 30 jours, et cette durée est notée dans `docs/REGISTRE_TRAITEMENTS.md`.

### Point 10 : la carte de profil et les photos
- Un clic sur un nom ou une photo, partout dans la messagerie, ouvre une carte avec :
  - la photo, le nom, et si la personne est en ligne (présence actuelle, sans historique) ;
  - son statut ;
  - ses fonctions et son pôle ;
  - son responsable, d'après l'organigramme ;
  - « En commun » : les équipes et les groupes que **les deux personnes** peuvent lire ;
  - les boutons **Envoyer un message** (seulement si `may_contact` le permet) et **Annuaire**.
- **La carte ne montre rien de plus que l'annuaire** : ni e-mail, ni téléphone, ni salaire, ni contrat. Sa réponse est filtrée par un `response_model` explicite.
- Les **photos** de « Mon compte » (déjà possibles, `PhotoForm`) remplacent les initiales partout dans la messagerie. Les initiales restent quand il n'y a pas de photo. Dans la messagerie, un lien « Ajouter ma photo » mène à « Mon compte » pour qui n'en a pas encore.

### Point 11 : l'onglet Documents partout
- **Partout** (canaux, groupes, conversations à deux), trois onglets : **Discussion, Documents, Épinglés**.
  - **Documents** liste les fichiers envoyés dans la conversation, sous le titre « Envoyés ici » : nom, auteur, date, type, taille, et un lien **« Voir dans la discussion »**. Recherche par nom, filtre par type.
  - **Épinglés** liste les messages épinglés, qui existent déjà.
- **Canaux de pôle, en plus** :
  - les onglets **Budget** et **À valider**, selon les droits, inchangés ;
  - dans l'onglet Documents, une deuxième partie **« Coffre-fort du pôle »**, visible seulement avec l'accès au coffre-fort. C'est l'ancien onglet `documents` de `tabs.py`, renommé pour éviter la confusion.
- **Un fichier est visible exactement comme son message** :
  - pas d'historique partagé, pas de fichier d'avant ;
  - une personne qui a quitté la conversation ne le voit plus que pendant sa période de relecture ;
  - le fichier d'un message supprimé par son auteur disparaît de l'onglet tout de suite, et suit la règle de l'ADR-0053 pour un message supprimé.

### Point 12 : télécharger une image
- Un bouton **« Télécharger »** sur les images, dans la discussion et dans l'onglet Documents. Il passe par les mêmes contrôles et le même journal qu'aujourd'hui.

### Point 13 : remplacé par le point 17
La présentation en **publications** (un cadre par message, une case « Répondre à ce message » ouverte sous chacun) a été construite à l'étape F. Le porteur l'a trouvée lourde le 23/12/2026 : elle est remplacée par le point 17.

### Point 14 : des sondages plus lisibles (ajouté le 23/12/2026)
Retour du porteur : sur l'écran actuel, les barres vides, les résultats et le nom des votants se mélangent. Décision (images 17 à 19) :
- **Les résultats sont toujours visibles, avec les pourcentages**, même avant de voter.
- **Chaque réponse est une ligne cliquable**, avec un rond à cocher. Son score remplit le **fond de la ligne** (plus de barre séparée), avec le nombre de votes, le pourcentage et les petites photos des votants. Le nom des votants n'est plus écrit entre les réponses.
- **Avant mon vote**, les fonds sont gris, avec l'aide « Choisissez une réponse. Vous pourrez la changer. ».
- **Après mon vote**, ma réponse passe en vert et s'encadre, et une phrase la rappelle : « Vous avez choisi “Vendredi midi” ». On peut changer son vote tant que le sondage est ouvert, ou le **retirer** en touchant de nouveau son choix ; la barre bouge tout de suite, sans attendre le serveur (ajouté par le porteur le 23/12/2026).
- **En-tête** : « Sondage · un seul choix », puis la question en gras.
- **En bas** : « 4 personnes ont voté sur 9 » et « Voir qui a voté ». « Sur 9 » compte les lecteurs actuels de la conversation, et seules des personnes qui peuvent la lire apparaissent.
- **Sondage fermé** : l'étiquette « Fermé le … à … », et la réponse en tête marquée d'une coche.
- Le rappel « Simple avis : ce sondage ne vaut ni vote, ni décision » reste.

### Point 15 : une mise en forme qu'on comprend (ajouté le 23/12/2026)
Retour du porteur : les boutons « G », « I » et liste ne sont pas compris, et « Gras » insère des astérisques (`**texte**`, `*texte*` pour l'italique) dans la zone d'écriture (`Composer.tsx`, `wrap`). Ce n'est pas naturel. Décision (image 21) :
- **La zone d'écriture affiche directement le texte mis en forme**, comme dans Word ou Teams : le gras en gras, l'italique penché, la liste avec ses puces, la citation en retrait. Aucune astérisque visible.
- **Un bouton « Aa »** (infobulle « Mise en forme ») fait apparaître la barre **Gras, Italique, Liste, Citation**. Chaque bouton porte son nom en toutes lettres, et l'état actif se voit. Le bouton de citation actuel rejoint cette barre.
- On sélectionne du texte puis on clique, ou on clique puis on écrit. Les raccourcis Ctrl+B et Ctrl+I (Cmd sur Mac) fonctionnent.
- **Le format stocké et envoyé ne change pas** (le même balisage restreint qu'aujourd'hui) : le serveur, le chiffrement et l'affichage des messages restent identiques.
- **Sécurité** : un coller ne garde que le texte brut, sans HTML ni styles. Pas de bibliothèque d'éditeur lourde sans justification (CLAUDE.md, sécurité 12) : quelques lignes avec un champ `contenteditable` strict valent mieux. Tester le coller, l'annulation (Ctrl+Z), les mentions @ dans ce champ, le clavier seul, le lecteur d'écran et le téléphone.

### Point 16 : une zone d'écriture plus claire, avec la priorité en toutes lettres (ajouté le 23/12/2026)
Retour du porteur : l'icône ⚠ (priorité, qui passe à chaque clic de normal à important puis urgent) et l'icône à traits (sondage) ne sont pas parlantes. Décision (images 20, 22, 23 et 24) :
- **La barre du bas** : joindre un fichier, @ (mentionner), **Aa** (mise en forme), **+**, puis un bouton de priorité **écrit** : « ! Normal ▾ ». Le bouton Envoyer reste à droite.
- **Le « + »** ouvre un menu avec **Sondage** (« Poser une question avec plusieurs réponses ») et **Envoyer plus tard** (« Choisir le jour et l'heure d'envoi »). Il remplace l'icône de sondage et l'horloge d'envoi programmé. D'autres actions pourront s'y ajouter plus tard.
- **Le bouton de priorité** ouvre un menu de trois choix, chacun expliqué en une ligne : **Normal** (« Le message habituel »), **Important** (orange, « Marqué en orange pour qu'on le remarque »), **Urgent** (rouge, « Marqué en rouge, à lire tout de suite »). On écrit « Normal », sans E, comme « Important » et « Urgent », car il s'agit du message. Si « Urgent » fait plus que marquer en rouge dans le code actuel, l'explication le dit.
- **Une priorité choisie se voit avant l'envoi** : le bouton prend la couleur, et un bandeau en haut de la zone dit « Ce message sera marqué Important », avec « Retirer ».
- Chaque bouton a son nom pour le lecteur d'écran et une infobulle.

### Point 17 : des canaux mixtes, discussion et sujets (ajouté et validé le 23/12/2026)
Retour du porteur : la présentation en publications construite à l'étape F (une case « Répondre à ce message » ouverte sous chaque message) est lourde. Après comparaison de trois pistes (publications comme Teams, discussion comme le Teams actuel, choix par canal), le porteur a choisi une **présentation mixte**, qui garde les avantages des deux (images 06 et 25). Elle est la même dans tous les canaux, sans réglage.

**La discussion, comme dans un groupe**
- On écrit en bas. Les messages courants sont de simples lignes, sans cadre, dans l'ordre du temps, avec des repères de jour (« Lundi », « Aujourd'hui »).
- **Aucune case de réponse ouverte en permanence.**
- **Répondre à un message précis** : au survol (appui long sur téléphone), une petite barre apparaît avec les réactions rapides, **« Répondre »** et « … ». « Répondre » ouvre une case sous ce message seulement.
- Les réponses se **déplient sur place**, en retrait, avec la case « Répondre à … » ; « Masquer » les replie. Pas de deuxième colonne. Elles restent dépliées pendant la visite, pas d'une fois sur l'autre.

**Les sujets avec titre, pour ce qui compte**
- Dans la zone d'écriture, un bouton **« Ajouter un titre »** ouvre un champ « Titre du sujet » ; le bouton Envoyer devient **« Publier »** (image 25). Le titre est facultatif et court (proposition : 120 caractères au plus).
- Un message avec titre s'affiche comme une **carte** : barre de couleur à gauche, titre en gras, texte, puis ses réponses. Il reste à sa place dans l'ordre du temps.
- Tout membre qui peut écrire dans un canal peut y publier un sujet avec titre. Les groupes et les conversations à deux ne changent pas.

**Ne rien rater**
- **Aperçu des réponses repliées**, sous tout message qui en a : « 5 réponses · 1 nouvelle », les photos de ceux qui ont répondu, et la dernière réponse (« Hortense : Des flyers aux péages ? »). Un clic déplie.
- **Ligne de rappel dans le fil** : quand quelqu'un répond à un message, une ligne discrète apparaît à l'heure de la réponse, là où on lit : « Hortense a répondu dans *Objectif d'inscriptions* : Des flyers aux péages ? ». Pour un message sans titre, on cite son début. Un clic mène à la réponse. Plusieurs réponses au même message dans la même heure sont **regroupées** en une seule ligne (« 3 nouvelles réponses dans … »), pour ne pas encombrer.
- **Bandeau « Sujets en cours »** en haut du canal : les sujets avec titre qui ont eu une activité dans les **30 derniers jours**, en pastilles, avec le nombre de réponses non lues ; un clic mène au sujet. « Tous les sujets » ouvre la liste complète, avec une recherche.

**Ce qui ne change pas**
- Les réponses restent des **fils** au sens de l'ADR-0053 : aucune règle de lecture propre, suivi déduit. Le titre, le bandeau et la ligne de rappel suivent exactement les droits de lecture du canal (canal privé, historique non partagé, conversations quittées).
- Le fil d'activité et les notifications restent identiques. Le titre d'un sujet y apparaît quand il existe.
- La réponse citée reste possible.

**Côté technique**
- Le **titre** est une nouvelle donnée du message : migration non destructive, compatible avec la version précédente du code, **chiffré** comme le texte, compris dans les versions d'un message modifié, dans la recherche et dans la conservation actuelle.
- La ligne de rappel et le bandeau se **calculent** à partir des messages existants ; ils ne créent pas de nouvelle table de données personnelles.
- La zone d'écriture des images 06 et 25 applique le point 16 ; le bouton « Ajouter un titre » s'y ajoute entre « Aa » et « + ».
- Mettre à jour la SPEC §6.L, l'ADR-0054 et le `GLOSSARY.md` (« sujet » : `topic`) là où ils décrivent la présentation en publications ; `docs/REGISTRE_TRAITEMENTS.md` pour le titre.

## 4. Découpage en tickets

| Ticket | Contenu | Remarque |
|---|---|---|
| **F0**, petites corrections | Points 1, 2 et 12 | |
| **F1**, les affichages | Point 7 | Interface seulement |
| **F2**, les équipes | Points 4, 5, 6 et 3 | Règles d'accès, migrations, logo : le gros du risque |
| **F3**, le confort | Points 8, 9, 10, 11 et 13 | |
| **F4**, sondages et zone d'écriture (#218) | Points 14, 15 et 16 | Ajoutés le 23/12/2026 |
| **F5**, canaux mixtes (#222) | Point 17 | Séparé de F4 à la demande du porteur, F4 étant déjà faite |

Puis le **nouveau contrôle de sécurité par un agent distinct** sur toute la messagerie (étapes A à F et corrections de la PR #203), et le staging.

Chaque ticket suit la « Définition de terminé » de `CLAUDE.md`. En particulier :
- **Analyse des menaces** dans la PR. Pour F2 surtout : canaux privés, propriétaires, propriétaire automatique, associé extérieur invité, fuites par SSE, NOTIFY, Web Push, recherche, activité et compteurs.
- **Toutes les règles dans `policies`**, testées par tableaux de cas, avec les permissions, le périmètre (IDOR) et l'accès non authentifié.
- **Migrations** non destructives, compatibles avec la version précédente du code, et testées dans les deux sens. Retrait de droits UPDATE et DELETE pour toute table en ajout seul.
- **Actions sensibles auditées** : changement de propriétaire, propriétaire automatique, fermeture et réouverture, membres ajoutés ou retirés, création d'un canal privé, logo.
- **`docs/REGISTRE_TRAITEMENTS.md`** mis à jour dans la même PR : appartenances, propriétaires, réglages de notification, repère d'activité, logo.
- **Guide utilisateur** (`jini.guide`), filtré par permission.
- **Tests Playwright** des parcours suivants :
  - créer une équipe ;
  - créer un canal privé et vérifier qu'un non-membre n'en voit rien ;
  - @canal ;
  - passer en plein écran, en panneau, puis en fenêtre ;
  - chercher une personne et lui écrire ;
  - ouvrir un élément d'activité ;
  - répondre à un message dans un canal (bouton « Répondre », réponses dépliées sur place), publier un sujet avec titre, suivre la ligne de rappel et le bandeau « Sujets en cours » (point 17).
- **Jeu de démonstration** (`demo-seed`) complété : une équipe commune avec deux propriétaires, un logo et une associée extérieure invitée, un canal privé, un groupe sans nom, des éléments d'activité.

## 5. Réponses du porteur (22/12/2026, 23 h 31)

1. **Point 2** : on a le choix, « sans l'historique » par défaut, avec les garde-fous du point 2.
2. **Point 5** : canaux privés autorisés dans les équipes de pôle, créés seulement par les propriétaires (responsable du pôle, direction).
3. **Point 9** : le fil d'activité remonte sur 30 jours.
4. **Mise en page** : menu sous sa propre photo (statut, enregistrés, à venir, conversations quittées, réglages) ; icône des signalements à part, pour qui les traite.

## 6. Animations

Le porteur veut une messagerie, et plus largement un Jini, un peu plus vivants, **sans abus et sans perte de lisibilité ni de confort**. La demande générale pour tout Jini fait l'objet d'un ticket à part (issue #205, « Animations discrètes dans tout Jini »). Dans la messagerie, chaque ticket F applique ces règles aux moments suivants :
- un nouveau message qui arrive glisse doucement en place ; la liste ne saute pas ;
- une réaction ajoutée grossit brièvement ; un message épinglé ou envoyé le confirme d'un court retour visuel ;
- le panneau, le passage en plein écran et le dépliage des réponses sous un message se font par une transition courte qui montre d'où vient le contenu ;
- le compteur de non lus change sans clignoter ;
- « … est en train d'écrire » : trois points animés, discrets, dans la discussion et dans la liste ;
  jamais dans un canal (porteur, 23/12/2026).

Jamais d'animation en boucle hors de ce dernier cas, jamais d'animation qui retarde une action, et tout est coupé avec `prefers-reduced-motion`.

Noter chaque étape dans l'issue #83, comme d'habitude.
