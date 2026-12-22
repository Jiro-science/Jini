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
#   $JINI_ROOT/<env>/compose.yaml, compose.deploy.yaml, .env (secrets, droits 600),
#   backups/ (droits 700), version (commit déployé).
# Variables optionnelles : JINI_ROOT (défaut /opt/jini), JINI_PULL=0 (essais locaux, sans
# registre), JINI_HEALTH_URL (défaut http://127.0.0.1:${JINI_HTTP_PORT:-8080}/api/health).
set -euo pipefail

usage() { echo "Usage : $0 <staging|production> <commit (40 caractères hexadécimaux)>" >&2; exit 2; }
[ $# -eq 2 ] || usage
TARGET_ENV=$1
VERSION=$2
case "$TARGET_ENV" in staging | production) ;; *) usage ;; esac
[[ "$VERSION" =~ ^[0-9a-f]{40}$ ]] || usage

TARGET_DIR="${JINI_ROOT:-/opt/jini}/$TARGET_ENV"
cd "$TARGET_DIR"
umask 077

# Audit M2 (22/12/2026) : l'environnement vient de la cible, jamais d'une ligne oubliée du .env
# (sans elle, Compose et l'API se croiraient en local et couperaient les garde-fous de serveur).
# La variable du shell l'emporte sur le .env dans Compose.
env_value() { sed -n "s/^$1=//p" .env | tail -n 1 | tr -d '"'"'"'[:space:]'; }
declared=$(env_value JINI_ENVIRONMENT)
if [ -n "$declared" ] && [ "$declared" != "$TARGET_ENV" ]; then
  echo "Refusé : JINI_ENVIRONMENT=$declared dans .env, cible $TARGET_ENV." >&2
  exit 1
fi
case "$(env_value JINI_LOCAL_TEST_ACCOUNTS)" in
  "" | false | False | 0) ;;
  *) echo "Refusé : JINI_LOCAL_TEST_ACCOUNTS est interdit sur un serveur." >&2; exit 1 ;;
esac
export JINI_ENVIRONMENT="$TARGET_ENV"

log() { printf '[%s] %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"; }

compose() {
  docker compose -p "jini-$TARGET_ENV" -f compose.yaml -f compose.deploy.yaml --env-file .env "$@"
}

PREVIOUS=$(cat version 2>/dev/null || true)
log "Déploiement $TARGET_ENV : ${PREVIOUS:-aucune} → $VERSION"

# 1. Sauvegarde préalable (si une base tourne déjà).
mkdir -p backups
if [ -n "$PREVIOUS" ] && JINI_VERSION="$PREVIOUS" compose ps --status running --services | grep -qx db; then
  # Les deux bases : une mise à jour de Zitadel migre aussi la sienne.
  BACKUP_FILE="backups/$(date -u +%Y%m%dT%H%M%SZ)-before-${VERSION:0:12}"
  for database in jini zitadel; do
    JINI_VERSION="$PREVIOUS" compose exec -T db pg_dump -U jini_owner -d "$database" \
      --format=custom > "$BACKUP_FILE-$database.dump"
    [ -s "$BACKUP_FILE-$database.dump" ] || { log "ÉCHEC : sauvegarde de $database vide, déploiement annulé"; exit 1; }
  done
  log "Sauvegarde : $BACKUP_FILE-jini.dump, $BACKUP_FILE-zitadel.dump"
else
  BACKUP_FILE=""
  log "Pas de base en service : premier déploiement, pas de sauvegarde"
fi

# 2. Images du commit (avant tout arrêt : si elles manquent, rien n'a changé).
if [ "${JINI_PULL:-1}" != "0" ]; then
  JINI_VERSION="$VERSION" compose pull --quiet
fi

health_check() {
  local url="${JINI_HEALTH_URL:-http://127.0.0.1:${JINI_HTTP_PORT:-8080}/api/health}"
  for _ in $(seq 1 10); do
    curl --fail --silent --max-time 3 "$url" > /dev/null && return 0
    sleep 3
  done
  return 1
}

# 3. Migrations et démarrage, puis contrôle de santé.
if JINI_VERSION="$VERSION" compose up --detach --no-build --wait --wait-timeout 180 && health_check; then
  echo "$VERSION" > version
  log "SUCCÈS : $TARGET_ENV en version $VERSION"
  exit 0
fi

# 4. Retour arrière du code.
log "ÉCHEC du démarrage ou du contrôle de santé de $VERSION"
JINI_VERSION="$VERSION" compose logs --no-color --tail 50 api worker migrate proxy || true
if [ -z "$PREVIOUS" ]; then
  log "Aucune version précédente : rien à rétablir"
  exit 1
fi
log "Retour à la version précédente $PREVIOUS"
# Sans repasser par les migrations (--no-deps) : l'ancienne version ne connaît pas une révision
# plus récente et Alembic échouerait. D'où la règle : migrations compatibles avec la version
# précédente du code (ajouter d'abord, retirer dans une livraison ultérieure).
if JINI_VERSION="$PREVIOUS" compose up --detach --no-build --no-deps --wait --wait-timeout 180 api worker proxy && health_check; then
  log "Version précédente rétablie ($PREVIOUS)."
else
  log "ALERTE : la version précédente ne redémarre pas non plus."
fi
if [ -n "$BACKUP_FILE" ]; then
  log "Si une migration de $VERSION a modifié la base de façon incompatible, restaurer la"
  log "sauvegarde (efface les écritures faites depuis) après décision humaine :"
  log "  JINI_VERSION=$PREVIOUS docker compose -p jini-$TARGET_ENV ... exec -T db \\"
  log "    pg_restore -U jini_owner -d <jini|zitadel> --clean --if-exists < $BACKUP_FILE-<base>.dump"
fi
exit 1
