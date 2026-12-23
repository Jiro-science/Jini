# Déploiement de Jini

Reconstruction après sinistre et secrets du coffre de secours : [`RECONSTRUCTION.md`](RECONSTRUCTION.md).

État : **préparé mais désactivé** jusqu'à la commande du VPS (ADR-0002). Activation : ticket
« Mise en place du staging » (#26).

## Chaîne

```text
fusion sur main ──> workflow Images : construit api/proxy/db, Trivy (vulnérabilités + secrets),
                    publie ghcr.io/jiro-science/jini-*:<commit>   (jamais d'étiquette mobile)
                └─> workflow Déploiement (si DEPLOIEMENT_ACTIF=true) ──> staging automatiquement
production : déclenchement manuel du workflow Déploiement par le porteur, avec un commit déjà
             validé sur le staging
```

Sur le serveur, `deploy.sh <env> <commit>` : sauvegarde de la base (`pg_dump`), téléchargement
des images, migrations et démarrage (`--wait`), contrôle de santé ; en cas d'échec, retour
automatique à la version précédente du code. **La base n'est jamais restaurée automatiquement**
(cela effacerait les écritures faites depuis la sauvegarde) : la commande de restauration est
affichée, la décision est humaine.

## Règle pour les migrations

Le retour arrière relance l'ancienne version **sans** ses migrations. Chaque migration doit donc
rester compatible avec la version précédente du code : ajouter d'abord (colonne, table), ne
retirer ou renommer que dans une livraison ultérieure, une fois la précédente stabilisée.

**Messagerie** : revenir à une version d'avant les équipes (migrations 0049 à 0052) demande de couper
la messagerie tant que l'ancienne version tourne. Elle ne connaît ni les canaux privés, ni les
fermetures : accueil en erreur, personne retirée d'une équipe qui lit encore un canal privé (audit du
23/12/2026, G4). Un nouveau genre de conversation se livre en deux fois : d'abord le code qui le
connaît, ensuite celui qui le crée.

## Serveur (à préparer au ticket #26)

Pas à pas pour le porteur : [`STAGING.md`](STAGING.md). Durcissement du VPS : `server-setup.sh`.

```text
/opt/jini/deploy.sh                 copie de deploy/deploy.sh (root:root, 755)
/opt/jini/<staging|production>/
  compose.yaml, compose.deploy.yaml copies du dépôt
  .env                              secrets de l'environnement (600), jamais dans Git
  backups/                          sauvegardes (700), copiées hors du serveur (SPEC §12.3)
  version                           commit déployé (écrit par deploy.sh)
```

- Utilisateur `deploiement` dédié, membre du groupe `docker`, SSH par clé uniquement ;
  la clé autorisée peut être limitée à `command="/opt/jini/deploy.sh ..."`.
- Accès au registre : `docker login ghcr.io` avec un jeton en lecture seule (`read:packages`).
- Staging et production : ports `JINI_HTTP_PORT` distincts dans chaque `.env`.
- **Sauvegardes (ADR-0027)** : un bucket R2 séparé par environnement (jeton propre), plus la
  seconde copie chez Scaleway avec verrouillage des objets (SPEC §12.3). Dans le `.env` :
  `COMPOSE_PROFILES=backup`, `JINI_BACKUP_AGE_RECIPIENT` (clé **publique** « age » ; la clé privée
  reste dans le coffre de secours, D44), `JINI_BACKUP_S3_*`, `JINI_DB_BACKUP_PASSWORD`. Procédure
  de reconstruction : `deploy/RECONSTRUCTION.md`.
- **Bucket des fichiers (ADR-0026)** : un bucket R2 privé par environnement, en **juridiction UE**,
  sans accès public ; un jeton R2 propre (lecture et écriture d'objets de ce bucket) dans le
  `.env` : `JINI_FILES_S3_ENDPOINT` (https), `JINI_FILES_S3_BUCKET`, `JINI_FILES_S3_ACCESS_KEY_ID`,
  `JINI_FILES_S3_SECRET_ACCESS_KEY`. Sans eux, l'API refuse de démarrer.
- **Clés de la messagerie (ADR-0053)** : `JINI_MESSAGE_KEYS=1:<secret>` (`openssl rand -hex 32`), au
  coffre de secours **avant** le premier démarrage : la perdre rend tous les messages illisibles.
  Sans elle, l'API refuse de démarrer. Changer de clé : ajouter `,2:<nouveau secret>` et garder la
  première, qui lit les anciens messages.
- **Notifications sur l'appareil** : `JINI_PUSH_VAPID_PRIVATE_KEY`, une clé P-256 en base64url
  (`openssl ecparam -name prime256v1 -genkey -noout -outform DER | dd bs=1 skip=7 count=32
  2>/dev/null | basenc --base64url | tr -d '='`). Vide : aucune notification. La changer désabonne
  tous les appareils. Le serveur doit pouvoir joindre `fcm.googleapis.com`,
  `updates.push.services.mozilla.com`, `*.push.apple.com` et `*.notify.windows.com` en HTTPS.
- **Bucket des ancrages (ADR-0025), avant la première mise en service** : un bucket R2 par
  environnement, en **juridiction UE**, avec un **verrou de bucket** (règle sans préfixe, rétention
  de 10 ans) posé chez Cloudflare (`wrangler r2 bucket lock` ou l'API). Jini ne pose ni ne vérifie
  ce verrou. Un jeton R2 propre à ce bucket (lecture et écriture d'objets, rien d'autre) dans le
  `.env` : `JINI_ANCHOR_S3_ENDPOINT` (https), `JINI_ANCHOR_S3_BUCKET`,
  `JINI_ANCHOR_S3_ACCESS_KEY_ID`, `JINI_ANCHOR_S3_SECRET_ACCESS_KEY`. Sans eux, le worker refuse de
  démarrer.

- **Freinage de la page de connexion (audit M3, porteur 22/12/2026)** : Zitadel ne verrouille
  plus un compte après des mots de passe faux (sinon n'importe qui bloquerait le Président en
  tapant son adresse). Poser chez Cloudflare une règle de limitation de débit sur
  `auth.<domaine>`, chemins `/ui/v2/login*` et `/oauth/v2/*` en POST : au plus 10 requêtes par
  minute et par adresse IP, puis blocage 10 minutes. La vérifier sur le staging.
- **Environnement** : `deploy.sh` impose `JINI_ENVIRONMENT` = la cible et refuse un `.env` qui
  dit autre chose ou qui active `JINI_LOCAL_TEST_ACCOUNTS` (audit M2). L'essai local du script
  demande donc un `.env` de serveur (https, SMTP, buckets).

## Activation (ticket #26)

Secrets du dépôt : `DEPLOY_SSH_KEY`, `DEPLOY_SSH_KNOWN_HOSTS`, `CF_ACCESS_CLIENT_ID`,
`CF_ACCESS_CLIENT_SECRET`. Variables : `DEPLOY_SSH_HOST`, `DEPLOY_SSH_USER`, puis
`DEPLOIEMENT_ACTIF=true` en dernier.

## Essai local du script

```bash
# Images locales étiquetées ghcr.io/jiro-science/jini-*:<commit>, dossier staging préparé :
JINI_ROOT=/chemin/essai JINI_PULL=0 JINI_HEALTH_URL=http://127.0.0.1:18080/api/health \
  bash deploy/deploy.sh staging <commit>
```
