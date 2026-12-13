# CLAUDE.md — conventions techniques

Ce dépôt est **public** et ne contient que le code. Ce fichier se limite aux conventions techniques.

## Règle de confidentialité

Rien de confidentiel dans ce dépôt :

- ni clé, ni mot de passe, ni jeton, ni fichier `.env` ;
- ni donnée personnelle (recettes, stock, cave, comptes), même dans les tests : jeux d'essai inventés seulement ;
- ni document de conception ou de suivi du projet (ils vivent ailleurs).

Toute configuration passe par des variables d'environnement, documentées dans `.env.example`. Rien de propre à une installation (domaine, adresse d'un serveur, nom d'un groupe) n'est écrit en dur.

## Pile

| Couche | Choix |
| --- | --- |
| Serveur | Python 3.12, FastAPI, uvicorn : un seul processus sert l'API JSON (`/api/…`) et les pages statiques |
| Base | SQLite par le module standard `sqlite3`, sans ORM |
| Pages | HTML, CSS et JavaScript natifs (modules ES), sans cadriciel ni étape de construction |
| Tests | pytest (`tests/`) |
| Livraison | Un conteneur Docker (`Dockerfile`, `compose.yaml`), image amd64 sur `ghcr.io/magicgg91/popote-cellier-app` |

**Aucun nouveau langage, cadriciel ou dépendance notable sans accord préalable du mainteneur**, arguments à l'appui. Les dépendances se déclarent, figées (`==`), dans `requirements.in` (production) et `requirements-dev.in` (tests et CI) ; `requirements.txt` et `requirements-dev.txt` en sont tirés par `pip-compile --generate-hashes --allow-unsafe --strip-extras`, avec empreintes.

## Arborescence

```
app/                 serveur Python
  main.py            création de l'application, routes
  config.py          lecture des variables d'environnement
  db.py              connexion SQLite et migrations
  migrations/        fichiers SQL numérotés
web/                 pages servies telles quelles
  css/popote.css     variables de thème et composants
  js/                modules ES
  i18n/fr.json       textes de l'interface
  guide/fr/          guide d'utilisation (Markdown) et ses captures
tests/               tests pytest
```

## Commandes

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install --require-hashes -r requirements-dev.txt
python -m pytest
ruff check app tests && bandit -q -c pyproject.toml -r app
POPOTE_DEV_USER=dev DATA_DIR=./data uvicorn --factory app.main:create_app --reload
docker build -t popote-cellier .
```

## Conventions

- **Base de données** : chaque changement de schéma est une nouvelle migration `app/migrations/NNNN_description.sql`. On ne modifie jamais une migration déjà fusionnée dans `main`. Clés étrangères actives, dates en texte ISO 8601 UTC.
- **API** : routes sous `/api/`, JSON en entrée et en sortie. Les pages statiques sont montées en dernier.
- **Interface** : français par défaut, prête pour l'anglais. Aucun texte en dur dans le HTML ou le JavaScript : une clé dans `web/i18n/fr.json`, posée par `data-i18n` ou `t("clé")`. Mobile-first, zones tactiles d'au moins 44 px, contraste AA, thèmes clair, sombre et auto (`data-theme`).
- **Sécurité des pages** : `textContent`, jamais `innerHTML` avec une donnée. Un `aria-label` sur chaque bouton-icône.
- **Données importées** : chaque champ importé garde sa provenance (source, date, confiance) et reste modifiable.
- **Validation** : aucune action à effet de bord sur des données (déduction, envoi vers un service tiers) sans confirmation de l'utilisateur.
- **Modules** : chaque module fonctionnel peut être désactivé par utilisateur ; le code d'un module ne suppose jamais qu'un autre est actif.
- **Guide d'utilisation** : toute fonction visible nouvelle ou changée met à jour sa page dans `web/guide/fr/` (et le sommaire `index.md`). Captures en WebP, sur des données inventées, 780 px de large au plus.
- **Quoi de neuf** : chaque PR ajoute en tête de `web/changelog.json` une entrée dont `version` est son numéro de PR (repère interne, jamais affiché : l'écran montre une section par entrée, titrée par sa date), avec des lignes courtes en français et en anglais, sans rien d'interne (`admin: true` pour une ligne réservée à l'administrateur). Le workflow `Tests` vérifie que la première entrée porte le numéro de la PR.
- **Tests** : toute fonction ou route nouvelle a ses tests ; `python -m pytest` et `ruff check app tests` passent avant chaque PR. Un écran nouveau entre dans `ROUTES` de `tests/test_front.py`.
- **Langue du code** : noms en anglais, commentaires, messages de commit et PR en français.

## Git

- Travail sur la branche `dev`, **une PR par phase** vers `main`, découpée en commits (un par étape, qui passe les tests). Jamais de push direct sur `main`.
- Le workflow `Tests` tourne sur chaque PR ; le workflow `Image Docker` construit et publie l'image à chaque merge sur `main`.
- La description de PR dit ce qui a changé, comment le vérifier, et les gestes manuels restants.
