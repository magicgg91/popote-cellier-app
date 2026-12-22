# Réglages

Les réglages s'ouvrent sur la carte de votre compte, puis deux groupes : **Général** et **Informations**.

![Les réglages sur un téléphone](images/reglages.webp)

## Mon compte

La carte en haut des réglages ouvre **Mon compte**. Tout ce qui s'y trouve ne concerne que vous.

- **Sécurité** :
  - **Mot de passe** : le changer ferme vos sessions ouvertes sur les autres appareils.
  - **Sessions** : le nombre de sessions ouvertes (vos appareils) et « Se déconnecter des autres appareils ». Une session non utilisée pendant 7 jours se ferme d'elle-même.
  - **Fournisseur d'identité** (si le serveur en a un) : la page dit si votre compte y est relié. Rien n'est relié d'office : pour le relier, redonnez votre mot de passe et touchez « Relier à … » ; vous passez par le fournisseur, puis revenez à Popote. Vous pourrez ensuite vous connecter avec lui.
- **Double authentification** (facultative) : le badge dit si elle est activée. En plus du mot de passe, un code à 6 chiffres donné par une application d'authentification (Aegis, 2FAS, Google Authenticator, Bitwarden…). Pour l'activer, redonnez votre mot de passe, scannez le QR code, saisissez un code pour vérifier, puis gardez précieusement les **codes de secours** : ils ne s'affichent qu'une fois, et chacun remplace une fois le code du téléphone.
- **Apparence** : la ligne dit le thème et la couleur en cours ; touchez-la pour ouvrir sa page. Le thème : clair, sombre, ou auto, qui suit le téléphone. La couleur d'accent (terracotta, olive, bleu, prune, sapin ou graphite) teinte toute l'application. Ces choix ne valent que pour vous, sur tous vos appareils.
- **Langue** : français ou anglais. « Automatique » suit la langue du navigateur. Ce guide suit le même choix.
- **Connexions** : les services reliés à Popote, un bloc par service. Fermé, un bloc dit en une ligne où en est le service (connecté, clé enregistrée, requêtes restantes…) ; touchez-le pour l'ouvrir.
  - **Listo** : l'adresse de votre Listo et la connexion qui permet « Envoyer à Listo ». Voir [Envoyer à Listo](listo.md).
  - **GrapeMinds** (avec le module Cave) : votre clé d'API GrapeMinds, pour compléter les fiches de vin (voir [La cave](cave.md)). Collez la clé, puis « Enregistrer la clé » ; « Tester la connexion » vérifie que GrapeMinds l'accepte et met à jour le nombre de requêtes restantes ce mois-ci. La clé est chiffrée sur le serveur et n'est jamais réaffichée : seuls ses 4 derniers caractères le sont. Personne d'autre, pas même l'administrateur, ne peut la lire. « Remplacer la clé » et « Supprimer la clé » sont à côté.
  - **Lecture par IA** (avec les modules Cave ou Recettes) : qui lit les étiquettes de la cave et les recettes en photo ou en PDF ([Importer une recette](importer.md)). Fermé, le bloc dit le choix actuel. **Qui lit vos photos** : d'abord le modèle de la maison puis votre service, seulement le modèle de la maison (aucune photo ne quitte le serveur), seulement votre service, ou **Personne** (ajout par code-barres ou à la main seulement) ; seuls les choix possibles sont proposés. **Service d'IA** : votre propre service, pour lire les étiquettes de la cave et les recettes en photo ou en PDF ([Importer une recette](importer.md)) : OpenAI (ChatGPT), Anthropic (Claude), Mistral, Gemini, OpenRouter, ou une adresse compatible OpenAI (un Ollama sur votre ordinateur, LM Studio…). Choisissez le service, gardez le modèle proposé ou changez-le, collez votre clé d'API, puis « Enregistrer » ; « Tester la connexion » vérifie que le service répond et connaît le modèle. Un abonnement grand public (ChatGPT Plus, Claude Pro…) ne donne pas de clé : elle se crée dans la console développeur du fournisseur. Comme pour GrapeMinds, la clé est chiffrée et n'est jamais réaffichée, même à l'administrateur. Le plafond mensuel limite le nombre de lectures par votre service. « Modifier » ouvre le formulaire, « Fermer » le replie. L'administrateur trouve en dessous le **modèle de la maison** : voir [Les comptes de la famille](comptes.md).
  - **Assistants IA** (si l'administrateur les a ouverts) : l'adresse à donner à votre assistant IA, vos connexions, ce que chacune a fait, « Déconnecter ». Voir [Utiliser Popote avec un assistant IA](assistants-ia.md).

![Réglages › Connexions](images/connexions.webp)
- **Mes données** : « Exporter mes données » télécharge un fichier ZIP : toutes les recettes et leurs photos, avec vos favoris, notes, commentaires et historique, vos foyers, le stock et la cave que vous voyez (sans votre clé GrapeMinds). Les données sont au format JSON, lisible par d'autres logiciels.
- **Données et confidentialité** : la page du guide qui dit ce qui part vers d'autres services et ce qui est gardé ([Données et confidentialité](donnees.md)).
- **Se déconnecter**, en bas de la page, ferme la session sur le serveur et efface de cet appareil la copie gardée pour le mode hors ligne et vos brouillons ; le téléphone ne reçoit plus les notifications (rallumez-les dans Réglages › Notifications à la prochaine connexion). Si des modifications attendent encore le réseau, une fenêtre le dit avant. Une session fermée ailleurs (délai, autre appareil, mot de passe changé) ramène à l'écran de connexion, puis à la page où vous étiez.

![Mon compte](images/mon-compte.webp)

## Accueil

Choisit les tuiles, leur ordre, leur largeur et ce qu'elles montrent. L'aperçu, en haut, montre la disposition. Sous « Tuiles affichées », glissez une tuile par sa poignée pour la déplacer, ou utilisez les flèches ; touchez une tuile pour choisir sa largeur (moitié ou pleine largeur ; sur un ordinateur, les tuiles se rangent en colonnes et la largeur ne compte plus) et, quand c'est possible, son contenu : la recette du jour avec sa photo en grand ou compacte, 3 ou 6 éléments pour les favorites, les récentes, les tuiles du stock et « Avec mon stock », la liste Listo des tuiles « Courses » (voir [Envoyer à Listo](listo.md)) ; son interrupteur la masque. Les tuiles d'action (ajouter ou importer une recette, scanner un produit, ajouter une bouteille) sont les entrées du menu **Ajouter** : leur ordre est celui du menu, et l'aperçu les résume en une ligne « Ajouter ». Les tuiles masquées restent sous « Autres tuiles », prêtes à être réaffichées. Tout est enregistré au fur et à mesure ; masquer une tuile n'efface rien. « Revenir à la disposition par défaut » remet l'accueil de départ.

## Notifications

La cloche de l'accueil, ce qui vous est signalé et le résumé du jour sur le téléphone : voir [Les notifications](notifications.md).

## Hors ligne

Ce que ce téléphone garde sans réseau (cave, stock, recettes, photos en option), la mise à jour des données et les modifications en attente du réseau : voir [Sans réseau](hors-ligne.md).

## Modules

Affichez ou masquez Recettes, Planning, Repas partagés, Stock et Cave. Un module masqué garde toutes ses données, et ce choix ne change rien pour les autres comptes.

Seuls les modules que l'administrateur vous autorise apparaissent ici (voir [Les comptes de la famille](comptes.md)).

Sous « Réglages des modules », **Afficher la nutrition** ajoute les calories et les nutriments sous les ingrédients d'une recette (voir [Les recettes](recettes.md)). **Cave** ouvre les réglages de la cave : types affichés, alerte « Bientôt passé », un lien vers la lecture par IA et l'import d'un tableur (voir [La cave](cave.md)). **Planning** choisit les repas affichés dans la semaine : petit-déjeuner, midi, goûter, soir (voir [Le planning des repas](planning.md)).

## Foyers

Voir [Les foyers](foyers.md).

## Liens publics

Les recettes et bouteilles que vous avez partagées par un lien, chacune avec « Retirer ». Voir [Partager une recette ou une bouteille](partage.md).

## Administration

Pour l'administrateur seulement : les comptes de la famille, un lien vers le **modèle de la maison** (réglé dans Connexions › Lecture par IA), l'export des données de toute la famille et leur restauration. Voir [Les comptes de la famille](comptes.md).

Dans l'onglet Réglages, la section **Sécurité** regroupe :

- le **journal de sécurité** : connexions et échecs, changements de mot de passe et de double authentification, comptes créés, modifiés ou supprimés, liaisons au fournisseur, restaurations, accords donnés aux assistants IA… avec la date, la personne, le compte visé et l'adresse IP. Il est gardé un an ;
- le **réseau local** : les noms de machines de votre réseau (par exemple un Ollama ou un Listo à la maison) que le service d'IA de chacun et les serveurs Listo ont le droit de joindre. Sans eux, seuls les sites publics sont accessibles ;
- le **nom de navigateur** : le nom sous lequel Popote demande les pages des sites de recettes (Chercher, import par lien, photos). Par défaut, c'est le nom de Popote ; certains sites le refusent. « Utiliser ce navigateur » recopie le nom du navigateur ouvert, « Nom par défaut » revient à celui de Popote, puis « Enregistrer ». La page est alors demandée avec les mêmes en-têtes que ce navigateur. Un site protégé par un pare-feu anti-robots peut refuser quand même : passez alors par l'onglet « Texte ». Le journal note seulement « Personnalisé » ou « Nom de Popote », jamais le nom.

Si le serveur est relié à un fournisseur d'identité, la section **Connexion** de l'onglet Réglages garde le **secret du client** donné par le fournisseur : collez-le, puis « Enregistrer ». Il est chiffré sur le serveur et n'est plus jamais affiché, seulement ses quatre derniers caractères. Tant qu'il manque, le bouton « Se connecter avec … » reste caché.

Le serveur chiffre ses secrets (sessions, secret du fournisseur, clés d'API, double authentification) avec une **clé de chiffrement** donnée par la variable `POPOTE_SECRET_KEY`. Si l'onglet Réglages signale qu'elle est encore dans un fichier, copiez le contenu du fichier `secret.key` du dossier des données dans cette variable (fichier `.env` à côté de `compose.yaml`), puis relancez le conteneur : le fichier est alors supprimé. Gardez une copie de cette clé à part : sans elle, chacun doit ressaisir ses clés d'API et refaire sa double authentification.

## Aide et À propos

**Aide** ouvre ce guide. **À propos** donne la version en service (un lien vers son code), et dit si une mise à jour est disponible : la vérification se fait toute seule, au plus toutes les six heures, et le bouton à côté la refait tout de suite. Pour l'administrateur, un point bleu sur **Réglages** (barre du bas, ou menu de gauche sur ordinateur) signale une nouvelle version ; il reste jusqu'à son installation. Pour mettre à jour, récupérez la nouvelle image et relancez le conteneur. La page mène aussi au projet sur GitHub, et donne la licence et la source des données : produits scannés (Open Food Facts), nutrition des recettes (table Ciqual de l'Anses), fruits et légumes de saison (ADEME, Impact CO2).

Une fois le serveur mis à jour, l'appli prend la nouvelle version d'elle-même : elle la cherche quand vous revenez dessus et toutes les heures, puis se recharge au prochain changement d'écran (jamais au milieu d'une saisie ni en mode cuisine). Si un écran semble pourtant rester sur l'ancienne version, **Vider le cache de l'appli**, en bas d'**À propos**, reprend tout au serveur et recharge l'appli ; vos réglages et vos modifications en attente sont gardés.

## Quoi de neuf

Après chaque mise à jour, un bandeau en haut de l'**Accueil** dit que Popote a été mis à jour : « Voir les nouveautés » ouvre la liste, la croix le ferme jusqu'à la prochaine mise à jour. Le bandeau ne revient pas sur un compte qui vient d'être créé.

![Le bandeau de l'Accueil après une mise à jour](images/quoi-de-neuf-accueil.webp)

Tant que les nouveautés n'ont pas été lues, une pastille s'affiche sur la ligne **À propos**. **Réglages › À propos › Quoi de neuf** montre une section par mise à jour, titrée par sa date, la plus récente en tête (deux mises à jour du même jour restent séparées) ; chaque changement porte une étiquette **Nouveau**, **Amélioré** ou **Corrigé**. Ouvrir la page éteint la pastille.

![Réglages › À propos › Quoi de neuf](images/quoi-de-neuf.webp)

L'administrateur voit aussi les changements qui ne concernent que lui (étiquette **Admin**). Pour savoir si une nouvelle version est sortie, c'est le point bleu sur **Réglages** et la page **À propos** (voir plus haut).

L'administrateur voit en plus, en tête de page, la section **À venir** (« Pas encore installée ») : les nouveautés de la dernière version publiée qu'il n'a pas encore installée, lues sur GitHub au plus une fois par heure. La plus récente des mises à jour installées porte le badge **Votre version**. Rien de publié au-delà de votre version, ou la vérification des mises à jour coupée : pas de section **À venir**.

![Quoi de neuf pour l'administrateur : À venir, puis Votre version](images/quoi-de-neuf-a-venir.webp)
