# Mails en local (jamais sur un serveur) : image officielle figée par empreinte, avec les correctifs
# Alpine publiés après elle (Trivy : busybox, openssl).
FROM axllent/mailpit:v1.34.1@sha256:1c0beb8db617aa61841cfcbb166529a6c246f606059038e3b0bf08d609fbfb3d
# Date des correctifs : la changer refait la couche, que le cache de la CI garderait sinon.
ARG PATCHED_ON=2026-12-19
RUN echo "Correctifs du $PATCHED_ON" && apk upgrade --no-cache
USER 1000:1000
