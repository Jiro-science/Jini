# Activation : seconde passkey exigée par Jini, codes de secours reportés

> **Remplacé en partie par l'ADR-0050 (21/12/2026)** : une passkey suffit désormais pour un rôle sensible ; la seconde reste recommandée.

ADR-0014 prévoit à l'activation : passkey proposée en premier, deux passkeys pour les rôles sensibles (D19), codes de secours remis à tous. Il demandait de vérifier ce que Zitadel v4 permet (ticket #16), et de laisser le porteur trancher ce qui manque.

## Constats (Zitadel v4.20.2, login v2, vérifiés le 15 novembre 2026)

- **Codes de secours** : l'API de Zitadel sait les générer (`POST /v2/users/{id}/recovery_codes`) et les vérifier dans une session. En revanche, **aucune page de login v2 ne permet de les saisir**, ni en v4.20.3 ni dans la branche principale de Zitadel : remis à l'activation, ils seraient inutilisables pour se connecter.
- **Ordre à l'activation** : après le code d'invitation, la page « Choisir une méthode » de login v2 affiche « Mot de passe » avant « Passkey ». Cet ordre n'est pas réglable. Une fois une méthode enregistrée, la page n'en propose plus d'autre.
- **Seconde passkey** : la page `passkey/set?loginName=…` de login v2 enregistre une passkey de plus, dans la session Zitadel de la personne. Vérifié avec un compte jetable : deux passkeys, sur deux authentificateurs virtuels.
- **Lien d'enregistrement à code** (`/v2/users/{id}/passkeys/registration_link`) : il exige la permission `user.passkey.write`, qu'au niveau de l'organisation seul `ORG_OWNER` possède. Le compte de service garde `ORG_USER_MANAGER` (ADR-0020) : ce lien n'est pas utilisé.
- `ORG_USER_MANAGER` suffit pour compter les passkeys d'une personne et lire son identifiant de connexion.

## Décision

Le porteur a décidé le 15 novembre 2026 (complète ADR-0014 et D19, inchangée) :

- **Codes de secours reportés.** Les replis restent la seconde passkey pour un rôle sensible, le TOTP pour un compte non sensible, puis la réinitialisation tracée confirmée par deux personnes (ADR-0014, #70). Un ticket de suivi les ajoutera quand login v2 permettra de les saisir.
- **Seconde passkey : droits en attente.** Un rôle sensible qui n'a pas encore deux passkeys enregistrées ne garde que les permissions de base (son compte, sa session, l'annuaire, la page d'initialisation). Les autres routes répondent 403 `second_passkey_required`. C'est le même mécanisme que `passkey_required` (ADR-0019).
- **Passkey en premier : guidage par Jini.** Le mail d'invitation dit de choisir « Passkey » et de préférer celle du téléphone (QR code). « Mon compte » propose d'ajouter une passkey à qui n'en a aucune, et exige la seconde des rôles sensibles. Le mot de passe et le TOTP restent possibles pour les comptes non sensibles.

Choix techniques (sans décision du porteur requise) :

- Jini **compte** les passkeys dans Zitadel à chaque connexion, puis à la demande de la personne (« C'est fait : vérifier »). Il garde ce nombre sur la session (`sessions.passkey_count`) : le contrôle se fait à chaque requête, sans appeler Zitadel. Un changement de ce nombre est inscrit au journal d'audit.
- **Nombre inconnu** (Zitadel injoignable) : un rôle sensible reste en attente. Le refus est la règle par défaut, jamais l'inverse.
- L'ajout passe par `GET /api/me/passkeys/setup`, qui redirige vers la page `passkey/set` de Zitadel. L'adresse est construite à partir de l'émetteur OIDC configuré, et l'identifiant de connexion est celui de la session : la route n'accepte aucun paramètre. Jini n'enregistre jamais de passkey lui-même (sécurité n°2).
- Le relevé et le lien sont limités à 10 appels par minute et par adresse.

## Conséquences

- Il faut confirmer avec le porteur si D52 (« mot de passe et deux passkeys ») exige vraiment un mot de passe pour un rôle sensible activé par passkey : Jini n'en impose pas.
- Après l'ajout, Zitadel affiche sa page « Vous êtes connecté » sans retour vers Jini. Le lien s'ouvre donc dans un nouvel onglet, et la personne revient à « Mon compte » pour faire vérifier.
- Une personne qui supprime une passkey dans Zitadel en cours de session garde ses droits jusqu'à sa prochaine connexion ou vérification. La durée maximale d'une session borne ce délai.
