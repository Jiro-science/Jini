# Mails en local (jamais sur un serveur) : image officielle, avec les correctifs
# Alpine publiés après elle (Trivy : busybox, openssl).
FROM axllent/mailpit:v1.35.1
# Date des correctifs : la changer refait la couche, que le cache de la CI garderait sinon.
ARG PATCHED_ON=2026-12-19
RUN echo "Correctifs du $PATCHED_ON" && apk upgrade --no-cache
USER 1000:1000
