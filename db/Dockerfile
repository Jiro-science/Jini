# Base Jini : image officielle PostgreSQL 18, démarrée directement en utilisateur « postgres ».
# Données dans /var/lib/postgresql/18/docker (nouvel emplacement de l'image 18 ; le volume se monte
# sur /var/lib/postgresql). Sommes de contrôle des données activées par défaut à l'initdb (ADR-0015).
# gosu ne sert qu'à quitter root au démarrage ; inutile ici, il est retiré (Trivy : binaire Go
# compilé avec une bibliothèque standard vulnérable). Les scripts de db/init créent les rôles.
FROM postgres:18.6-alpine3.24@sha256:9ba53c7d41ea093baf5c1ba635ba5434c4f979880527d49bb7d9237d3193085b
# Correctifs Alpine publiés après l'image de base (Trivy : krb5-libs, CVE-2026-107364 et
# suivantes, corrigées en 1.22.3-r0).
# Date des correctifs Alpine : la changer refait la couche, que le cache de la CI garderait sinon.
ARG PATCHED_ON=2026-12-19
RUN echo "Correctifs du $PATCHED_ON" && apk upgrade --no-cache && rm -f /usr/local/bin/gosu
COPY --chown=root:root --chmod=0555 init/ /docker-entrypoint-initdb.d/
USER postgres
