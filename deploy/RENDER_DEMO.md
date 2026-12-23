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

## Résultats de l'étude Render (21/12/2026)

La lecture de la documentation Render et des fichiers de déploiement du dépôt fait apparaître des contraintes plus précises que le simple découpage Compose :

### 1. Le volume d'amorçage Zitadel n'est pas partageable

Le Compose actuel monte le même volume `zitadel-bootstrap` dans Zitadel, Login v2, `zitadel-config` et le seed. Render indique qu'un disque persistant appartient à un seul service et qu'il n'est pas accessible depuis les autres services. Un job ponctuel ne peut pas non plus lire le disque d'un autre service.

Conséquence : traduire chaque service Compose en service Render sans changer le mécanisme de secrets ne fonctionnera pas. Il faut remplacer ce partage de fichiers par un mécanisme inter-services adapté (par exemple des secrets d'environnement individuels ou un stockage de secrets externe), sans exposer les PAT dans les logs ni dans le dépôt. La configuration OIDC actuelle attend également des fichiers pour le secret client et le jeton de service ; ces interfaces doivent être adaptées et testées.

### 2. La base PostgreSQL doit conserver les rôles séparés

Le script `db/init/10-roles.sh` crée les rôles `jini_migrator`, `jini_app`, `jini_purge`, `jini_backup` et `zitadel`, ainsi que la base Zitadel. Cette séparation est intentionnelle : l'API ne doit notamment pas disposer du droit DELETE. Le déploiement doit donc vérifier que l'utilisateur d'administration de la base Render permet l'initialisation nécessaire, ou conserver une instance PostgreSQL dédiée basée sur l'image `db/Dockerfile` avec un disque persistant. Il ne faut pas remplacer les rôles par un compte superutilisateur partagé entre les applications.

### 3. Le seed ne peut pas être simplement lancé comme un job Render

Le seed actuel :
- lit le PAT d'amorçage de Zitadel depuis un fichier ;
- crée des identités dans Zitadel ;
- ouvre lui-même des sessions applicatives synthétiques avec un niveau MFA déclaré ;
- insère ensuite les données via l'API au nom de chaque personne.

Ce mécanisme est pratique pour le poste local, mais ne prouve pas qu'un testeur a réellement accompli les facteurs d'authentification. Il ne faut pas l'activer tel quel sur une URL publique. La solution devra créer les utilisateurs et leurs rôles sans fabriquer de sessions utilisateur ; les testeurs devront se connecter normalement et satisfaire les exigences de passkey/MFA de Jini.

### 4. Architecture recommandée pour le prototype Render

Pour limiter la quantité de changements et éviter le partage de disques :
- conserver une base PostgreSQL dédiée à la démo, avec les rôles et les deux bases attendues ;
- utiliser un fournisseur Zitadel séparé pour la démo (instance dédiée, domaine HTTPS dédié), plutôt que déployer immédiatement Zitadel et Login v2 en deux services Render qui dépendent de fichiers partagés ;
- adapter les interfaces de configuration Jini pour accepter les secrets nécessaires de manière sûre sans volume partagé, puis valider l'issuer, les URLs de callback et les permissions de l'application OIDC ;
- conserver le stockage de fichiers et d'ancrages dans des buckets S3/R2 privés distincts ;
- déployer API, worker, Gotenberg et proxy comme services séparés, puis exécuter un seed révisé qui ne crée aucune session authentifiée à la place des testeurs.

Cette architecture suppose la disponibilité d'une instance Zitadel dédiée et de ses secrets d'administration/client pour la démo. Si l'on veut absolument auto-héberger Zitadel sur Render, il faudra d'abord revoir plus profondément le bootstrap et le transfert sécurisé des identifiants entre services.

### 6. Décision PostgreSQL : Render Postgres managé, sous réserve d'un test de privilèges

Pour le prototype, retenir **Render Postgres managé** plutôt que d'héberger PostgreSQL dans un service Docker avec disque persistant : cela réduit l'exploitation, donne accès aux sauvegardes et exports gérés sur les offres payantes, et permet des connexions privées entre services de la même région. Le Blueprint peut déclarer la base et injecter sa chaîne de connexion interne via `fromDatabase`.

Cette décision n'autorise pas à considérer l'initialisation Jini comme compatible sans test. `db/init/10-roles.sh` attend de pouvoir créer plusieurs rôles (`jini_migrator`, `jini_app`, `jini_purge`, `jini_backup`, `zitadel`), créer la base `zitadel`, modifier les privilèges de schémas et accorder `pg_read_all_data` au rôle de sauvegarde. La documentation Render décrit les identifiants gérés et la création de bases supplémentaires, mais ne garantit pas que le rôle initial possède les privilèges requis pour toutes ces opérations ni l'administration des rôles prédéfinis PostgreSQL.

**Plan de validation avant Blueprint exécutable :**
1. Créer une instance Render Postgres temporaire, isolée, sans donnée réelle.
2. Avec son utilisateur initial, tester séparément `CREATE DATABASE`, `CREATE ROLE`, `ALTER DEFAULT PRIVILEGES`, `GRANT` sur schémas et tables, et l'appartenance à `pg_read_all_data`.
3. Ne pas exécuter le script actuel en bloc avant de connaître le résultat de chaque capacité.
4. Si les opérations nécessaires sont permises, adapter le bootstrap pour Render, en supprimant du périmètre démo le rôle `jini_backup` s'il n'est pas nécessaire et en conservant les comptes applicatifs séparés. Les sauvegardes natives Render remplacent alors le conteneur backup pour cette démo.
5. Si la création des rôles ou les grants requis sont refusés, ne pas donner le compte propriétaire à l'API : basculer vers le conteneur PostgreSQL existant sur disque persistant, ou revoir l'architecture des bases après un test dédié.

Render permet de créer des bases supplémentaires sur une même instance et ses connexions internes entre services d'une même région sont privées. L'URL interne n'exige pas TLS, mais `sslmode=require` peut être activé ; les connexions externes imposent TLS. Les Blueprints permettent de déclarer la base, sa région, son utilisateur initial et de référencer sa chaîne de connexion. Références : documentation Render Postgres, Blueprint YAML et gestion des identifiants.

### 5. Ce qui n'a pas encore été exécuté

Aucune ressource Render n'a été créée, aucun déploiement n'a été lancé et aucun secret n'a été demandé ou ajouté. Le dépôt ne contient pas encore de Blueprint Render exécutable. C'est volontaire : le créer avant de résoudre le partage des secrets et l'initialisation PostgreSQL produirait un manifeste trompeur, qui échouerait au démarrage ou conduirait à affaiblir la sécurité.

## Compléments après vérification de la documentation Render (21/12/2026)

La documentation officielle confirme les points suivants :

- Un Blueprint `render.yaml` peut décrire des services Docker `web`, `pserv` (privés), `worker`, `cron`, ainsi que des bases PostgreSQL gérées. Il sait relier les variables d'environnement entre services et bases. Les secrets peuvent être demandés au premier provisionnement (`sync: false`) ou gérés dans des groupes de variables ; ils ne doivent pas être écrits en clair dans le manifeste.
- Un disque persistant n'est accessible qu'à une seule instance de service. Il n'est pas disponible pendant un build, un pre-deploy ou un one-off job. Cela confirme que le volume de bootstrap Zitadel partagé par Compose doit disparaître de l'architecture Render.
- Render Postgres permet de créer plusieurs bases dans une même instance et de créer des utilisateurs PostgreSQL additionnels. Cela rend plausible une seule instance dédiée à la démo pour les bases `jini` et `zitadel`, tout en gardant des rôles distincts. En revanche, la documentation publique consultée ne garantit pas les privilèges exacts du compte initial pour reproduire toutes les commandes de `db/init/10-roles.sh` (notamment création de rôles, bases, propriétaires et privilèges par défaut). Il faudra valider ces commandes sur une base de test avant de choisir définitivement Render Postgres plutôt qu'une image PostgreSQL dédiée.
- Les services privés Render ne sont pas joignables depuis Internet, mais peuvent communiquer avec les services du même réseau privé. C'est adapté à l'API, au worker et à Gotenberg ; un worker ne reçoit pas de trafic entrant privé, contrairement à un service privé qui écoute sur un port.

Références :
- [Blueprint YAML Reference](https://render.com/docs/blueprint-spec)
- [Persistent Disks](https://render.com/docs/disks)
- [Private Services](https://render.com/docs/private-services)
- [Create and Connect to Render Postgres](https://render.com/docs/postgresql-creating-connecting)
- [Database Credential Rotations](https://render.com/docs/postgresql-credentials)

### Décisions de mise en œuvre pour la démo

1. **Identité séparée** : utiliser une instance Zitadel dédiée à la démo, distincte de toute instance de production. Elle doit conserver la politique de connexion de Jini (MFA obligatoire, passkeys disponibles/exigées selon les rôles, pas d'inscription libre). Il faut confirmer le mode d'hébergement et le support de Login v2 avant de figer les URL et le manifeste.
2. **Données** : utiliser une base dédiée à la démo, jamais une base de production. Les rôles `jini_migrator`, `jini_app`, `jini_purge`, `jini_backup` et `zitadel` restent séparés. Si les privilèges Render Postgres ne permettent pas de les créer correctement, basculer vers le conteneur PostgreSQL du dépôt avec un disque persistant attaché à ce seul service.
3. **Secrets OIDC et Zitadel** : remplacer les dépendances aux volumes partagés par des secrets runtime propres à chaque service (fichiers secrets Render ou variables secrètes lorsque le code le permet). Le PAT d'administration ne doit être monté que dans le job de configuration/seed qui en a strictement besoin ; il ne doit jamais être transmis à l'API publique ni au frontend.
4. **Données fictives** : conserver les dix profils et le contenu métier existants, mais ne pas exécuter `jini.demo.seed` sur Render en l'état. Il crée des sessions synthétiques avec un niveau MFA déclaré. La prochaine adaptation doit séparer la création des identités et des données métier de la création de sessions. Aucun utilisateur ne doit pouvoir se connecter avec un profil pré-authentifié ou un contournement de passkey/MFA.
5. **Périmètre d'accès** : seul le frontend/proxy reçoit du trafic public. L'API peut être un service privé si le proxy peut la joindre sur le réseau privé Render ; les bases, le worker et Gotenberg restent non publics. Les buckets de fichiers et d'ancrages sont privés et réservés à la démo.

### État exact après cette vérification

Le manifeste Render n'est toujours pas ajouté : les références de services et les variables peuvent être décrites, mais le processus de provisionnement des rôles PostgreSQL et le parcours de seed sans session synthétique ne sont pas encore validés. Ajouter maintenant un Blueprint qui prétend créer une démo complète serait prématuré. Aucun service ni aucune base Render n'ont été créés.

## Analyse du seed existant et blocage de sécurité

Lecture du code de `backend/src/jini/demo/seed.py` : le risque est plus précis que « sessions synthétiques ».

- `Seeder.as_()` appelle directement `open_session()` en base avec un `VerifiedIdentity` construit localement, un ID token factice, `amr=["user", "mfa"]` et `passkey_count=2`. Ce n'est pas une authentification OIDC : le seed fabrique lui-même les preuves de connexion et de MFA/passkeys.
- Le client `Api` réutilise ensuite le cookie de cette session pour appeler les routes métier. Le seed ferme les sessions à la fin, mais les événements et les données créés restent en base.
- Le script refuse actuellement tout environnement différent de `local` dans `main()`. Ce garde-fou doit rester en place tant qu'un parcours alternatif n'a pas été conçu et testé.
- Le seed n'est pas uniquement une suite d'appels API : l'historique de capital, des dépenses et des recettes est également inséré directement en base pour respecter les dates passées et les chaînes d'audit. Il faudra conserver explicitement ces règles si le seed est refactorisé.
- `already_seeded()` vérifie seulement l'existence du pôle « Opérations ». Ce n'est pas un mécanisme de reprise transactionnelle complet : une exécution interrompue au milieu peut laisser un jeu partiel que la relance ne réparera pas automatiquement.

### Conséquence technique

Il serait dangereux de simplement autoriser `JINI_ENVIRONMENT=staging` dans le seed, de remplacer `passkey_count=2` par une autre valeur, ou d'ajouter un mode « démo » qui ouvre des sessions en base. Cela créerait un contournement de l'authentification sur une instance accessible publiquement.

La voie de refactorisation retenue pour étude est un **importateur de données de démonstration sans session utilisateur** :

1. créer les identités fictives dans l'instance Zitadel de démonstration et récupérer leurs vrais `sub` OIDC ;
2. créer les comptes, profils, fonctions et qualités Jini à partir de ces sujets, sans ouvrir de session ;
3. importer les données métier via une couche d'import interne dédiée, avec des acteurs explicites et contrôlés, en réutilisant les services métier et fonctions d'audit existants autant que possible ;
4. pour chaque écriture directe nécessaire à l'historique, reproduire les invariants, contraintes et événements chaînés et couvrir le résultat par des tests ;
5. vérifier les droits et l'isolation du job d'import : accès ponctuel à la base démo, aucune route publique, aucun jeton de session, aucun accès à la production ;
6. rendre l'import relançable après interruption par identifiants stables et transactions/étapes vérifiables, plutôt que par le seul test du département « Opérations ».

Ce travail n'est pas un simple changement de configuration : les routes métier imposent actuellement un acteur connecté et des contrôles d'autorisation. Un importateur doit définir une identité d'exécution technique distincte, traçable dans l'audit et incapable de se faire passer pour un utilisateur final. Avant de coder ce mécanisme, il faut définir comment les événements qui exigent un acteur humain (approbations, signatures, décisions) seront représentés sans prétendre qu'une personne s'est authentifiée.

### Contrôles d'acceptation à ajouter

- le seed échoue hors de `local` tant que le nouveau mode n'est pas explicitement activé et autorisé ;
- aucun appel à `open_session` depuis le nouveau chemin d'import ;
- aucune session, cookie, ID token ou preuve MFA/passkey n'est créée par le seed ;
- chaque compte importé correspond à un sujet réellement créé dans le Zitadel de démonstration ;
- les données et événements restent fictifs et identifiés comme tels ;
- un second lancement ne duplique pas les données ; une interruption puis reprise ne laisse pas un état déclaré « complet » alors qu'il est partiel ;
- les rôles et permissions sont testés après une connexion OIDC réelle avec passkey/MFA ;
- aucun secret ni jeton ne figure dans les logs, les artefacts ou le dépôt.

**Décision :** ne pas modifier aujourd'hui le garde-fou du seed ni exposer le mode local sur Render. Le chantier d'importateur doit être traité comme une évolution fonctionnelle et de sécurité, puis testé en local/CI avant d'être intégré au Blueprint.

## Validation backend après correction de formatage (21/12/2026)

Le run CI `50769783479` sur le commit `ac2fe78` est terminé. Résultats vérifiés dans les journaux du job backend et dans le résumé des jobs :

- `ruff format --check` : réussi ;
- `ruff check` : réussi ;
- `mypy` : réussi ;
- suite pytest avec PostgreSQL, Mailpit et stockage de test : **1 202 tests réussis** ;
- Bandit et Semgrep : réussis ;
- Gitleaks (historique complet) et détection des fichiers modifiés : réussis.

Le frontend a été ignoré parce que les changements ne concernent pas le frontend. La pile complète (images, Trivy, Playwright, ZAP et audits) a été ignorée parce que la PR est encore en brouillon. Le job final « Passage complet » échoue volontairement tant que la PR est en brouillon : ce statut n'est pas un échec des tests backend.

## Test du journal pour les imports techniques sans acteur humain

Le module d'audit permet déjà un événement sans acteur humain : `record_event(..., actor_id=None)`. Un test DB dédié a été ajouté dans `backend/tests/db/test_audit.py` pour garantir qu'un événement technique de fixture peut être inscrit dans la chaîne, puis vérifié par `verify_chain`, sans créer de session ni attribuer l'action à une personne.

Ce test valide uniquement la capacité du journal à tracer un import système. Il ne valide pas encore l'importateur métier ni la façon de représenter les décisions historiques, dont `recorded_by` reste obligatoire.

## Précision sur le modèle d'audit et le futur importateur

L'inspection de `jini.audit.journal.record_event`, `AuditEvent`, `jini.decisions.models.Decision` et des routes du registre des décisions affine le problème :

- `audit_events.actor_id` est nullable, et `record_event` accepte explicitement `actor_id=None`. Un événement système d'import peut donc être distingué d'une action utilisateur, sans inventer une session.
- En revanche, `decisions.recorded_by` est obligatoire et référence `identity.users`. Les routes du registre construisent aussi l'auteur depuis la session courante et appliquent les politiques de rôle. Le seed actuel crée donc des décisions historiques au nom de personnes fictives via une session synthétique.
- On ne doit pas convertir ces décisions en décisions « système » en mettant simplement `recorded_by` à NULL : le schéma l'interdit et cela effacerait la distinction entre inscription humaine et import technique.

La prochaine conception doit séparer explicitement deux types de données :
1. **Faits de démonstration préchargés** : importés comme fixtures identifiées comme telles, avec une traçabilité technique (acteur d'audit nul ou acteur technique explicite, selon le schéma et les conventions retenues), sans prétendre qu'un testeur a pris une décision.
2. **Actions réellement effectuées pendant les tests** : créées uniquement par les routes et services normaux après authentification OIDC réelle, avec les permissions, MFA/passkey et confirmations habituelles.

Les décisions fictives historiques nécessitent un traitement dédié : soit elles sont représentées comme documents/événements de démonstration préchargés distincts des décisions enregistrées par un utilisateur, soit le modèle reçoit une provenance de fixture explicite et visible. Toute évolution de schéma devra être motivée par un ADR, migration et tests. Ne pas modifier le modèle ni créer un acteur technique privilégié sans cette décision.

## Première modification de code : tests de garde du seed (21/12/2026)

Le fichier `backend/tests/db/test_demo_seed.py` contient désormais deux tests unitaires ciblés sur `main()` :

- environnement `staging` : le seed doit retourner 1 avant de construire le client Zitadel ;
- environnement `local` sans `JINI_DEMO_PASSWORD` : le seed doit retourner 1 avant tout appel externe.

Ces tests verrouillent les deux garde-fous existants contre une régression accidentelle. Ils ne rendent pas le seed compatible Render et ne constituent pas encore l'importateur sans session synthétique. Le test d'intégration existant du jeu de données continue, lui, à vérifier le parcours local complet avec sessions synthétiques.

La prochaine étape de conception reste l'import technique traçable et sans identité utilisateur simulée. Il faut définir les acteurs d'audit et la représentation des décisions historiques avant de déplacer les écritures métier actuelles.

## Disponibilité des workflows GitHub Actions (21/12/2026)

Les logs fournis pour le run GitHub Actions `50767221991` montrent que les jobs `Parties modifiées`, `Secrets (gitleaks, tout l'historique)` et `Passage complet` **n'ont pas démarré**. GitHub affiche explicitement : « The job was not started because recent account payments have failed or your spending limit needs to be increased. »

Il ne s'agit donc pas d'un échec des scripts de CI ni d'une détection Gitleaks. Les tests backend/frontend et les contrôles statiques ont été ignorés parce que les jobs prérequis n'ont pas pu être lancés. Le statut de cette exécution ne permet aucune conclusion sur la qualité du code.

Action requise côté compte GitHub : vérifier **Settings → Billing & plans** (moyen de paiement récent et/ou limite de dépenses Actions), puis relancer le workflow. Aucun contrôle de sécurité ne doit être désactivé pour contourner ce blocage.

En attendant le rétablissement de GitHub Actions, les modifications de cette branche doivent être vérifiées localement avec les commandes du dépôt et leurs résultats consignés ; les jobs distants devront ensuite être relancés.

## Vérification du test d'audit et analyse approfondie du seed (21/12/2026)

Le run CI `50771209652` sur le commit `0353818` est terminé :

- Gitleaks : réussi ;
- détection des fichiers modifiés : réussie ;
- backend (format, lint, typage et tests DB) : réussi ;
- Bandit et Semgrep : réussis ;
- pytest : **1 203 tests réussis**, dont le nouveau test d'événement d'audit sans acteur humain ;
- frontend : ignoré, aucun fichier frontend modifié ;
- pile complète : ignorée car la PR est en brouillon ;
- job final « Passage complet » : échec du garde de statut Draft, pas un échec des tests backend.

### Risques supplémentaires révélés par la lecture complète de `jini.demo.seed`

Le problème d'import n'est pas limité au registre des décisions :

- `past_capital` insère directement des mouvements historiques avec `proposed_by` et appelle `record(..., actor=...)` pour des validations humaines fictives ;
- `past_expense` et `settle_in_the_past` écrivent directement les dépenses, approbations et paiements en attribuant les événements à des utilisateurs fictifs ;
- `add_revenues` écrit directement des recettes historiques avec `recorded_by` lié au compte Finance ;
- d'autres étapes passent par les routes API et génèrent des décisions, signatures, contrats et validations au nom des comptes fictifs.

Il ne suffit donc pas de remplacer les appels `open_session` par des écritures SQL. Il faut préserver les invariants métier, mais ne pas falsifier la provenance des décisions, approbations, paiements ou signatures.

Autre faiblesse à traiter avant tout import distant : `already_seeded()` considère le jeu présent dès qu'un département nommé « Opérations » existe. Le seed exécute ses étapes séparément, capture certaines erreurs dans `Seeder.step` et peut donc laisser une installation partielle. Une relance peut alors conclure à tort que le jeu est déjà installé et ne pas réparer les étapes manquantes. Ce contrôle n'est pas une vraie idempotence transactionnelle.

### Stratégie d'import à retenir avant implémentation

1. Ajouter un manifeste de seed/version (par exemple une table ou un enregistrement de contrôle) qui distingue `pending`, `running`, `completed` et `failed`, avec identifiant de jeu et version de schéma.
2. Définir les fixtures comme données préchargées, avec provenance explicite et horodatage d'import ; ne pas créer de fausses sessions et ne pas simuler de MFA/passkey.
3. Conserver les identifiants des utilisateurs fictifs comme références de données uniquement lorsque le modèle métier exige un sujet/personne. Ne jamais présenter ces références comme preuve que la personne a personnellement exécuté l'action.
4. Ne pas précharger les actes qui ont une valeur de preuve ou de consentement (décisions, approbations, signatures) comme s'ils étaient authentifiés. Les remplacer dans le scénario de démonstration par des actions que les testeurs accomplissent réellement, ou concevoir une représentation de simulation distincte, clairement marquée comme telle.
5. Faire des opérations de fixture des étapes déterministes et relançables, chacune avec des clés stables et des contrôles de complétude ; une interruption ne doit jamais marquer le jeu `completed`.
6. Ajouter des tests qui vérifient l'absence de session, cookie, ID token, preuve MFA/passkey et d'action humaine falsifiée, ainsi que la reprise après interruption.
7. Conserver le seed actuel strictement local jusqu'à ce que le nouvel import soit validé. Ne pas activer un mode serveur simplement pour Render.

**Décision à ce stade :** le prochain changement de code ne doit pas être un refactoring mécanique de `Seeder.as_()`. Il faut d'abord créer un ADR et un modèle de provenance/état du jeu de fixtures, puis implémenter par domaine et tester les invariants. Le seed local existant reste inchangé.


## ADR-0050 — fixtures distantes sans actions humaines (21/12/2026)

Un ADR dédié a été ajouté : `docs/adr/0050-fixtures-demo-sans-actions-humaines.md`.

Décision pour la première démo distante : importer uniquement les identités/profils/référentiels et les états métier qui ne prétendent pas représenter une décision humaine. Ne pas précharger les décisions, validations, oppositions, signatures, approbations ou paiements attribués à un utilisateur. Les testeurs accompliront ces actions après une vraie connexion OIDC. Le journal d'audit peut tracer les opérations de fixture avec `actor_id=None`, sans créer de session.

L'ADR définit aussi les états d'import (`pending`, `running`, `completed`, `failed`), les clés stables, la reprise après interruption, les critères d'acceptation et les alternatives rejetées. Il ne modifie aucun modèle et ne prétend pas qu'un importateur existe déjà.



## Première brique d'implémentation : suivi versionné des fixtures

L'ADR-0050 est maintenant suivi d'une première brique de schéma, sans encore importer de données métier :

- `backend/src/jini/demo/fixture_models.py` définit `DemoFixtureRun` et `DemoFixtureStep` ;
- `backend/src/jini/migrations/versions/0052d_demo_fixture_runs.py` crée les deux tables, avec contraintes d'état cohérentes, unicité du jeu/version et unicité de chaque étape par exécution ;
- `backend/src/jini/db/models.py` enregistre les modèles pour la comparaison Alembic ;
- les privilèges `jini_app` sont explicitement révoqués sur ces tables : l'API métier ne peut pas modifier l'état de l'import. Le job d'import devra utiliser un rôle distinct et limité.

Les états autorisés sont `pending`, `running`, `completed` et `failed`. Les contraintes SQL imposent la cohérence entre état, dates de début/fin et code d'erreur. L'index et les contraintes uniques empêchent de créer plusieurs exécutions concurrentes du même jeu/version ou plusieurs occurrences d'une étape dans la même exécution.

**Limite actuelle :** ce commit pose uniquement le modèle et la migration. Il n'existe pas encore de runner, de logique de reprise, de fixtures, de CLI ni de service Render. La prochaine étape est d'ajouter des tests de migration/contraintes, puis un service de suivi transactionnel qui n'ouvre aucune session utilisateur.



## Tests DB du suivi des fixtures (21/12/2026)

La migration `0052d_demo_fixture_runs.py` a été alignée sur la convention de nommage des contraintes SQLAlchemy/Alembic. Deux tests DB ont été ajoutés dans `backend/tests/db/test_migrations.py` :

- vérification que le rôle applicatif ne possède aucun droit SELECT/INSERT/UPDATE sur `demo_fixture_runs` et `demo_fixture_steps` ;
- vérification que les tables et contraintes d'état/version sont présentes après migration.

Ces tests utilisent les fixtures PostgreSQL de test existantes et le compte applicatif réel `jini_app`. Ils ne valident pas encore l'isolation d'un rôle de job dédié (à créer avant l'exécution distante), ni un gestionnaire de reprise. Le nouveau run CI doit confirmer la migration et les droits en pratique ; aucun résultat n'est présumé avant sa fin.


## Rôle PostgreSQL dédié à l'import (21/12/2026)

La branche ajoute maintenant un rôle optionnel `jini_demo_import` dans `db/init/10-roles.sh`. Il n'est créé que si `JINI_DB_DEMO_IMPORT_PASSWORD` est fourni à l'initialisation d'une base neuve. La migration `0052d` lui accorde alors SELECT, INSERT et UPDATE sur les deux tables de suivi des imports ; elle continue de retirer tous ces droits à `jini_app`.

Points de vigilance :
- ne pas définir le secret dans les environnements qui n'utilisent pas l'import de démonstration ;
- l'initialisation `10-roles.sh` est exécutée à la création du volume PostgreSQL : ajouter la variable après l'initialisation d'un volume existant ne crée pas automatiquement le rôle ;
- le rôle n'a encore aucun droit sur les tables métier ; c'est volontaire tant que le périmètre du futur importateur n'est pas spécifié ;
- le compte ne doit pas être utilisé pour exécuter des migrations ni pour se connecter depuis l'API.

Cette première étape prépare l'isolation du job, mais ne constitue pas encore un importateur opérationnel. Les tests d'intégration du rôle doivent être ajoutés avant d'utiliser cette configuration sur Render.


## Validation CI et limite actuelle du rôle d'import (21/12/2026)

La CI du commit `7694c9e` (run 50781656755) est terminée : le job Backend (format Ruff, lint, Mypy, PostgreSQL, migrations et tests) est vert ; Gitleaks, Bandit et Semgrep sont également verts. Pytest rapporte **1 207 tests réussis**. Le job Frontend et la pile complète ont été ignorés par les règles de sélection des changements. Le job final « Passage complet » échoue parce que la PR est encore en brouillon : ce résultat ne signifie pas que le backend échoue.

La revue du seed existant confirme qu'il crée des sessions synthétiques en déclarant notamment `amr=["user", "mfa"]` et `passkey_count=2`. Ce code reste réservé au local et ne doit pas être exécuté sur Render.

Le rôle `jini_demo_import` est volontairement limité aux tables `demo_fixture_runs` et `demo_fixture_steps`. Il ne peut pas écrire dans `jini.users` ni dans les autres tables métier. **Il ne constitue donc pas encore un compte d'import métier opérationnel.** Il ne faut pas élargir ses droits globalement ni lui accorder les droits du migrateur. Avant de coder le premier import, il faut définir une frontière de privilèges explicite : soit des opérations métier étroites exposées par une procédure contrôlée, soit un rôle distinct aux droits table-par-table minimaux, avec tests négatifs sur les tables sensibles (décisions, signatures, validations et sessions).

Le test de connexion du rôle de suivi insère et met à jour une exécution et une étape, puis annule sa transaction. Il prouve l'accès aux tables de suivi, pas la capacité à importer des données métier. Cette distinction doit rester visible dans les critères d'acceptation.

## Réutilisation du mécanisme d'initialisation existant (21/12/2026)

L'inspection de `backend/src/jini/bootstrap/execute.py`, `bootstrap/plan.py`, `identity/zitadel_accounts.py` et de leurs tests révèle qu'un flux serveur sûr existe déjà pour créer une organisation sans session utilisateur synthétique. Il est préférable de le réutiliser ou de l'adapter plutôt que de réimplémenter la création des profils :

- `parse_plan()` valide intégralement un plan TOML (personnes, adresses, pôles, fonctions et qualités) avant écriture ; il impose notamment un Président et un titulaire Finance.
- `execute()` crée ou retrouve les identités Zitadel par adresse avec le compte de service `jini-api`, associe les vrais sujets OIDC aux comptes Jini, crée les profils, pôles et affectations, et écrit les événements d'audit avec `actor_id=None`. Il ne crée ni session, ni cookie, ni preuve MFA/passkey.
- Les fonctions et qualités portent un `bootstrap_run_id` et n'ouvrent aucun droit avant la confirmation du Président et d'un fondateur. La confirmation est effectuée dans l'application avec une vraie session, passkey et authentification récente. Les tests DB couvrent cette séparation des pouvoirs.
- Les comptes non activés reçoivent une invitation Zitadel ; le code d'invitation est envoyé par mail et n'est pas journalisé.

Ce mécanisme est un candidat solide pour la phase « identités et organisation », mais il ne peut pas être appelé tel quel pour les dix identités actuelles du seed : celui-ci utilise des adresses fictives en `@jini.localhost`, alors que le bootstrap exige des adresses valides et envoie de vraies invitations. Il faudra fournir des adresses contrôlées par les testeurs (ou une stratégie d'activation adaptée à l'environnement de démonstration), sans mot de passe partagé ni adresse présentée comme vérifiée sans justification.

Autre limite fonctionnelle : le bootstrap n'accepte qu'une initialisation en attente ou confirmée à la fois. Il est conçu pour établir une organisation et attendre une validation humaine, pas pour charger directement un catalogue de comptes de démonstration actifs. Les droits ne seront donc pas disponibles immédiatement : c'est une propriété de sécurité, pas un défaut à contourner. Le parcours de test devra inclure la confirmation réelle, ou une décision de produit distincte devra définir un mode d'organisation de démonstration qui ne falsifie pas les approbations.

**Décision de conception provisoire :** réutiliser `parse_plan()`, `IdentityAccounts` et autant que possible `execute()` pour la création des identités/profils ; ne pas créer un second chemin SQL pour ces mêmes objets. Avant toute implémentation Render, spécifier le traitement des adresses, des invitations, de la confirmation et du cycle de vie des dix profils. Le rôle `jini_demo_import` reste limité aux tables de suivi des fixtures et ne doit pas être élargi pour exécuter le bootstrap.

## Limites du bootstrap existant avant réutilisation pour la démo (21/12/2026)

Une lecture détaillée de `bootstrap/execute.py`, `bootstrap/plan.py`, `bootstrap/routes.py`, `bootstrap/status.py`, `identity/zitadel_accounts.py` et des modèles révèle plusieurs limites qui interdisent de brancher directement ce flux sur le job Render :

1. **Les affectations ne sont pas idempotentes.** `execute()` retrouve les comptes Jini et les pôles actifs, mais crée de nouvelles lignes `FunctionAssignment` et `CapacityAssignment` à chaque nouvelle exécution. Une exécution contestée ne bloque pas la suivante (`blocking_run()`) ; la relance peut donc dupliquer les affectations et les événements. L'empreinte du fichier est stockée, mais aucune contrainte d'unicité ne déduplique les affectations par personne/fonction/pôle/date.
2. **Le bootstrap n'est pas un import silencieux.** Il envoie des invitations réelles après le commit, et son parcours de revue attend des confirmations authentifiées par passkey et ré-authentification récente. Ces exigences sont pertinentes pour l'organisation réelle, mais doivent être prises en compte dans l'expérience de test et ne doivent pas être simulées.
3. **La vérification d'adresse est déclarée à la création.** `ZitadelAccounts.ensure_person()` crée le compte avec `email.isVerified = true`, sur la base de l'hypothèse que le fichier a été relu par le Président et un fondateur. Ce mécanisme ne prouve pas à lui seul que le destinataire contrôle l'adresse. Pour les testeurs externes, il faut vérifier le comportement réel du flux d'invitation et de validation de Zitadel avant d'utiliser cette méthode ; ne pas assimiler l'approbation du fichier à une preuve de possession de la boîte mail.
4. **Le plan n'est pas un manifeste de fixtures versionné.** Son SHA-256 identifie le fichier, mais les lignes d'affectation ne portent pas une clé stable de fixture permettant une reprise étape par étape. Le mécanisme de revue est append-only et le statut se calcule depuis les réponses ; il ne remplace pas le suivi `demo_fixture_runs/steps` prévu pour un job technique.
5. **Le bootstrap peut réutiliser un pôle existant par nom.** C'est utile pour l'initialisation organisationnelle, mais ce comportement n'assure pas à lui seul que le pôle appartient à cette version du jeu de démonstration ni qu'il a été créé avec les mêmes paramètres.

### Décision affinée

Ne pas lancer `execute()` automatiquement au démarrage de l'API ou comme seed Render. Ne pas appeler `ensure_person()` avec des adresses fictives `@jini.localhost`, et ne pas modifier `isVerified` pour contourner la vérification d'adresse.

Pour une première démo publique, deux parcours restent acceptables à étudier :

- **Parcours avec testeurs identifiés :** utiliser le mécanisme de bootstrap existant avec les adresses réelles des personnes qui testeront, vérifier le flux d'invitation et de possession de l'adresse, puis laisser les personnes concernées et les fondateurs effectuer les confirmations réelles requises. Cela implique une préparation manuelle et n'est pas un job de fixtures entièrement autonome.
- **Parcours de fixtures techniques :** concevoir un import distinct, versionné et relançable, qui ne crée pas de droits actifs par lui-même. Les identités doivent être créées/activées par un parcours OIDC normal ; les profils et référentiels importés ne doivent pas être présentés comme une validation humaine. Toute création d'affectation doit préserver le modèle de droits existant et faire l'objet d'une décision métier explicite.

Avant toute modification du bootstrap, ajouter des tests démontrant le comportement attendu en cas de contestation puis de nouvelle exécution, ainsi que la vérification réelle de l'adresse côté Zitadel. Les permissions SQL du rôle `jini_demo_import` restent limitées aux tables de suivi : aucune extension de privilèges n'est justifiée à ce stade.

## Vérification de la CI et portée réelle du seed local (21/12/2026)

Le workflow CI #331 associé au commit `e28dff7` est terminé. Les jobs Gitleaks, Bandit/Semgrep et Backend sont réussis ; le backend exécute formatage Ruff, lint Ruff, Mypy et Pytest (**1 207 tests réussis**). Frontend et pile complète sont ignorés par les filtres de chemins. Le job final échoue uniquement parce que la PR est encore en brouillon : le log indique explicitement `DRAFT=true`, avec les résultats des contrôles précédents tous en succès. Ce n'est pas un échec de tests.

Le test `test_every_step_of_the_demo_data_goes_through` confirme aussi que le seed local complet est idempotent dans son périmètre : une deuxième exécution n'ajoute aucune étape. Il le fait toutefois en créant des identités de test, en ouvrant des sessions synthétiques et en passant les opérations métier par l'API sous l'identité de chaque rôle. Cette idempotence locale ne rend pas le mécanisme acceptable en staging : les sessions synthétiques, claims MFA/passkey et actes métier attribués à des personnes restent interdits pour la démo publique.

### Conséquence pour le périmètre Render

Le jeu local ne peut pas être simplement « copié » dans Render. Il sert à tester l'ensemble des circuits métier, mais une grande partie de sa valeur vient précisément de l'exécution d'actes au nom des personnes (décisions, apports, paiements, justificatifs et validations). Créer ces lignes directement par SQL, ou les faire passer par l'API avec des sessions fabriquées, produirait une fausse histoire d'activité.

La prochaine implémentation ne doit donc pas être un portage partiel de `seed.py`. Le premier lot Render doit rester limité à :

- déployer une pile isolée avec base et stockage dédiés ;
- migrer le schéma ;
- créer les vrais comptes de test via le parcours d'inscription/invitation Zitadel ;
- créer uniquement les données de référence explicitement autorisées et sans effet d'autorisation ;
- fournir un parcours de prise en main qui demande aux testeurs d'effectuer eux-mêmes les premières actions dans l'application.

Le chargement d'un historique financier fictif complet est reporté jusqu'à ce qu'un mode de démonstration métier soit spécifié : chaque donnée doit être explicitement marquée comme fixture, ne pas être confondue avec un acte humain réel, ne pas ouvrir de droits et ne pas entrer dans les chaînes de preuve ou d'audit comme si elle avait été signée. Aucun schéma de ce type n'est encore implémenté.

## Faisabilité Render : cartographie des services et prérequis (21/12/2026)

### Ce que confirme le dépôt

La pile Compose n'est pas transposable telle quelle : elle repose sur quatre réseaux Docker isolés (`edge`, `data`, `auth`, `convert`), plusieurs volumes nommés partagés entre services et un PostgreSQL auto-initialisé avec plusieurs rôles et deux bases. La surcharge de déploiement actuelle remplace les images Compose, mais conserve les réseaux et volumes de la pile. Render ne lance pas ce fichier Compose comme une pile managée : il faut déclarer chaque service dans un Blueprint et remplacer les mécanismes de partage de volumes.

### Cartographie Render à valider

| Composant actuel | Cible Render envisagée | Point à traiter |
|---|---|---|
| Caddy `proxy` | Un Web Service Docker public | Écouter sur le port `PORT` fourni par Render ; terminer TLS côté Render ou conserver Caddy derrière le load balancer ; router les domaines app et auth. |
| FastAPI `api` | Private Service Docker | Port interne, accessible uniquement depuis le proxy et services internes. Le health check actuel `/api/health` doit être déclaré. |
| Worker | Background Worker Docker | Connexion DB + stockage R2 ; aucune dépendance au volume local. |
| Zitadel | Private Service Docker | Persistance indispensable de sa configuration et de ses données ; vérifier le mode de stockage, la disponibilité, les mises à jour et les paramètres de proxy externe. |
| Page Zitadel Login | Private Service Docker | Routage sous le domaine auth, cohérence des cookies et des en-têtes transmis. |
| PostgreSQL | Render Postgres managé | Préparer explicitement les deux bases (`jini`, `zitadel`) et les rôles SQL. Le mécanisme actuel d'init du conteneur `db` ne s'exécute pas sur une base managée. |
| Gotenberg | Private Service Docker | API seule autorisée à le joindre ; vérifier les limites mémoire et le temps de conversion sur le plan retenu. |

### Périmètre des services pour la première démo

Ne pas déployer tous les conteneurs Compose par réflexe. Le worker n'est pas un simple composant facultatif : il exécute les tâches planifiées, notamment le cycle de conservation/purge et les opérations qui dépendent du stockage d'ancrages. Il doit donc être inclus si ces fonctions restent activées dans la démo, avec ses rôles PostgreSQL et ses identifiants S3 propres ; ne pas lui donner les identifiants de l'API ou de Zitadel par commodité.

Gotenberg peut être omis uniquement si les parcours de démonstration n'appellent aucune génération ou conversion PDF. Si une fonctionnalité Jini testée l'utilise, le déployer comme service privé et vérifier le timeout, la mémoire et le réseau depuis l'API. Une simple absence de Gotenberg ne doit pas produire un succès silencieux : les fonctionnalités PDF doivent être explicitement désactivées ou signaler une indisponibilité claire.

Le conteneur `backup` du dépôt est un job spécialisé qui lit plusieurs bases et écrit une sauvegarde chiffrée. Il ne faut pas le lancer avec un rôle Render non validé, ni lui transmettre le credential propriétaire. Pour une démo temporaire sur Postgres managé, s'appuyer sur les sauvegardes natives disponibles sur le plan choisi et documenter leur rétention ; si l'on utilise le conteneur PostgreSQL auto-hébergé, prévoir un plan de sauvegarde/restauration distinct avant d'y mettre des données de test importantes.
| Stockage fichiers et ancrages | Cloudflare R2, buckets distincts | Garder les buckets privés, juridiction UE, droits minimaux et verrouillage des ancrages déjà requis par les ADR. |
| `migrate` | Pre-deploy command ou tâche dédiée | Ne lancer Alembic qu'une fois, avec le rôle migrateur et après disponibilité de PostgreSQL. Vérifier les limites de durée et l'ordre des services. |
| `zitadel-config` | Tâche d'initialisation dédiée | Le service actuel écrit des identifiants et un jeton de service dans des volumes partagés. Render ne partage pas un disque persistant entre services : il faut remplacer ce transfert de fichiers par un mécanisme sûr de secrets/configuration, sans mettre les jetons dans les logs ni dans Git. |
| `demo-account` / `demo-seed` | Aucun service permanent | Ne pas déployer ces profils Compose ; ils sont réservés au local/CI et le seed fabrique des sessions et actes métier. |

### Bloqueurs avant de produire un Blueprint exécutable

1. **Transfert des secrets Zitadel :** l'API lit `client_id`, `client_secret` et le jeton du compte de service dans des fichiers générés par `zitadel-config`. Les disques Render sont attachés à un seul service et ne sont pas partageables. Il faut définir une stratégie de provisioning et de rotation des secrets compatible avec ce modèle.
2. **Initialisation SQL :** l'image PostgreSQL du dépôt crée les rôles, bases et permissions. Avec Render Postgres, il faut une procédure de bootstrap idempotente et testée qui crée les bases `jini` et `zitadel`, les rôles et les permissions minimales sans utiliser le superutilisateur dans l'API.
3. **Zitadel stateful :** vérifier si l'image Zitadel et ses dépendances peuvent tourner de façon fiable sur un Private Service Render avec disque persistant attaché. Le stockage de ses données doit être durable et sauvegardé ; le service ne doit pas être considéré comme stateless.
4. **Routage OIDC :** confirmer les domaines publics définitifs (application et issuer Zitadel), les URL de callback/logout et les en-têtes proxy. Le paramètre `JINI_OIDC_ISSUER` doit être identique à l'émetteur publié par Zitadel, en HTTPS.
5. **Coût et quotas :** chiffrer les services privés, le Web Service, le worker, PostgreSQL, les disques et le trafic R2. Ne pas supposer que le plan gratuit convient : les disques persistants nécessitent un service payant et l'architecture comprend plusieurs processus continus.
6. **Protection de la démo :** base, buckets, comptes Zitadel et domaines entièrement distincts de toute instance réelle ; aucune donnée de production, aucun secret de production, aucune connexion inter-environnement.

### Configuration R2 : fichiers et ancrages

Le backend expose déjà deux ensembles de paramètres S3 indépendants : `JINI_FILES_S3_*` pour les justificatifs et `JINI_ANCHOR_S3_*` pour les ancrages. La configuration doit donc utiliser deux buckets R2 dédiés à la démo, avec des identifiants distincts et limités au bucket correspondant. Définir `*_S3_ENDPOINT` sur l'endpoint S3 du compte R2, `*_S3_REGION=auto`, `*_S3_BUCKET` sur le nom exact du bucket, et les clés d'accès dédiées. Ne pas réutiliser les identifiants locaux RustFS.

**Limite de sécurité à lever avant tout déploiement :** l'ADR-0025 et le code d'initialisation du stockage exigent un verrouillage/rétention WORM pour les ancrages. La simple compatibilité S3 de R2 ne prouve pas l'équivalence de cette garantie. Il faut vérifier que la fonctionnalité R2 Object Lock / bucket lock répond précisément aux opérations et à la durée de rétention attendues par Jini, puis tester une tentative de suppression prématurée avec les clés de l'application. Si cette garantie n'est pas démontrée, ne pas utiliser R2 pour les ancrages ; garder ce service hors du périmètre de la démo ou choisir un stockage dont l'immutabilité est prouvée.

Pour les justificatifs, le bucket reste privé et les liens signés sont de courte durée (`JINI_FILE_LINK_SECONDS`, valeur par défaut 60 s). Le compte d'accès de l'application ne doit pas recevoir de droits de gestion de bucket ni de politique de rétention. Les clés d'administration utilisées pour créer les buckets et configurer leur verrouillage restent hors des services Jini.

### Pourquoi aucun `render.yaml` n'est encore ajouté

Un Blueprint incomplet donnerait l'impression que le déploiement est prêt alors que les points 1 à 4 empêchent actuellement l'API et Zitadel de démarrer correctement. Il faut d'abord remplacer le partage de fichiers de secrets et le bootstrap PostgreSQL, puis écrire le Blueprint et valider sa structure. La documentation Render confirme les services privés, workers, Postgres, Blueprints et disques persistants, mais précise aussi qu'un disque est attaché à un seul service et ne peut pas être monté par un autre service ; un Cron Job ne peut pas non plus disposer d'un disque. Ces contraintes sont déterminantes pour le modèle actuel de Jini.

### CI de la branche

Le workflow #332 associé au commit précédent `e66cec1` est terminé : Gitleaks, Backend (Ruff format/lint, Mypy, Pytest) et Bandit/Semgrep sont réussis. Frontend et pile complète sont ignorés par les filtres de chemins. Le seul job en échec est le contrôle final qui refuse explicitement les PR en brouillon (`DRAFT=true`) ; le log montre `RESULTS=success success success success skipped skipped`. Cela ne correspond pas à un échec du code backend. Le présent document n'est pas encore validé par sa propre CI.

## Correction : distribution des secrets avec les Environment Groups Render (21/12/2026)

La contrainte de partage des secrets peut être résolue sans volume partagé et sans changement immédiat de l'API. Render permet de lier un même Environment Group à plusieurs services ; il peut contenir des variables et des Secret Files, accessibles à l'exécution dans chaque service lié. Pour les services Docker, un Secret File nommé `oidc_client_secret` est lisible à `/etc/secrets/oidc_client_secret`. Les fichiers sont disponibles au runtime, pas à utiliser comme secrets dans une image construite.

Le code actuel de Jini prend déjà en charge les interfaces nécessaires :

- `JINI_OIDC_CLIENT_ID` peut fournir directement l'identifiant du client OIDC ;
- `JINI_OIDC_CLIENT_SECRET_FILE=/etc/secrets/oidc_client_secret` fournit le secret du client ;
- `JINI_ZITADEL_SERVICE_TOKEN_FILE=/etc/secrets/zitadel_service_token` fournit le PAT du compte de service `jini-api`.

### Procédure de provisionnement retenue pour le premier environnement de test

1. Démarrer Zitadel avec son stockage persistant et son accès console initial, sans exposer de compte de production.
2. Effectuer une configuration initiale contrôlée dans la console Zitadel : projet Jini, application OIDC confidentielle (Authorization Code), URL de callback et logout correspondant au domaine Render, politiques de connexion/passkeys, compte machine `jini-api` et rôle minimal `ORG_USER_MANAGER` prévu par ADR-0020.
3. Créer le PAT du compte machine et récupérer le secret OIDC une seule fois par un canal d'administration contrôlé. Ne jamais les imprimer dans les logs ni les committer.
4. Créer un Environment Group propre à l'environnement Render de démonstration. Y ajouter `JINI_OIDC_CLIENT_ID` comme variable et deux Secret Files destinés à l'API : `oidc_client_secret` et `zitadel_service_token`.
5. Pour conserver Login v2, créer un troisième Secret File `login_client_token`, contenant le PAT du compte machine `login-client`, et le rendre accessible uniquement au service Login v2 via `ZITADEL_SERVICE_USER_TOKEN_FILE=/etc/secrets/login_client_token`. Ne pas confondre ce PAT avec celui du compte `jini-api`.
6. Lier les secrets OIDC et le PAT `jini-api` uniquement à l'API. Lier le PAT `login-client` uniquement au service Login v2. Le worker et les jobs de migration ne reçoivent aucun de ces secrets par défaut.
7. Ne jamais transmettre le PAT d'amorçage `jini-config` à l'API publique ni à Login v2 : il sert uniquement à l'administration/provisionnement initial de Zitadel. Ne pas déployer `zitadel-config` dans ce premier parcours : ce job écrit ses sorties dans des volumes locaux à Compose et ne sait pas publier de façon sûre les nouvelles valeurs dans un Environment Group Render. L'automatisation de ce provisionnement sera un lot distinct si elle devient nécessaire.

### Conditions de sécurité et rotation

- Un Environment Group dédié à la démo ; ne jamais réutiliser celui de production.
- Ne lier le PAT qu'aux services qui en ont réellement besoin. Le worker n'en a pas besoin par défaut ; l'API l'utilise pour gérer les comptes de l'organisation.
- PAT machine dédié, rôle minimal, durée de vie/rotation planifiée ; révoquer l'ancien PAT après rotation et redéployer les services concernés.
- Secret OIDC distinct de tout autre environnement, redirection HTTPS exacte, issuer identique au domaine public Zitadel.
- Les secrets ne sont pas transmis comme Docker build args, copiés dans l'image, écrits dans le dépôt ou affichés dans les journaux.

Cette approche évite de partager un disque Render (impossible entre services), conserve le modèle fichier en lecture seule de Jini et ne nécessite pas de faire sortir automatiquement des secrets générés d'un job vers le plan de contrôle Render. Elle implique une étape de provisionnement initiale manuelle, assumée pour une démo temporaire.

Références : documentation Render « Environment Variables and Secrets » et « Using Secrets with Docker » (Secret Files à `/etc/secrets/`, Environment Groups liés à plusieurs services).

## PostgreSQL managé Render : ce qui est compatible et ce qui reste à prouver (21/12/2026)

### Capacités confirmées dans la documentation Render

- Une instance Render Postgres peut contenir plusieurs bases ; une base supplémentaire se crée avec `CREATE DATABASE` via la session PSQL fournie par Render.
- Les services Render de la même région utilisent l'URL interne, sans traverser Internet. Les connexions internes peuvent aussi imposer TLS avec `sslmode=require` (certificat interne auto-signé ; ne pas utiliser `verify-ca`/ `verify-full` avec ce certificat).
- Render permet de créer et supprimer des identifiants PostgreSQL gérés depuis le Dashboard ou l'API. Les utilisateurs créés directement par `CREATE USER` restent valides, mais ne sont pas gérés/visibles dans cette interface.
- Render fournit des sauvegardes et, sur les plans payants, la restauration à un instant donné. La suppression d'une instance Postgres supprime aussi ses sauvegardes conservées par Render : exporter avant suppression.

### Ce qui ne se transpose pas depuis `db/init/10-roles.sh`

Ce script est exécuté par l'entrypoint de l'image officielle PostgreSQL au premier démarrage du volume, sous le compte propriétaire initial. Il crée les rôles `jini_migrator`, `jini_app`, `jini_purge`, éventuellement `jini_demo_import`, puis `zitadel` et `jini_backup` (membre de `pg_read_all_data`). Il crée aussi la base `zitadel` et attribue son propriétaire. Render Postgres ne lance pas cette image ni ses scripts `/docker-entrypoint-initdb.d`.

La documentation Render confirme les identifiants PostgreSQL gérés, mais ne garantit pas que l'utilisateur par défaut dispose de `CREATEROLE`, des droits nécessaires pour accorder l'appartenance à `pg_read_all_data`, ou de la capacité de créer et posséder les deux bases comme dans le conteneur local. **Ne pas supposer que le script peut être exécuté tel quel** et ne pas accorder de privilèges superuser à l'API pour le contourner.

### Cible prudente pour le premier déploiement

1. Prévoir deux instances Render Postgres distinctes, dans la même région que les services (Frankfurt à évaluer) : une pour Jini, une pour Zitadel. Cela maintient la séparation des données et des cycles de vie sans dépendre de la création d'une seconde base par un compte non-superuser. Cette option coûte plus cher qu'une instance unique ; elle est proposée pour réduire le risque du premier déploiement, pas comme exigence Render.
2. Créer les identifiants nécessaires via la gestion de credentials Render, plutôt que par `CREATE ROLE` au runtime. Pour Jini, préserver les rôles distincts migrateur, API et purge ; ne pas faire tourner l'API avec le credential propriétaire par défaut. La faisabilité des GRANT, du propriétaire de schéma et des droits de suppression table par table doit être démontrée sur une instance jetable avant d'écrire l'initialiseur.
3. Pour la démo, utiliser les sauvegardes natives Render pour les bases managées et ne pas déployer le conteneur `backup` avant d'avoir vérifié les permissions de `pg_read_all_data` et le besoin réel d'un export chiffré applicatif. Cela n'autorise pas à supprimer ou affaiblir les garanties de sauvegarde exigées en production.
4. Adapter la configuration de l'API à l'hôte interne Render : `JINI_DB_HOST`, `JINI_DB_PORT`, `JINI_DB_NAME` et les secrets des rôles. Le code construit aujourd'hui l'URL SQLAlchemy depuis ces champs, et non depuis une variable `DATABASE_URL`. Ajouter un réglage explicite de TLS PostgreSQL (par exemple `JINI_DB_SSLMODE=require`) avant de l'utiliser sur Render, puis tester SQLAlchemy/Alembic avec le certificat interne Render.
5. Configurer Zitadel avec son URL PostgreSQL interne et `sslmode=require` ; le DSN Compose actuel utilise `sslmode=disable` et ne doit pas être repris sur Render.
6. Tester la procédure sur des bases jetables : création des rôles, propriétaire du schéma, migrations Alembic, permissions effectives de l'API (pas de DELETE), permissions ciblées du worker/purge, et connexion Zitadel. Capturer les résultats des requêtes `has_database_privilege`, `has_schema_privilege`, `has_table_privilege` et `pg_has_role` dans les tests/documentation.

### Point d'arrêt

À ce stade, aucune migration ou configuration de base n'a été modifiée. Le premier test doit être un prototype jetable, hors de toute donnée de production, pour vérifier les privilèges réellement accordés par Render. Tant que ce test n'a pas prouvé les permissions minimales, aucun `render.yaml` ne doit supposer que l'initialisation SQL est automatisable.

## Précision sur le nombre d'instances PostgreSQL (21/12/2026)

La documentation Render confirme qu'une instance Render Postgres peut héberger plusieurs bases : une seconde base se crée avec `CREATE DATABASE` via la commande PSQL fournie dans le Dashboard. La recommandation précédente de créer deux instances Postgres distinctes était donc trop prudente et augmente inutilement le coût de la première démo. **Cible révisée : une seule instance Render Postgres en région Frankfurt, avec deux bases distinctes `jini` et `zitadel`**, sous réserve de valider les rôles et privilèges sur une instance jetable. Les bases restent logiquement séparées, mais partagent le même serveur, les mêmes ressources et le même domaine de panne ; ce n'est pas une isolation équivalente à deux instances.

La gestion des credentials Render permet d'ajouter/supprimer des utilisateurs PostgreSQL et de faire tourner le credential par défaut. Les utilisateurs créés avec `CREATE USER` ne sont pas gérés par Render. La documentation ne précise pas les privilèges exacts accordés à chaque utilisateur géré, ni si l'utilisateur initial peut créer les rôles Jini et les grants complexes du script local. Ces points restent donc à vérifier sur l'instance temporaire. <https://render.com/docs/postgresql-creating-connecting> <https://render.com/docs/postgresql-credentials>

### Exécution du diagnostic en lecture seule

Le fichier `deploy/render-postgres-capabilities.sql` est un relevé de l'état courant, pas un test actif de création de rôles ou de bases. Après création de l'instance Render Postgres jetable, exécuter ce fichier avec le compte initial depuis la commande PSQL du Dashboard :

```bash
psql "$RENDER_PG_EXTERNAL_URL" -v ON_ERROR_STOP=1 -f deploy/render-postgres-capabilities.sql
```

Ne jamais inscrire l'URL contenant le mot de passe dans le dépôt, un ticket ou les logs CI. Conserver uniquement les résultats non sensibles : `is_superuser`, `can_create_database`, `can_create_roles`, droits sur le schéma et appartenance à `pg_read_all_data`. Le relevé n'établit pas à lui seul que `CREATE ROLE`, `ALTER DEFAULT PRIVILEGES`, `GRANT` sur toutes les tables et changement de propriétaire fonctionneront ; ces opérations doivent être testées séparément sur l'instance jetable, avec des rôles et objets temporaires, puis nettoyées. Le script de diagnostic ne modifie rien.

### Procédure de validation à exécuter sur la base jetable

1. Créer une instance Postgres Render de test, version 18, région Frankfurt, accès externe désactivé après provisionnement ; ne pas créer de service applicatif avant d'avoir vérifié les droits.
2. Avec la commande PSQL fournie par Render, créer la base `zitadel` sur la même instance (Render documente explicitement cette opération). Garder `jini` comme base initiale.
3. Tester si le compte initial peut créer les rôles `jini_migrator`, `jini_app`, `jini_purge`, `jini_backup` et `zitadel`, créer le schéma `jini`, changer les propriétaires et accorder les privilèges nécessaires. Ne pas présumer que `CREATEROLE`, `pg_read_all_data` ou l'équivalent du superutilisateur sont disponibles.
4. Si les rôles peuvent être créés, utiliser des identifiants techniques séparés et appliquer les GRANT minimaux du script existant ; sinon, arrêter et revoir l'architecture plutôt que donner le compte propriétaire à l'API.
5. Tester les connexions Jini et Zitadel séparément, les migrations Alembic, les privilèges de suppression de l'API et du worker, puis supprimer l'instance jetable après avoir conservé les résultats non sensibles.

Pour le premier environnement de test, les sauvegardes natives Render peuvent couvrir la récupération de l'instance Postgres payante. Les instances gratuites ne fournissent pas PITR ni export logique géré ; la base gratuite est limitée dans le temps (30 jours) et ne doit pas servir de stockage durable pour une démo partagée. <https://render.com/docs/postgresql-backups> <https://render.com/hosting/postgresql>

Le code Jini compose aujourd'hui son URL depuis `JINI_DB_HOST`, `JINI_DB_PORT`, `JINI_DB_NAME`, les noms d'utilisateurs et les secrets distincts ; il ne consomme pas directement `DATABASE_URL`. Render recommande l'URL interne lorsque le service et la base sont dans la même région. Le TLS interne est facultatif et utilise un certificat auto-signé ; `sslmode=require` le force, mais `verify-ca` et `verify-full` ne sont pas pris en charge avec ce certificat. Pour une URL externe, TLS est obligatoire et `sslmode=disable` est rejeté. <https://render.com/docs/postgresql-creating-connecting>

## Première modification technique : TLS PostgreSQL configurable (21/12/2026)

Le backend accepte maintenant `JINI_DB_SSLMODE`, limité volontairement à `disable` ou `require` :

- valeur par défaut `disable`, conservant le comportement local ;
- valeur Render prévue : `require`, pour chiffrer les connexions internes à PostgreSQL ;
- la valeur est appliquée par SQLAlchemy aux trois URLs du backend : rôle applicatif, migrateur Alembic et purge ;
- aucune option `verify-ca` ou `verify-full` n'est proposée, car le certificat interne Render est auto-signé et ces modes ne sont pas pris en charge dans ce contexte.

La variable est transmise par Compose à l'API, au worker et au service de migration. Le test `backend/tests/test_database_ssl.py` vérifie les valeurs par défaut, le mode `require` sur les trois URLs et le rejet d'une valeur non autorisée. Le fichier `.env.example` garde la configuration locale par défaut implicite ; aucune modification des mots de passe ou secrets n'est requise.

**Limites restantes :** le DSN PostgreSQL de Zitadel est désormais configurable séparément via `JINI_ZITADEL_DB_SSLMODE` (voir la section suivante). La faisabilité des privilèges du compte initial Render n'a pas été démontrée ; aucun script de création des rôles managés n'est donc ajouté à ce stade.

### Configuration TLS PostgreSQL de Zitadel

Le DSN PostgreSQL du service Zitadel accepte maintenant `JINI_ZITADEL_DB_SSLMODE` dans `compose.yaml` : `disable` par défaut pour le développement local, `require` pour une connexion Render chiffrée. Cette variable est distincte de `JINI_DB_SSLMODE`, qui configure les connexions SQLAlchemy du backend (API, migrations et purge). La modification ne prouve pas encore que les privilèges du compte Render permettent de créer les rôles et les deux bases ; cette validation reste un prérequis avant le déploiement.


### Portée réelle des secrets Render

Les Secret Files peuvent bien être définis dans un Environment Group puis rendus accessibles aux services auxquels ce groupe est lié. Cette capacité permet de fournir manuellement les secrets déjà générés à l'API Jini. Elle ne constitue toutefois pas un canal de publication pour les secrets créés dynamiquement par le job `zitadel-config` : ce job ne peut pas écrire dans le plan de contrôle Render ni modifier un Environment Group. Le parcours retenu pour la première démo reste donc le provisionnement manuel contrôlé décrit plus haut, sans déployer `zitadel-config`.

Le PAT `jini-api` doit être lié uniquement à l'API. Le PAT `login-client` doit être lié uniquement à Login v2. Le PAT d'amorçage `jini-config` reste réservé au provisionnement initial et ne doit être monté dans aucun service public. Le secret OIDC est destiné au composant qui termine le flux OIDC (l'API) ; le worker et les jobs de migration n'en ont pas besoin par défaut.

### Vérification de l'interface de secret de Login v2

Le `compose.yaml` fournit actuellement le jeton du compte machine Login v2 par `ZITADEL_SERVICE_USER_TOKEN_FILE=/zitadel/bootstrap/login-client.pat`. Pour Render, le chemin doit pointer vers le Secret File dédié, par exemple `/etc/secrets/login_client_token`, sans changer le nom de variable attendu par l'image. Le PAT `login-client` est distinct du PAT `jini-api` et du PAT d'amorçage `jini-config`.

Avant de figer le manifeste, il reste à vérifier sur l'image/version exacte de Login v2 que le processus lit bien cette variable au runtime et que le fichier est lisible par l'utilisateur non-root `1001:1000` configuré dans Compose. Le seul fait que Compose transmette le chemin ne prouve pas le comportement de l'image. Le test d'acceptation devra démarrer Login v2 avec un Secret File monté en lecture seule, vérifier son endpoint de santé, puis effectuer un parcours réel de connexion OIDC/MFA. Aucun PAT réel ne doit apparaître dans les logs de test.

### Résultat de l'inspection de l'image Login v2 (21/12/2026)

Le dépôt épingle `ghcr.io/zitadel/zitadel-login:v4.20.5` par digest dans `zitadel-login/Dockerfile`, puis repasse à l'utilisateur `nextjs`. Le Compose force actuellement `user: "1001:1000"`, transmet `ZITADEL_SERVICE_USER_TOKEN_FILE` et expose un health check HTTP sur `/ui/v2/login/healthy`. Ces éléments confirment la configuration attendue par le dépôt, mais pas le contrat interne de lecture du fichier par cette image. Aucun test runtime de l'image avec un Secret File Render n'a été exécuté dans cette PR ; il serait incorrect d'affirmer que le chemin `/etc/secrets` et ses permissions fonctionnent déjà.

**Décision pour le premier prototype :** l'architecture recommandée plus haut reste l'utilisation d'un fournisseur Zitadel dédié, administré séparément, afin d'éviter de déployer le couple Zitadel/Login v2 sur Render avant d'avoir validé son bootstrap et ses secrets. Le protocole Secret File Login v2 ne s'applique que si l'on décide explicitement d'auto-héberger cette paire. Il ne faut pas construire simultanément les deux architectures dans le premier Blueprint.
