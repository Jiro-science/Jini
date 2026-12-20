# Stockage local (RustFS, jamais sur un serveur) : image officielle figée par empreinte, avec les
# correctifs Alpine publiés après elle (Trivy : busybox, openssl).
FROM rustfs/rustfs:1.0.7@sha256:69bd3c4d8d79b74723bfd68c9fbd9085155d4d4b44a5a136d87502f3075cc68c
USER root
# Date des correctifs Alpine : la changer refait la couche, que le cache de la CI garderait sinon.
ARG PATCHED_ON=2026-12-19
RUN echo "Correctifs du $PATCHED_ON" && apk upgrade --no-cache
USER 10001:10001
