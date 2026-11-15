# Sauvegarde : pg_dump chiffré par clé publique (age), restauration vérifiée table par table

Ticket #25 (SPEC §12.3, D44). Les bases de Jini et de Zitadel sont sauvegardées et chiffrées vers un bucket séparé, une restauration complète est prouvée, et la procédure de reconstruction est écrite pour une autre personne que le porteur.

## Décision (choix techniques)

- **Service `backup`** construit sur **la même image PostgreSQL 18** que la base : `pg_dump` et `pg_restore` ont ainsi la version majeure du serveur. Deux paquets Alpine maintenus y sont ajoutés :
  - **`age`**, outil de chiffrement éprouvé (aucune cryptographie maison) ;
  - **`py3-boto3`**, pour l'envoi S3.
  Le script `backup/jini_backup.py` tient en un seul fichier, sans dépendance au reste de Jini, pour être lu en entier par qui le lance.
- **Chiffrement par clé publique** : le serveur ne détient que la clé publique (`JINI_BACKUP_AGE_RECIPIENT`). Il **ne peut pas relire ses propres sauvegardes**, et un attaquant maître du serveur non plus. La clé privée est dans le coffre de secours (D44). À la restauration, elle passe par l'entrée standard et n'est écrite que dans le dossier temporaire en mémoire du conteneur.
- **Lecture seule** : la sauvegarde se connecte avec le rôle `jini_backup` (`pg_read_all_data`), sans aucun droit d'écriture. Seule la restauration, opération exceptionnelle et manuelle, utilise le superutilisateur, passé à part.
- **Contenu** :
  - `pg_dump` (format custom) de chaque base ;
  - une **copie des ancrages** du bucket verrouillé, pour qu'une sauvegarde se vérifie seule ;
  - un **manifeste** : empreinte SHA-256 de chaque fichier et **nombre exact de lignes de chaque table**.
  L'archive tar est chiffrée puis envoyée sous `backups/AAAA/MM/JJ/jini-<instant>.tar.age`.
- **Restauration vérifiée** :
  - empreintes contrôlées avant `pg_restore` ;
  - nombre de lignes comparé table par table après la restauration ;
  - arrêt à la première différence.
  Deux modes : bases neuves suffixées (essai) ou bases vides d'un serveur reconstruit (`--suffix ""`).
- **Contrôle d'intégrité après restauration** (`python -m jini.integrity.check`) : chaînes recalculées et comparées aux ancrages du bucket. Un ancrage **postérieur** à l'état restauré traduit une perte de données depuis la sauvegarde, pas une falsification : il est compté à part. Une empreinte différente reste un écart.
- **Planification** : le service `backup` (profil `backup`) sauvegarde chaque jour à `JINI_BACKUP_HOUR_UTC`, ou à la demande (`run --rm backup backup`). Un échec est journalisé et retenté le lendemain.
- **Essai automatique** : `deploy/restore-test.sh` refait tout le parcours avec une clé jetable, en local et dans la CI à chaque PR.
- **Local** : bucket `jini-backups` créé par `storage-config` dans RustFS. **Serveur** : bucket R2 séparé, avec ses identifiants, et seconde copie chez Scaleway avec verrouillage des objets (SPEC §12.3), à mettre en place avec le serveur (#26).

## Conséquences

- La seconde copie Scaleway et la surveillance des sauvegardes (alerte en cas d'échec) restent à faire avec la mise en place du serveur.
- Une base locale créée avant ce changement n'a pas le rôle `jini_backup` : `docker compose --env-file .env.example down -v` le recrée, ou bien on le crée à la main avec les instructions de `db/init/10-roles.sh`.
- La restauration dans les bases vides d'un serveur neuf (`--suffix ""`) sera éprouvée lors du premier essai de reconstruction par une autre personne (D44).
