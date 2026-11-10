# Passkey des rôles sensibles et ré-authentification : valeurs réelles de `amr`

D25 demande que Jini vérifie lui-même, par le champ `amr` de l'ID token, qu'un rôle sensible s'est connecté avec une passkey. Les valeurs exactes émises par Zitadel restaient à relever au lot 1. La SPEC §7.2 fixe aussi à 5 minutes la validité de la ré-authentification des actions sensibles.

**Valeurs relevées le 10 novembre 2026** (Zitadel v4.20.2, login v2, pile locale) :

| Connexion | `amr` |
|---|---|
| Passkey seule | `["user", "mfa"]` |
| Mot de passe, puis enregistrement d'une passkey | `["pwd", "user", "mfa"]` |
| Mot de passe et TOTP (ADR-0012) | `["pwd", "otp", "mfa"]` |

Méthode : compte de test `e2e-passkey`, passkey jouée par l'authentificateur virtuel de Chromium (Playwright), `amr` lu dans la session ouverte par Jini. Le test `frontend/e2e/passkey.spec.ts` refait ce parcours à chaque CI.

**Décision** :
- **Passkey** : `user` (présence vérifiée sur un authentificateur WebAuthn) doit figurer dans `amr` pour un **rôle sensible** : fondateur, Président, finance, administrateur technique.
- **Sans passkey**, un rôle sensible ne garde que les permissions de base (voir son compte, gérer sa session). Toute autre route répond 403 avec le code `passkey_required`, et « Mon compte » propose de se reconnecter avec la passkey. Le contrôle se fait **à chaque requête** : une fonction sensible reçue en cours de session l'exige dès la requête suivante.
- **Ré-authentification** : une action sensible se déclare `requires(..., recent_auth=True)`. Elle exige `mfa` dans `amr` et un `auth_time` datant de **moins de 5 minutes** (réglage `JINI_REAUTHENTICATION_MINUTES`). Un `auth_time` absent ou dans le futur est refusé. Sinon : 403 avec le code `reauthentication_required`. Se reconnecter (`prompt=login`) ouvre une session neuve et rouvre l'action.
- Un compte non sensible peut se connecter avec le TOTP de secours (ADR-0014).

**Conséquences** :
- Les codes `passkey_required` et `reauthentication_required` sont stables : l'interface et les tests s'appuient sur eux, jamais sur le message.
- **Clé de sécurité (U2F)** : acceptée comme une passkey pour un rôle sensible (décision du porteur du 10 novembre 2026). WebAuthn la signale aussi par `user`, et elle résiste aussi à l'hameçonnage. Elle reste un choix possible, jamais une obligation : la porter partout peut être lourd, et la passkey du téléphone ou de l'ordinateur reste proposée en premier (ADR-0014).
- Aucune action sensible n'existe encore : la signature, les validations de capital et les réglages s'en serviront en la déclarant.
