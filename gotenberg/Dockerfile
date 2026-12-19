# Conversion en PDF (ADR-0047) : variante officielle de Gotenberg sans navigateur. Jini ne convertit
# que des fichiers de bureau et des images ; Chromium, inutile ici, apportait un millier d'alertes.
FROM gotenberg/gotenberg:8-libreoffice
USER root
# Date des correctifs : la changer refait la couche, que le cache de la CI garderait sinon.
ARG PATCHED_ON=2026-12-19
RUN echo "Correctifs du $PATCHED_ON" && apt-get update && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/*
USER gotenberg
