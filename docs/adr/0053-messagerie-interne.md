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
| Contenu | Texte, images avec aperçu et fichiers (règles de SPEC §4.7), mentions, recherche, messages non lus, cartes d'objets Jini. Vocaux et réactions plus tard. |
| Carte d'un objet | Une dépense, un document ou un objectif se partage par une carte. Elle **ne donne aucun droit** : le détail n'apparaît qu'à qui le voit déjà. |
| Confidentialité | Une conversation privée ou de groupe n'est lisible que de ses participants ; ni le Président ni l'administrateur technique n'y ont accès dans Jini. |
| Chiffrement | Le texte des messages est **chiffré dans la base**, avec une clé gardée hors de la base. Pas de chiffrement de bout en bout. |
| Modifier, supprimer | L'auteur corrige son message (mention « modifié ») ou le supprime : caché tout de suite (mention « message supprimé »), contenu **réellement effacé après 30 jours**. |
| Conservation | Pas d'effacement automatique au départ ; durée réglable par le Président. |
| Notifications | Sur le téléphone et l'ordinateur : nom de l'expéditeur et début du message. Chacun peut couper une conversation. Les mails restent sans texte. |
| « Vu » et « En ligne » | Oui ; chacun peut désactiver « Vu » ; « En ligne » n'a **aucun historique**, pour ne pas servir à surveiller les employés. |
| Signaler un message | Un participant peut signaler un message (harcèlement, menace) : ce message et les quelques messages autour sont transmis au **Président**, ou à un **fondateur** si le Président est concerné. |
| Téléphone | Site installable sur l'écran d'accueil d'abord, application mobile ensuite, sur la même API. |
| Appels et calendrier | **Une autre version.** Le module est conçu pour les recevoir. |
| Ordre | Zitadel 4.23.1 et #180, puis la messagerie et son contrôle de sécurité, puis le staging (#26). Python 3.15 attend. |

## Pourquoi pas Mattermost

C'est l'image Docker toute prête la plus proche du besoin. Au 22 décembre 2026 :
- sa version libre (Team Edition, depuis la v11) n'a plus de connexion unique : il faudrait un
  second compte, hors de Zitadel et de l'exigence de passkey ;
- sa version gratuite « Entry » n'affiche que les 10 000 derniers messages ;
- les droits (pôles, associés extérieurs) seraient à tenir en double, et un second outil serait à
  sécuriser et à mettre à jour.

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
- **Notifications** : Web Push, dont le contenu est chiffré jusqu'à l'appareil. Elles passent par les
  services de Google, Apple ou Mozilla : le serveur doit pouvoir les joindre.
- **Hors des chaînes d'intégrité** : un message n'est pas une preuve. Le journal d'audit reçoit les
  signalements, leur lecture et les changements de réglage, avec des identifiants seulement.

## Conséquences

- La première mise en service réelle attend la messagerie (modifie ADR-0021).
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
