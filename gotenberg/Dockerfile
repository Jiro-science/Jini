# Conversion en PDF (ADR-0047) : variante officielle de Gotenberg sans navigateur. Jini ne convertit
# que des fichiers de bureau et des images ; Chromium, inutile ici, apportait un millier d'alertes.
#
# Les deux programmes Go sont recompilés, à code égal (étiquettes officielles, commit figé), avec
# Go 1.27.5 et golang.org/x/net corrigés (CVE-2026-97044, 97047 à 97050, 97053). À retirer quand une
# version officielle les reprend.
FROM golang:1.27.5 AS binaires
# Sans l'état Git, comme l'image officielle : sinon le binaire s'annonce en « 8.0.0 » et Trivy lui
# prête des failles corrigées depuis longtemps.
ENV CGO_ENABLED=0 GOFLAGS=-buildvcs=false
WORKDIR /pdfcpu
RUN git init -q && git fetch -q --depth 1 https://github.com/pdfcpu/pdfcpu 35ea259eb27d5a607f797edd41fd8a9e50a1f818 \
 && git checkout -q FETCH_HEAD \
 && go build -trimpath -ldflags "-s -w -X main.version=v0.16.3 -X github.com/pdfcpu/pdfcpu/pkg/pdfcpu/model.VersionStr=v0.16.3" \
    -o /binaires/pdfcpu ./cmd/pdfcpu
WORKDIR /gotenberg
RUN git init -q && git fetch -q --depth 1 https://github.com/gotenberg/gotenberg 9857db83e074bf8b886f2b3dfce99dc9e68a828c \
 && git checkout -q FETCH_HEAD \
 && go get golang.org/x/net@v0.64.0 \
 && go build -trimpath -ldflags "-s -w -X github.com/gotenberg/gotenberg/v8/cmd.Version=8.40.0" \
    -o /binaires/gotenberg ./cmd/gotenberg-libreoffice

FROM gotenberg/gotenberg:8-libreoffice@sha256:ce2fc1d0a43de0ecc6bbaa2d1ec7b3df06384408dd74f5826c33eedfa4dec7ab
USER root
# Date des correctifs : la changer refait la couche, que le cache de la CI garderait sinon.
ARG PATCHED_ON=2026-12-19
RUN echo "Correctifs du $PATCHED_ON" && apt-get update && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/*
COPY --from=binaires /binaires/gotenberg /binaires/pdfcpu /usr/bin/
USER gotenberg
