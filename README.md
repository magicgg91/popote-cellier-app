# Popote & Cellier

Application web auto-hébergée pour la cuisine et la maison : recettes, stock du garde-manger et cave à vins et spiritueux. Pensée pour le téléphone, installable comme application (PWA), en français et en anglais (au choix de chaque compte). Un seul conteneur Docker, une base SQLite.

- **Recettes** : saisie, import par lien ou copier-coller, mode cuisine pas à pas avec minuteurs, vins de la cave qui vont avec, calories et nutriments par personne (table Ciqual, à activer par compte).
- **Planning** : les repas de la semaine, communs au foyer, avec des idées tirées du stock et des favorites oubliées, et les courses de la semaine comparées au stock repas par repas.
- **Repas partagés** : un repas, un seul lien d'invitation envoyé par message, des réponses sans compte (prénom, oui / peut-être / non, combien de personnes), les comptes d'autres foyers invités par leur nom, et qui apporte quoi, compté par type (une recette du livre compte dans les courses, une bouteille de la cave est repérée sur sa fiche).
- **Stock** : produits, lots et dates par foyer, scan du code-barres (Open Food Facts), saisie rapide, recettes faisables avec ce qu'il y a, ingrédients retirés après la cuisson.
- **Cave** : vins et spiritueux, ajout par photo de l'étiquette, code-barres ou fiche de La Maison du Whisky, période de garde, bouteilles entamées, casiers, dégustations, vins à racheter, fiches complétées par GrapeMinds.
- **Autour** : accueil à tuiles, notifications et résumé du jour sur le téléphone, consultation et modifications sans réseau, statistiques de la cave et des recettes, envoi des courses vers Listo, recettes et bouteilles partagées par un lien public ouvert sans compte, « Quoi de neuf » après chaque mise à jour.
- **Famille** : comptes par personne (mot de passe, double authentification, fournisseur OIDC en option), foyers partagés avec des accès réglés par personne, modules activables par compte, export et restauration.

Le [guide d'utilisation](web/guide/fr/index.md) ([en anglais](web/guide/en/index.md)) est servi par l'application (Réglages › Aide) et se lit aussi ici.

## Installation (Docker Compose)

```bash
mkdir popote-cellier && cd popote-cellier
curl -O https://raw.githubusercontent.com/magicgg91/popote-cellier-app/main/compose.yaml
mkdir data && sudo chown 10001:10001 data
(umask 077; echo "POPOTE_SECRET_KEY=$(openssl rand -base64 32)" > .env)
```

`.env` garde la clé maîtresse, le seul secret de l'installation : elle chiffre ce que la base garde de secret (clé des sessions, secret OIDC, clés d'API, double authentification). Rangez-en une copie à part, hors des sauvegardes du dossier `data`.

Mettez votre adresse dans `POPOTE_PUBLIC_URL` (`compose.yaml`), puis :

```bash
docker compose up -d
```

L'application écoute sur le port 8000, publié sur `127.0.0.1` seulement : elle n'est pas joignable en direct depuis le réseau. Placez-la derrière un proxy inverse en HTTPS (sur l'hôte, il vise `127.0.0.1:8000` ; dans un conteneur du même réseau Docker, retirez `ports` et visez `popote-cellier:8000`), puis ouvrez-la : le premier écran crée le compte administrateur. Faites-le tout de suite après le premier démarrage, avant d'ouvrir l'adresse aux autres : tant qu'aucun compte n'existe, la première personne qui arrive le crée.

**Proxy inverse** : donnez son adresse vue du conteneur dans `FORWARDED_ALLOW_IPS` (par exemple l'adresse du conteneur du proxy sur le réseau Docker, ou la passerelle du réseau si le proxy tourne sur l'hôte). Sans elle, toutes les requêtes semblent venir du proxy : la limite des tentatives de connexion par adresse IP vaut alors pour tout le monde à la fois. N'y mettez jamais `*` : n'importe quel client pourrait alors choisir l'adresse sous laquelle il se présente.

Mise à jour : `docker compose pull && docker compose up -d`. `compose.yaml` ne contient aucun secret.

**Surveillance** : l'image porte son propre `HEALTHCHECK`, qui appelle `/api/health` (la base répond) toutes les 30 secondes ; `docker ps` affiche alors `healthy` ou `unhealthy`. Il marche même sans rien dans `compose.yaml`. Pour changer l'intervalle, le délai ou le nombre d'essais, décommentez le bloc `healthcheck` de `compose.yaml` ; pour le couper, `healthcheck: { disable: true }`.

## Configuration

Toute la configuration passe par des variables d'environnement, toutes visibles dans `compose.yaml`. Référence complète : [`.env.example`](.env.example).

| Variable | Rôle | Défaut |
| --- | --- | --- |
| `POPOTE_PUBLIC_URL` | **À remplir.** Adresse publique, avec `https://`, sans `/` final | vide : refus de démarrer |
| `POPOTE_SECRET_KEY` | **À remplir.** Clé maîtresse, 32 octets en base64 (`openssl rand -base64 32`), dans `.env` | vide : refus de démarrer |
| `FORWARDED_ALLOW_IPS` | Adresses ou réseaux du proxy inverse, seuls crus pour `X-Forwarded-For` et `X-Forwarded-Proto` (voir « Proxy inverse ») | `127.0.0.1` |
| `TZ` | Fuseau horaire (date du jour, heure du journal) | `UTC` |
| `POPOTE_SESSION_DAYS` | Durée d'une session sans se reconnecter, en jours | `30` |
| `POPOTE_OIDC` | `on` : connexion aussi par un fournisseur d'identité OIDC | désactivée |
| `POPOTE_OIDC_ISSUER` | Émetteur OIDC (adresse du fournisseur), en https | vide |
| `POPOTE_OIDC_CLIENT_ID` | Identifiant du client déclaré chez le fournisseur | `popote-cellier` |
| `POPOTE_OIDC_NAME` | Nom du fournisseur sur le bouton « Se connecter avec … » | `SSO` |
| `POPOTE_LOCAL_LOGIN` | `off` : plus de connexion par mot de passe, fournisseur seulement | activée |
| `POPOTE_UPDATE_CHECK` | `off` : plus de vérification des mises à jour (Réglages › À propos, API publique de GitHub, au plus toutes les 6 heures ; nouveautés à venir dans Quoi de neuf, au plus toutes les heures) | activée |
| `POPOTE_LOG_LEVEL` | Niveau du journal : `debug`, `info`, `warning`, `error` | `info` |
| `POPOTE_OLLAMA_URL` | Facultatif : se règle plutôt dans l'interface (Réglages › Modèle de la maison, administrateur). Serveur Ollama du modèle de la maison, proposé à tous pour lire les étiquettes de la cave (ex. `http://ollama:11434`) ; ce qui est enregistré dans l'interface le remplace. Chacun peut aussi relier son propre service d'IA dans Réglages › Connexions | vide |
| `POPOTE_OLLAMA_MODEL` | Modèle de vision d'Ollama, lui aussi réglable dans l'interface | `qwen2.5vl` |
| `POPOTE_MCP` | `on` : ouvre la porte `/mcp` des assistants IA (Claude…), voir plus bas | désactivée |
| `POPOTE_MCP_SITES` | Sites où un assistant peut renvoyer la personne après l'accord (sous-domaines compris ; localhost toujours) | `claude.ai,claude.com` |
| `DATA_DIR` | Dossier des données | `/data` dans l'image |

Le dossier des données contient la base SQLite et les photos, aucun secret en fichier. Sauvegardez-le en entier, et la clé de `.env` à part.

**Secrets dans les sauvegardes.** La base garde, chiffrés par `POPOTE_SECRET_KEY`, la clé des sessions, le secret du client OIDC, les codes de double authentification et les clés d'API de chacun (Réglages › Connexions). Une sauvegarde du dossier des données ne permet pas de les lire sans la clé. Si la clé est perdue ou remplacée, chacun ressaisit ses clés d'API et refait sa double authentification, l'admin ressaisit le secret OIDC, et tout le monde se reconnecte.

## Comptes et connexion

- **Premier lancement** : l'écran « Bienvenue » crée le compte administrateur (identifiant et mot de passe d'au moins 10 caractères).
- **Autres comptes** : Réglages, « Comptes de la famille », « Ajouter un compte ». Un mot de passe provisoire s'affiche une fois ; la personne le remplace à sa première connexion.
- **Double authentification** : facultative, pour chacun dans Réglages › Mon compte › Sécurité : un code à 6 chiffres d'une application d'authentification, et dix codes de secours à usage unique.
- **Tentatives** : cinq erreurs en quinze minutes pour un même compte depuis une même adresse IP la bloquent quinze minutes, et vingt erreurs bloquent l'adresse IP. Au-delà de dix erreurs sur un compte, toutes adresses confondues, chaque essai attend un délai qui double (cinq minutes au plus) : personne ne peut verrouiller le compte d'un autre. Ces compteurs sont gardés en mémoire : un redémarrage les remet à zéro, et l'application tourne en un seul processus.
- **Mots de passe** : au moins 10 caractères, refusés s'ils figurent parmi les plus courants ; gardés hachés par scrypt (paramètres OWASP, environ 128 Mio de mémoire par calcul : laissez au conteneur au moins 512 Mio).
- **Sessions** : gardées sur le serveur, qui n'en stocke qu'une empreinte. Une session non utilisée pendant 7 jours se ferme, et aucune ne dure plus de `POPOTE_SESSION_DAYS`. Se déconnecter ferme la session sur le serveur, désabonne le téléphone des notifications et efface les données gardées par le navigateur. Mon compte › Sécurité montre les sessions ouvertes et les ferme sur les autres appareils ; changer de mot de passe les ferme aussi.
- **Journal de sécurité** : connexions, échecs, changements de mot de passe ou de double authentification, comptes créés, modifiés ou supprimés, restaurations… Gardé un an, il se lit dans Administration › Réglages › Journal de sécurité et part aussi dans le journal du serveur.
- **Suppression d'un compte** : dans la fiche du compte, l'administrateur le supprime définitivement en recopiant son identifiant. Ses données personnelles partent avec lui ; un foyer où il était seul est supprimé, un foyer partagé passe à un autre membre, et les recettes de la famille restent, sans auteur.

### Connexion avec un fournisseur d'identité (facultative)

Avec un fournisseur OpenID Connect à la maison, chacun peut aussi se connecter par son compte chez ce fournisseur.

1. Chez le fournisseur, déclarez un client confidentiel :
   - **adresse de retour** : `{POPOTE_PUBLIC_URL}/auth/callback` (ex. `https://popote.exemple.fr/auth/callback`) ;
   - **portées** : `openid profile` ;
   - **PKCE** obligatoire, méthode `S256` ;
   - **authentification du client** : `client_secret_basic` (secret envoyé en HTTP Basic) ;
   - **secret** : une longue chaîne au hasard, par exemple `openssl rand -base64 48`.
2. Dans `compose.yaml`, décommentez `POPOTE_OIDC`, `POPOTE_OIDC_ISSUER`, et si besoin `POPOTE_OIDC_CLIENT_ID` et `POPOTE_OIDC_NAME`, puis `docker compose up -d`. `docker logs popote-cellier` doit dire « Connexion avec … activée » ; sinon, le message dit ce qui manque.
3. Connecté en administrateur par mot de passe, saisissez le secret du client dans Administration › Réglages. Il est gardé chiffré en base et n'est plus jamais affiché (seulement ses quatre derniers caractères). Le bouton « Se connecter avec … » apparaît dès qu'il est enregistré.

Quel compte s'ouvre :

- le compte déjà relié à cette identité du fournisseur (son `sub`) ;
- sinon, une **demande de compte** part à l'admin, qui l'accepte (en corrigeant l'identifiant et le nom) ou la refuse.

Un compte à mot de passe n'est jamais relié d'office d'après son identifiant : la personne, connectée, le relie elle-même dans Mon compte › Sécurité, « Relier à … », mot de passe redonné. Dans « Comptes de la famille », l'admin peut délier un compte.

La double authentification faite chez le fournisseur (`amr` contient `mfa`) suffit : Popote ne redemande alors pas son propre code.

Pour réserver un compte au fournisseur, l'admin choisit « … seulement » dans sa fiche ; pour tout le monde, `POPOTE_LOCAL_LOGIN=off`. Dans les deux cas, les sessions ouvertes par mot de passe sont fermées. Il reste toujours au moins un administrateur actif qui se connecte par mot de passe, pour le jour où le fournisseur est en panne (avec `POPOTE_LOCAL_LOGIN=off`, retirez la ligne pour le retrouver).

### Plus aucun admin ne peut se connecter

```bash
docker exec popote-cellier python -m app.rescue <identifiant>
```

Le compte redevient administrateur, actif, avec mot de passe ; sa double authentification est retirée et un mot de passe provisoire s'affiche.

### Mise à jour depuis une version précédente

**Clés en fichiers (`secret.key`, `session.key`, `oidc-client-secret`).** Les versions précédentes les gardaient dans le dossier des données. Au démarrage, `session.key` et `oidc-client-secret` passent en base, chiffrés, et les fichiers sont supprimés. `secret.key` est encore lu, avec un avertissement dans le journal, jusqu'à ce que sa valeur soit copiée dans `.env` :

```bash
(umask 077; echo "POPOTE_SECRET_KEY=$(sudo cat data/secret.key)" > .env)
```

Ajoutez la ligne `POPOTE_SECRET_KEY` de `compose.yaml` (ci-dessus) à votre copie, puis `docker compose up -d` : la clé étant la même, `secret.key` est supprimé. Avec une clé différente, l'application refuse de démarrer plutôt que de perdre les secrets.

Les anciennes variables (`APP_URL`, `OIDC_ISSUER`, `OIDC_CLIENT_SECRET`, `AUTH_DEV_USER`…) ne sont plus lues : l'application refuse de démarrer et dit laquelle remplacer. Les comptes déjà créés par OIDC restent reliés à leur identité et passent « fournisseur seulement » ; leur identifiant devient celui du fournisseur, ou `compte-<numéro>` s'il ne convient pas. Pour en faire un compte à mot de passe : `python -m app.rescue` (ci-dessus).

## Navigateurs pris en charge

Les versions récentes de Safari (iOS et macOS 17.5 ou plus), Chrome, Edge, Firefox et Samsung Internet. Sur un navigateur plus ancien qui ne connaît pas `light-dark()`, les couleurs du thème clair s'appliquent toujours. Les notifications sur iPhone demandent iOS 16.4 ou plus et l'application installée sur l'écran d'accueil.

Le serveur compresse lui-même ses réponses (gzip) : inutile de le faire dans le proxy inverse, qui peut les transmettre telles quelles.

## Sur le téléphone

- **Installer** : ouvrez l'application dans le navigateur du téléphone, puis « Ajouter à l'écran d'accueil ». L'installation, l'écran maintenu allumé du mode cuisine et la consultation hors ligne demandent une adresse en HTTPS.
- **Mode cuisine** : depuis une fiche, « Passer en mode cuisine » affiche les étapes une par une en grand, avec les ingrédients à cocher et les minuteurs. L'écran reste allumé tant que le mode est ouvert. Les minuteurs continuent si l'on change d'étape ou de page ; l'avancement est gardé un jour sur l'appareil.
- **Notifications** : la cloche de l'accueil signale ce qui demande attention (produit sous le seuil, date limite proche, vin à boire vite, envoi à Listo bloqué). Chacun peut recevoir un résumé par jour sur son téléphone, à l'heure choisie (Réglages › Notifications). Ces notifications du téléphone (Web Push) demandent une adresse en HTTPS et, sur iPhone, l'application ajoutée à l'écran d'accueil ; le serveur doit pouvoir joindre les services de notification des navigateurs (Google, Apple, Mozilla, Microsoft). Sa clé de signature est créée et gardée chiffrée en base.
- **Hors ligne** : la cave, le stock et les recettes de la personne restent consultables sans réseau, mode cuisine compris (`/api/offline`, mis à jour à l'ouverture et toutes les heures ; photos en option, dans Réglages › Hors ligne). Sans réseau, sortir ou ajouter une bouteille, changer un niveau ou une quantité du stock est noté sur l'appareil et envoyé dans l'ordre au retour du réseau ; une modification devenue impossible est signalée, sans rien changer. Le reste demande le réseau. Les données gardées sur l'appareil sont effacées à la déconnexion.

## Sur la tablette et l'ordinateur

- **Mise en page** : à partir d'une tablette, la barre du bas devient un menu sur le côté et l'accueil passe sur quatre colonnes. Sur ordinateur, la liste des recettes reste à gauche et la fiche choisie s'ouvre à droite.
- **Mode cuisine** : sur une tablette en paysage, l'étape et la liste des ingrédients s'affichent côte à côte, sans onglets.
- **Saisie** : l'édition d'une recette se fait sur deux colonnes. On peut glisser une photo sur la zone prévue ou la coller (Ctrl + V), et enregistrer avec Ctrl + Entrée. La touche « / » place le curseur dans la recherche.
- **Accueil** : ses tuiles se choisissent dans Réglages, « Personnaliser l'accueil ».

## Importer une recette

Depuis la liste des recettes, le bouton d'import (ou « Importez-la » sur la page de création) propose plusieurs façons :

- **Chercher sur les sites** : la recherche interroge en parallèle Marmiton, 750g, CuisineAZ, Ptitchef et Cookomix (une page de résultats chacun, à la demande de la personne) et lit titre, lien, vignette, note et durée dans leurs pages de résultats. Les vignettes passent par le serveur (hôtes d'images de ces six sites seulement). Une recette choisie est ensuite lue comme un lien collé. La même recherche s'ouvre depuis la liste des recettes, avec la saisie en cours.
- **Depuis un lien** : l'application lit les données de recette que publient la plupart des sites (format schema.org JSON-LD : Marmiton, 750g, Cuisine AZ…), et télécharge la photo. Si elles manquent ou sont incomplètes, [recipe-scrapers](https://github.com/hhursev/recipe-scrapers) prend le relais sur la page déjà téléchargée (lecteurs propres à chaque site, microdonnées, RDFa), sans jamais rien lire d'autre sur le réseau ; ses champs y sont notés de confiance moyenne.
- **Copier-coller** : le texte collé est découpé par des règles simples (titre, « Pour 6 personnes », durées, intertitres « Ingrédients » et « Préparation », étapes numérotées). Aucun service extérieur ni modèle de langue.

Rien n'est enregistré avant la relecture : chaque champ y porte une pastille (« Lu sur la page », « Déduit », « À vérifier ») et les lignes d'ingrédients douteuses montrent le texte d'origine. Une recette déjà importée depuis la même page est signalée. Après l'enregistrement, chaque champ garde sa provenance (source, date) tant qu'il n'est pas modifié.

Une fois l'application installée sur Android, elle apparaît dans le menu « Partager » du navigateur : partager une page de recette ouvre directement la relecture.

Le serveur ne lit que des sites publics (http ou https, ports standard) : les adresses du réseau local sont refusées. Il doit pouvoir joindre ces sites ; derrière un pare-feu sortant, autorisez les domaines des sites et de leurs images.

## Nutrition

Les calories et nutriments d'une recette (Réglages › Modules › Afficher la nutrition, désactivé par défaut) sont calculés hors ligne avec la [table de composition nutritionnelle Ciqual](https://ciqual.anses.fr) de l'Anses, livrée avec l'application (`app/data/ciqual.csv`, Licence Ouverte). Source : « Anses. 2025. Table de composition nutritionnelle des aliments Ciqual ». Les valeurs sont reprises telles quelles ; `scripts/ciqual.py` régénère le fichier depuis les classeurs publiés (français et anglais). Les correspondances usuelles (noms courants, poids d'une pièce, part mangée, densité) sont dans `app/data/nutrition_common.csv`. Aucun appel réseau.

## Foyers

Le stock et la cave appartiennent à un foyer (Réglages › Foyers). Une personne peut être dans plusieurs foyers.

- **Créer un foyer** : la personne qui le crée en devient propriétaire.
- **Entrer dans un foyer** : on le demande depuis « Autres foyers » ; le propriétaire accepte en choisissant les accès, ou refuse.
- **Accès** : pour chaque personne, le stock et la cave se règlent séparément (aucun, lire, modifier) ; la cave peut se limiter à certains types de bouteilles.
- **Copropriétaires** : le propriétaire peut en nommer ; ils règlent aussi les personnes et leurs accès. Il peut aussi donner la propriété à une autre personne du foyer, et reste alors dans le foyer avec le droit de modifier.

## Stock

Chaque foyer a son stock (onglet Stock). Avec plusieurs foyers, on choisit celui qu'on affiche ; l'application s'en souvient.

- **Emplacements** : Frigo, Congélateur, Placard et Cellier au départ ; on les renomme, en ajoute ou en retire dans Réglages › Foyers.
- **Produits et lots** : un produit peut avoir plusieurs lots, chacun avec sa quantité et ses dates (à consommer avant, de préférence avant).
- **Alertes** : « Bientôt périmés » (3 jours pour « à consommer avant », 7 pour « de préférence avant ») et « Sous le seuil » quand la quantité passe sous le seuil choisi.
- **Habituels** : les produits qu'on veut toujours avoir.
- **Scanner** (bouton +) : la caméra lit le code-barres, ou on le tape. Un produit déjà en stock s'ouvre pour ajouter un lot ; sinon la fiche est préremplie depuis [Open Food Facts](https://world.openfoodfacts.org) (nom, marque, quantité du paquet, photo), avec une pastille sur chaque champ lu, qui part dès qu'on le change.
- **Saisie rapide** (depuis l'écran du scanner) : « 6 œufs, 1 kg farine », un produit par ligne ou par virgule. L'aperçu rapproche chaque ligne d'un produit du foyer (singulier ou pluriel, début du nom, grammes et kilos…) et montre la quantité après ajout ; quand plusieurs produits conviennent, on choisit. Rien n'est ajouté avant de valider.
- **Que me manque-t-il ?** (sur une recette, pour le nombre de personnes choisi) : ce qui est dans le stock du foyer, ce qu'il faut acheter (« il manque 50 g »), et « Copier la liste de courses » à coller dans la saisie multi-articles de Listo. Un ingrédient mal reconnu se rattache au bon produit d'un geste ; Popote s'en souvient pour le foyer.
- **Après la cuisson** (fin du mode cuisine) : la liste des ingrédients à retirer du stock, quantités modifiables, le lot qui périme le plus tôt d'abord. Rien n'est retiré avant de valider.

Pour Open Food Facts, le serveur doit pouvoir joindre `world.openfoodfacts.org` et `images.openfoodfacts.org` ; seul le code-barres est envoyé. Sans réseau, on complète la fiche à la main. Sur les navigateurs sans lecteur de codes-barres intégré (iPhone, ordinateur), la lecture passe par [barcode-detector](https://github.com/Sec-ant/barcode-detector), servi par l'application elle-même (`web/vendor/`).

## Cave

La cave appartient elle aussi à un foyer (onglet Cave). Une fiche décrit un vin d'un millésime donné, ou un spiritueux ; elle a une ou plusieurs bouteilles, chacune avec son emplacement (casier ou non), sa contenance et sa provenance (achetée, avec prix et lieu d'achat, ou offerte). Détails : [La cave](web/guide/fr/cave.md).

- **Ajouter** : photo de l'étiquette, code-barres (Open Food Facts), adresse d'une fiche de La Maison du Whisky pour un spiritueux, ou saisie à la main. Rien n'est enregistré avant la relecture du brouillon, et chaque champ repris garde sa source.
- **Lire les étiquettes** : par le **modèle de la maison**, un modèle de vision d'Ollama sur votre réseau (réglé par l'administrateur dans Réglages › Modèle de la maison, ou par `POPOTE_OLLAMA_URL`), et/ou par le service d'IA de chacun, avec sa propre clé (Anthropic, OpenAI, Mistral, Google Gemini ou OpenRouter, dans Réglages › Connexions). Chacun choisit qui lit ses photos ; « Seulement à la maison » les garde sur le serveur.
- **GrapeMinds** : complète un vin (région, cépages, accords, période de garde estimée…) avec la clé de chacun ; un vin trouvé est gardé pour tout le foyer.
- **Suivi** : période de garde (trop tôt, à boire, bientôt passé, passé), bouteilles entamées et leur niveau, sorties (bue, offerte, cassée) avec « Annuler », dégustations et notes du foyer, liste « À racheter » commune au foyer.
- **Accès** : le propriétaire du foyer règle pour chacun la cave (aucun, lire, modifier), les types de bouteilles et, s'il le faut, les emplacements visibles.

**Accords** : sur une recette, « À boire avec » propose les bouteilles du foyer qui conviennent au plat (accords GrapeMinds ou saisis, sinon la couleur) ; sur la fiche d'un vin, l'onglet « Recettes » propose les recettes qui vont avec. Voir [Les recettes](web/guide/fr/recettes.md).

## Listo

Chaque compte peut relier son [Listo](web/guide/fr/listo.md) (Réglages › Connexions) et y envoyer les produits à racheter, chacun dans la liste de courses choisie, depuis le stock, la fiche d'un produit, « Que me manque-t-il ? » ou une recette. La connexion se fait par OAuth : Popote ne voit que les listes cochées dans Listo. Un envoi qui échoue parce que Listo ne répond pas est gardé et renvoyé plus tard.

## Liens publics

Une recette ou une bouteille se partage par un lien (`/p/<jeton>`) qui ouvre une page en lecture seule, sans compte : la fiche réduite à une liste blanche de champs (jamais de nom, de note personnelle, de stock, d'emplacement ni de prix ; rien de ce qui vient de GrapeMinds ou de La Maison du Whisky). Chacun retire ses liens dans Réglages › Liens publics ; l'administrateur les coupe tous d'un interrupteur. Les pages portent `noindex` et une politique de contenu stricte, et chaque adresse IP est limitée à 120 ouvertures par minute. Si un proxy inverse protège l'application par une authentification, laissez passer `/p/` pour que les liens s'ouvrent sans compte. Voir [Partager une recette ou une bouteille](web/guide/fr/partage.md).

Une invitation à un [repas partagé](web/guide/fr/repas.md) utilise les mêmes liens, avec un formulaire de réponse sans JavaScript ni compte. Chaque réponse reçoit un lien personnel ; le téléphone de l'invité s'en souvient par un cookie limité à cette invitation. Sept jours après le repas, les liens se ferment et les prénoms et mots des invités sans compte sont effacés.

## Assistants IA (MCP)

Avec `POPOTE_MCP=on`, Popote ouvre `/mcp`, une porte au protocole MCP (HTTP « streamable », JSON-RPC) : chacun peut relier Claude ou un autre assistant à son compte dans Réglages › Connexions › Assistants IA. L'accord passe par OAuth 2.1 (PKCE S256, inscription dynamique ou document d'application CIMD), sur un écran « Autoriser » qui redemande le mot de passe (et le code de double authentification) ; la personne choisit lecture seule ou lecture et écriture, et les modules visibles. Jetons d'une heure, renouvelés 30 jours, gardés hachés ; 120 appels par minute et par connexion. Aucun outil ne supprime, ni ne touche aux comptes, foyers, partages, liens publics, réglages, clés, exports ou à Listo. Chaque écriture est notée dans un journal de 30 jours. L'administrateur règle « Assistants IA » compte par compte, comme un module. Si un proxy inverse protège l'application, laissez passer `/mcp`, `/oauth/` et `/.well-known/oauth-*`. Voir [Utiliser Popote avec un assistant IA](web/guide/fr/assistants-ia.md).

## Statistiques et nouveautés

- **Statistiques** (onglet Stats) : la cave (bouteilles, payé, sorties, garde, entrées et sorties, pays…) et les recettes (cuisinées, favorites…), sur 3 mois, 12 mois ou depuis le début, avec le tableau des chiffres sous chaque graphique. Voir [Les statistiques](web/guide/fr/statistiques.md).
- **Quoi de neuf** : après chaque mise à jour, un bandeau sur l'accueil mène à Réglages › À propos › Quoi de neuf, la liste des nouveautés en phrases courtes. Elle vient de [`web/changelog.json`](web/changelog.json), écrit à la main à chaque PR.
- **Mises à jour** : Réglages › À propos dit si une nouvelle image est publiée (API publique de GitHub, au plus toutes les 6 heures ; `POPOTE_UPDATE_CHECK=off` pour couper). Quoi de neuf montre à l'administrateur les nouveautés de la dernière image publiée, pas encore installée (journal lu sur GitHub, au plus toutes les heures). Rien n'est jamais installé tout seul.

## Guide d'utilisation

Les pages du guide sont des fichiers Markdown de `web/guide/fr/` et `web/guide/en/` (selon la langue du compte), affichés par l'application (Réglages › Aide, route `#/aide`) et disponibles hors ligne ; leurs captures, en WebP, ne sont gardées qu'à la première lecture. L'application n'en lit qu'un sous-ensemble : titres, paragraphes, listes, encadrés (`>`), images seules sur leur ligne, liens vers une autre page (`stock.md`), un écran (`#/stock`) ou une adresse https, gras et code.

## Sauvegarde

Tout l'état de l'application est dans le dossier `data/` : la base SQLite `popote.sqlite3` et le dossier `photos/`. La base tourne en mode WAL : copier le fichier pendant une écriture, ou sans ses fichiers `-wal` et `-shm`, peut donner une copie incohérente. Deux façons sûres :

- arrêter le conteneur (`docker compose stop`), copier `data/`, puis le relancer ;
- ou, sans arrêt, faire d'abord une copie cohérente de la base par SQLite lui-même, puis sauvegarder `data/` :

```bash
docker exec popote-cellier python -c "import sqlite3; sqlite3.connect('/data/popote.sqlite3').execute(\"VACUUM INTO '/data/sauvegarde.sqlite3'\")"
```

`VACUUM INTO` refuse d'écraser un fichier existant : supprimez l'ancienne copie avant (`rm data/sauvegarde.sqlite3`). C'est `sauvegarde.sqlite3` qu'il faut alors restaurer, renommé en `popote.sqlite3`, conteneur arrêté. Gardez la clé `POPOTE_SECRET_KEY` de `.env` à part : sans elle, les secrets chiffrés de la base sont perdus.

**Export** : une archive ZIP lisible sans l'application :

- `export.json` : les recettes (ingrédients, étapes, étiquettes, provenance des champs importés), les foyers, le stock et la cave, et les données personnelles (favoris, notes, commentaires, historique « cuisinée le », réglages, accueil) ;
- `photos/` : chaque photo en pleine taille, nommée par son identifiant, celui que cite `export.json`.

« Exporter mes données » (Réglages › Mon compte) donne les données de son compte ; « Exporter les données de la famille », réservé aux administrateurs, celles de tous les comptes. Le champ `version` du fichier indique son format. L'archive ne contient ni mot de passe, ni clé d'API, ni connexion à Listo.

**Restauration** : un administrateur peut remettre un export de la famille, pour changer de serveur ou revenir en arrière (Administration › Réglages, « Restaurer depuis une archive »). Un aperçu montre ce que contient l'archive et ce que devient chaque compte (rapprochés par identifiant ; les absents sont créés sans mot de passe) avant toute modification ; une copie de la base actuelle est gardée 30 jours, avec un retour en arrière. Voir [Les comptes de la famille](web/guide/fr/comptes.md).

L'export et la restauration complètent la sauvegarde du dossier `data/` sans la remplacer.

## Accès réseau du serveur

Derrière un pare-feu sortant, le serveur n'a besoin que de ce que vous utilisez :

| Pour | Hôtes |
| --- | --- |
| Importer une recette par lien | les sites des recettes et de leurs images |
| Chercher une recette sur les sites | `www.marmiton.org`, `www.750g.com`, `www.cuisineaz.com`, `www.ptitchef.com`, `www.cookomix.com`, `www.cocktail.fr`, `www.1001cocktails.com` et leurs images (`assets.afcdn.com`, `static.750g.com`, `img.cuisineaz.com` ; les quatre derniers servent leurs images eux-mêmes) |
| Fiches produit et code-barres | `world.openfoodfacts.org`, `images.openfoodfacts.org` |
| Spiritueux de La Maison du Whisky | `www.whisky.fr` et l'hôte de ses photos |
| Bières d'Untappd | `untappd.com`, `assets.untappd.com` et son service de recherche (`*-dsn.algolia.net`) |
| Fiches de V and B (vins, bières, spiritueux) | `www.vandb.fr` et ses images (`s3.eu-central-1.amazonaws.com`) |
| Fiches de Whiskies du Monde (spiritueux) | `www.whiskiesdumonde.fr` |
| GrapeMinds | `api.grapeminds.eu` |
| Lecture des étiquettes par le service d'IA de chacun | `api.anthropic.com`, `api.openai.com`, `api.mistral.ai`, `generativelanguage.googleapis.com`, `openrouter.ai` |
| Modèle de la maison | votre serveur Ollama |
| Listo | l'adresse du Listo de chaque compte |
| Notifications sur le téléphone | les services Web Push des navigateurs (Google, Apple, Mozilla, Microsoft) |
| Vérification des mises à jour | `api.github.com` |

Les adresses choisies par les comptes (service d'IA personnel, serveur Listo, pages importées) ne peuvent joindre que des sites publics : le nom est résolu une seule fois, l'adresse vérifiée, et la connexion part vers cette adresse-là. Pour un service hébergé sur votre réseau (un Ollama personnel, un Listo chez vous), l'administrateur autorise son nom dans Administration › Réglages › Réseau local. Le modèle de la maison, réglé par l'administrateur, n'est pas concerné.

Seul ce qui est nécessaire part : le code-barres pour Open Food Facts, le domaine et le nom du vin pour GrapeMinds, la photo de l'étiquette pour le service d'IA choisi.

## Développement

Voir [`CLAUDE.md`](CLAUDE.md) pour la pile, l'arborescence et les conventions. Chaque PR ajoute en tête de [`web/changelog.json`](web/changelog.json) une entrée portant son numéro (vérifié par le workflow `Tests`).

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install --require-hashes -r requirements-dev.txt
python -m pytest
ruff check app tests && bandit -q -c pyproject.toml -r app && pip-audit --require-hashes -r requirements.txt
POPOTE_DEV_USER=dev DATA_DIR=./data uvicorn --factory app.main:create_app --reload
```

Les dépendances se déclarent dans `requirements.in` (production) et `requirements-dev.in` (tests et CI) ; `requirements.txt` et `requirements-dev.txt` en sont tirés avec toutes les dépendances indirectes et leurs empreintes :

```bash
pip-compile --generate-hashes --allow-unsafe --strip-extras requirements.in
pip-compile --generate-hashes --allow-unsafe --strip-extras requirements-dev.in
```

Les tests du front (`tests/test_front.py` : chaque écran sans erreur ni violation d'accessibilité grave, en clair et en sombre) demandent Chromium et axe-core ; sans eux, ils sont sautés :

```bash
python -m playwright install chromium
npm install --no-save --prefix /tmp/axe axe-core@4.14.1
POPOTE_AXE=/tmp/axe/node_modules/axe-core/axe.min.js python -m pytest tests/test_front.py
```

Dependabot propose chaque semaine, sur `dev`, les mises à jour des dépendances Python, des actions GitHub et de l'image de base. L'image Docker est reconstruite sans cache chaque lundi (et quand on relance le workflow à la main), ses paquets Debian sont mis à jour au moins une fois par jour, et elle n'est publiée que si trivy n'y trouve aucune vulnérabilité haute ou critique corrigée.

## Licence

[Apache-2.0](LICENSE)
