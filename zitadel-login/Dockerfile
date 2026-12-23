# Page de connexion de Zitadel (login v2, ADR-0012) : image officielle figée par empreinte, dont on
# retire les outils de gestion de paquets de Node (npm, npx, corepack, yarn). Inutiles à
# l'exécution (le serveur est lancé par node), ils embarquent des dépendances vulnérables
# signalées par Trivy (brace-expansion, undici). Même principe que pip dans l'image de l'API.
FROM ghcr.io/zitadel/zitadel-login:v4.23.1@sha256:2b91af955f88d53391f2c9524435bb5c67ed69ed609c99d08eef96241ec54ea6
USER root
# Date des correctifs Alpine : la changer refait la couche, que le cache de la CI garderait sinon.
ARG PATCHED_ON=2026-12-19
RUN echo "Correctifs du $PATCHED_ON" && apk upgrade --no-cache
RUN rm -rf /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/corepack \
    /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack \
    /usr/local/bin/yarn /usr/local/bin/yarnpkg
USER nextjs
