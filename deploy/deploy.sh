#!/usr/bin/env bash
# Déploie une version de Jini sur le serveur (staging ou production).
#
#   deploy.sh <staging|production> <commit>
#
# Déroulé : sauvegarde de la base → téléchargement des images du commit → migrations et
# démarrage (attente « healthy ») → contrôle de santé. En cas d'échec après le démarrage,
# retour automatique à la version précédente du code. La base n'est JAMAIS restaurée
# automatiquement : restaurer efface ce qui a été écrit depuis la sauvegarde, c'est une
# décision humaine (procédure affichée en fin d'échec).
#
# Arborescence attendue sur le serveur (mise en place par le ticket « Mise en place du staging ») :
#   $JINI_RACINE/<env>/compose.yaml, compose.deploy.yaml, .env (secrets, droits 600),
#   backups/ (droits 700), version (commit déployé).
# Variables optionnelles : JINI_RACINE (défaut /opt/jini), JINI_PULL=0 (essais locaux, sans
# registre), JINI_SANTE_URL (défaut http://127.0.0.1:${JINI_HTTP_PORT:-8080}/api/health).
set -euo pipefail

usage() { echo "Usage : $0 <staging|production> <commit (40 caractères hexadécimaux)>" >&2; exit 2; }
[ $# -eq 2 ] || usage
ENV_CIBLE=$1
VERSION=$2
case "$ENV_CIBLE" in staging | production) ;; *) usage ;; esac
[[ "$VERSION" =~ ^[0-9a-f]{40}$ ]] || usage

DOSSIER="${JINI_RACINE:-/opt/jini}/$ENV_CIBLE"
cd "$DOSSIER"
umask 077

journal() { printf '[%s] %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"; }

compose() {
  docker compose -p "jini-$ENV_CIBLE" -f compose.yaml -f compose.deploy.yaml --env-file .env "$@"
}

PRECEDENTE=$(cat version 2>/dev/null || true)
journal "Déploiement $ENV_CIBLE : ${PRECEDENTE:-aucune} → $VERSION"

# 1. Sauvegarde préalable (si une base tourne déjà).
mkdir -p backups
if [ -n "$PRECEDENTE" ] && JINI_VERSION="$PRECEDENTE" compose ps --status running --services | grep -qx db; then
  SAUVEGARDE="backups/$(date -u +%Y%m%dT%H%M%SZ)-avant-${VERSION:0:12}.dump"
  JINI_VERSION="$PRECEDENTE" compose exec -T db pg_dump -U jini_owner -d jini --format=custom > "$SAUVEGARDE"
  [ -s "$SAUVEGARDE" ] || { journal "ÉCHEC : sauvegarde vide, déploiement annulé"; exit 1; }
  journal "Sauvegarde : $SAUVEGARDE"
else
  SAUVEGARDE=""
  journal "Pas de base en service : premier déploiement, pas de sauvegarde"
fi

# 2. Images du commit (avant tout arrêt : si elles manquent, rien n'a changé).
if [ "${JINI_PULL:-1}" != "0" ]; then
  JINI_VERSION="$VERSION" compose pull --quiet
fi

sante() {
  local url="${JINI_SANTE_URL:-http://127.0.0.1:${JINI_HTTP_PORT:-8080}/api/health}"
  for _ in $(seq 1 10); do
    curl --fail --silent --max-time 3 "$url" > /dev/null && return 0
    sleep 3
  done
  return 1
}

# 3. Migrations et démarrage, puis contrôle de santé.
if JINI_VERSION="$VERSION" compose up --detach --no-build --wait --wait-timeout 180 && sante; then
  echo "$VERSION" > version
  journal "SUCCÈS : $ENV_CIBLE en version $VERSION"
  exit 0
fi

# 4. Retour arrière du code.
journal "ÉCHEC du démarrage ou du contrôle de santé de $VERSION"
JINI_VERSION="$VERSION" compose logs --no-color --tail 50 api migrate proxy || true
if [ -z "$PRECEDENTE" ]; then
  journal "Aucune version précédente : rien à rétablir"
  exit 1
fi
journal "Retour à la version précédente $PRECEDENTE"
# Sans repasser par les migrations (--no-deps) : l'ancienne version ne connaît pas une révision
# plus récente et Alembic échouerait. D'où la règle : migrations compatibles avec la version
# précédente du code (ajouter d'abord, retirer dans une livraison ultérieure).
if JINI_VERSION="$PRECEDENTE" compose up --detach --no-build --no-deps --wait --wait-timeout 180 api proxy && sante; then
  journal "Version précédente rétablie ($PRECEDENTE)."
else
  journal "ALERTE : la version précédente ne redémarre pas non plus."
fi
if [ -n "$SAUVEGARDE" ]; then
  journal "Si une migration de $VERSION a modifié la base de façon incompatible, restaurer la"
  journal "sauvegarde (efface les écritures faites depuis) après décision humaine :"
  journal "  JINI_VERSION=$PRECEDENTE docker compose -p jini-$ENV_CIBLE ... exec -T db \\"
  journal "    pg_restore -U jini_owner -d jini --clean --if-exists < $SAUVEGARDE"
fi
exit 1
