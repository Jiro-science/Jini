# Images maison pour Caddy et PostgreSQL, en attendant des images officielles corrigées

Trivy (#7) bloque deux images officielles. **Caddy 2.11.9** embarque `golang.org/x/net` v0.60.0 (CVE-2026-78661, HIGH), et aucune release corrigée n'existe encore. **PostgreSQL 17.11** (image officielle Alpine) contient `gosu`, compilé avec une bibliothèque standard Go vulnérable (1 CRITICAL, 25 HIGH). Plutôt que d'ignorer ces alertes, on construit deux images maison au plus près des officielles (complète D43 et D50) :

- **Proxy** (`proxy/Dockerfile`) : `xcaddy build v2.11.9 --replace golang.org/x/net=golang.org/x/net@v0.62.0` dans l'image officielle `caddy:2.11.9-builder-alpine`. Le binaire est copié dans l'image officielle `caddy:2.11.9-alpine`, sans capacité Linux (`XCADDY_SETCAP=0`, le conteneur tourne avec `cap_drop: ALL`). La version 0.62.0 est déjà celle de la branche principale de Caddy.
- **Base** (`db/Dockerfile`) : image officielle `postgres:18.6-alpine3.24` depuis la migration vers PostgreSQL 18 (ADR-0015 ; d'abord `17.11`), `gosu` supprimé, scripts `db/init` intégrés, `USER postgres`. L'image démarre directement sans root : `gosu` ne servait qu'à quitter root au démarrage.
- Les deux images de départ sont figées par empreinte, surveillées par Dependabot et scannées par Trivy à chaque PR et chaque lundi. Le scan du lundi rapporte aussi l'état des images officielles.

**Condition de retour aux images officielles** :
- **Caddy** : dès qu'une release publiée embarque `golang.org/x/net` ≥ 0.62.0 et que Trivy ne signale plus de HIGH/CRITICAL sur l'image officielle. Suivi mensuel par un ticket dédié.
- **PostgreSQL** : on peut revenir à l'image officielle dès qu'elle ne remonte plus d'alerte. On peut aussi garder la version sans `gosu`, puisque le démarrage sans root est un gain en soi ; c'est à décider au moment du retour.

**Conséquences** : la construction du proxy est plus longue (compilation Go, environ 2 minutes en CI). Ces images ne sont plus exactement les images officielles : tout écart de comportement doit être couvert par les tests de bout en bout.

## Revérification du 9 novembre 2026 (migration vers PostgreSQL 18, #41)

La condition de retour à l'image officielle de PostgreSQL a été revérifiée avec Trivy, avec les options de la CI (`--severity HIGH,CRITICAL --ignore-unfixed`) :

| Image | Résultat |
|---|---|
| `postgres:18.6-alpine3.24` (officielle, `sha256:123b1799…`) | **refusée** : 26 failles (1 CRITICAL, CVE-2025-68121 ; 25 HIGH), toutes dans `usr/local/bin/gosu` (bibliothèque standard Go 1.24.6). Alpine et PostgreSQL : 0 |
| image maison sur `18.6`, `gosu` retiré | **acceptée** (0) |

L'image officielle embarque toujours `gosu` vulnérable : **on garde l'image maison**, reconstruite sur la 18. La condition de retour reste la même : revenir à l'officielle dès qu'elle passe Trivy, et la lancer alors sous l'utilisateur `postgres` (non root) par Compose.
