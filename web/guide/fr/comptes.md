# Les comptes de la famille

Cette page concerne l'administrateur : **Réglages › Administration**, en deux onglets. **Comptes** : la liste des comptes et les demandes de compte. **Réglages** : un lien vers le modèle de la maison, le rangement des préparations des ingrédients, l'export des données de toute la famille et leur restauration.

## Créer un compte

« Ajouter un compte » : un identifiant (lettres sans accent, chiffres, point, tiret, tiret bas), un nom affiché, et, au besoin, le rôle d'administrateur.

Un **mot de passe provisoire** s'affiche une seule fois : transmettez-le à la personne, elle le remplacera à sa première connexion.

## Les demandes de compte

Si le serveur est relié à un fournisseur d'identité, une personne qui s'y connecte sans avoir de compte Popote crée une demande. Corrigez l'identifiant et le nom si besoin, puis « Accepter » ; « Refuser » l'empêche de refaire une demande avant 30 jours.

## La fiche d'un compte

Touchez un compte dans la liste :

- **Nom affiché** : se corrige à tout moment ; l'identifiant, lui, ne change pas.
- **Rôle** : Utilisateur ou Administrateur.
- **Fonctions autorisées** : les modules (Recettes, Stock, Cave) que la personne peut utiliser. Une fonction retirée disparaît de sa navigation et de ses réglages, sans rien effacer ; rendue, elle revient comme elle était. Un administrateur a toujours toutes les fonctions. Quand la porte des assistants IA est ouverte (variable `POPOTE_MCP=on`), « Assistants IA » s'y ajoute : retiré, il déconnecte aussitôt les assistants de la personne (voir [Utiliser Popote avec un assistant IA](assistants-ia.md)).
- **Connexion** (si le serveur a un fournisseur d'identité) : « Mot de passe ou » le fournisseur, ou le fournisseur « seulement ».

![La fiche d'un compte](images/compte.webp)

## Dépanner une personne

Dans la partie **Sécurité** de la fiche :

- **Réinitialiser le mot de passe** : un nouveau mot de passe provisoire remplace l'actuel, et la personne est déconnectée partout.
- **Désactiver la double authentification** : pour une personne qui a perdu son téléphone et ses codes de secours. Elle pourra la réactiver.
- **Délier** le fournisseur d'identité : sa prochaine connexion avec lui, avec le même identifiant, reliera de nouveau le compte.
- **Désactiver le compte** : la personne est déconnectée et ne peut plus entrer ; ses recettes et ses données restent. « Réactiver le compte » lui rend l'accès.
- **Supprimer le compte** : définitif. Une feuille dit ce qui part (connexions, sessions, clés, réglages, favoris, notes et avis personnels, historique « cuisinée le », liens publics) et ce qui reste : les recettes de la famille, les repas prévus et partagés, sans auteur. Un foyer où la personne était seule est supprimé avec son stock et sa cave ; un foyer qu'elle partageait et qui lui appartenait passe à un copropriétaire, sinon au membre le plus ancien. Pour confirmer, recopiez l'identifiant du compte. Demandez d'abord à la personne d'exporter ses données (Mon compte › Exporter mes données) si elle veut les garder. Votre propre compte ne se supprime pas d'ici. Voir aussi [Données et confidentialité](donnees.md).

## Modèle de la maison

Réglages › Connexions › **Lecture par IA**, partie **Modèle de la maison**, visible de l'administrateur seul (avec les modules Cave ou Recettes ; l'onglet Réglages de l'administration y mène) : un modèle de vision servi par [Ollama](https://ollama.com) sur le serveur de la famille, que tous les comptes peuvent utiliser pour lire les étiquettes. Il ne demande ni clé ni abonnement, et aucune photo ne quitte le serveur.

- **Adresse d'Ollama** : par exemple `http://ollama:11434` si Ollama tourne dans un conteneur voisin.
- **Modèle par défaut** : un modèle de vision déjà téléchargé dans Ollama, sous son nom exact, étiquette comprise, tel que l'affiche `ollama list` (`qwen3-vl:8b-instruct`, par exemple). Préférez une variante « instruct » : une variante qui « réfléchit » avant de répondre peut mettre plusieurs minutes par étiquette. Sans étiquette, Ollama cherche la version `:latest`.
- **Modèle par usage** (facultatif) : un autre modèle pour les **étiquettes des bouteilles**, les **recettes** en photo ou en PDF, ou la **traduction**. Laissé vide, l'usage prend le modèle par défaut. Les deux premiers lisent des images : il leur faut un modèle de vision. La traduction ne lit que du texte : un modèle sans images, souvent plus rapide, suffit.

![Connexions › Lecture par IA, modèle de la maison](images/modele-maison.webp)

« Tester la connexion » vérifie qu'Ollama répond et qu'il a bien ce modèle, puis lui fait lire une petite image de test : la page dit le texte lu et le temps mis (avec un modèle par usage, une ligne par usage, la traduction étant essayée sur une courte phrase). Le premier essai est plus long (le modèle se charge en mémoire, où il reste ensuite une demi-heure) ; si l'essai dépasse une trentaine de secondes, une étiquette sera pénible à lire, et un modèle plus petit ou une carte graphique aidera. Pour aller vite, le modèle de la maison reçoit une photo réduite et une consigne courte : il cherche d'abord le nom, le domaine ou la distillerie, le millésime, le degré et la contenance, sans les cépages ni la période de dégustation. En cas d'échec, le message dit la cause (serveur injoignable, modèle non installé, délai dépassé ou réponse illisible), et le détail est noté dans les journaux du serveur. « Retirer le modèle de la maison » le désactive pour tout le monde : seuls les comptes qui ont relié leur propre service d'IA peuvent alors lire les étiquettes. Si une adresse est déjà donnée par la configuration du serveur (`POPOTE_OLLAMA_URL`), la page la reprend ; ce qui est enregistré ici la remplace.

Chaque personne choisit ensuite, juste au-dessus dans le même bloc, qui lit ses photos : le modèle de la maison, son propre service d'IA, l'un puis l'autre, ou personne.

## Tout traduire

Administration, onglet Réglages, **Traduction du contenu** › **Tout traduire** : traduit d'un coup les recettes et les fiches de la cave de tous les foyers. Choisissez **Tout** (chaque élément dans la langue qui lui manque), **Français** ou **Anglais**, puis **Simuler** : rien n'est envoyé, la page compte les recettes et les fiches à traduire, les traductions à refaire (l'original a changé) et celles déjà faites, et estime le temps. « Traduire N éléments… » lance la traduction après une confirmation.

![Administration › Tout traduire, simulation](images/tout-traduire.webp)

La traduction tourne ensuite sur le serveur, avec votre IA (le modèle de la maison d'abord, selon votre réglage de lecture) : une barre suit l'avancement, et **Arrêter** l'interrompt (ce qui est traduit reste). Un élément qui échoue est repris une fois, à la fin ; s'il échoue encore, il est compté parmi les échecs, et une nouvelle simulation le retrouvera. Une erreur qui empêche tout (plafond d'envois atteint, IA coupée, clé refusée) arrête la traduction et la page en dit la cause. Les traductions modifiées à la main ne sont jamais remplacées.

## Ranger les préparations des ingrédients

Les recettes enregistrées avant que Popote sache lire les préparations peuvent garder « émincés » ou « en rondelles » dans le nom d'un ingrédient : la liste de courses demande alors « oignons émincés » et le stock ne retrouve pas les oignons. Quand il y en a, l'onglet **Réglages** montre « Ranger les préparations des ingrédients » avec leur nombre.

La page montre, recette par recette, le nom d'avant barré, le nom d'après et la précision qui reçoit la préparation (une précision déjà notée est gardée). Tout est coché d'office ; décochez ce qui doit rester tel quel (« gruyère râpé » s'achète râpé, il n'est d'ailleurs pas proposé). Rien ne change avant **Appliquer**.

![Ranger les préparations des ingrédients](images/preparations.webp)

## Exporter les données de la famille

Dans l'onglet **Réglages**, « Exporter les données de la famille » télécharge un fichier ZIP : toutes les recettes et leurs photos, les foyers, le stock et la cave, avec les favoris, notes et réglages de chaque compte, en JSON. Pour une sauvegarde complète du serveur, sauvegardez aussi son dossier des données.

## Liens publics

Dans l'onglet **Réglages**, « Autoriser les liens publics » permet à chacun de partager une recette ou une bouteille par un lien ouvert sans compte ; le nombre de liens existants est indiqué dessous. Coupés, les liens ne s'ouvrent plus et le bouton Partager disparaît, sans que rien soit supprimé. Voir [Partager une recette ou une bouteille](partage.md).

## Restaurer depuis une archive

« Restaurer depuis une archive », sous l'export, remet les données d'un export de la famille : pour changer de serveur, ou pour revenir à une sauvegarde. Seul un export de la famille est accepté (pas un export personnel).

1. **Choisir l'archive** : le fichier est envoyé et lu, rien ne change encore.
2. **Aperçu** : la date de l'export, qui l'a fait, ce qu'il contient, et ce que devient chaque compte. Les comptes sont rapprochés par identifiant : un compte qui existe ici garde son mot de passe, sa double authentification et ses connexions ; un compte absent est créé sans mot de passe, à lui donner ensuite depuis l'onglet **Comptes**. L'archive ne contient ni mots de passe, ni clés d'API, ni connexion à Listo, ni réglages d'administration : ils restent ceux d'ici.
3. **Confirmation** : tout ce qui est ici est remplacé (recettes, foyers, stock, cave, favoris, notes, accueil de chacun), et tous les liens publics sont retirés. « Garder une copie de la base actuelle » est coché d'office ; cochez « J'ai compris… » pour lancer la restauration.
4. **Fin** : le résumé, les comptes à qui donner un mot de passe, et la copie gardée.

![Aperçu d'une archive](images/restauration-apercu.webp)

![Confirmation de la restauration](images/restauration.webp)

La copie de la base est gardée 30 jours dans le dossier des données (`copies/`). Tant qu'elle existe, elle apparaît sur la même page, sous « Copies d'avant restauration » : la toucher remet les données comme juste avant la restauration (ce qui a été fait depuis est perdu). Les liens entre ingrédients et produits du stock appris au fil des retraits ne sont pas dans l'archive : ils se réapprennent.

> Il reste toujours au moins un administrateur actif qui se connecte par mot de passe, pour le jour où le fournisseur d'identité serait en panne.
