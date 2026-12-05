# Le stock

Le stock suit ce qu'il y a dans la maison : garde-manger, frigo, congélateur, produits ménagers. Il appartient à un [foyer](foyers.md).

## Le foyer affiché

Avec plusieurs foyers, le nom du foyer en haut de l'écran permet de changer de foyer ; Popote se souvient du dernier choisi. En lecture seule, le stock s'affiche sans rien à modifier.

## La liste

![La liste du stock](images/stock.webp)

Les produits sont rangés par emplacement (Frigo, Congélateur, Placard, Cellier au départ). Pour chacun : la quantité en stock et la date la plus proche.

- **Bientôt périmés** : « à consommer avant » dans les 3 jours, « de préférence avant » dans les 7 jours, ou déjà dépassé.
- **Sous le seuil** : moins que la quantité « Prévenir sous » du produit.
- **Habituels** : les produits que vous rachetez toujours.

Un filtre correspond à chaque alerte, et « Chercher un produit » filtre par nom ou par marque. L'onglet Chercher et la recherche de l'accueil trouvent aussi les produits du foyer affiché.

Avec les filtres « Sous le seuil » et « Habituels », « Copier la liste de courses » copie les produits affichés, avec la quantité qui manque pour revenir au seuil quand il est fixé. Si vous avez relié votre Listo, « Envoyer à Listo » les envoie directement, chacun dans sa liste : voir [Envoyer à Listo](listo.md). La fiche d'un produit a aussi ce bouton.

Sur l'accueil, les tuiles « Bientôt périmés » et « Sous le seuil » montrent les produits du foyer affiché, les plus urgents d'abord ; « Tous » ouvre la liste filtrée. Elles s'ajoutent dans Réglages › Accueil, avec le raccourci « Scanner un produit ».

## Produits et lots

Un produit (nom, marque, emplacement, catégorie, unité) a un ou plusieurs **lots** : ce qui a été acheté ensemble, avec sa quantité et ses dates (achat, à consommer avant, de préférence avant).

- **Ajouter un lot** : sur la fiche du produit, pour un nouvel achat.
- **Modifier un lot** : le toucher, changer sa quantité ou ses dates, ou le retirer.
- **Réapprovisionnement** : « Prévenir sous » fixe le seuil d'alerte ; « Produit habituel » marque un produit que vous rachetez toujours, pour le retrouver dans le filtre « Habituels ».

Une recette cuisinée puise d'abord dans le lot qui périme le plus tôt.

Les emplacements se règlent sur la fiche du foyer (Réglages › Foyers), avec l'accès « Modifier » au stock : ajouter, renommer, supprimer. Les produits d'un emplacement supprimé restent, sans emplacement.

## Scanner un produit

Le bouton + du stock ouvre le scanner. Visez le code-barres avec la caméra :

- **Produit déjà dans le stock du foyer** : sa fiche s'ouvre sur « Ajouter un lot ».
- **Produit nouveau** : la fiche se préremplit depuis Open Food Facts, une base collaborative de produits (nom, marque, quantité du paquet, photo). Le nom est pris dans la langue de votre compte quand la base l'a. Seul le code-barres lui est envoyé.

Les champs repris portent une pastille « Open Food Facts », ou « À vérifier » pour l'unité, déduite du texte de la base. Une pastille disparaît dès que vous changez le champ.

> Sans caméra (refusée, absente, ou adresse sans https), tapez le code sous le cadre. « Produit sans code-barres » ouvre une fiche vide.

## Saisie rapide

Pour ranger les courses en une fois, « Saisie rapide » (depuis le scanner) : tapez « 6 œufs, 1 kg farine, 2 l lait », un produit par ligne ou séparés par des virgules.

![La saisie rapide](images/saisie.webp)

L'aperçu se met à jour pendant la frappe, sans rien enregistrer :

- Chaque ligne est rapprochée d'un produit du foyer, sans tenir compte des accents, des majuscules ni du pluriel (« oeuf » trouve « Œufs », « farine » trouve « Farine de blé T55 »).
- Plusieurs produits possibles : choisissez, ou « Nouveau produit ». Un nouveau produit demande son emplacement.
- Les unités se convertissent (g et kg ; ml, cl et l). Une unité incompatible est signalée : corrigez ou retirez la ligne.

« Ajouter » enregistre tout d'un coup ; les dates se règlent ensuite sur chaque produit.
