# Données et confidentialité

Popote & Cellier tourne sur un serveur de la famille : vos recettes, votre stock, votre cave et vos réglages y restent. Cette page dit ce qui en sort, ce qui est gardé et combien de temps, et comment récupérer ou effacer vos données.

## Ce qui part vers d'autres services

Rien ne part sans une action de votre part, et seulement ce qui est nécessaire :

- **Open Food Facts** : le code-barres scanné ou saisi, pour remplir la fiche d'un produit du stock ou d'un spiritueux.
- **Service d'IA de lecture** (le modèle de la maison, Claude ou le service relié dans Réglages › Connexions) : la photo de l'étiquette d'une bouteille, ou la photo et les pages d'un PDF d'une recette à importer. Selon le service choisi, cette image quitte la maison ; le modèle de la maison, lui, tourne sur votre réseau. Pour une **traduction**, le même service reçoit les textes de la recette ou de la fiche (titre, ingrédients, étapes, description, notes), sans photo ni nom de personne.
- **GrapeMinds** : le domaine et le nom du vin, avec votre propre clé.
- **La Maison du Whisky** : le nom cherché, pour proposer des fiches de spiritueux.
- **Import par lien** : le serveur ouvre la page de la recette, comme un navigateur ; le site voit l'adresse du serveur, pas la vôtre.
- **Listo** : les produits que vous envoyez, vers votre propre Listo.
- **Assistant IA relié** (Réglages › Connexions › Assistants IA) : ce que vous l'autorisez à lire, dans les modules choisis.
- **Notifications sur le téléphone** : elles passent par le service de notifications du navigateur (Google, Apple, Mozilla ou Microsoft), chiffrées : ce service ne peut pas les lire.
- **Mises à jour** : le serveur demande à GitHub si une nouvelle version existe, sans rien envoyer de vos données. L'administrateur peut couper cette vérification.

Popote n'a ni publicité, ni traceur, ni police ou script chargé d'un autre site.

## Ce qui est gardé, et combien de temps

- Vos données restent sur le serveur tant que votre compte existe.
- **Sessions** : une session non utilisée pendant 7 jours se ferme d'elle-même.
- **Journal de sécurité** (connexions, changements de mot de passe…) : un an, lu seulement par l'administrateur.
- **Journal d'un assistant IA** : 30 jours.
- **Invités d'un repas partagé** sans compte : leur prénom et leur mot sont effacés sept jours après le repas.
- **Copie de la base** faite avant une restauration : 30 jours.
- **Clés et mots de passe** : jamais en clair ; les mots de passe sont hachés, les clés d'API chiffrées, et personne, pas même l'administrateur, ne peut relire votre clé.

## Sur votre téléphone ou votre ordinateur

Pour marcher sans réseau, l'application garde une copie de ce que vous avez consulté. **Se déconnecter** efface cette copie, vos brouillons et vos préférences de cet appareil (sauf l'apparence et la langue), et coupe les notifications du téléphone. Si des modifications attendent encore le réseau, Popote vous prévient avant.

## Récupérer ou effacer vos données

- **Exporter** : Réglages › Mon compte › Exporter mes données donne une archive lisible sans l'application (vos recettes, foyers, stock, cave, notes, réglages et photos).
- **Corriger** : chaque fiche, chaque champ importé reste modifiable.
- **Effacer** : l'administrateur peut supprimer votre compte (voir [Les comptes de la famille](comptes.md)). Vos données personnelles partent avec lui ; les recettes de la famille restent, sans votre nom. Exportez vos données avant si vous souhaitez les garder.
