# Compte de service Zitadel de l'API, limité aux utilisateurs de l'organisation

Plusieurs fonctions du lot 1 obligent Jini à agir dans Zitadel pendant qu'il tourne :
- créer un compte et envoyer l'invitation (initialisation #16, inscription d'un employé #19) ;
- fermer les sessions Zitadel d'une personne et réinitialiser ses facteurs (ADR-0014, #15).

Jusqu'ici, l'API n'avait aucun droit dans Zitadel : seul le client OIDC de la connexion (ADR-0011). Le jeton d'administration de l'instance sert uniquement au service `zitadel-config`, qui s'arrête après la configuration.

Le porteur a choisi le 10 novembre 2026 un **compte de service limité** :
- le service `zitadel-config` crée un utilisateur machine **`jini-api`**, membre de **l'organisation** avec le seul rôle **`ORG_USER_MANAGER`**. Il n'a aucun rôle sur l'instance : ni politiques, ni projets, ni applications ;
- son **jeton d'accès personnel (PAT)** est écrit dans un **volume privé** (`zitadel-service`, droits `0640`), que l'API monte **en lecture seule**. La variable `JINI_ZITADEL_SERVICE_TOKEN_FILE` donne le chemin, jamais la valeur (même exception que l'ADR-0011) ;
- le jeton n'est régénéré que si le fichier manque, et les anciens jetons du compte sont alors révoqués ;
- seules les routes concernées s'en servent, **après** les validations du module `policies`. Chaque appel qui modifie un compte est inscrit au journal d'audit.

Rôle `ORG_USER_MANAGER` vérifié le 10 novembre 2026 sur Zitadel v4.20.2 (pile locale). Il suffit pour lire les comptes et leurs facteurs (passkeys, TOTP, clés de sécurité), créer un compte, ainsi que chercher et fermer les sessions d'une personne.

**Risque accepté** : une API compromise pourrait agir sur les comptes de l'organisation (créer, réinitialiser des facteurs, fermer des sessions). Elle ne peut pas lire un mot de passe ni un secret de second facteur, ni modifier la politique de connexion. Le filet :
- la trace chaînée de chaque action ;
- le mail à la personne et à tous les fondateurs après une réinitialisation (ADR-0014) ;
- le réseau : l'API ne joint Zitadel que par le réseau interne `auth`.

**Conséquences** :
- Le volume `zitadel-service` fait partie de ce qu'il faut sauvegarder ou savoir régénérer (#25). S'il manque, `zitadel-config` émet un nouveau jeton et révoque l'ancien.
- Rotation : supprimer le fichier puis relancer `zitadel-config`.
- Le worker n'a pas ce jeton : il n'agit pas sur les comptes.
