# Proxy Jini : construit le frontend puis le sert avec Caddy.
# Contexte de build : la racine du dépôt.
FROM node:22.23.4-alpine3.24 AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json frontend/.npmrc ./
RUN npm ci --ignore-scripts
COPY frontend/ ./
RUN npm run build

FROM caddy:2.11.9-alpine AS runtime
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
