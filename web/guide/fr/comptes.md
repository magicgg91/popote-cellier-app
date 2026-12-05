# Les comptes de la famille

Cette page concerne l'administrateur : **Réglages › Administration**. On y trouve la liste des comptes, les demandes de compte et l'export des données de toute la famille.

## Créer un compte

« Ajouter un compte » : un identifiant (lettres sans accent, chiffres, point, tiret, tiret bas), un nom affiché, et, au besoin, le rôle d'administrateur.

Un **mot de passe provisoire** s'affiche une seule fois : transmettez-le à la personne, elle le remplacera à sa première connexion.

## Les demandes de compte

Si le serveur est relié à un fournisseur d'identité, une personne qui s'y connecte sans avoir de compte Popote crée une demande. Corrigez l'identifiant et le nom si besoin, puis « Accepter » ; « Refuser » l'empêche de refaire une demande avant 30 jours.

## La fiche d'un compte

Touchez un compte dans la liste :

- **Nom affiché** : se corrige à tout moment ; l'identifiant, lui, ne change pas.
- **Rôle** : Utilisateur ou Administrateur.
- **Fonctions autorisées** : les modules (Recettes, Stock, Cave) que la personne peut utiliser. Une fonction retirée disparaît de sa navigation et de ses réglages, sans rien effacer ; rendue, elle revient comme elle était. Un administrateur a toujours toutes les fonctions.
- **Connexion** (si le serveur a un fournisseur d'identité) : « Mot de passe ou » le fournisseur, ou le fournisseur « seulement ».

![La fiche d'un compte](images/compte.webp)

## Dépanner une personne

Dans la partie **Sécurité** de la fiche :

- **Réinitialiser le mot de passe** : un nouveau mot de passe provisoire remplace l'actuel, et la personne est déconnectée partout.
- **Désactiver la double authentification** : pour une personne qui a perdu son téléphone et ses codes de secours. Elle pourra la réactiver.
- **Délier** le fournisseur d'identité : sa prochaine connexion avec lui, avec le même identifiant, reliera de nouveau le compte.
- **Désactiver le compte** : la personne est déconnectée et ne peut plus entrer ; ses recettes et ses données restent. « Réactiver le compte » lui rend l'accès.

## Lecture des étiquettes

Réglages › Mon compte › Connexions, sous « Pour toute l'installation » (visible de l'administrateur seulement) : le bloc **Lecture des étiquettes** choisit qui lit les photos d'étiquettes, pour ajouter une bouteille à la cave :

- **Modèle local, puis Claude** : le modèle du serveur de la famille d'abord ; Claude seulement s'il ne trouve pas le nom du vin.
- **Modèle local seulement** : aucune photo ne quitte le serveur.
- **Claude seulement** : chaque photo est envoyée à Anthropic.
- **Désactivée** : ajout par code-barres ou à la main seulement.

Le bloc **Modèle local (Ollama)** dit si un modèle est réglé : il se règle dans la configuration du serveur (`POPOTE_OLLAMA_URL`, voir `.env.example`). Dans le bloc **Claude (Anthropic)**, collez une clé d'API Anthropic : elle est chiffrée sur le serveur et n'est jamais réaffichée. Le plafond mensuel limite le nombre de lectures par Claude ; au-delà, l'ajout se fait à la main jusqu'au mois suivant. La personne relit toujours le brouillon avant d'enregistrer.

> Il reste toujours au moins un administrateur actif qui se connecte par mot de passe, pour le jour où le fournisseur d'identité serait en panne.
