# Proxy Jini : construit le frontend puis le sert avec Caddy.
# Contexte de build : la racine du dépôt.
FROM node:22.23.4-alpine3.24 AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json frontend/.npmrc ./
RUN npm ci --ignore-scripts
COPY frontend/ ./
RUN npm run build

# Caddy recompilé avec golang.org/x/net corrigé (CVE-2026-78661, Trivy HIGH) : la v2.11.9
# publiée embarque x/net v0.60.0. Revenir au binaire officiel dès qu'une release de Caddy inclut
# x/net >= 0.62.0 (déjà le cas sur la branche principale de Caddy).
FROM caddy:2.11.9-builder-alpine@sha256:646fee578e680989ca5c7fd1ce6f1de574d19fd71ef2221810cc0510a9f40c86 AS caddy-build
# XCADDY_SETCAP=0 : pas de capacité cap_net_bind_service sur le binaire (port 8080, conteneur
# lancé avec cap_drop: ALL ; un binaire qui réclame une capacité ne peut alors pas s'exécuter).
RUN XCADDY_SETCAP=0 xcaddy build v2.11.9 --replace golang.org/x/net=golang.org/x/net@v0.62.0 --output /usr/bin/caddy

FROM caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0 AS runtime
COPY --from=caddy-build /usr/bin/caddy /usr/bin/caddy
RUN addgroup -S -g 10002 caddy-app \
 && adduser -S -D -H -u 10002 -G caddy-app caddy-app \
 && mkdir -p /var/lib/caddy-app \
 && chown caddy-app:caddy-app /var/lib/caddy-app
ENV XDG_DATA_HOME=/var/lib/caddy-app \
    XDG_CONFIG_HOME=/var/lib/caddy-app
COPY proxy/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv
USER 10002:10002
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/"]
