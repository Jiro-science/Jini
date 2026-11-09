# Rôle de purge distinct et conservation des données techniques

Le rôle applicatif n'a jamais le droit de supprimer (D42, SPEC §10.4). Mais certaines données ne sont ni métier ni preuve : les sessions de navigateur et les demandes de connexion du ticket #11 en sont les premières. Les garder sans limite contredirait la minimisation (D47) : une session porte une adresse IP et un appareil. Le porteur a décidé le 9 novembre 2026 (complète D42, D47 et la SPEC §11.3) :

- Une session expirée ou fermée est **marquée « terminée »**. Elle ne garde ni jeton ni donnée d'authentification : seule l'empreinte du cookie, inutilisable, reste en base.
- Les sessions terminées sont **conservées 12 mois** (réglage), puis **supprimées par une purge planifiée** du worker.
- La purge utilise un **rôle PostgreSQL dédié, `jini_purge`**, distinct du rôle applicatif. Il n'a que `SELECT` et `DELETE`, et seulement sur les tables techniques désignées une à une par les migrations. Il ne peut ni insérer ni modifier, et il ne voit pas les autres tables (`users` comprise).
- La **durée de conservation des journaux techniques et des adresses IP est fixée à 12 mois** (SPEC §11.3).
- Chaque passage de la purge est **tracé dans le journal d'audit**.

Ce rôle servira aussi aux autres durées de conservation : chaque nouvelle table purgeable reçoit ses droits de `jini_purge` dans sa propre migration, avec sa durée en réglage.

**Mise en œuvre au ticket #11** :
- rôle créé à l'initialisation de la base (`db/init/10-roles.sh`) ;
- droits donnés par la migration 0002 ;
- commande `python -m jini.conservation`, en deux étapes :
  1. le rôle applicatif marque terminées les sessions expirées, à l'instant réel de leur expiration ;
  2. le rôle de purge supprime ce qui a dépassé 12 mois.

**Conséquences** :
- La **planification par le worker** et la **trace dans le journal d'audit chaîné** dépendent du worker et du ticket #13 : un ticket de suivi les relie. D'ici là, chaque passage écrit son bilan dans le journal technique.
- Une adresse IP de l'**audit** ne peut pas vivre dans la chaîne (D48 : uniquement des UUID). Pour être purgeable à 12 mois, elle doit être stockée hors de la chaîne, reliée à l'entrée par son UUID. C'est à prévoir dans le ticket #13.
- Une base locale créée avant ce changement n'a pas le rôle : la recréer (`docker compose --env-file .env.example down -v`).
