#!/bin/sh
# Parties modifiées par une PR (CI allégée, ADR-0028). Écrit backend, frontend, code et heavy
# dans $GITHUB_OUTPUT. Hors PR (main, scan du lundi, lancement manuel) : tout est concerné.
# Entrées : EVENT, BASE_REF, DRAFT ; FILES (liste de fichiers) pour les essais en local.
set -eu

if [ -n "${FILES:-}" ]; then
  files=$FILES
elif [ "${EVENT:-}" = pull_request ]; then
  files=$(git diff --name-only "origin/$BASE_REF...HEAD")
else
  files=ALL
fi

has() {
  [ "$files" = ALL ] && return 0
  printf '%s\n' "$files" | grep -qE "$1"
}

backend=false
frontend=false
code=false
# Les workflows et ce script concernent tout : un changement de CI se vérifie en entier.
ci='^\.github/'
has "^(backend|db|backup)/|^compose[^/]*\.yaml$|^\.env\.example$|$ci" && backend=true
has "^frontend/|$ci" && frontend=true
# Code = tout sauf la documentation (dossier docs/, fichiers Markdown) et les paramètres de
# l'agent (.claude/), sans effet sur l'application.
if [ "$files" = ALL ] || printf '%s\n' "$files" | grep -qvE '^docs/|\.md$|^\.claude/|^$'; then
  code=true
fi
heavy=false
if [ "$code" = true ] && [ "${DRAFT:-false}" != true ]; then
  heavy=true
fi

{
  echo "backend=$backend"
  echo "frontend=$frontend"
  echo "code=$code"
  echo "heavy=$heavy"
} | tee -a "${GITHUB_OUTPUT:-/dev/null}"
