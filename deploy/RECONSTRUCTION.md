# Procédure de reconstruction de Jini

Procédure écrite pour qu'une autre personne que le porteur puisse reconstruire Jini sur un nouveau serveur (D44). Elle est complétée et testée au ticket #25 (sauvegarde et restauration). Seule la partie sur les secrets est fixée à ce stade.

## Secrets à reprendre du coffre de secours

Aucun de ces secrets n'est dans le dépôt, les images ou les sauvegardes de la base. Ils sont dans le coffre de secours (D44), un jeu par environnement.

| Secret | Variable | Rôle |
|---|---|---|
| Clé maîtresse de Zitadel | `ZITADEL_MASTERKEY` | Déchiffre les données sensibles de la base de Zitadel (ADR-0012). **Sans elle, la base de Zitadel restaurée est inutilisable.** |
| Mots de passe des rôles PostgreSQL | `POSTGRES_PASSWORD`, `JINI_DB_*_PASSWORD`, `ZITADEL_DB_PASSWORD` | Accès des services à la base |
| Clé de déchiffrement des sauvegardes | (ticket #25) | Lire les sauvegardes chiffrées |

## Zitadel

1. Restaurer la base `zitadel` à partir de la sauvegarde.
2. Remettre **la même** `ZITADEL_MASTERKEY` que celle de l'environnement sauvegardé, prise dans le coffre.
3. Démarrer la pile. `zitadel-config` réapplique la configuration versionnée. Le secret du client OIDC est régénéré seulement si le volume `oidc-client` n'a pas été restauré (ADR-0011).
4. Vérifier qu'une connexion aboutit (mot de passe et second facteur).

Si la clé maîtresse est perdue : voir ADR-0012, section « Si elle est perdue ».
