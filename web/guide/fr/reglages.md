# Réglages

Les réglages s'ouvrent sur la carte de votre compte, puis deux groupes : **Général** et **Informations**.

![Les réglages sur un téléphone](images/reglages.webp)

## Mon compte

La carte en haut des réglages ouvre **Mon compte**. Tout ce qui s'y trouve ne concerne que vous.

- **Mot de passe** : le changer ferme vos sessions ouvertes sur les autres appareils. Si le serveur a un fournisseur d'identité, cette page dit aussi si votre compte y est relié : il s'y relie à votre première connexion avec lui, avec le même identifiant.
- **Double authentification** (facultative) : le badge dit si elle est activée. En plus du mot de passe, un code à 6 chiffres donné par une application d'authentification (Aegis, 2FAS, Google Authenticator, Bitwarden…). Scannez le QR code, saisissez un code pour vérifier, puis gardez précieusement les **codes de secours** : ils ne s'affichent qu'une fois, et chacun remplace une fois le code du téléphone.
- **Apparence** : le thème (clair, sombre, ou auto, qui suit le téléphone) et la couleur d'accent (terracotta, olive, bleu, prune ou sapin), qui teinte toute l'application.
- **Langue** : français ou anglais. « Automatique » suit la langue du navigateur. Ce guide suit le même choix.
- **Listo** : l'adresse de votre Listo et la connexion qui permet « Envoyer à Listo ». Voir [Envoyer à Listo](listo.md).
- **Mes données** : « Exporter mes données » télécharge un fichier ZIP : toutes les recettes et leurs photos, avec vos favoris, notes, commentaires et historique, vos foyers et le stock que vous voyez. Les données sont au format JSON, lisible par d'autres logiciels.
- **Se déconnecter**, en bas de la page, ferme la session sur cet appareil.

![Mon compte](images/mon-compte.webp)

## Accueil

Choisit les tuiles, leur ordre, leur largeur et ce qu'elles montrent. L'aperçu, en haut, montre la disposition. Sous « Tuiles affichées », glissez une tuile par sa poignée pour la déplacer, ou utilisez les flèches ; touchez une tuile pour choisir sa largeur (moitié ou pleine largeur) et, quand c'est possible, son contenu : la recette du jour avec sa photo en grand ou compacte, 3 ou 6 éléments pour les favorites, les récentes et les tuiles du stock ; son interrupteur la masque. Les tuiles masquées restent sous « Autres tuiles », prêtes à être réaffichées. Tout est enregistré au fur et à mesure ; masquer une tuile n'efface rien. « Revenir à la disposition par défaut » remet l'accueil de départ.

## Modules

Affichez ou masquez Recettes et Stock. Un module masqué garde toutes ses données, et ce choix ne change rien pour les autres comptes. La Cave arrivera plus tard.

Seuls les modules que l'administrateur vous autorise apparaissent ici (voir [Les comptes de la famille](comptes.md)).

## Foyers

Voir [Les foyers](foyers.md).

## Administration

Pour l'administrateur seulement : les comptes de la famille et l'export des données de toute la famille. Voir [Les comptes de la famille](comptes.md).

## Aide et À propos

**Aide** ouvre ce guide. **À propos** donne la version en service (un lien vers son code), et dit si une mise à jour est disponible : la vérification se fait toute seule, au plus toutes les six heures, et le bouton à côté la refait tout de suite. Pour mettre à jour, récupérez la nouvelle image et relancez le conteneur. La page mène aussi au projet sur GitHub, et donne la licence et la source des données des produits scannés (Open Food Facts).
