# Démo Jini sur Render — branche temporaire

> **Statut : cadrage technique, pas encore déployable.** Cette branche prépare une instance de démonstration isolée sur Render. Elle ne modifie pas le déploiement de production et ne doit pas être interprétée comme une activation de production.

## Objectif

Mettre à disposition de quelques testeurs une instance Jini indépendante, alimentée par le jeu de données fictives gabonaises déjà présent dans le dépôt. Les testeurs doivent pouvoir essayer les différents rôles (président, fondatrice/fondateur, finance, administration, responsable de pôle, RH, salarié, commercial et associé) et les circuits de l'application.

La démo doit être isolée de toute donnée et de tout secret de production. Elle ne doit pas réutiliser une base, un fournisseur d'identité, un bucket ou des identifiants de production.

## Ce que le dépôt permet déjà

- Le frontend React/Vite est compilé et servi par le conteneur Caddy défini dans `proxy/Dockerfile`.
- L'API FastAPI est construite par `backend/Dockerfile`.
- Zitadel, son interface Login v2 et son initialiseur sont des services distincts dans `compose.yaml`.
- PostgreSQL est initialisé avec plusieurs rôles et deux bases logiques applicatives dans l'image `db`.
- Gotenberg assure la conversion de documents en PDF.
- Le worker exécute les tâches planifiées.
- Le jeu de démonstration est implémenté dans `backend/src/jini/demo/seed.py`. Il crée dix utilisateurs fictifs dans Zitadel, leurs comptes et rôles Jini, puis peuple les données en passant par l'API. Les justificatifs sont aussi téléversés via l'API.

## Pourquoi un simple déploiement du dépôt sur Render ne suffit pas

Render ne lance pas directement cette pile Docker Compose comme un environnement complet. Il faut décrire et relier les services séparément, leurs domaines, leurs volumes et leurs variables secrètes.

Il existe en outre deux blocages fonctionnels à traiter avant de lancer le seed sur un serveur :

1. **Le seed est explicitement réservé au local.** Le module de démonstration et le service Compose `demo-seed` sont documentés « en local uniquement ». Le seed utilise notamment des sessions synthétiques et ouvre des sessions au nom de chaque rôle pour créer les données.
2. **Les comptes de test sont refusés en environnement serveur.** Dans `backend/src/jini/config.py`, `JINI_LOCAL_TEST_ACCOUNTS=true` est rejeté pour `staging` et `production`. Le contournement local retire l'exigence de passkey pour les rôles sensibles. Il ne faut donc ni changer l'environnement en `local` sur une instance publique, ni désactiver cette protection pour faire fonctionner le seed.

La démo Render nécessite un mode de démonstration distinct et explicitement sécurisé, ou une adaptation du seed qui conserve les contrôles d'authentification normaux. Cette décision doit être implémentée et testée avant de fournir des identifiants aux testeurs. Le seed ne doit pas être rendu exécutable sur un serveur par une simple suppression de garde.

## Architecture cible à étudier sur Render

| Composant | Rôle dans la démo | Point à valider |
| --- | --- | --- |
| Proxy / frontend | Point d'entrée HTTPS de l'application et routage API | Domaine applicatif et routage vers l'API |
| API FastAPI | Logique métier Jini | Variables, secrets OIDC, connexion DB et stockage |
| PostgreSQL | Données Jini et Zitadel, selon le schéma retenu | Initialisation des rôles/bases, persistance et sauvegarde |
| Zitadel | Identité et authentification | Domaine HTTPS dédié, configuration OIDC et persistance |
| Zitadel Login v2 | Interface de connexion | Routage sous le domaine d'authentification |
| Gotenberg | Conversion PDF | Service privé et disponibilité mémoire |
| Worker | Tâches planifiées | Rôles DB et stockage d'ancrages |
| Stockage objet | Justificatifs et ancrages | Buckets privés, clés dédiées à la démo et URLs HTTPS |
| Seed de démonstration | Création des dix comptes et du jeu fictif | Mode de seed serveur sécurisé, exécution unique et idempotence |

Les services doivent communiquer sur le réseau privé Render autant que possible. Seuls le proxy applicatif et le point d'entrée d'authentification doivent être publics. Les services internes (API, worker, Gotenberg et bases) ne doivent pas recevoir de trafic public direct.

## Sécurité et exploitation

- Utiliser des ressources Render et des buckets dédiés à la démo, sans connexion à la production.
- Générer des secrets propres à cet environnement ; les stocker dans les variables secrètes Render, jamais dans Git, un fichier d'exemple rempli ou une PR.
- Configurer des domaines HTTPS distincts pour l'application et l'issuer OIDC, puis vérifier que l'issuer annoncé est identique à celui utilisé par le navigateur et l'API.
- Ne pas exposer les interfaces d'administration de Zitadel, PostgreSQL, Gotenberg ou l'API.
- Ne pas réutiliser les mots de passe locaux ni publier un mot de passe commun dans le dépôt.
- Prévoir une procédure de réinitialisation de la base de démo. Les comptes partagés entre testeurs peuvent se gêner mutuellement et les actions métier modifient les données.
- Ne pas activer les workflows VPS existants : `deploy/README.md` indique qu'ils sont préparés pour un VPS et restent désactivés tant que `DEPLOIEMENT_ACTIF` n'est pas activé.
- Ne pas considérer les tests locaux ou les contrôles CI comme une preuve de déploiement Render.

## Étapes de validation proposées

1. Confirmer les types de services Render disponibles et les limites de persistance/réseau du plan choisi.
2. Construire une configuration Render dédiée, sans réutiliser `compose.deploy.yaml` tel quel.
3. Déployer d'abord PostgreSQL et valider l'initialisation des rôles et des bases.
4. Déployer Zitadel et Login v2, configurer le domaine HTTPS et valider le parcours OIDC.
5. Déployer le stockage objet privé, puis l'API et les migrations.
6. Déployer Gotenberg, le worker et le proxy ; vérifier les health checks et les flux réseau.
7. Concevoir le mode seed de démo sûr, exécuter le seed une seule fois et vérifier les dix rôles, les connexions et les autorisations.
8. Tester les fonctions principales, les justificatifs, les validations, les journaux d'audit, les redémarrages et la persistance après redéploiement.
9. Fournir l'URL et les accès aux testeurs seulement après validation de sécurité.

## Critères d'acceptation

- L'instance est accessible en HTTPS et indépendante de la production.
- L'authentification OIDC fonctionne sur le domaine public configuré.
- Les dix profils fictifs et les données de démonstration sont présents.
- Les autorisations sont vérifiées pour chaque rôle ; un rôle ne peut pas effectuer les actions d'un autre.
- Les justificatifs restent disponibles après redémarrage/redéploiement.
- Les services internes ne sont pas publiquement accessibles.
- Aucun secret ni donnée réelle n'est présent dans le dépôt ou la démo.
- Une procédure documentée permet de réinitialiser l'environnement de test.

## Périmètre de cette PR

Cette PR ajoute le cadrage et la documentation de la tentative Render. Elle ne prétend pas que Jini est déjà déployé sur Render, ne crée aucune ressource Render et ne modifie pas les paramètres de production. Les adaptations de code nécessaires au seed sécurisé et la configuration Render exécutable feront l'objet des commits suivants sur cette branche, après validation des choix d'architecture et des limites du plan Render.
