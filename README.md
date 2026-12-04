# Popote & Cellier

Application web auto-hébergée pour la cuisine et la maison : recettes, garde-manger, cave à vin et cave à spiritueux. Pensée pour le téléphone, installable comme application (PWA), en français.

> Le projet démarre : cette version ne contient que le socle technique.

## Installation (Docker Compose)

```bash
mkdir popote-cellier && cd popote-cellier
curl -O https://raw.githubusercontent.com/magicgg91/popote-cellier-app/main/compose.yaml
curl -o .env https://raw.githubusercontent.com/magicgg91/popote-cellier-app/main/.env.example
mkdir data && sudo chown 10001:10001 data
docker compose up -d
```

L'application écoute sur le port 8000 (variable `PORT`). Placez-la derrière un proxy inverse en HTTPS.

## Configuration

Toute la configuration passe par des variables d'environnement, décrites dans [`.env.example`](.env.example).

| Variable | Rôle | Défaut |
| --- | --- | --- |
| `PORT` | Port publié par `compose.yaml` | `8000` |
| `DATA_DIR` | Dossier des données (base SQLite, photos) | `/data` dans l'image |
| `LOG_LEVEL` | Niveau de journalisation | `info` |

## Sauvegarde

Tout l'état de l'application est dans le dossier `data/` : sauvegardez-le.

## Développement

Voir [`CLAUDE.md`](CLAUDE.md) pour la pile, l'arborescence et les conventions.

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest
DATA_DIR=./data uvicorn app.main:app --reload
```

## Licence

[Apache-2.0](LICENSE)
