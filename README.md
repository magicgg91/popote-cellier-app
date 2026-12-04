# Popote & Cellier

Application web auto-hébergée pour la cuisine et la maison : recettes, garde-manger, cave à vin et cave à spiritueux. Pensée pour le téléphone, installable comme application (PWA), en français.

> Le projet démarre : cette version contient le socle (connexion, comptes, modules, préférences) les recettes saisies à la main et l'accueil à tuiles. Le mode cuisine et l'import arrivent ensuite.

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
| `APP_URL` | Adresse publique, sans `/` final ; obligatoire avec OIDC | vide |
| `SESSION_SECRET` | Clé de signature des sessions | générée dans `DATA_DIR/session.key` |
| `OIDC_ISSUER` | Émetteur OpenID Connect ; vide désactive OIDC | vide |
| `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` | Identifiants du client OIDC | vides |
| `OIDC_SCOPES` | Portées demandées | `openid profile email groups` |
| `OIDC_ADMIN_GROUP` | Groupe des administrateurs ; vide : le premier compte | vide |
| `OIDC_ALLOWED_GROUPS` | Groupes autorisés, séparés par des virgules ; vide : tous | vide |
| `AUTH_DEV_USER` | Développement seulement : connexion automatique sans OIDC | vide |

Sans `OIDC_ISSUER` ni `AUTH_DEV_USER`, personne ne peut se connecter.

### Exemple de client Authelia

```yaml
identity_providers:
  oidc:
    clients:
      - client_id: popote-cellier
        client_name: Popote & Cellier
        client_secret: '$pbkdf2-sha512$...'   # condensé du secret mis dans OIDC_CLIENT_SECRET
        authorization_policy: two_factor
        redirect_uris:
          - https://popote.exemple.fr/auth/callback   # {APP_URL}/auth/callback
        scopes: [openid, profile, email, groups]
        require_pkce: true
        pkce_challenge_method: S256
        token_endpoint_auth_method: client_secret_basic
```

## Sauvegarde

Tout l'état de l'application est dans le dossier `data/` (base SQLite et dossier `photos/`) : sauvegardez-le.

## Développement

Voir [`CLAUDE.md`](CLAUDE.md) pour la pile, l'arborescence et les conventions.

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest
AUTH_DEV_USER=dev DATA_DIR=./data uvicorn --factory app.main:create_app --reload
```

## Licence

[Apache-2.0](LICENSE)
