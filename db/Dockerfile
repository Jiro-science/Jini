# Base Jini : image officielle PostgreSQL 18, démarrée directement en utilisateur « postgres ».
# Données dans /var/lib/postgresql/18/docker (nouvel emplacement de l'image 18 ; le volume se monte
# sur /var/lib/postgresql). Sommes de contrôle des données activées par défaut à l'initdb (ADR-0015).
# gosu ne sert qu'à quitter root au démarrage ; inutile ici, il est retiré (Trivy : binaire Go
# compilé avec une bibliothèque standard vulnérable). Les scripts de db/init créent les rôles.
FROM postgres:18.6-alpine3.24@sha256:123b17998ccaf47e53b502e8c6a1e79afd8f579c6f3eec83c563da026f957395
# Correctifs Alpine publiés après l'image de base (Trivy : krb5-libs, CVE-2026-107364 et
# suivantes, corrigées en 1.22.3-r0).
RUN apk upgrade --no-cache  && rm -f /usr/local/bin/gosu
COPY --chown=root:root --chmod=0555 init/ /docker-entrypoint-initdb.d/
USER postgres
