FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/data

WORKDIR /app

# Fuseaux horaires, pour la variable TZ.
RUN apt-get update && apt-get install -y --no-install-recommends tzdata && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY web ./web

# Commit et dépôt de la construction, pour Réglages › À propos et la vérification des mises à jour.
ARG GIT_COMMIT=""
ARG SOURCE_REPO=""
ENV POPOTE_COMMIT=$GIT_COMMIT \
    POPOTE_SOURCE=$SOURCE_REPO

# Utilisateur sans privilèges ; le dossier des données doit lui appartenir (UID 10001).
RUN groupadd --system --gid 10001 popote \
    && useradd --system --uid 10001 --gid 10001 --no-create-home popote \
    && mkdir -p /data && chown popote /data
USER popote

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"

# En-têtes X-Forwarded-* lus seulement depuis les proxies de FORWARDED_ALLOW_IPS (lu par uvicorn ;
# 127.0.0.1 par défaut) : un client direct ne peut pas se faire passer pour une autre adresse.
CMD ["uvicorn", "--factory", "app.main:create_app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
