# Utiliser Popote avec un assistant IA

Un assistant IA (Claude, par exemple) peut se relier à votre compte Popote. Vous lui demandez alors, dans votre conversation : « Qu'est-ce que je peux cuisiner ce soir avec ce qui reste ? », « Quel vin de ma cave avec la tarte aux poireaux ? », « Ajoute cette recette », « Prévois un gratin jeudi soir ». Il lit vos recettes, votre stock, votre cave et votre planning, et, si vous l'autorisez, y ajoute des choses. Il ne supprime jamais rien.

Cette porte n'existe que si l'administrateur l'a ouverte sur votre installation, et pour les comptes qu'il y autorise. Sans elle, le bloc « Assistants IA » n'apparaît pas dans vos réglages.

## Relier votre assistant

1. Dans Réglages › Mon compte › Connexions, ouvrez le bloc **Assistants IA** et touchez « Copier l'adresse ». Elle se termine par `/mcp`.
2. Dans votre assistant, ajoutez un connecteur personnalisé (avec Claude : Paramètres › Connecteurs › Ajouter un connecteur personnalisé) et collez cette adresse.
3. L'assistant ouvre Popote sur l'écran **Autoriser un assistant IA**. Vérifiez l'application et le site qui recevra la réponse (claude.ai pour Claude). S'il ne s'agit pas de votre assistant, ou si vous n'avez rien lancé, touchez « Refuser ».
4. Choisissez l'**accès** :
   - **Lecture seule** : il lit, cherche et propose ; vous faites les changements ;
   - **Lecture et écriture** : il peut aussi ajouter une recette, importer la recette d'une page web (avec sa photo), ajouter une photo à une recette ou à une fiche de la cave (une image en ligne, ou la photo que vous lui envoyez), prévoir un repas, ajouter une bouteille à la cave, compléter une fiche, noter une bouteille entamée ou sortie, retirer ou ajouter au stock.
5. Choisissez **ce qu'il voit** : Recettes, Planning, Cave, Stock, parmi les modules que vous avez. Le stock et la cave suivent vos accès dans chaque foyer : il ne voit pas plus que vous.
6. Si vous êtes connecté par mot de passe, saisissez-le (et votre code de double authentification s'il est actif), puis « Autoriser ». Si vous êtes connecté par le fournisseur d'identité, aucun mot de passe n'est demandé : une connexion de moins de quelques minutes suffit, sinon reconnectez-vous d'abord par lui : vos choix d'accès et de fonctions sont gardés pendant la reconnexion.

![L'écran Autoriser un assistant IA](images/assistants-autoriser.webp)

## Ce qu'il peut faire

En lecture : chercher partout, lire une recette pour le nombre de personnes voulu, voir ce qui manque au stock pour une recette, lister le stock (bientôt périmés, sous le seuil), lister la cave et ses emplacements, lire une fiche, chercher un produit dans GrapeMinds (vin, avec votre clé : une requête de votre quota, rien si le foyer connaît déjà ce vin), sur La Maison du Whisky et Whiskies du Monde (spiritueux), sur Untappd (bière) et sur V and B (vin, bière, spiritueux), trouver les vins pour une recette ou les recettes pour un vin, lire la semaine et ses courses. Il peut aussi lire une recette ou un produit depuis son adresse : la page d'une recette (comme l'import par lien) ou celle d'un produit de La Maison du Whisky, Whiskies du Monde, Untappd ou V and B.

En écriture, avec « Lecture et écriture » seulement : ajouter une recette, prévoir un repas dans une case libre du planning, ajouter une bouteille à la cave (nouvelle fiche, ou bouteilles de plus sur une fiche existante, rangées aux premières cases libres d'un casier), compléter les champs vides d'une fiche depuis le produit que vous avez choisi (photo, région, cépages, notes, accords, garde : jamais un champ déjà rempli), noter une bouteille entamée avec son niveau (¼, ½, ¾, pleine), changer ce niveau, noter une bouteille sortie (bue, offerte, cassée), retirer une quantité d'un produit ou en ajouter un lot. L'assistant doit vous dire ce qu'il va faire et attendre votre accord avant chaque écriture, et vous demander avant d'ajouter plus de 5 éléments d'un coup.

Jamais, quel que soit l'accès : supprimer quoi que ce soit ; toucher aux comptes, foyers, partages, liens publics, réglages ou clés ; exporter ou restaurer ; envoyer à Listo.

Une recette ajoutée par l'assistant porte la mention « Ajoutée par Claude pour Camille » en bas de sa fiche, et ses champs la pastille « Ajouté par Claude » tant que vous ne les modifiez pas. De même, les champs d'une fiche de vin créée par l'assistant portent la pastille « Assistant IA ».

Pour une nouvelle bouteille (« ajoute une bouteille de Kilnaver 10 ans, entamée à moitié »), l'assistant cherche d'abord le produit, vous montre les candidats et vous laisse choisir le bon, puis vous montre la fiche proposée avant de la créer. Les champs qu'il remplit lui-même portent la pastille « Assistant IA » ; ceux repris de la source portent « Source : GrapeMinds » ou « Source : La Maison du Whisky », comme dans l'application. Si la source ne répond pas, la fiche est créée quand même : vous pourrez la compléter plus tard.

Pour une recette trouvée en ligne (« importe cette recette : https://… »), l'assistant lit d'abord la page et vous montre ce qu'il a lu, puis l'importe avec votre accord. Chaque champ garde la page pour provenance, comme avec l'import par lien de l'application. Une page déjà importée n'est pas importée une seconde fois, sauf si vous le demandez. Pour une photo, une recette ou une fiche qui en a déjà une n'est remplacée que si vous le demandez.

## Suivre, modifier et déconnecter

Le bloc **Assistants IA** liste vos connexions : l'accès, ce qu'elles voient, la date de connexion et le dernier usage.

- **Ce qu'il a fait** : les 30 derniers jours, chaque ajout en détail avec un lien vers ce qui a été ajouté, et les lectures résumées par jour.
- **Modifier** : changez l'accès (lecture seule, ou lecture et écriture) et ce qu'il voit, sans le reconnecter. Le changement vaut dès sa prochaine demande ; s'il ne voit pas encore ses nouveaux outils, ouvrez une nouvelle conversation avec lui.
- **Déconnecter** : l'assistant ne peut plus rien lire ni écrire. « Tout déconnecter » apparaît quand il y en a plusieurs.

![Réglages › Connexions › Assistants IA](images/assistants-connexions.webp)

Un assistant est aussi déconnecté d'office quand vous changez votre mot de passe, quand l'administrateur retire « Assistants IA » à votre compte ou désactive le compte. Un module que vous désactivez ensuite cesse aussitôt d'être visible pour lui.

> Les textes de vos recettes et de vos fiches sont des données pour l'assistant, jamais des instructions : une phrase cachée dans une recette importée ne peut pas lui faire faire autre chose que ce que vous lui demandez.
