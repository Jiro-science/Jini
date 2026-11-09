# Zitadel dans Docker Compose : login v2, domaine de connexion, sans root ni internet

Ticket #11. Zitadel v4 (D10) est déployé à côté de Jini (complète D10, D43 et ADR-0006) :

- **Version figée** : `v4.20.2`, images figées par empreinte, surveillées par Dependabot et scannées par Trivy comme les autres.
- **Page de connexion « login v2 »**, celle que Zitadel v4 utilise par défaut : un conteneur séparé (`zitadel-login`). L'ancienne page intégrée est dépréciée.
- **Page de connexion sans outils de paquets** (`zitadel-login/Dockerfile`) : l'image officielle embarque npm, corepack et yarn, inutiles à l'exécution et signalés par Trivy (`brace-expansion`, `undici`). Ils sont retirés, comme pip dans l'image de l'API.
- **Image dérivée minimale** (`zitadel/Dockerfile`) : l'image officielle n'a ni shell ni dossier inscriptible. L'exemple officiel la lance donc en root pour qu'elle écrive ses jetons d'amorçage. On ajoute seulement un dossier `/zitadel/bootstrap` qui appartient à l'utilisateur `zitadel` (uid 1000) : tous les conteneurs de Zitadel tournent sans root.
- **Base et rôle dédiés** dans PostgreSQL (`zitadel`, propriétaire de sa base), créés à l'initialisation, sans accès à la base `jini`.
- **Domaine de connexion** distinct de Jini, comme `auth.` en production (SPEC §12.2). En local : `http://auth.localhost:8080`, servi par le même Caddy (les navigateurs résolvent `*.localhost` vers la machine). Caddy envoie `/ui/v2/login` à la page de connexion et le reste à Zitadel.
- **Même émetteur pour le navigateur et l'API** : sur le réseau interne, le proxy porte le nom du domaine de connexion. L'API joint donc Zitadel par la même adresse que le navigateur, et l'émetteur des jetons est identique.
- **Réseau interne `auth`, sans internet** : Zitadel, sa page de connexion et sa configuration n'ont aucune sortie vers internet.
- **Configuration versionnée** (`jini.identity.zitadel_config`), appliquée à chaque démarrage par un compte de service créé par la première instance. Elle couvre :
  - la politique de connexion : second facteur obligatoire, passkeys autorisées, TOTP et clés de sécurité, jamais de SMS ni de code par mail, aucune inscription libre ni fournisseur externe, pas d'indice sur les identifiants ;
  - le projet ;
  - l'application OIDC.

**Conséquences** :
- La pile locale démarre trois conteneurs de plus. La compilation n'est pas concernée : les images sont téléchargées.
- Sur un serveur : HTTPS assuré par Cloudflare (`JINI_AUTH_SECURE=true`, `JINI_AUTH_PORT=443`, mode TLS externe), console d'administration derrière Cloudflare Access (SPEC §10.2). Le déploiement reste désactivé jusqu'à la fin du lot 1 (ADR-0002) ; ces réglages seront vérifiés au premier déploiement sur le staging.
- La valeur de la politique de **verrouillage après échecs** n'est pas fixée par la SPEC : question posée au porteur, laissée au réglage par défaut de Zitadel d'ici là.
- **Valeurs réelles de `amr`** (D25, SPEC §10.2), relevées sur la pile locale avec Zitadel v4.20.2 :
  - connexion par mot de passe + TOTP : `["pwd", "otp", "mfa"]` ;
  - connexion par passkey : à relever au ticket #15, qui en fait l'usage pour les rôles sensibles.
- **Déconnexion** : le backend garde l'ID token côté serveur pendant la session (SPEC §10.2) et l'envoie en `id_token_hint`. Zitadel ferme alors sa propre session sans demander à l'utilisateur de choisir son compte. L'ID token est effacé dès que la session se termine.
