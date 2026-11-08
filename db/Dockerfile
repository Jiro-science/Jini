# Base Jini : image officielle PostgreSQL, démarrée directement en utilisateur « postgres ».
# gosu ne sert qu'à quitter root au démarrage ; inutile ici, il est retiré (Trivy : binaire Go
# compilé avec une bibliothèque standard vulnérable). Les scripts de db/init créent les rôles.
FROM postgres:18.4-alpine3.24@sha256:9a8afca54e7861fd90fab5fdf4c42477a6b1cb7d293595148e674e0a3181de15
RUN rm -f /usr/local/bin/gosu
COPY --chown=root:root --chmod=0555 init/ /docker-entrypoint-initdb.d/
USER postgres
