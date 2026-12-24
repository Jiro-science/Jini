# ADR-0054 : messagerie, équipes ouvertes à tous, canaux privés et affichages

- Statut : accepté par le porteur (22 décembre 2026, `docs/agents/MESSAGERIE-F.md`) ; prend effet à la fusion de sa PR
- Complète : ADR-0053, SPEC §6.L, tickets #207 à #210 (étape F de #185)
- Modifie : ADR-0053 (« la direction crée et gère les équipes communes » ; « un associé extérieur ne voit ni les équipes ni leurs canaux »)

## Contexte

Après les étapes A à E, le porteur a comparé la messagerie à Teams. Il manquait de la souplesse
(équipes, canaux privés, groupe sans nom) et de la place à l'écran.

## Décisions du porteur

| Sujet | Décision |
|---|---|
| Groupe | Le nom est facultatif : sans nom, on voit les prénoms des autres participants. |
| Ajouter à une conversation à deux | Un nouveau groupe naît, la conversation à deux ne change pas. **Sans l'historique** par défaut, ou avec : lecture seule, jusqu'à l'instant du partage, annoncé à tous en tête du groupe, audité. |
| Équipes communes | **Toute personne interne en crée une** et en devient propriétaire. Les propriétaires gèrent nom, logo, membres, propriétaires, réglages et fermeture. Le dernier ne part pas sans successeur ; s'il perd l'accès à la messagerie, le **Président** devient propriétaire. |
| Équipes de pôle, Toute l'entreprise | Membres automatiques, ni fermées ni renommées. Propriétaires **déduits** : responsable du pôle et direction ; direction pour Toute l'entreprise. |
| Associé seulement extérieur | **Invité** dans une équipe commune, il en est membre, jamais propriétaire. Il ne voit aucune autre équipe. En privé, rien ne change. |
| Canaux privés | Lisibles de leurs seuls membres, choisis dans l'équipe. Les propriétaires de l'équipe en voient le nom dans les réglages et peuvent les fermer, **sans en lire les messages**. Ouvert ou privé se choisit à la création, sans retour. Dans une équipe de pôle, seuls ses propriétaires en créent. |
| Fermer, jamais supprimer | Un canal (sauf « Général ») ou une équipe commune passe en lecture seule, et peut rouvrir. |
| Mentions de tous | @tous dans un groupe ; @canal et @équipe dans un canal. Réservées aux propriétaires dans Toute l'entreprise et les équipes de pôle ; réglables dans une équipe commune. |
| Notifications | Par conversation : tout, mentions et réponses, ou rien. Un canal se masque pour soi. |
| Activité | Un fil sur **30 jours**, déduit, séparé de la cloche de Jini. |
| Canaux mixtes | Une discussion, et des **sujets avec titre** en carte. Les réponses restent sous leur message, repliées. Remplace les publications de l'étape F3 (porteur, 23/12/2026). **Remplacé par les canaux simples de l'ADR-0060.** |
| Affichages | Plein écran, panneau ou fenêtre à part ; le choix reste sur l'appareil. |

## Choix faits à l'étape F0 (#207)

- **Le partage est un lien borné, pas une copie** : le groupe garde la conversation d'origine et le
  numéro du dernier message partagé (`shared_from`, `shared_until`). Rien n'est dupliqué : un message
  supprimé disparaît aussi du partage.
- La borne se prend **sous le verrou de la conversation** : un message en cours d'envoi est avant ou
  après, jamais à moitié. Le rôle applicatif ne peut pas la modifier ensuite.
- On lit le texte **de l'instant du partage** : une correction faite ensuite entre les deux personnes
  n'y apparaît pas. Son ancien texte étant effacé après 30 jours, le message se montre alors
  « corrigé », sans texte.
- Une seule règle ouvre cet historique (`may_read_shared`) : être dans le groupe et en avoir tout
  l'historique. Quitter le groupe le ferme, sans les 30 jours de relecture, qui portent sur le groupe.
- Seules la page de lecture et l'ouverture d'un fichier connaissent ces messages : ni réponse, ni
  réaction, ni transfert, ni recherche, ni signalement par le groupe (les deux personnes d'origine
  gardent le leur).
- C'est **l'exception écrite à RG-39** : l'une des deux personnes décide, l'autre en est prévenue, son
  accord n'est pas demandé. La notice d'information le dit.
- Télécharger une image passe par la route existante, avec les mêmes contrôles.

## Choix faits à l'étape F1 (#208)

- **Interface seulement** : aucune route, aucune donnée de plus. Le choix et la largeur du panneau
  restent dans le navigateur ; la conversation ouverte dans le panneau aussi, pour l'onglet.
- La fenêtre à part a sa propre adresse, `/messagerie/fenetre` ; la conversation reste dans l'ancre,
  que le navigateur n'envoie pas au serveur.
- **Entre fenêtres, aucun message n'est échangé** : la fenêtre à part agit sur celle qui l'a ouverte,
  ce que le navigateur refuse à toute autre origine. Une fiche s'ouvre dans la fenêtre principale par
  son nom, rouverte au besoin. La CSP ne change pas.
- En dessous de 1200 pixels, le panneau laisse la place au plein écran.

## Choix faits à l'étape F2 (#209)

- **Un canal privé a sa propre nature en base** (`private`), que l'ancienne version du code ne connaît
  pas : relancée, elle le refuse au lieu de l'ouvrir. On le lit si l'on en est membre **et** membre de
  l'équipe ; quitter l'équipe le ferme aussitôt.
- La direction n'est propriétaire d'une équipe de pôle que si elle en est membre (RG-39). Pour Toute
  l'entreprise, la direction comprend les responsables de pôle ; cette équipe n'a que son canal Général.
- Un associé seulement extérieur ne crée pas de canal et n'est propriétaire ni d'une équipe, ni d'un
  canal privé. Si le dernier propriétaire d'un canal privé s'en va, le plus ancien membre interne le
  devient ; sans membre interne, le canal se ferme.
- Un compte bloqué garde sa place, sans effet. Sans Président en fonction, une équipe commune sans
  propriétaire attend le prochain.
- Un canal montre tout son historique à qui y entre, et ne change pas de nom. Un message de canal privé
  ne se transfère pas ailleurs.
- Le logo est réencodé en JPEG par le navigateur, sans ses métadonnées, et servi aux seuls membres.
- Seuls les canaux se masquent. Un canal masqué prévient encore d'une mention personnelle.
- @canal dans un fil prévient, mais n'abonne pas au fil. `notify` remplace la sourdine, encore écrite
  pour la version précédente du code.

## Choix faits à l'étape F3 (#210)

- **Le fil d'activité ne stocke rien** : il se déduit à la lecture, avec les droits d'aujourd'hui. Perdre
  l'accès à une conversation retire ses éléments. Seuls s'ajoutent la date d'une réaction (les anciennes,
  sans date, n'y sont pas) et le repère « tout lu ».
- Un message n'y apparaît qu'une fois, pour sa raison la plus forte. Lu dans sa conversation, il est lu
  dans l'Activité ; arrivées, réactions et épinglages attendent « Tout marquer comme lu ».
- « Discussions » ne montre pas les canaux vides, masqués ou fermés ; la recherche les trouve.
- Un canal se présente en publications : les trois dernières réponses arrivent avec la page, les autres
  à la demande. L'ancienne vue séparée du fil disparaît, ses adresses ouvrent la publication.
  **Présentation remplacée à l'étape F5.**
- La recherche de personnes se fait dans l'annuaire déjà reçu, sans nouvelle route.

## Précisions après le contrôle de sécurité (23/12/2026)

- **Historique partagé** : seules les deux personnes d'origine peuvent ajouter quelqu'un avec cet
  historique (RG-39). Un autre membre du groupe ajoute sans lui.
- **Sortie d'un canal privé** : elle suit l'appartenance réelle à l'équipe, même pour un compte bloqué
  ou sans rôle. Un compte seulement bloqué garde sa place.
- **Bornes techniques** : 20 équipes et 100 canaux créés par personne sur 30 jours, fermés compris,
  parce qu'ils ne se suppriment pas.
- Rapport : `docs/security/2026-12-23-audit-messagerie-etape-f.md`.

## Choix faits à l'étape F4 (#218, 23/12/2026)

- **Champ de saisie sans bibliothèque** : un `contenteditable` que le navigateur gère (curseur, Ctrl+Z,
  clavier du téléphone). Il n'y entre que du texte brut ; à l'envoi, seul le balisage connu en ressort.
  Il repose sur `document.execCommand`, ancien mais seul à garder l'annulation.
- **Citation** : une ligne qui commence par « > ». Le serveur et le format stocké ne changent pas ; seul
  l'affichage reconnaît cette ligne. Un ancien message qui commençait ainsi s'affiche en citation.
- **Sondage** : la réponse d'une personne qui ne lit plus la conversation n'est ni montrée ni comptée,
  même après la fermeture. Elle reste en base. À égalité, toutes les réponses en tête sont marquées.
- Entrée envoie, Maj+Entrée va à la ligne, y compris dans une liste (au choix de la personne depuis
  #228, ci-dessous). Une ligne vide termine la liste ou
  la citation.

## Choix faits à l'étape F5 (#222, 23/12/2026)

> Présentation remplacée par l'ADR-0060 (24/12/2026).

- **Un sujet est un message avec un titre**, pas un nouvel objet : ses réponses restent un fil au sens de
  l'ADR-0053, sans règle de lecture propre.
- **Titre** : chiffré comme le texte et lié à son message, gardé dans les versions, montré avec un
  signalement. La base l'efface avec le texte, même si l'ancien code tourne encore (migration 0053). Un
  titre ne remplace pas le texte ou le fichier.
- Le titre se corrige avec le message ; vidé, le message redevient simple. Transféré hors d'un canal, il
  devient la première ligne du texte. Un sujet ne se prévoit pas pour plus tard.
- **Ligne de rappel** : calculée par message et par heure pleine, placée à la dernière réponse du groupe.
  Une réponse supprimée n'y compte plus.
- **« Nouvelles » et réponses non lues** : pour qui suit le fil (auteur, participant ou personne
  mentionnée), comme avant. Les autres voient le nombre de réponses et la ligne de rappel.
- **Bornes** : 20 sujets dans le bandeau ; 500 dans la liste, la recherche trouvant les plus anciens.

## Conséquences

- La règle de lecture des canaux change à l'étape F2 : un **nouveau contrôle de sécurité par un agent
  distinct** suit l'étape F3, avant le staging. Il relit aussi les dernières corrections de la PR #203.
- Le registre des traitements se complète à chaque étape.

## Préférences et couleurs (#228, porteur, 23/12/2026)

- **Préférences dans le compte**, pour suivre la personne sur tous ses appareils : des colonnes de plus
  dans `messaging_preferences`, qui a déjà une ligne par personne (« Vu », statut), plutôt qu'une seconde
  table (migration 0056). Chacun ne lit et ne change que les siennes.
- **Entrée s'adapte à l'appareil** : le choix ne vaut qu'avec un vrai pointeur (ordinateur). Au
  téléphone, elle va toujours à la ligne et le bouton envoie.
- **Sept couleurs d'équipe** (migration 0055). Annuler la migration remet au vert les équipes orange ou
  bleu-vert.
- **« Tout marquer comme lu »** : pour soi seulement ; pas de raccourci Maj+Échap, pris par Chrome.
