# ADR-0053 : messagerie interne, construite dans Jini

- Statut : accepté par le porteur en séance (22 décembre 2026) ; prend effet à la fusion de sa PR
- Complète : SPEC §6.L, ticket #185
- Modifie : ADR-0021 (la messagerie passe avant la première mise en service réelle)

## Contexte

Le porteur veut une messagerie d'équipe du type Teams dans Jini. WhatsApp ne convient pas au
travail : écrire à plusieurs personnes et passer d'une conversation à l'autre y est pénible, ce
n'est pas professionnel, et un seul outil pour tout facilite la vie de l'entreprise.

## Décisions du porteur

| Sujet | Décision |
|---|---|
| But | Remplacer WhatsApp pour le travail, en suivant les usages de Teams. |
| Construire ou intégrer | **Construire dans Jini**, comme un module de l'API existante. |
| Qui | Toute personne qui a un compte et des droits dans Jini. Une personne **seulement associée extérieure** n'écrit qu'à la direction et aux fondateurs, et dans les groupes où on l'ajoute ; elle ne voit ni les équipes ni leurs canaux. |
| Cumul | **Associé extérieur et employé : les deux comptent.** Les droits s'additionnent (RG-01). S'il perd sa fonction, il redevient seulement associé extérieur : il sort des équipes et ne crée plus de groupe. Un tableau de cas le vérifiera. |
| Conversations | Messages privés, groupes, **équipes avec canaux**. Chaque pôle est une équipe avec un canal « Général », ses membres y entrent automatiquement ; un canal général réunit toute l'entreprise, sauf les personnes seulement associées extérieures. |
| Création | Un groupe : tout le monde, sauf les personnes seulement associées extérieures (usage de Teams). Un canal : le responsable du pôle. Une équipe commune à plusieurs pôles : la direction. |
| Historique | Un nouveau membre voit tout l'historique d'un canal ; dans un groupe, la personne qui l'ajoute choisit. |
| Contenu | Texte mis en forme (gras, italique, listes, liens), images avec aperçu et fichiers (règles de SPEC §4.7), mentions, recherche, messages non lus, réactions, réponse à un message précis (citation), message épinglé, cartes d'objets Jini. Vocaux plus tard. |
| Ranger ses conversations | Mettre en sourdine, épingler en haut, marquer comme non lue. |
| « … est en train d'écrire » | Oui ; jamais enregistré. À deux ou en groupe seulement, pas dans les canaux (porteur, 23/12/2026). |
| Aperçu des liens | **Non pour l'instant** : le serveur irait lire des adresses envoyées par les utilisateurs (risque de faille SSRF). |
| Carte d'un objet | Une dépense, un document ou un objectif se partage par une carte. Elle **ne donne aucun droit** : le détail n'apparaît qu'à qui le voit déjà. |
| Confidentialité | Une conversation privée ou de groupe n'est lisible que de ses participants ; ni le Président ni l'administrateur technique n'y ont accès dans Jini. |
| Chiffrement | Le texte des messages est **chiffré dans la base**, avec une clé gardée hors de la base. Pas de chiffrement de bout en bout. |
| Modifier, supprimer | L'auteur corrige son message (mention « modifié ») ou le supprime : caché tout de suite (mention « message supprimé »), contenu **réellement effacé après 30 jours**. |
| Conservation | Comme Teams : messages gardés **sans limite par défaut** ; durée réglable plus tard par le Président. |
| Notifications | Sur le téléphone et l'ordinateur : nom de l'expéditeur et début du message, sauf conversation en sourdine. Les mails restent sans texte. |
| « Vu » et « En ligne » | Oui ; chacun peut désactiver « Vu » ; « En ligne » n'a **aucun historique**, pour ne pas servir à surveiller les employés. |
| Signaler un message | Un participant peut signaler un message (harcèlement, menace) : ce message et les quelques messages autour sont transmis au **Président**, ou à un **fondateur** si le Président est concerné. |
| Téléphone | Site installable sur l'écran d'accueil d'abord, application mobile ensuite, sur la même API. |
| Appels et calendrier | **Une autre version.** Le module est conçu pour les recevoir. |
| Ordre | Zitadel 4.23.1 et #180, puis les étapes A à E de la messagerie, son contrôle de sécurité, puis le staging (#26). Python 3.15 attend. |

## Étapes de cette version

Une PR par étape, chacune testée et utilisable seule.

| Étape | Contenu | Ticket |
|---|---|---|
| **A, le cœur** | Messages privés, groupes, canaux, fichiers, mentions, recherche, non lus, « Vu », « En ligne » ; réactions, citation, mise en forme, message épinglé, sourdine, conversation épinglée ou non lue, « est en train d'écrire ». Aussi ce que l'usage réel exige dès le départ : chiffrement, correction et suppression, notifications, signalement. | #191 |
| **B, le confort** | Statut personnalisé (« Absent jusqu'au… »), transférer, enregistrer un message, important ou urgent ; **cartes** d'une dépense, d'un document ou d'un objectif | #192 |
| **C, l'organisation** | Fils de discussion dans les canaux, sondage rapide | #193 |
| **D, l'avantage Jini** | Onglets Jini dans le canal d'un pôle (budget, dépenses à valider, documents), visibles seulement par qui y a déjà droit | #194 |
| **E, le temps** | Envoyer plus tard et « me le rappeler », par le worker existant | #195 |

Le **contrôle de sécurité** de la messagerie se fait à la fin de l'étape E. Si le calendrier glisse,
Jini peut être mis en service après n'importe quelle étape ; le contrôle se fait alors **avant**
cette mise en service, sur les étapes livrées (SPEC §10.6).

## Outils écartés

Comparaison des coûts et de la personnalisation faite par le porteur (22 décembre 2026) :

| Outil | Raison |
|---|---|
| **Mattermost** | Gratuit limité : 10 000 messages affichés (« Entry »), ou pas de connexion Zitadel (« Team Edition », depuis la v11) ; sinon environ 10 $ par personne et par mois. L'afficher dans une page de Jini est bloqué par défaut et non pris en charge ; garder son seul moteur laisserait l'interface, les droits et les comptes à construire. |
| **Zulip** | Notifications sur téléphone gratuites jusqu'à 10 personnes seulement ; apparence non personnalisable. |
| **Element** | Version gratuite non prévue pour une entreprise ; prix sur devis. |

**Aucun ne connaît les pôles, les droits ni les cartes de Jini** : tout serait tenu en double, avec un
second outil à sécuriser et à mettre à jour.

Contrepartie assumée : Jini construit et entretient sa propre messagerie, plus simple que Teams.

## Conception [RECOMMANDÉ]

- **La conversation est le centre.** Privé, groupe et canal sont une même table, avec un type. Un
  appel ou une réunion s'y rattachera plus tard, avec les mêmes membres et les mêmes droits.
- **Un message a un type** (`text`, `file`, `card`). `voice`, `call` et `event` s'ajouteront sans
  refaire l'existant ; ils ne sont pas créés maintenant.
- **Les règles d'accès vivent dans `policies`** (qui écrit à qui, qui crée, qui ajoute, qui lit),
  testées par tableaux de cas. Toute lecture vérifie l'appartenance à la conversation.
- **Temps réel sans service de plus** : l'API pousse les nouveautés au navigateur, PostgreSQL
  (`LISTEN`/`NOTIFY`) relie les processus. Une notification interne ne contient que des
  identifiants. Le choix entre SSE et WebSocket se fait au premier ticket, par un essai.
- **Chiffrement** : AES-GCM par la bibliothèque `cryptography`, déjà présente. La clé vient d'une
  variable d'environnement, avec un numéro de version pour la changer. Elle va au coffre de
  secours, séparée des sauvegardes (comme `ZITADEL_MASTERKEY`, ADR-0012).
- **Recherche** : PostgreSQL ne peut pas indexer un texte chiffré. Le serveur déchiffre et parcourt
  les seules conversations de la personne, avec une limite. À mesurer avec un volume réaliste.
- **Mise en forme** : une liste fermée de styles, affichée par des éléments de l'interface ; jamais de
  HTML venu d'un utilisateur. Liens `http` et `https` seulement.
- **Envoi différé** : les droits sont revérifiés au moment de l'envoi, pas à la programmation.
- **Notifications** : Web Push, dont le contenu est chiffré jusqu'à l'appareil. Elles passent par les
  services de Google, Apple ou Mozilla : le serveur doit pouvoir les joindre.
- **Hors des chaînes d'intégrité** : un message n'est pas une preuve. Le journal d'audit reçoit les
  signalements, leur lecture et les changements de réglage, avec des identifiants seulement.

## Choix faits à l'étape A (#191)

- **SSE plutôt que WebSocket.** Le navigateur n'a besoin que d'écouter ; il écrit par les routes
  ordinaires. Un flux SSE est lui-même une route ordinaire : permission déclarée, contrôle au
  démarrage, cookie, reconnexion par le navigateur. Un WebSocket échapperait au contrôle « route sans
  permission bloquée ». Vérifié à travers Caddy, à deux personnes.
- **Droits recalculés à chaque événement**, et session revérifiée toutes les 20 secondes. Un flux
  ouvert ne garde aucune connexion à la base et ne prolonge pas la session.
- **Un seul processus de l'API** : la présence est dans sa mémoire. Avec plusieurs processus, les
  messages arriveraient toujours (`NOTIFY`), mais « En ligne » serait incomplet.
- **Fichiers hors de `files/`** : mêmes contrôles à l'entrée, mais chacun chiffré avec sa propre clé.
  Effacer un fichier, c'est oublier sa clé : il devient illisible jusque dans le bucket.
- **Notifications sans `pywebpush`** : `http-ece` (chiffrement, RFC 8291) avec `joserfc` et `httpx2`,
  déjà présents. Seuls les services de Google, Apple, Mozilla et Microsoft sont joints.
- **Recherche mesurée** : 20 000 messages déchiffrés et parcourus en 0,5 à 0,8 seconde sur le poste de
  développement. C'est la limite d'une recherche ; au-delà, l'interface dit que les plus anciens n'ont
  pas été parcourus.

## Choix faits à l'étape B (#192)

- **Une carte ne garde que le type et l'identifiant.** La fiche est relue à chaque affichage par les
  règles de son propre module (dépenses, coffre-fort, objectifs), avec la session du lecteur : aucune
  règle n'est recopiée. Sans droit, la réponse ne contient ni titre, ni montant, ni type, ni
  identifiant. Seule une personne qui voit la fiche la partage. Traiter un signalement n'ouvre pas
  non plus la fiche.
- **Transférer, c'est copier** : la copie et ses fichiers, chiffrés à part, restent si l'original est
  supprimé. Elle nomme l'auteur d'origine et **ne se modifie pas**, sinon on lui ferait dire ce qu'il
  n'a pas écrit. Les personnes citées ne sont pas prévenues une seconde fois.
- **Statut** : texte chiffré, fin obligatoire (un an au plus), un seul par personne, écrasé par le
  suivant. Il cesse d'être rendu à son terme et la purge quotidienne l'efface. Il n'est montré qu'aux
  personnes à qui l'on peut écrire, comme « En ligne ».
- **Messages enregistrés** : accès relu à chaque ouverture de la liste ; personne d'autre ne sait
  qu'un message est gardé.

## Choix faits à l'étape C (#193)

- **Un fil n'a aucune règle de lecture à lui** : ses réponses sont des messages du canal, lus avec les
  droits du canal. Un seul niveau, dans les canaux seulement.
- **Suivre un fil ne s'enregistre pas**, cela se déduit : l'auteur du premier message, qui y a
  répondu, qui y est mentionné. Le fil compte comme non lu et prévient pour ces seules personnes ; la
  sourdine du canal vaut pour ses fils.
- **La question d'un sondage est le texte de son message** : chiffrée, cherchée, signalée et effacée
  comme lui. Elle ne se modifie pas et ne se transfère pas : les réponses changeraient de sens.
- **Une réponse par personne**, garantie par la clé de la table, même pour deux envois simultanés ; la
  suivante écrase la précédente, sans historique. Seul l'auteur clôt, sans retour.
- **Aucun lien avec les décisions ni les consultations** ; l'écran le dit sous chaque sondage.

## Choix faits à l'étape D (#194)

- **Rien ne passe par la messagerie** : la conversation dit seulement quels onglets montrer. La page
  appelle ensuite la route du module (budgets, dépenses, coffre-fort), qui décide avec ses règles.
- **Budget et dépenses à valider** : montrés à qui voit déjà ceux du pôle (son responsable ; finance et
  Président s'ils sont membres du pôle). **Documents** : montré à tout membre du pôle.
- **Le filtre par pôle ne fait que réduire** ce que la personne voit. Pour le coffre-fort, il ne répond
  que pour son propre pôle ou à qui voit déjà le public des documents : sinon, il dirait avec quel
  pôle un document est partagé.
- **Valider depuis l'onglet ouvre la fiche existante** : même route, même circuit.

## Choix faits à l'étape E (#195)

- **L'envoi prévu garde l'identifiant du futur message**, et les deux s'écrivent dans la même
  transaction : un arrêt du worker ne perd ni ne double rien, la clé primaire refuse le second.
  La notification part après : un arrêt à cet instant précis peut la perdre, jamais le message.
- **Droits relus à l'heure de l'envoi.** Perdus : rien ne part ; l'auteur encore actif est prévenu,
  une personne partie ne l'est pas.
- **Plus d'une heure de retard** : rien ne part, l'auteur envoie, change ou annule (porteur).
- **Un texte seulement**, avec sa priorité, dans une conversation ou un fil : ni fichier, ni carte,
  ni réponse citée, dont les droits peuvent changer d'ici l'envoi.
- **50 envois prévus au plus par personne**, dans l'année. Personne d'autre ne les voit.
- **Texte effacé** dès qu'il est parti (il est dans le message) ou annulé ; sans décision de son
  auteur, après 30 jours, comme un message supprimé.
- **Rappel** : un seul par personne et par message. Message supprimé ou conversation quittée : le
  rappel s'éteint sans rien dire.
- **Le worker reçoit les clés de la messagerie et des notifications**, et un réseau de sortie sur un
  serveur : il en avait déjà besoin pour les mails et les ancrages dans R2, l'oubli ne se voyait pas
  en local. Il ne publie toujours aucun port.

## Décisions du porteur après l'audit (22 décembre 2026)

Rapport : `docs/security/2026-12-22-audit-messagerie.md`.

| Sujet | Décision |
|---|---|
| Message corrigé puis signalé | Le signalement montre aussi les textes **remplacés dans les 30 jours qui le précèdent**, pour le message signalé et ses voisins seulement. Le mode d'emploi dit qu'une correction garde l'ancien texte 30 jours. |
| Groupe quitté | Pendant **30 jours**, la personne relit les seuls messages du temps où elle y était, et peut les signaler. Rien d'après son départ, aucune écriture. |
| Notifications et session | La **déconnexion** coupe l'appareil ; l'**expiration** automatique d'une session, non. Un compte bloqué ou désactivé ne reçoit plus rien. |
| Durées | Motif et suite d'un signalement : **un an après la clôture** (à faire vérifier par un juriste). Appareil retiré : **30 jours**. |
| Numérotation des messages | Commune à toutes les conversations : un compte peut en déduire un volume global, ni qui, ni où, ni quoi. **Risque accepté.** En contrepartie, **aucun compteur global de messages** n'est affiché dans Jini. Le bilan de la purge, au journal d'audit, ne compte que des messages effacés. |
| Mobile et ordinateur | Phase suivante, même API : **préparés, pas construits** (ci-dessous). |

Comment c'est fait :
- **Le départ se fige sous un verrou** : numéro du dernier message et nom du groupe à cet instant.
  Ce qui précède l'arrivée se referme aussi, même si l'historique avait été partagé. Un message corrigé ensuite est montré dans son texte d'alors ; supprimé ensuite, il reste supprimé.
  Ni participants, ni réactions, ni votes. Vaut pour un départ choisi ou subi, dans un groupe ; un
  canal suit le pôle ou l'équipe et n'est pas concerné.
- **Toute écriture relit les droits après ce verrou** : une demande partie avant un retrait ne passe
  pas après lui.
- **Un rôle qui n'ouvre pas la messagerie n'y donne rien** : un employé à qui on retire ce droit, et
  qui est aussi associé extérieur, n'y est plus qu'associé extérieur (précise RG-42).
- **« Couper sur tous mes appareils »** demande ensuite un geste pour réactiver chacun ; après une
  simple déconnexion, l'appareil reprend à la connexion suivante.
- **Un signalement effacé n'ouvre plus** les messages qu'il transmettait. Sa ligne et sa trace au
  journal d'audit restent.

## Applications mobile et ordinateur : ce qui est prêt

- **Notifications** : chaque appareil a un type, « web » aujourd'hui, « expo » réservé au mobile. Tout
  envoi passe par **une seule fonction** (`push.deliver`), qui écarte les comptes sans droit, puis
  choisit le service selon le type. Un autre service s'y ajoute sans refaire la table. L'API
  n'enregistre que des appareils « web » pour l'instant.
- **CSRF** : cette protection vaut pour les connexions **par cookie**, que le navigateur joint tout
  seul à une requête forgée par un autre site. La future connexion **par jeton** du mobile (PKCE
  natif) n'a pas ce risque : l'application joint elle-même son jeton. Elle passera par la **même
  dépendance `requires`**, avec les mêmes permissions, la même exigence de passkey et la même
  authentification récente. Pour ne pas affaiblir le site : une requête qui porte le cookie de
  session exige toujours le jeton CSRF, **même si elle présente aussi un jeton d'accès**.
- **Aucune règle seulement dans l'interface** (vérifié route par route) : elle montre ou cache un
  bouton d'après la réponse du serveur, qui refait le contrôle, limites de longueur et de nombre
  comprises.
- **Ordinateur** : d'abord le site installé (Chrome, Edge ; Windows et Mac), avec les notifications
  actuelles. Plus tard, une application de bureau (Tauri ou Electron) autour du même site, sans autre
  code ; ses notifications seront à vérifier, ces outils ne gèrent pas forcément le Web Push.
- **Essai en fenêtre d'application** (Chromium, réponses fictives) : installable, fichiers et passkey
  dans un onglet à part, téléchargement, notification affichée, retour après connexion. Un défaut
  corrigé : un PDF de « Mes fichiers » prenait la place de Jini. **À essayer sur le staging** : vrai
  Zitadel, vraie passkey, clic sur une vraie notification, Edge, Mac et iPhone (où une fenêtre
  installée peut ne pas partager la connexion du navigateur).

## Conséquences

- La première mise en service réelle attend la messagerie, sauf décision du porteur de la faire après
  une étape (modifie ADR-0021).
- **Exception écrite à « rien ne s'efface »** (SPEC §4.2), réservée à la messagerie : le contenu d'un
  message supprimé, et des messages plus vieux que la durée réglée s'il y en a une. La ligne reste,
  vidée de son contenu ; seul le rôle de purge le fait (ADR-0010).
- Un message effacé subsiste dans les sauvegardes chiffrées jusqu'à leur expiration.
- **Limite du chiffrement** : il protège d'un vol de la base ou d'une sauvegarde, pas d'une personne
  qui contrôle le serveur en marche. La notice d'information doit le dire.
- **Perdre la clé rend tous les messages illisibles.**
- Le début d'un message est visible sur un écran verrouillé, sauf réglage du téléphone.
- Registre des traitements et notice : mis à jour dans la PR qui crée les tables.

## Questions juridiques ouvertes

À vérifier avant la mise en service (SPEC §15), sans supposer la réponse :
- garder des messages sans durée fixée, au regard de la loi 001/2011 et du niveau RGPD ;
- information des employés sur la messagerie, et accès de l'employeur en cas de litige.
