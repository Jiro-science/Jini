"""Fixtures partagées."""

import os

# Les tests vérifient toujours les vraies règles de sécurité : jamais le mode « comptes de test »
# du local (`.env.example` l'active pour la pile locale).
os.environ["JINI_LOCAL_TEST_ACCOUNTS"] = "false"
