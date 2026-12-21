# Démonstration distante : fixtures sans usurpation d'actions humaines

Contexte : PR #175, préparation d'une instance de démonstration isolée sur Render. Le seed existant (`jini.demo.seed`) reste un outil local de test d'intégration ; il ouvre des sessions synthétiques avec un niveau MFA/passkey déclaré et exécute des opérations au nom de personnes fictives. Ce mécanisme ne doit pas être réutilisé sur une instance accessible à des testeurs.

## Décision

La première version distante de la démo utilisera un **import de fixtures sans session utilisateur**. Elle ne cherchera pas à reproduire intégralement l'historique généré par le seed local.

Le périmètre de l'import initial est limité à :

- les identités fictives précréées dans le fournisseur OIDC dédié à la démo, puis les comptes Jini reliés à leurs vrais sujets OIDC ;
- les profils, fonctions, qualités, pôles et données de référence nécessaires à la navigation et à l'affichage ;
- les données métier initiales qui peuvent être représentées comme état de démonstration sans prétendre qu'une personne a pris une décision, approuvé, signé ou payé.

**Aucune action réservée à une personne ne sera préchargée comme si cette personne l'avait authentifiée.** En particulier, la première version distante ne précréera pas de décisions, validations, oppositions, signatures, approbations ni paiements attribués à un utilisateur. Ces actions devront être effectuées par les testeurs depuis l'application, après une authentification OIDC réelle et les contrôles d'autorisation habituels.

Les références vers des utilisateurs fictifs peuvent être conservées lorsqu'elles désignent une personne concernée (par exemple un titulaire ou un salarié). Elles ne doivent pas être interprétées comme preuve que cette personne a effectué une action. Les champs d'auteur tels que `recorded_by`, `proposed_by` ou `confirmed_by` ne seront jamais remplis avec un compte fictif pour contourner cette règle.

## Traçabilité de l'import

- Les opérations d'import sont des opérations techniques, distinctes des actions utilisateur.
- Elles sont tracées dans le journal d'audit avec `actor_id=None` (ou un acteur technique dédié si une décision ultérieure le justifie), une action explicite de type `demo.fixture.imported`, et un identifiant/version de jeu de fixtures.
- Le journal d'audit conserve ses règles d'intégrité et d'ajout seul (ADR-0016).
- Aucun cookie, session Jini, ID token, preuve MFA/passkey ou jeton d'accès utilisateur n'est créé ou simulé par l'import.
- Les identités sont créées dans le fournisseur OIDC de démonstration par un processus d'administration distinct. L'import associe les vrais sujets OIDC retournés aux comptes Jini ; il ne crée pas de faux sujets authentifiés.

## Idempotence et reprise

L'import sera versionné et piloté par un état persistant, au minimum :

- `pending` : import déclaré, pas encore terminé ;
- `running` : étapes en cours ;
- `completed` : toutes les étapes obligatoires ont été vérifiées ;
- `failed` : arrêt sur erreur, avec étape fautive identifiable.

Chaque fixture aura une clé stable dans le périmètre du jeu et de sa version. Une étape ne sera déclarée terminée qu'après commit et vérification de ses invariants. Une relance devra reprendre ou réparer un état partiel sans dupliquer les lignes. Le simple constat qu'un pôle nommé « Opérations » existe ne constitue pas une preuve d'import complet.

Les secrets d'administration OIDC et les identifiants de base nécessaires au job seront fournis uniquement à l'exécution, avec le moindre privilège. Le job ne sera pas exposé par une route publique et n'aura aucun accès à la production.

## Ce qui reste inchangé

- Le seed local existant, ses sessions synthétiques et ses tests d'intégration restent réservés à l'environnement local/CI. Son garde-fou d'environnement ne doit pas être assoupli.
- Les routes métier et les contrôles d'autorisation restent la voie normale pour les actions réalisées par les testeurs.
- Les modèles métier conservent leurs contraintes d'auteur obligatoire tant qu'une évolution distincte, justifiée et migrée n'a pas été décidée.
- La première version Render reste isolée de la production, avec un fournisseur OIDC, une base et des buckets dédiés.

## Conséquences

- La démo distante ne reproduira pas nécessairement tous les tableaux de bord et historiques riches du seed local dès son premier déploiement. Certains indicateurs dépendant de mouvements effectifs ou d'approbations seront vides jusqu'à ce que les testeurs réalisent les actions correspondantes.
- Les scénarios de test devront guider les testeurs pour créer réellement les propositions, validations et signatures, plutôt que leur présenter un historique fabriqué.
- Les données d'état préchargées doivent être limitées aux modèles dont la sémantique est compatible avec une fixture. Pour tout modèle dont l'auteur signifie une action humaine, l'import attend une évolution de modèle explicitement décidée ou omet la donnée.
- Une future version pourra introduire une provenance de simulation visible dans les écrans et les exports, mais uniquement après une décision dédiée, une migration, une revue de sécurité et des tests.

## Critères d'acceptation avant Render

- Aucun chemin du nouvel import n'appelle `open_session`, `end_session` ou ne construit de `VerifiedIdentity`.
- Aucun jeton/cookie ou facteur MFA/passkey n'est généré par l'import.
- Toute donnée préchargée est identifiable par son jeu/version de fixtures et ne falsifie aucun auteur humain.
- Les opérations d'import sont traçables sans acteur humain et vérifiables dans la chaîne d'audit.
- Une interruption au milieu de l'import ne marque jamais le jeu comme `completed`.
- Une relance après succès ne duplique pas les données ; une relance après échec reprend ou signale précisément l'étape à réparer.
- Les tests vérifient les permissions après une authentification OIDC réelle, séparément de l'import.
- Le seed local continue de passer ses tests sans changement de comportement.

## Alternatives écartées

- **Réutiliser le seed local sur Render** : rejeté, car il fabrique des sessions et des preuves MFA/passkey.
- **Rendre `recorded_by` nullable pour le seed** : rejeté, car cela confondrait action humaine et import technique et affaiblirait les invariants du registre.
- **Attribuer les actions à un compte administrateur technique** : rejeté pour la première version, car cela donnerait à un acteur technique une apparence d'auteur métier et pourrait contourner les règles de séparation des pouvoirs.
- **Importer tout l'historique puis le marquer simplement « fictif » dans la documentation** : rejeté, car la provenance doit être portée et vérifiable dans les données, pas seulement expliquée à l'extérieur.

## Statut

Décision retenue pour le périmètre initial de la démo Render. L'implémentation est à venir ; cet ADR ne prétend pas qu'un import distant existe déjà.
