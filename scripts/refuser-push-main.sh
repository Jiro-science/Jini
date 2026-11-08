#!/usr/bin/env bash
# Hook pre-push (via pre-commit) : refuse tout push vers main (ADR-0005).
# main ne reçoit des changements que par une Pull Request fusionnée sur GitHub, CI verte.
set -euo pipefail

if [ "${PRE_COMMIT_REMOTE_BRANCH:-}" = "refs/heads/main" ]; then
  echo "Push vers main refusé : passer par une branche et une Pull Request (ADR-0005)." >&2
  exit 1
fi
