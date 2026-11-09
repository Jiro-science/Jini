# Page de connexion de Zitadel (login v2, ADR-0012) : image officielle figée par empreinte, dont on
# retire les outils de gestion de paquets de Node (npm, npx, corepack, yarn). Inutiles à
# l'exécution (le serveur est lancé par node), ils embarquent des dépendances vulnérables
# signalées par Trivy (brace-expansion, undici). Même principe que pip dans l'image de l'API.
FROM ghcr.io/zitadel/zitadel-login:v4.20.2@sha256:09c1a6ea523818401f0740cca0991fc09166e5c2f15c6999f2806d2b5f4845eb
USER root
RUN rm -rf /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/corepack \
    /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack \
    /usr/local/bin/yarn /usr/local/bin/yarnpkg
USER nextjs
