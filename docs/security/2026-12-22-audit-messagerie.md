# Audit de sécurité de la messagerie interne (22 décembre 2026)

Audit par un agent distinct, sans le contexte de développement (SPEC §10.6). Code audité : commit `6cc01cc`. Références : OWASP ASVS niveau 2, Top 10, API Security Top 10.

Méthode : lecture du code (messagerie, règles, filtres par pôle, purge, worker, droits des migrations 0044 à 0047, interface, Compose, Caddy), puis des essais ciblés sur la base de test jetable (127.0.0.1:55433). Les fichiers d'essai sont restés hors du dépôt, qui n'a pas été modifié. Aucun `.env` réel lu, aucune cible hors de la machine : les services de notification étaient simulés.

Bilan : **0 critique, 0 élevée, 4 moyennes, 10 faibles**. Aucun essai n'a permis de lire, par l'API, une conversation privée ou de groupe dont on n'est pas participant.

« Vérifiée » : reproduite par un essai. « Déduite » : lue dans le code seulement.

---

## Moyenne

### M1. Un téléphone volé continue de recevoir le début des messages, même après le déblocage du compte

- **Où** : `backend/src/jini/messaging/push.py:154` (`recipients`) et `:221` (`_send`), `backend/src/jini/factor_resets/routes.py:181-235`, `backend/src/jini/identity/routes.py:249`, `backend/src/jini/messaging/routes.py:1399`, `frontend/src/api.ts:103-105`.
- **Le problème** : un appareil enregistré n'est lié à aucune session. Le serveur ne le coupe ni à la déconnexion, ni à l'expiration de la session, ni à la réinitialisation des facteurs. Seul le navigateur le retire, quand la personne se déconnecte depuis cet appareil. Il n'existe pas non plus de liste de ses appareils : la personne ne peut pas couper celui qu'elle n'a plus en main.
- **Vérifiée** : après `POST /api/factor-resets`, la session de l'employé répond 401, mais le message suivant part toujours vers son ancien appareil. Même résultat après `POST /api/auth/logout`.
- **Scénario** : le téléphone d'un fondateur est volé. Le Président débloque son compte, ferme les sessions et retire les facteurs. Le voleur voit encore s'afficher le nom de l'expéditeur et les 120 premiers caractères de chaque message privé, sans limite de durée.
- **Correction** : désactiver tous les appareils de la personne dans `_end_jini_sessions` ; désactiver ceux de la session à la déconnexion, côté serveur ; ajouter « Mes appareils » avec « tout couper ». Que faire à la simple expiration d'une session est un choix du porteur : couper alors rendrait les notifications peu utiles.
- **Test permanent** : après un déblocage, puis après une déconnexion, `send_message` ne joint aucun ancien appareil.

### M2. Retirer le droit « messagerie » à un rôle n'arrête ni les notifications ni les envois prévus

- **Où** : `backend/src/jini/policies/messaging.py:50` (`member`), `backend/src/jini/messaging/service.py:42`, `:75`, `:239`, `backend/src/jini/messaging/later.py:142`.
- **Le problème** : c'est le motif de l'ancienne faille E1. `messaging.use` peut être retiré à un rôle par une décision (`policies/role_rights.py`). Les routes l'appliquent, mais la règle de messagerie ne regarde que « a au moins un rôle », donc les rôles bruts.
- **Vérifiée** (retrait simulé en remplaçant `role_rights`, sans passer par une décision) : la personne reçoit 403 dans Jini, mais son appareil reçoit la notification du message suivant, et son envoi prévu part dans le groupe.
- **Scénario** : les fondateurs ferment la messagerie aux associés extérieurs. Ceux-ci continuent de lire le début des messages sur leur téléphone, et leurs messages prévus partent encore.
- **Correction** : dans `service.person`, ne rendre aucun rôle quand `permissions_for(roles)` ne contient pas `messaging.use`. Tout le reste en découle.
- **Test permanent** : droit retiré, donc ni notification, ni envoi, ni rappel, ni présence, et la personne n'est plus joignable.

### M3. L'auteur d'une menace peut la soustraire au signalement

- **Où** : `backend/src/jini/messaging/reports.py:273`, `backend/src/jini/messaging/routes.py:733` et `:1126`, `frontend/src/messaging/MessageItem.tsx:196`.
- **Le problème**, par trois chemins :
  1. **Corriger avant le signalement** : le Président ne reçoit que le nouveau texte, sans mention « modifié ». L'ancien texte est pourtant en base pendant 30 jours. **Vérifiée** : « MENACE GRAVE » corrigé en « Bonne journée », le Président lit seulement « Bonne journée ».
  2. **Retirer la victime du groupe** : tout membre interne peut en retirer un autre. **Vérifiée** : la victime obtient ensuite 404 en signalant.
  3. **Supprimer le message** : l'interface cache les actions d'un message supprimé. L'API accepte encore ce signalement (**vérifiée** : 201), mais rien ne le propose. L'absence dans l'interface est déduite de la lecture.
- **Correction** : transmettre avec le signalement les versions de moins de 30 jours et la mention « modifié » ; garder « Signaler » sur un message supprimé ; permettre à une personne retirée de signaler, pendant 30 jours, un message écrit pendant sa présence. Ces choix touchent RG-41 : à valider par le porteur.
- **Test permanent** : les trois scénarios ci-dessus.

### M4. L'accueil de la messagerie coûte cher et se multiplie par le nombre de personnes connectées

- **Où** : `backend/src/jini/messaging/service.py:75` (`everyone`, environ 6 requêtes par personne), `backend/src/jini/messaging/routes.py:522`, `backend/src/jini/messaging/realtime.py:118`, `frontend/src/pages/Messaging.tsx:92`, `frontend/src/App.tsx:131`.
- **Mesuré** : avec 50 personnes, un seul `GET /api/messaging` fait **309 requêtes SQL et prend environ 0,7 s** sur ce poste. La route n'a aucune limite de débit.
- **Déduit** : chaque message d'un canal pousse un événement à toutes les pages ouvertes, qui relisent cette liste. Avec 50 pages Messagerie ouvertes, un message coûterait environ 15 000 requêtes SQL. L'effet réel sous charge n'a pas été mesuré.
- **Scénario** : une seule personne envoie des messages en boucle dans « Toute l'entreprise », dans la limite permise de 300 par minute. Jini ralentit pour tous, y compris les validations. Un usage normal soutenu pourrait suffire.
- **Correction** : lire rôles et fonctions de tout le monde en une ou deux requêtes ; limiter `GET /messaging` ; compter l'envoi par personne et non seulement par adresse, car aujourd'hui une personne peut épuiser la limite de tout son bureau.
- **Test permanent** : le nombre de requêtes SQL de l'accueil ne dépend pas du nombre de personnes.

---

## Faible

### F1. Une adresse d'appareil mal formée prive les autres de leurs notifications
- **Où** : `backend/src/jini/messaging/push.py:61` et `:258`.
- **Vérifiée** : `https://fcm.googleapis.com/a<retour à la ligne>b` est acceptée. À l'envoi, `httpx2.InvalidURL` n'est pas une `HTTPError` : la boucle s'arrête. Essai avec deux appareils sains après elle : **0 prévenu sur 2**.
- **Scénario** : un membre d'un groupe enregistre cette adresse ; des collègues ne sont plus prévenus, sans le savoir. Les messages restent dans Jini.
- **Correction** : refuser espaces et caractères de contrôle à l'enregistrement ; isoler chaque appareil dans la boucle.
- **Test** : un appareil fautif n'empêche pas les suivants.

### F2. Nombre d'appareils illimité par personne
- **Où** : `backend/src/jini/messaging/routes.py:1374`, `backend/src/jini/messaging/push.py:221`.
- **Vérifiée** : 300 appareils acceptés pour une personne, donc 300 appels pour un message. **Déduit** : ces appels se suivent, avec 5 secondes d'attente au plus chacun, et occupent un fil d'exécution de l'API ou le worker, qui fait aussi les ancrages.
- **Correction** : 10 appareils actifs au plus (le plus ancien est coupé) et une durée totale d'envoi bornée.
- **Test** : le onzième appareil coupe le premier.

### F3. Un flux actif survit à la fin de la session
- **Où** : `backend/src/jini/messaging/routes.py:1448`.
- **Le problème** : la session n'est revérifiée qu'après 20 secondes **de silence**, contrairement à l'ADR-0053 (« toutes les 20 secondes »).
- **Vérifiée** (délai réduit à 2 s) : 8 secondes après la déconnexion, le flux restait ouvert et a reçu 10 événements ; il s'est fermé dès le silence revenu.
- **Effet limité** : des identifiants seulement, jamais de texte. La personne reste aussi « En ligne ».
- **Correction** : revérifier selon l'heure écoulée, pas selon le silence.
- **Test** : session fermée et événements continus, donc flux terminé.

### F4. « Vu » désactivé : on reçoit quand même les lectures des autres
- **Où** : `backend/src/jini/messaging/routes.py:833`, `backend/src/jini/messaging/realtime.py:118`.
- **Vérifiée** : une personne qui a coupé son « Vu » reçoit `{"kind":"read","by":…}` dans son flux quand l'autre lit. L'écran ne le montre pas, mais les outils du navigateur oui. La réciprocité promise est contournée.
- **Correction** : n'envoyer l'événement `read` qu'aux personnes dont le « Vu » est actif.
- **Test** : aucun événement `read` pour qui l'a coupé.

### F5. Un message envoyé juste avant une arrivée peut échapper à l'historique caché
- **Où** : `backend/src/jini/messaging/service.py:283-301`.
- **Vérifiée** en gardant ouverte la transaction de l'envoi : le numéro du message n'est pas encore visible quand `hidden_until` est calculé, et le nouveau venu lit ensuite ce message. En réel, la fenêtre est de quelques millisecondes et ne se choisit pas facilement.
- **Correction** : un verrou par conversation, pris par l'envoi et par l'ajout.
- **Test** : le même essai à deux transactions.

### F6. Les anciens comptes restent visibles de tous
- **Où** : `backend/src/jini/messaging/routes.py:617`.
- **Vérifiée** : l'associé extérieur reçoit le nom d'un compte désactivé, absent de `/api/directory`. Le registre dit pourtant qu'un compte désactivé « disparaît aussitôt de l'annuaire ». **Déduit** : l'identifiant de sa photo est rendu aussi. **Supposé** : une inscription en attente pourrait apparaître de même.
- **Correction** : comptes actifs, plus les seuls anciens présents dans les conversations de la personne, sans photo.
- **Test** : un ancien compte sans conversation commune n'est pas rendu.

### F7. Effacement et registre des traitements : quatre écarts
- **Où** : `backend/src/jini/retention/__init__.py:62-95`, `docs/REGISTRE_TRAITEMENTS.md:45`.
- **Vérifiée** :
  1. **Motif et suite d'un signalement** jamais effacés : 31 jours après la suppression d'un message dont le signalement est clos, le message est vide mais le motif, qui le citait, reste lisible. Le registre n'annonce aucune durée.
  2. **Appareil retiré** : adresse et clés encore en base après 800 jours simulés. Aucune durée annoncée.
  3. **Envoi prévu d'une personne partie** : texte encore présent 200 jours après, jusqu'à la date prévue (un an au plus).
  4. **Nom des groupes, équipes et canaux** : stocké en clair (« Licenciement de Awa ») et absent du registre.
- **Correction** : fixer une durée pour 1 et 2 (question au porteur) ; annuler les envois prévus au départ ; chiffrer le nom des groupes, ou au moins le déclarer.
- **Test** : chaque cas dans le test de purge, et le nom de groupe dans `test_nothing_is_written_in_clear`.

### F8. Noms de groupe non nettoyés, et erreurs 500 sur des saisies anormales
- **Où** : `backend/src/jini/messaging/routes.py:93`, `:695`, `:705`, `:861`, `:951`, `:968` et `:1374`.
- **Vérifiée** : un nom avec inversion du sens de lecture, un nom invisible ou avec retour à la ligne est accepté (201), alors que le texte des messages est nettoyé. Il sert de titre de notification et peut donc tromper. Un caractère nul dans un nom ou une adresse d'appareil, ou un `before` démesuré, donne une erreur 500 (générique, sans fuite constatée).
- **Correction** : passer les noms par `_clean`, refuser un nom vide ensuite, borner `before` et `after`.
- **Test** : ces saisies donnent 422.

### F9. Épingler reste possible quand on ne peut plus écrire
- **Où** : `backend/src/jini/policies/messaging.py:194`, `backend/src/jini/messaging/routes.py:1188`.
- **Vérifiée** : un associé extérieur dont l'interlocuteur a quitté la direction reçoit 403 pour écrire, mais 200 pour épingler. **Déduit** : même chose dans le canal d'un pôle fermé, « qui se lit seulement ».
- **Correction** : appeler aussi `writable` dans `pin`.
- **Test** : épingler est refusé là où écrire l'est.

### F10. Le numéro des messages révèle l'activité des autres
- **Où** : `backend/src/jini/messaging/routes.py:450`.
- **Vérifiée** : la numérotation est commune à toute l'entreprise. Entre deux de ses messages, un employé a compté exactement les 7 messages écrits dans une conversation privée qu'il ne voit pas. Ni qui, ni où, ni quoi.
- **Correction** : une numérotation par conversation, ou accepter ce risque par écrit.
- **Test** : le numéro ne dépend pas des autres conversations.

---

## Observations, sans faille démontrée

- **Flux abandonné** : si l'envoi des en-têtes attend et que le client est déjà parti, `center.close` n'est jamais appelé ; après 8 cas, la personne reçoit 429 et paraît toujours « En ligne ». Reproduit avec un serveur simulé seulement : **aucun flux perdu sur 80 coupures avec un vrai uvicorn**. À rendre plus robuste.
- **Chiffrement** : le contenu est lié à son UUID, mais pas à son rôle. Quelqu'un qui peut écrire dans la base pourrait remettre une ancienne version, ou copier `file_key` dans `name` (déduit).
- **Changer de clé** ne rechiffre pas l'existant : une clé compromise reste nécessaire, et utile à un voleur. À écrire dans la procédure.
- **Corrections, réactions, groupes, appareils et rappels** n'ont pas de limite de débit propre (déduit).
- **Transférer une carte** qu'on ne voit pas soi-même est accepté. Sans fuite : chaque lecteur garde ses droits. L'ADR dit pourtant que seule une personne qui voit la fiche la partage (déduit).

---

## Ce qui a été contrôlé sans rien trouver

Par essai :
- **Fichiers** : HTML déguisé en PNG refusé (415), fichier non envoyé d'une autre personne introuvable (404) ; réponses avec `nosniff`, `no-store` et une politique de contenu fermée.
- **CSRF** : envoi et recherche refusés sans jeton (403).
- **Rôle sensible sans passkey** : le Président reçoit 403 sur les sept adresses de lecture essayées, flux et signalements compris.
- **Mise en forme** : pas de blocage du navigateur avec cinq textes de 4 000 caractères environ conçus pour cela (2,5 ms au pire).

Par lecture, avec les tests existants du dépôt relus mais **non relancés** :
- **Périmètre** : conversation, message, fil, sondage et choix, carte, pièce jointe, signalement, envoi prévu, rappel et équipe repassent par la règle d'appartenance ; réponse 404 commune.
- **Historique caché** : citation, épingle, recherche, enregistrés, rappels et `around` respectent `hidden_until` (hors F5).
- **Personne retirée, partie ou qui change de pôle** : droits relus à chaque requête, événement, notification et envoi prévu (hors M2).
- **Associé extérieur** : ni équipes ni canaux, présence et statuts limités à ses interlocuteurs.
- **Signalement** : messages figés, jamais traité par l'auteur ni par celui qui signale, lecture auditée.
- **SSRF** : liste fermée de services en https, sans redirection ; aucun contournement trouvé.
- **Interface** : aucun HTML interprété, liens `http(s)` seulement, `sw.js` n'ouvre que `/messagerie`.
- **Base** : droits par colonne cohérents ; `jini_app` ne peut ni effacer ni changer l'auteur, la conversation ou la date ; la purge ne supprime aucun message.
- **Journaux** : pas de texte de message ; les adresses d'appareil ne sont pas écrites (clients HTTP au niveau WARNING).
- **Filtres par pôle** des dépenses et du coffre-fort : ils réduisent la liste sans l'élargir.
- **Réseaux** : `egress` n'ouvre aucun port ; `data` et `auth` restent internes.

## Ce qui n'a pas pu être contrôlé

- La pile complète : Caddy, Cloudflare, flux SSE à travers le proxy, sortie réseau réelle du worker et des sauvegardes.
- Un vrai navigateur et un vrai téléphone : notifications, écran verrouillé, changement de compte sur un appareil partagé.
- Les vrais services de Google, Apple, Mozilla et Microsoft.
- La charge réelle à plusieurs dizaines de personnes (M4 est en partie calculée).
- La suite de tests complète, l'annulation des migrations, une restauration de sauvegarde et un vrai changement de clé.
- Les questions juridiques (durée sans limite, information des employés, accès de l'employeur).

Note : un de mes essais avait laissé 5 comptes fictifs dans la base jetable. Je les ai retirés ; elle ne contient plus aucun compte.

---

## Suites données (22 décembre 2026)

Écrites par le développement, après vérification de chaque point dans le code. Tests permanents : `backend/tests/db/test_messaging_audit.py`.

| Faille | Suite |
|---|---|
| M1 | **Corrigée** : une réinitialisation des facteurs coupe tous les appareils ; une déconnexion coupe ceux de la session ; « Couper sur tous mes appareils » dans les réglages. À l'expiration d'une session, l'appareil reste actif : **choix du porteur** |
| M2 | **Corrigée** à la source (`service.people`) : sans le droit « messagerie », ni notification, ni envoi prévu, ni rappel, et la personne n'est plus joignable |
| M3 | **Corrigée** (décisions du porteur) : « Signaler » reste proposé sur un message supprimé ; textes remplacés dans les 30 jours transmis ; un groupe quitté se relit et se signale pendant 30 jours |
| M4 | **Corrigée** : nombre de requêtes indépendant de l'effectif, limite par personne sur l'accueil et l'envoi. Charge réelle à mesurer sur le staging |
| F1 | **Corrigée** : adresse stricte, et un appareil fautif n'arrête plus les suivants |
| F2 | **Corrigée** : 10 appareils par personne, 30 secondes au plus par message |
| F3 | **Corrigée** : session revérifiée selon l'heure, pas selon le silence |
| F4 | **Corrigée** |
| F5 | **Corrigée** : verrou par conversation entre envoi et arrivée |
| F6 | **Corrigée** : un ancien compte n'est nommé que là où il a pris part, sans photo |
| F7 | **Corrigée** : envois prévus d'une personne partie effacés, noms de groupe déclarés au registre, signalement clos effacé après un an, appareil retiré après 30 jours |
| F8 | **Corrigée** |
| F9 | **Corrigée** |
| F10 | **Risque accepté par le porteur** (ADR-0053) ; aucun compteur global de messages dans Jini |

Observations non traitées ici : flux abandonné (non reproduit avec un vrai serveur), procédure de changement de clé, limites de débit propres aux corrections et réactions.

---

## Second contrôle (22 décembre 2026)

Mené par un second agent distinct sur les corrections ci-dessus et les décisions du porteur, avant leur fusion : **0 critique, 0 élevée, 1 moyenne, 10 faibles**. Aucun essai n'a permis à une personne étrangère à une conversation de la lire. Tests permanents : même fichier, `test_n1…` à `test_n11…`.

| Faille | Constat | Suite |
|---|---|---|
| **N1, moyenne** | Une demande d'ajout partie avant un retrait passait après lui : la personne retirée revenait seule, avec l'historique | **Corrigée** : droits relus après le verrou du groupe |
| N2 | Même cause : un message pouvait s'écrire juste après le retrait | **Corrigée** : même relecture pour toute écriture, envoi prévu compris |
| N3 | Un groupe quitté montrait aussi ce qui précède l'arrivée, si l'historique avait été partagé | **Corrigée** : seulement entre l'arrivée et le départ, selon la décision du porteur |
| N4 | Une correction en attente pendant le départ montrait le nouveau texte | **Corrigée** : heure prise après l'attente |
| N5 (F6) | Nom d'un ancien compte révélé par un historique caché | **Corrigée** |
| N6 (M2) | Droit retiré à un rôle, mais ouvert par un autre : la personne gardait les accès du premier | **Corrigée** : un rôle qui n'ouvre pas la messagerie n'y donne rien |
| N7, N8 (M4) | Réactions et corrections sans limite ; coût lié au nombre d'associés extérieurs et de personnes en ligne | **Corrigées** : 120 actions par minute et par personne ; lectures groupées |
| N9 (M1) | Un appareil pouvait se réactiver seul après « Couper sur tous mes appareils », ou rester lié à une session expirée | **Corrigée** : il faut un geste pour le réactiver ; rattaché à chaque connexion |
| N10 (F8) | Nom trop long après nettoyage (erreur 500), nom invisible | **Corrigée** |
| N11 | Un transfert refusé laissait ses fichiers dans le stockage | **Corrigée** : la limite se compte avant toute écriture |

Observations : le rôle de purge ne lit plus ni l'adresse ni les clés d'un appareil ; un retour arrière puis une remontée de la migration 0048 ne rouvrent plus un signalement effacé ; un test permanent exige le contrôle CSRF sur toute route modifiante. **Restent** : un transfert de gros fichiers fait attendre les ajouts et retraits du groupe pendant la copie ; à mesurer sur le staging.

Ces dernières corrections sont couvertes par leurs tests ; elles n'ont pas fait l'objet d'un troisième contrôle.

Non contrôlé : pile complète et Caddy, vrai téléphone, vrais services de notification, charge réelle (staging).
