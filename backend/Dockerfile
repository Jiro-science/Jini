# Construction du frontend React/Vite depuis la branche de démonstration.
# Le service Render conserve backend comme répertoire racine : on récupère donc
# le frontend depuis le dépôt public au même commit de branche.
FROM node:22-bookworm-slim AS frontend-build
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
 && update-ca-certificates \
 && rm -rf /var/lib/apt/lists/*
# Render donne ici le commit déployé : l'interface est celle de l'API, jamais une copie en cache.
ARG RENDER_GIT_COMMIT=
RUN echo "Interface : ${RENDER_GIT_COMMIT:-dernier commit}" \
 && git clone --depth 1 --branch test/render-demo https://github.com/Jiro-science/Jini.git /frontend \
 && if [ -n "$RENDER_GIT_COMMIT" ]; then \
      cd /frontend && git fetch --depth 1 origin "$RENDER_GIT_COMMIT" && git checkout -q FETCH_HEAD; \
    fi
WORKDIR /frontend/frontend
RUN npm ci && npm run build

# Étape 1 : installe les dépendances Python figées par uv.lock.
FROM python:3.13.18-slim-trixie AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
COPY alembic.ini ./
RUN uv sync --locked --no-dev --no-editable

# Étape 2 : image d'exécution minimale, sans uv ni outils de build, utilisateur non root.
FROM python:3.13.18-slim-trixie AS runtime
RUN apt-get update \
 && apt-get -y --no-install-recommends upgrade \
 && rm -rf /var/lib/apt/lists/* \
 && python -m pip uninstall --yes pip \
 && rm -rf /usr/local/lib/python3.13/ensurepip \
 && groupadd --system --gid 10001 jini \
 && useradd --system --uid 10001 --gid jini --no-create-home --shell /usr/sbin/nologin jini \
 && (getent group 1000 >/dev/null || groupadd --gid 1000 render-secrets) \
 && usermod --append --groups 1000 jini
WORKDIR /app
COPY --from=build --chown=root:root /app/.venv /app/.venv
COPY --from=build --chown=root:root /app/alembic.ini /app/alembic.ini
COPY --from=frontend-build --chown=root:root /frontend/frontend/dist /app/frontend
COPY start-render.sh /app/start-render.sh
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
USER jini
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=2).status == 200 else 1)"]
CMD ["sh", "/app/start-render.sh"]
