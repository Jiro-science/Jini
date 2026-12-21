# API Jini (et plus tard le worker, même image).
# Étape 1 : installe les dépendances figées par uv.lock dans un environnement virtuel.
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
# Correctifs de sécurité Debian publiés après l'image de base ; pip et ses copies embarquées
# (urllib3, msgpack…) sont inutiles à l'exécution : retirés (Trivy).
# Points de montage du client OIDC (ADR-0011) et du jeton du compte de service (ADR-0020) :
# écrits par zitadel-config (uid 1000, celui de Zitadel), lus par l'API (groupe jini) ; setgid :
# les fichiers créés héritent du groupe jini.
RUN apt-get update \
 && apt-get -y --no-install-recommends upgrade \
 && rm -rf /var/lib/apt/lists/* \
 && python -m pip uninstall --yes pip \
 && rm -rf /usr/local/lib/python3.13/ensurepip \
 && groupadd --system --gid 10001 jini \
 && useradd --system --uid 10001 --gid jini --no-create-home --shell /usr/sbin/nologin jini \
 # Render expose ses secret files à l'utilisateur via le groupe 1000 (docs Render Docker secrets). \
 && (getent group 1000 >/dev/null || groupadd --gid 1000 render-secrets) \
 && usermod --append --groups 1000 jini \
 && mkdir -p /var/lib/jini/oidc /var/lib/jini/zitadel \
 && chown 1000:10001 /var/lib/jini/oidc /var/lib/jini/zitadel \
 && chmod 2750 /var/lib/jini/oidc /var/lib/jini/zitadel
WORKDIR /app
COPY --from=build --chown=root:root /app/.venv /app/.venv
COPY --from=build --chown=root:root /app/alembic.ini /app/alembic.ini
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=2).status == 200 else 1)"]
# --proxy-headers : l'adresse du client vient de X-Forwarded-For, que Caddy réécrit avec une
# seule adresse qu'il a déterminée (CF-Connecting-IP de confiance, sinon l'adresse de connexion).
# L'API n'est joignable que par le proxy (réseau edge), d'où la confiance à toute adresse source.
# --no-access-log : remplacé par le journal jini.acces (sans paramètres d'URL ni IP).
CMD ["uvicorn", "jini.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header", \
     "--no-access-log", "--proxy-headers", "--forwarded-allow-ips", "*"]
