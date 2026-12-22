# Procédure de reconstruction de Jini

Procédure écrite pour qu'une autre personne que le porteur puisse reconstruire Jini sur un nouveau serveur, à partir des sauvegardes et du coffre de secours (D44, SPEC §12.3, ADR-0027). Elle doit être **suivie une fois par cette autre personne** avant la première mise en service réelle (D44). Chaque étape dit quoi vérifier avant de passer à la suivante.

## 0. Ce qu'il faut avoir sous la main

**Dans le coffre de secours** (D44), un jeu par environnement ; aucun de ces secrets n'est dans le dépôt, les images ou les sauvegardes :

| Secret | Variable | Rôle |
|---|---|---|
| Clé privée des sauvegardes | fichier `AGE-SECRET-KEY-1…` | Déchiffrer les sauvegardes. Le serveur n'a que la clé publique (`JINI_BACKUP_AGE_RECIPIENT`). **Sans elle, aucune sauvegarde n'est lisible.** |
| Clé maîtresse de Zitadel | `ZITADEL_MASTERKEY` | Déchiffre les données sensibles de la base de Zitadel (ADR-0012). **Sans elle, la base de Zitadel restaurée est inutilisable.** |
| Clés de la messagerie | `JINI_MESSAGE_KEYS` | Déchiffre les messages et leurs fichiers (ADR-0053). **Sans elle, tous les messages restaurés sont illisibles.** À ranger hors des sauvegardes. |
| Clé des notifications | `JINI_PUSH_VAPID_PRIVATE_KEY` | Notifications sur l'appareil. Perdue : chacun les active à nouveau. |
| Mots de passe des rôles PostgreSQL | `POSTGRES_PASSWORD`, `JINI_DB_*_PASSWORD`, `ZITADEL_DB_PASSWORD` | Accès des services à la base |
| Jetons R2 et Scaleway | `JINI_*_S3_*` | Buckets des fichiers, des ancrages et des sauvegardes |
| Accès aux comptes fournisseurs, clé SSH | — | Serveur, Cloudflare, Netim |

**Hors du serveur** : les mails d'ancrage reçus par les fondateurs (empreintes), pour la vérification finale.

## 1. Préparer le serveur

Suivre `deploy/README.md` (« Serveur ») : utilisateur, Docker, dossier `/opt/jini/<environnement>/` et son `.env` (600), rempli avec les secrets du coffre. **Remettre exactement les mêmes valeurs** que l'environnement perdu, en particulier `ZITADEL_MASTERKEY` et les mots de passe des rôles.

Vérifier : `docker compose -f compose.yaml -f compose.deploy.yaml config -q` ne signale rien.

## 2. Démarrer la base seule

```sh
docker compose -f compose.yaml -f compose.deploy.yaml up -d --wait db
```

L'initialisation crée les rôles (dont `jini_backup`) et les bases vides `jini` et `zitadel`.

## 3. Choisir et restaurer la sauvegarde

Lister les sauvegardes (la plus récente en dernier) :

```sh
docker compose -f compose.yaml -f compose.deploy.yaml --profile backup run --rm -T backup list
```

Restaurer **dans les bases vides** (`--suffix ""`), avec le superutilisateur, la clé privée étant lue sur l'entrée standard (elle n'est jamais écrite sur le disque du serveur) :

```sh
docker compose -f compose.yaml -f compose.deploy.yaml --profile backup run --rm -T \
  -e PGUSER=jini_owner -e PGPASSWORD="<POSTGRES_PASSWORD>" -e PGDATABASE=postgres \
  backup restore --suffix "" [--key backups/AAAA/MM/JJ/jini-….tar.age] < cle-sauvegarde.txt
```

Le script vérifie l'empreinte de chaque fichier de la sauvegarde, puis **le nombre de lignes de chaque table** après la restauration. Il s'arrête à la première différence.

Vérifier : la dernière ligne affiche `databases` (bases restaurées et nombre de lignes) et `anchors` (nombre d'ancrages copiés dans la sauvegarde).

## 4. Contrôler l'intégrité de la base restaurée

```sh
docker compose -f compose.yaml -f compose.deploy.yaml run --rm --no-deps -T worker \
  python -m jini.integrity.check
```

Les chaînes sont recalculées et comparées à **chaque ancrage du bucket verrouillé** (qui n'a pas été perdu : R2, verrou de 10 ans).

- `"problems": []` : aucune falsification.
- `anchored_after_this_state` > 0 : des entrées ont été ancrées **après** la sauvegarde. Elles sont perdues ; ce n'est pas une falsification. Le noter dans le compte rendu de l'incident.
- Toute ligne dans `problems` : **arrêter**. Alerte d'intégrité (SPEC §10.4) : examen par deux fondateurs, comparaison avec une sauvegarde plus ancienne.

## 5. Démarrer la pile

```sh
docker compose -f compose.yaml -f compose.deploy.yaml up -d --no-build --wait
```

Les migrations s'appliquent si le code déployé est plus récent que la sauvegarde. `zitadel-config` réapplique la configuration versionnée. Le secret du client OIDC est régénéré si le volume `oidc-client` n'a pas été restauré (ADR-0011).

Vérifier :
1. une connexion aboutit (passkey) ;
2. « Mon compte » affiche les fonctions et qualités attendues ;
3. un justificatif connu s'ouvre (bucket des fichiers).

Si la clé maîtresse de Zitadel est perdue : voir ADR-0012, section « Si elle est perdue ».

## 6. Vérification par un fondateur, hors du serveur

Sur son propre poste (`jini/integrity/offline.py`, bibliothèque standard seulement) :

```sh
docker compose -f compose.yaml -f compose.deploy.yaml run --rm --no-deps -T worker \
  python -m jini.integrity.export > chaines.jsonl
python offline.py chaines.jsonl --anchor audit:<n°>:<empreinte reçue par mail>
```

La sauvegarde contient aussi une copie des ancrages (dossier `anchors/` de l'archive déchiffrée), utilisable avec `--anchors-dir`.

## 7. Après la reconstruction

- Relancer la sauvegarde quotidienne (profil `backup`) et en faire une immédiatement (`backup backup`).
- Inscrire la reconstruction au journal des incidents, avec la sauvegarde utilisée et la fenêtre de données perdue.
- Toute utilisation d'un accès de secours déclenche une alerte d'intégrité aux fondateurs (D44).

## Essai en local

`sh deploy/restore-test.sh` (pile lancée) refait tout le parcours avec une clé jetable :
1. sauvegarde ;
2. restauration dans des bases d'essai `*_restored` ;
3. contrôle des lignes, des chaînes et des ancrages, dont un ancrage postérieur à la sauvegarde.

La CI le lance à chaque PR. **La restauration dans les bases vides d'un serveur neuf (`--suffix ""`, étape 3) n'est pas couverte par cet essai.** Elle sera éprouvée lors du premier essai de reconstruction par une autre personne (D44), avant la première mise en service réelle.
