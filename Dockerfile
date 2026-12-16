# Image de base épinglée par empreinte (tenue à jour par Dependabot), reconstruite chaque semaine.
FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/data

WORKDIR /app

# Correctifs de sécurité de Debian, et fuseaux horaires pour la variable TZ.
# APT_DAY (la date du jour, donnée par le workflow) invalide le cache de cette étape une fois
# par jour : sans lui, « apt-get upgrade » restait repris du cache et les correctifs sortis
# depuis n'étaient jamais installés.
ARG APT_DAY=
RUN echo "Paquets Debian du ${APT_DAY:-jour}" && apt-get update && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
# Versions et empreintes vérifiées ; pip, inutile ensuite, quitte l'image.
RUN pip install --no-cache-dir --require-hashes -r requirements.txt \
    && pip uninstall -y pip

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
