# Mise en place du staging, pas à pas (ticket #26)

Ce guide s'adresse au porteur. Les actions chez OVHcloud et Cloudflare se font dans leurs consoles, avec ses comptes ; Claude prépare et vérifie, mais ne crée ni compte ni secret à sa place. Le staging est un **serveur d'essai** : jamais de données réelles dessus.

Durée estimée : une demi-journée, en plusieurs fois si besoin. Chaque étape se termine par une vérification ; ne passer à la suivante qu'une fois la vérification faite.

Remplacer `<domaine>` par le domaine choisi (par exemple `taxipay-gabon.ga`). Le staging répond sur `jini-staging.<domaine>`, sa page de connexion sur `auth-staging.<domaine>`.

## 0. Avant de commencer

- Une **clé SSH ed25519** sur votre ordinateur (`ssh-keygen -t ed25519`), avec une phrase de passe. Seule la partie **publique** (`.pub`) sort de l'ordinateur.
- Le **coffre de secours** (gestionnaire de mots de passe) pour ranger chaque secret au moment où il est créé (D44).
- Ce dépôt à jour sur `main`.

## 1. Commander le VPS (OVHcloud)

1. VPS **8 Go de mémoire**, centre de données **en France** (Gravelines, Roubaix ou Strasbourg), système **Debian 13** ou **Ubuntu 24.04**.
2. À la commande, ajouter votre clé SSH **publique**.
3. Accepter le contrat de sous-traitance (DPA) d'OVHcloud (D47).

Vérification : `ssh root@<ip-du-vps>` vous connecte, sans mot de passe.

## 2. Durcir le serveur

Depuis votre ordinateur, à la racine du dépôt :

```bash
scp deploy/server-setup.sh root@<ip-du-vps>:/root/
ssh root@<ip-du-vps> "bash /root/server-setup.sh <votre-identifiant> '$(cat ~/.ssh/id_ed25519.pub)'"
ssh root@<ip-du-vps> passwd <votre-identifiant>   # mot de passe de sudo, rangé au coffre
```

Le script installe Docker et cloudflared, crée votre compte nominatif et le compte `deploiement`, interdit root et les mots de passe par SSH, journalise sudo, ferme tout en entrée sauf SSH et active les mises à jour automatiques.

Vérification, dans un **nouveau** terminal (gardez l'ancien ouvert tant que ce n'est pas bon) :
- `ssh <votre-identifiant>@<ip-du-vps>` fonctionne, puis `sudo -v` demande votre mot de passe ;
- `ssh root@<ip-du-vps>` est refusé.

## 3. Tunnel Cloudflare (aucun port web ouvert)

Dans Cloudflare : **Zero Trust → Networks → Tunnels → Create a tunnel** (type Cloudflared), nom `jini-staging`.
1. Copier la commande d'installation proposée (elle contient le **jeton du tunnel**, à ranger au coffre) et la lancer sur le serveur avec `sudo`. cloudflared est déjà installé, seule la ligne `cloudflared service install <jeton>` est utile.
2. Ajouter trois routes (« Public hostnames ») :

   | Nom | Service |
   |---|---|
   | `jini-staging.<domaine>` | `http://127.0.0.1:8080` |
   | `auth-staging.<domaine>` | `http://127.0.0.1:8080` |
   | `ssh-staging.<domaine>` | `ssh://127.0.0.1:22` |

Vérification : le tunnel est « Healthy » dans la console.

## 4. Cloudflare Access

**Zero Trust → Access → Applications → Add an application (Self-hosted)** :
1. `jini-staging.<domaine>` et `auth-staging.<domaine>` : politique « Allow », règle « Emails » avec les adresses des testeurs, plus une règle **Service Auth** pour le jeton de service de la CI.
2. `ssh-staging.<domaine>` : même politique (vous) ; et un **jeton de service** (Access → Service Auth → Create Service Token), nom `jini-deploiement` : son identifiant et son secret vont dans les secrets du dépôt (étape 8), jamais ailleurs.
3. La **console de Zitadel** (`auth-staging.<domaine>/ui/console`) : seulement vous.

Vérification, sur votre ordinateur :
```bash
cloudflared access ssh-config --hostname ssh-staging.<domaine>   # ajouter la sortie à ~/.ssh/config
ssh <votre-identifiant>@ssh-staging.<domaine>
```
Puis fermer le port SSH public : `sudo bash /root/server-setup.sh --close-ssh`, et vérifier que `ssh <votre-identifiant>@<ip-du-vps>` ne répond plus, alors que `ssh-staging.<domaine>` fonctionne toujours.

**Freinage de la page de connexion (audit M3)** : **Security → WAF → Rate limiting rules**, sur `auth-staging.<domaine>`, chemins commençant par `/ui/v2/login` ou `/oauth/v2/`, méthode POST, au plus 10 requêtes par minute et par IP, blocage 10 minutes.

## 5. Buckets R2 (juridiction UE)

Dans **R2**, créer en juridiction **EU** :

| Bucket | Usage | Réglage |
|---|---|---|
| `jini-staging-fichiers` | Pièces jointes (ADR-0026) | Privé |
| `jini-staging-ancrages` | Ancrages (ADR-0025) | Privé, **verrou de bucket** : règle sans préfixe, rétention 10 ans |
| `jini-staging-sauvegardes` | Sauvegardes (ADR-0027) | Privé |

Pour chacun, un **jeton R2 propre** (Object Read & Write, limité à ce bucket). Les identifiants vont dans le `.env` du serveur (étape 6) et au coffre.

Vérification : trois buckets, trois jetons distincts ; le verrou apparaît sur le bucket des ancrages.

## 6. Le `.env` du staging

Sur le serveur, en `deploiement` :

```bash
sudo -u deploiement -s
cd /opt/jini/staging
cp /chemin/vers/le/depot/compose.yaml /chemin/vers/le/depot/compose.deploy.yaml .
umask 077 && nano .env
```

Partir de `.env.example` du dépôt et changer chaque valeur. Les secrets se génèrent sur le serveur (`openssl rand -base64 32`, ou `openssl rand -hex 16` pour `ZITADEL_MASTERKEY`, qui doit faire exactement 32 caractères), et chaque valeur est rangée au coffre **avant** le premier démarrage (sans `ZITADEL_MASTERKEY`, Zitadel ne se restaure pas).

| Variable | Valeur du staging |
|---|---|
| `JINI_ENVIRONMENT` | `staging` (`deploy.sh` l'impose de toute façon) |
| `JINI_LOCAL_TEST_ACCOUNTS` | absente, ou `false` (`deploy.sh` refuse sinon) |
| `JINI_APP_URL` | `https://jini-staging.<domaine>` |
| `JINI_AUTH_HOST` | `auth-staging.<domaine>` |
| `JINI_AUTH_SCHEME`, `JINI_AUTH_SECURE`, `JINI_AUTH_PORT`, `JINI_AUTH_TLS_MODE` | `https`, `true`, `443`, `external` (le HTTPS s'arrête chez Cloudflare) |
| `JINI_OIDC_ISSUER` | `https://auth-staging.<domaine>` |
| `JINI_HTTP_PORT` | `8080` (la production prendra un autre port) |
| `POSTGRES_PASSWORD`, `JINI_DB_*_PASSWORD`, `ZITADEL_DB_PASSWORD`, `ZITADEL_MASTERKEY`, `ZITADEL_ADMIN_PASSWORD`, `ZITADEL_LOGIN_COOKIE_SECRET` | secrets générés, tous différents |
| `JINI_MESSAGE_KEYS`, `JINI_PUSH_VAPID_PRIVATE_KEY` | clés de la messagerie et des notifications (commandes dans `deploy/README.md`) ; la première va au coffre |
| `JINI_SMTP_HOST`, `JINI_SMTP_PORT`, `JINI_SMTP_SECURITY`, `JINI_SMTP_USER`, `JINI_SMTP_PASSWORD` | le SMTP choisi, chiffré (`starttls` ou `tls`) |
| `JINI_FILES_S3_*`, `JINI_ANCHOR_S3_*`, `JINI_BACKUP_S3_*` | endpoint R2 européen (`https://<compte>.eu.r2.cloudflarestorage.com`), bucket et jeton de l'étape 5 |
| `COMPOSE_PROFILES`, `JINI_BACKUP_AGE_RECIPIENT` | `backup` ; la clé **publique** « age » (la privée reste au coffre, D44) |
| `JINI_DEMO_PASSWORD` | absente : pas de compte de démonstration sur un serveur |

Vérification : `chmod 600 .env`, puis `JINI_VERSION=0000000000000000000000000000000000000000 docker compose -f compose.yaml -f compose.deploy.yaml --env-file .env config -q` ne signale rien.

## 7. Registre des images

Sur le serveur, en `deploiement` : `docker login ghcr.io -u <compte-github>` avec un jeton GitHub **classique en lecture seule** (`read:packages`), rangé au coffre.

## 8. Activer le déploiement (GitHub)

Dans **Settings → Secrets and variables → Actions** du dépôt :
- Secrets : `DEPLOY_SSH_KEY` (une clé ed25519 **dédiée**, créée pour l'occasion ; sa partie publique va dans `/home/deploiement/.ssh/authorized_keys`, précédée de `restrict ` : ni terminal ni redirection), `DEPLOY_SSH_KNOWN_HOSTS` (sortie de `ssh-keyscan` lancé à travers le tunnel), `CF_ACCESS_CLIENT_ID`, `CF_ACCESS_CLIENT_SECRET` (le jeton de service de l'étape 4).
- Variables : `DEPLOY_SSH_HOST` (`ssh-staging.<domaine>`), `DEPLOY_SSH_USER` (`deploiement`), `STAGING_URL` (`https://jini-staging.<domaine>`), puis **en dernier** `DEPLOIEMENT_ACTIF` = `true`.
- Copier `deploy/deploy.sh` en `/opt/jini/deploy.sh` (root, 755).

Vérification : le workflow « Déploiement » se lance après la prochaine fusion sur `main`, déploie le staging, puis le job « ZAP contre le staging » produit son rapport.

## 9. Premier démarrage et initialisation

1. Initialisation fictive (`docs/bootstrap.example.toml` adapté, **sans personne réelle**), prévisualisée puis exécutée (CLAUDE.md, « Initialisation »).
2. Connexion avec une passkey, sur un téléphone et sur un ordinateur.
3. Ancrage : un mail d'ancrage arrive aux fondateurs fictifs ; un objet apparaît dans `jini-staging-ancrages`.

## 10. Restauration testée sur le serveur

Suivre `deploy/RECONSTRUCTION.md` sur le staging lui-même : sauvegarde, restauration de Jini **et de Zitadel**, vérification des chaînes (`python -m jini.audit.verify`) et vérification hors du serveur par un fondateur. Noter la date et le résultat dans le ticket #26.

## Ce qui reste à la production

Les mêmes étapes, avec un second VPS (ou le même, port différent, décision à prendre), des buckets `jini-production-*`, des secrets tous différents, la notification à la CNPDCP (D47) et l'audit de sécurité sur le staging avant tout usage réel (SPEC §10.6).
