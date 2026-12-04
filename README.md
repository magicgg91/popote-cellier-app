# Popote & Cellier

Application web auto-hébergée pour la cuisine et la maison : recettes, garde-manger et cave (vins et spiritueux). Pensée pour le téléphone, installable comme application (PWA), en français.

> Le projet démarre : cette version contient le socle (connexion, comptes, modules, préférences), les recettes (saisie, import par lien ou copier-coller, export), l'accueil à tuiles et le mode cuisine. Le garde-manger et la cave arrivent ensuite.

## Installation (Docker Compose)

```bash
mkdir popote-cellier && cd popote-cellier
curl -O https://raw.githubusercontent.com/magicgg91/popote-cellier-app/main/compose.yaml
mkdir data && sudo chown 10001:10001 data
```

Remplissez les quatre variables de `compose.yaml` (adresse publique et client Authelia, voir plus bas), puis :

```bash
docker compose up -d
```

L'application écoute sur le port 8000. Placez-la derrière un proxy inverse en HTTPS. `compose.yaml` contient le secret du client : `chmod 600 compose.yaml`.

Mise à jour : `docker compose pull && docker compose up -d`.

## Configuration

Toute la configuration passe par des variables d'environnement. Seules les quatre variables marquées « À remplir » sont nécessaires ; les autres ont une valeur par défaut qui convient. Référence complète : [`.env.example`](.env.example).

| Variable | Rôle | Défaut |
| --- | --- | --- |
| `APP_URL` | **À remplir.** Adresse publique, sans `/` final | vide |
| `OIDC_ISSUER` | **À remplir.** Adresse d'Authelia (émetteur OpenID Connect), sans `/` final | vide |
| `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` | **À remplir.** Identifiants du client déclaré dans Authelia | vides |
| `OIDC_ADMIN_GROUP` | Facultatif. Groupe des administrateurs | vide : le premier compte connecté |
| `OIDC_ALLOWED_GROUPS` | Facultatif. Groupes autorisés, séparés par des virgules | vide : tous |
| `OIDC_SCOPES` | Portées demandées | `openid profile email groups` |
| `SESSION_SECRET` | Clé de signature des sessions | générée dans `DATA_DIR/session.key` |
| `LOG_LEVEL` | Niveau de journalisation | `info` |
| `DATA_DIR` | Dossier des données (base SQLite, photos) | `/data` dans l'image |
| `AUTH_DEV_USER` | Développement seulement : connexion automatique sans OIDC | vide |

Sans `OIDC_ISSUER` ni `AUTH_DEV_USER`, personne ne peut se connecter.

### Exemple de client Authelia

Pour générer le secret du client et son condensé :

```bash
docker run --rm authelia/authelia:latest authelia crypto hash generate pbkdf2 --variant sha512 --random --random.length 72 --random.charset rfc3986
```

Le mot de passe affiché (« Random Password ») va dans `OIDC_CLIENT_SECRET` ; le condensé (« Digest ») dans la configuration d'Authelia ci-dessous.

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

## Sur le téléphone

- **Installer** : ouvrez l'application dans le navigateur du téléphone, puis « Ajouter à l'écran d'accueil ». L'installation, l'écran maintenu allumé du mode cuisine et la consultation hors ligne demandent une adresse en HTTPS.
- **Mode cuisine** : depuis une fiche, « Passer en mode cuisine » affiche les étapes une par une en grand, avec les ingrédients à cocher et les minuteurs. L'écran reste allumé tant que le mode est ouvert. Les minuteurs continuent si l'on change d'étape ou de page ; l'avancement est gardé un jour sur l'appareil.
- **Hors ligne** : les recettes déjà ouvertes restent consultables sans réseau, mode cuisine compris. Les modifications demandent le réseau. Les données gardées sur l'appareil sont effacées à la déconnexion.

## Sur la tablette et l'ordinateur

- **Mise en page** : à partir d'une tablette, la barre du bas devient un menu sur le côté et l'accueil passe sur quatre colonnes. Sur ordinateur, la liste des recettes reste à gauche et la fiche choisie s'ouvre à droite.
- **Mode cuisine** : sur une tablette en paysage, l'étape et la liste des ingrédients s'affichent côte à côte, sans onglets.
- **Saisie** : l'édition d'une recette se fait sur deux colonnes. On peut glisser une photo sur la zone prévue ou la coller (Ctrl + V), et enregistrer avec Ctrl + Entrée. La touche « / » place le curseur dans la recherche.
- **Accueil** : ses tuiles se choisissent dans Réglages, « Personnaliser l'accueil ».

## Importer une recette

Depuis la liste des recettes, le bouton d'import (ou « Importez-la » sur la page de création) propose deux façons :

- **Depuis un lien** : l'application lit les données de recette que publient la plupart des sites (format schema.org : Marmiton, 750g, Cuisine AZ…), et télécharge la photo.
- **Copier-coller** : le texte collé est découpé par des règles simples (titre, « Pour 6 personnes », durées, intertitres « Ingrédients » et « Préparation », étapes numérotées). Aucun service extérieur ni modèle de langue.

Rien n'est enregistré avant la relecture : chaque champ y porte une pastille (« Lu sur la page », « Déduit », « À vérifier ») et les lignes d'ingrédients douteuses montrent le texte d'origine. Une recette déjà importée depuis la même page est signalée. Après l'enregistrement, chaque champ garde sa provenance (source, date) tant qu'il n'est pas modifié.

Une fois l'application installée sur Android, elle apparaît dans le menu « Partager » du navigateur : partager une page de recette ouvre directement la relecture.

Le serveur ne lit que des sites publics (http ou https, ports standard) : les adresses du réseau local sont refusées. Il doit pouvoir joindre ces sites ; derrière un pare-feu sortant, autorisez les domaines des sites et de leurs images.

## Sauvegarde

Tout l'état de l'application est dans le dossier `data/` (base SQLite et dossier `photos/`) : sauvegardez-le.

**Export** : Réglages, « Mes données », télécharge une archive ZIP lisible sans l'application :

- `export.json` : toutes les recettes (ingrédients, étapes, étiquettes, provenance des champs importés), les photos utilisées, et les données personnelles (favoris, notes sur 5, commentaires, historique « cuisinée le », réglages, accueil) ;
- `photos/` : chaque photo en pleine taille, nommée par son identifiant, celui que citent les recettes.

« Exporter mes données » donne les données personnelles de son compte ; « Exporter les données de la famille », réservé aux administrateurs, celles de tous les comptes. Le champ `version` du fichier indique son format. L'export complète la sauvegarde du dossier `data/` sans la remplacer.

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
