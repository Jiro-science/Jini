# Exception Trivy datée pour l'image Zitadel (CVE-2026-78661)

Trivy (#7) bloque l'image de Zitadel v4.20.2 : son binaire embarque `golang.org/x/net` v0.61.0, touché par la CVE-2026-78661 (HIGH, déni de service par du HTML piégé), corrigée en v0.62.0. C'est la même faille que pour Caddy (ADR-0006).

Constat au 9 novembre 2026 :
- v4.20.2 est la dernière version de Zitadel, et sa branche principale est encore en v0.61.0 : aucune version corrigée à court terme.
- `govulncheck` (mode binaire) confirme que les fonctions touchées (`html.Parse`, `html.Render`) sont présentes dans le binaire.

Pour Caddy, on avait recompilé le binaire. Ici, ce serait lourd et fragile à chaque mise à jour : la console Angular et le binaire Go seraient à reconstruire.

Le porteur a choisi le 9 novembre 2026 une **exception datée et suivie** (complète ADR-0006 et ADR-0007) :
- Le fichier `.trivy/zitadel.yaml` ignore **cette seule CVE**, **dans ce seul binaire** (`app/zitadel`). Il n'est passé (`--ignorefile`) **qu'à l'image `jini-zitadel`**, dans les workflows « Sécurité » et « Images ». Toutes les autres failles et toutes les autres images restent bloquantes.
- **Expiration au 9 décembre 2026** (`expired_at`) : passé cette date, la CI échoue de nouveau et la décision doit être revue.
- Un **ticket de suivi mensuel** (#50) vérifie si une version de Zitadel corrigée est publiée. Dès qu'elle l'est : on monte de version, on retire l'exception et on note dans cet ADR qu'elle est levée.
- **Risque accepté** : un déni de service de Zitadel, donc de la connexion à Jini. Il n'y a ni fuite ni altération de données. Aucune mise en service réelle n'est prévue avant le lot 2, et l'audit de sécurité par agent (ADR-0004) précède toute mise en service.

**Conséquences** : si la faille n'est toujours pas corrigée avant la première mise en service réelle, l'exception est réexaminée dans l'audit. La recompilation reste alors l'option de repli.

## Suite : exception levée le 20 décembre 2026

L'exception a expiré le 9 décembre et le porteur n'a pas souhaité la renouveler. Zitadel n'a toujours pas repris les correctifs (v4.22.1 embarque encore `x/net` v0.61.0). On applique donc le repli prévu : `zitadel/Dockerfile` recompile la v4.20.5, à code égal, avec les commandes du projet, Go 1.26.12, `x/net` v0.64.0 et `compress` v1.20.2. `.trivy/zitadel.yaml` est supprimé : plus aucune image n'a d'exception. La première construction est plus longue, les suivantes viennent du cache. Le suivi mensuel (#50) sert désormais à savoir quand revenir au programme officiel.

**Poste local** (20 décembre 2026) : la recompilation a échoué sur l'ordinateur du porteur, très probablement faute de mémoire. `JINI_ZITADEL_PROGRAM` choisit donc le programme : `officiel` dans `.env.example` (poste local, accessible depuis ce poste seulement, données fictives), `corrige` par défaut ailleurs. La CI impose `corrige` dans `compose.ci.yaml`, et Trivy échouerait sinon ; les images d'un serveur sont construites sans cette variable. La recompilation se fait aussi une étape à la fois.

## Suite : Zitadel 4.23.1 (22 décembre 2026)

- **Montée de la v4.20.5 à la v4.23.1**, image officielle, programme recompilé et page de connexion **ensemble** (remplace les PR Dependabot #155 et #156). La PR #155 ne changeait que l'image officielle : la CI aurait continué à recompiler le code de la v4.20.5, et restait verte. À chaque montée, changer dans `zitadel/Dockerfile` l'image officielle, le commit et les deux valeurs de version.
- La v4.23.0 corrige quatre failles de Zitadel, dont une élevée (GHSA-g7q4-vwjg-vxcq) et deux sur le changement de mot de passe (GHSA-mprv-mpwx-9prc, GHSA-4m83-xhx8-mmqq).
- La v4.23.1 embarque encore `golang.org/x/net` v0.61.0 et `compress` v1.19.1 : **la recompilation reste nécessaire**, avec les mêmes versions corrigées. Le suivi mensuel (#50) continue.
