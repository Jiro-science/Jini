# Conversion en PDF (ADR-0047) : variante officielle de Gotenberg sans navigateur. Jini ne convertit
# que des fichiers de bureau et des images ; Chromium, inutile ici, apportait un millier d'alertes.
FROM gotenberg/gotenberg:8-libreoffice@sha256:ce2fc1d0a43de0ecc6bbaa2d1ec7b3df06384408dd74f5826c33eedfa4dec7ab
USER root
# Date des correctifs : la changer refait la couche, que le cache de la CI garderait sinon.
ARG PATCHED_ON=2026-12-19
RUN echo "Correctifs du $PATCHED_ON" && apt-get update && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/*
USER gotenberg
