# Envoyer à Listo

Popote envoie les produits à racheter vers vos listes de courses Listo : chaque produit dans la liste de votre choix, avec sa quantité. Listo le range dans son rayon habituel. Un article déjà dans la liste et non coché n'est pas doublé ; un article coché (acheté la dernière fois) est remis dans la liste avec la nouvelle quantité.

## Relier votre Listo

Dans Réglages › Mon compte › Connexions, touchez le bloc Listo pour l'ouvrir :

1. **Adresse de votre Listo** : par exemple `https://listo.exemple.fr`, puis « Enregistrer ». Chaque compte Popote choisit son Listo.
2. **Connecter Listo** : Listo s'ouvre sur l'écran « Autoriser un assistant IA ». C'est normal : c'est ainsi que Listo appelle toutes les applications qui s'y connectent. Choisissez « Lecture et écriture », puis « Certaines listes » et cochez vos listes de courses. Confirmez qui vous êtes dans Listo (par votre mot de passe, ou par votre fournisseur d'identité si votre compte Listo s'y connecte ainsi), puis « Autoriser ».
3. De retour dans Popote, le bloc Listo est ouvert et indique « Connecté ».

![Le réglage Listo, connecté](images/listo-reglage.webp)

> Sur iPhone, l'application installée sur l'écran d'accueil ouvre Listo dans une fenêtre à part. Après « Autoriser », fermez cette fenêtre : de retour dans Popote, la connexion se termine d'elle-même, en quelques secondes. Faites-le dans la minute qui suit, sinon recommencez « Connecter Listo ». Il suffit de le faire une fois : ensuite, tout se fait depuis le téléphone, sans repasser par Listo.

Popote ne voit que les listes que vous avez cochées. Pour en ajouter une, reconnectez Listo et cochez-la.

## Envoyer des produits

« Envoyer à Listo » se trouve partout où l'on peut copier la liste de courses :

- **Stock**, filtres « Sous le seuil » et « Habituels » : les produits affichés ;
- **fiche d'un produit** : ce produit seul ;
- **Que me manque-t-il ?** : les ingrédients cochés ;
- **recette, sans le module Stock** : « Liste de courses », puis les ingrédients cochés.

Une fenêtre montre ce qui va partir. Pour chaque produit :

- **la case** : décochez ce que vous ne voulez pas envoyer ;
- **le nom** : modifiable. Une recette demande « Oignon émincé », vous achetez des « Oignons » : changez le nom avant d'envoyer. Popote s'en souvient : la prochaine fois, « Oignons » et la liste choisie sont proposés d'office ;
- **la quantité** : préremplie (ce qui manque pour revenir au seuil, ou la quantité de la recette), modifiable. Laissée vide, Listo garde la quantité qu'il connaissait ;
- **la liste** : si vous en avez plusieurs. Popote propose la dernière liste choisie pour ce produit ; « Tout vers » met tous les produits dans la même liste.

![La fenêtre d'envoi](images/listo-envoi.webp)

Rien ne part avant « Envoyer ». Ensuite, chaque produit indique ce qui s'est passé : ajouté (avec son rayon quand Listo le connaît), remis dans la liste, déjà dans la liste, ou refusé par Listo avec sa raison.

« Copier » reste disponible à côté, pour coller la liste ailleurs.

## Quand Listo ne répond pas

Si Listo ne répond pas au moment d'envoyer, l'envoi n'est pas perdu : il est gardé et repart tout seul dès que Listo répond, sans rien vous redemander. Popote réessaie toutes les 5 minutes, pendant 7 jours au plus. « Annuler l'envoi » le retire tant qu'il n'est pas parti.

![Envoi gardé pendant que Listo ne répond pas](images/listo-attente.webp)

Si Listo ne répond pas dès l'ouverture de la fenêtre, vos listes ne peuvent pas s'afficher : cochez les produits puis « Mettre en attente ». Chaque produit ira dans sa liste habituelle, sinon dans la dernière liste utilisée.

Tant qu'un envoi attend, l'accueil le signale (à vous seulement). Réglages › Mon compte › Connexions › Listo montre les envois en attente : « Annuler », ou « Réessayer maintenant ». Un envoi qui n'a pas pu partir en 7 jours est abandonné et signalé au même endroit, jusqu'à ce que vous le masquiez. Déconnecter Listo annule les envois en attente.

## La tuile « Courses » de l'accueil

Une fois Listo connecté, Réglages › Accueil propose la tuile « Courses » (sous « Autres tuiles »). Elle donne le nombre d'articles à acheter dans une liste de courses Listo, lu à chaque ouverture de l'accueil. Toucher la tuile ouvre la liste dans Listo.

- **En moitié** : le nombre et le nom de la liste.
- **En pleine largeur** : le nombre à gauche, les trois premiers articles à droite.
- **La liste** : touchez la tuile dans Réglages › Accueil. Par défaut, c'est la liste où sont partis vos derniers envois ; vous pouvez en choisir une autre. Pour suivre plusieurs listes, ajoutez une tuile par liste (trois au plus).

![Tuiles « Courses » sur l'accueil](images/listo-tuile.webp)

Si Listo ne répond pas, la tuile affiche « — » ; si la connexion a été coupée, elle mène aux réglages pour reconnecter Listo.

## Couper la connexion

- Dans Popote : Réglages › Mon compte › Connexions › Listo › « Déconnecter Listo ».
- Dans Listo : Mon compte › Assistants IA › « Déconnecter ».

Si Listo coupe la connexion (mot de passe changé, connexion retirée), Popote affiche « La connexion à Listo a été coupée » : reconnectez Listo dans les réglages. Popote garde la connexion vivante d'elle-même, même si vous n'envoyez rien pendant des semaines.

## Pour l'administrateur

Sur le serveur Listo, `LISTO_MCP=on` doit être réglé. Si `LISTO_MCP_SITES` est réglé, ajoutez-y le site de Popote. Le serveur de Popote doit joindre Listo par son adresse https publique. Le compte Listo de chaque personne doit avoir la case « Assistants IA » cochée.
