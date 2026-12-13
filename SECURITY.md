# Sécurité

*English below.*

## Signaler une faille

Ne publiez pas la faille dans une issue ni une discussion publique. Signalez-la en privé par GitHub : onglet **Security** du dépôt, puis **Report a vulnerability** (*GitHub Security Advisories*).

Dites ce qui est touché (route, écran, version ou commit de l'image : Réglages › À propos), comment le reproduire, et ce qu'un attaquant peut obtenir. N'utilisez que vos propres installations et des données inventées.

Le mainteneur, seul, répond dès que possible. Une fois la correction publiée, l'avis est rendu public, avec votre nom si vous le souhaitez.

## Versions suivies

Seule la dernière image publiée (`ghcr.io/magicgg91/popote-cellier-app:latest`, construite depuis `main`) reçoit les corrections. Elle est reconstruite chaque semaine pour les correctifs de Debian et de Python. Mettez à jour avec `docker compose pull && docker compose up -d`.

## Ce qui est en place

En-têtes de sécurité et politique de contenu stricte, contrôle de l'origine des requêtes qui modifient, sessions côté serveur, limite des tentatives de connexion, double authentification, appels sortants limités aux adresses publiques, journal de sécurité, analyse du code, des dépendances et de l'image à chaque PR et chaque construction. Le [README](README.md) détaille la configuration (proxy inverse, sauvegarde, accès réseau).

---

## Reporting a vulnerability

Please do not open a public issue. Report it privately through GitHub: the repository's **Security** tab, then **Report a vulnerability**. Include what is affected, how to reproduce it and the impact, tested only on your own installation with made-up data. The sole maintainer will answer as soon as possible. Only the latest published image (`latest`, built from `main`) receives fixes.
