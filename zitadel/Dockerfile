# Zitadel (ADR-0012) : image officielle, figée par empreinte, à laquelle on ajoute seulement le
# dossier d'amorçage /zitadel/bootstrap appartenant à l'utilisateur « zitadel » (uid 1000).
# L'image officielle n'a ni shell ni dossier inscriptible : sans ce dossier, il faudrait lancer
# Zitadel en root (comme l'exemple officiel) pour qu'il y écrive ses jetons d'amorçage.
#
# ZITADEL_PROGRAM : « corrige » (par défaut : CI, serveur) ou « officiel » (poste local, voir
# .env.example), qui évite une recompilation trop lourde pour un ordinateur de bureau.
ARG ZITADEL_PROGRAM=corrige
FROM alpine:3.25.0@sha256:69447917796609cfd4bc55d0e4989e311549510ca3c5ee4eb768e25dce5f78bc AS dossiers
RUN mkdir -p /zitadel/bootstrap && chmod 0750 /zitadel/bootstrap

# Programme recompilé, à code égal (v4.20.5, commit figé) et avec les commandes de Zitadel, pour
# reprendre Go 1.26.12, golang.org/x/net et compress corrigés (CVE-2026-78661, 97044, 97047 à 97049,
# 97053, 116591), que Zitadel n'a pas encore publiés (ADR-0013). Le commit et l'image officielle
# ci-dessous vont ensemble : les changer en même temps. À retirer dès qu'une version les corrige.
FROM golang:1.26.12-trixie AS go
FROM node:22-trixie AS programme
COPY --from=go /usr/local/go /usr/local/go
SHELL ["/bin/bash", "-euo", "pipefail", "-c"]
ENV PATH=/usr/local/go/bin:$PATH GOTOOLCHAIN=local GOFLAGS="-mod=mod -buildvcs=false" CI=true \
    NX_NO_CLOUD=true NX_DAEMON=false NX_TUI=false COREPACK_ENABLE_DOWNLOAD_PROMPT=0 \
    CYPRESS_INSTALL_BINARY=0 PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
WORKDIR /src
# Une étape à la fois : Zitadel lance sinon quatorze compilations ensemble, et la mémoire manque.
# Une seule couche, vidée à la fin : le cache de la CI ne garde que le programme.
RUN apt-get update && apt-get install -y --no-install-recommends unzip && corepack enable \
 && git init -q && git fetch -q --depth 1 https://github.com/zitadel/zitadel 59827a8ec6dd0c23acbba5d0ebdf41fdc857d66c \
 && git checkout -q FETCH_HEAD \
 && go get golang.org/x/net@v0.64.0 github.com/klauspost/compress@v1.20.2 \
 && pnpm install --frozen-lockfile \
 && node -e 'const f="apps/api/project.json",fs=require("fs"),p=JSON.parse(fs.readFileSync(f));p.targets["generate-install"].options.parallel=false;fs.writeFileSync(f,JSON.stringify(p))' \
 && pnpm nx run-many -t generate build-console -p @zitadel/api --parallel=1 \
 && CGO_ENABLED=0 go build -trimpath -o /zitadel-corrige \
    -ldflags "-s -w -X github.com/zitadel/zitadel/cmd/build.version=v4.20.5 -X github.com/zitadel/zitadel/cmd/build.commit=59827a8" \
 && /zitadel-corrige --version \
 && cd / && rm -rf /src /root/go /root/.cache /root/.local /var/lib/apt/lists/*

FROM ghcr.io/zitadel/zitadel:v4.20.5@sha256:cb21fe73badfe44972bb24a66cf0ebce6a8dc63ab8ed24567af6b731bd8bbf45 AS officiel

FROM officiel AS corrige
COPY --from=programme --chmod=0755 /zitadel-corrige /app/zitadel

FROM ${ZITADEL_PROGRAM}
COPY --from=dossiers --chown=1000:1000 /zitadel /zitadel
USER 1000:1000
