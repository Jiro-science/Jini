# Page de connexion de Zitadel (login v2, ADR-0012) : image officielle figée par empreinte, dont on
# retire les outils de gestion de paquets de Node (npm, npx, corepack, yarn). Inutiles à
# l'exécution (le serveur est lancé par node), ils embarquent des dépendances vulnérables
# signalées par Trivy (brace-expansion, undici). Même principe que pip dans l'image de l'API.
FROM ghcr.io/zitadel/zitadel-login:v4.20.3@sha256:8f730428dfd65cd8979d07ef4e34a59d44978e956692b7dbbc3bba4e4abb4f92
USER root
RUN rm -rf /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/corepack \
    /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack \
    /usr/local/bin/yarn /usr/local/bin/yarnpkg
USER nextjs
