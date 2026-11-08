# Base Jini : image officielle PostgreSQL, démarrée directement en utilisateur « postgres ».
# gosu ne sert qu'à quitter root au démarrage ; inutile ici, il est retiré (Trivy : binaire Go
# compilé avec une bibliothèque standard vulnérable). Les scripts de db/init créent les rôles.
FROM postgres:17.11-alpine3.24@sha256:3540c0362c809df084ffac0ae69fe794515f9de92692f02178bcdce0ef0302ac
RUN rm -f /usr/local/bin/gosu
COPY --chown=root:root --chmod=0555 init/ /docker-entrypoint-initdb.d/
USER postgres
