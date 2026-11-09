# Identifiants du client OIDC transmis par fichier, exception à « secrets en variables d'environnement »

Jini est un client OIDC **confidentiel** de Zitadel (backend en BFF, SPEC §10.2) : Authorization Code + PKCE, avec un secret client. C'est la recommandation pour un BFF. La configuration de Zitadel est versionnée : un script crée le projet et l'application OIDC. Or c'est **Zitadel qui génère** l'identifiant et le secret du client à la création de l'application ; on ne peut pas les choisir à l'avance pour les mettre dans un `.env`.

Le porteur a choisi le 9 novembre 2026 (complète D10, exception écrite à la règle de sécurité n°8 de `CLAUDE.md`) :
- le service `zitadel-config` écrit l'identifiant et le secret dans un **volume Docker privé** (`oidc-client`), un fichier chacun, droits `0640` ;
- l'API monte ce volume **en lecture seule** et lit les chemins donnés par `JINI_OIDC_CLIENT_ID_FILE` et `JINI_OIDC_CLIENT_SECRET_FILE`. C'est la convention des « secrets » Docker : la variable d'environnement donne le chemin, pas la valeur ;
- le secret n'apparaît donc ni dans `docker inspect`, ni dans l'environnement du processus, ni dans le dépôt, ni dans les journaux ;
- le secret n'est régénéré que s'il manque.

Toutes les autres valeurs secrètes restent en variables d'environnement.

**Conséquences** :
- Le volume `oidc-client` fait partie de ce qu'il faut sauvegarder ou savoir régénérer (ticket #25). Si le fichier du secret manque, `zitadel-config` en génère un nouveau, ce qui invalide l'ancien.
- Le point de montage dans l'image de l'API appartient à l'uid 1000 (celui de Zitadel et de `zitadel-config`) et au groupe de l'API, avec le bit setgid : l'écriture et la lecture n'exigent aucun conteneur root.
