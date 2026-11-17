# CI : pas de second passage complet après la fusion, images à la demande

Complète ADR-0028. Le 17 novembre 2026, 90 % du quota mensuel de GitHub Actions (3 000 minutes, GitHub Pro) était consommé. Le compteur couvre tout le cycle de facturation : le passage à Pro relève le plafond sans remettre le compteur à zéro. Sur les 778 minutes consommées après la mise en place d'ADR-0028, environ 320 venaient des 16 fusions du jour : chaque fusion relançait sur `main` la pile complète (environ 9 minutes), les jobs rapides et le workflow « Images » (environ 5 minutes), sur un contenu déjà vérifié.

## Décision

Décision du porteur du 17 novembre 2026 :

- **Push sur `main` (fusion)** : gitleaks seulement. Le contenu fusionné est celui qu'a vérifié le passage complet de la PR : la protection de `main` exige ce passage et une branche à jour avec `main`. Une PR qui suit la fusion d'une autre doit donc intégrer `main` et repasser son passage complet.
- **Workflow « Images »** : lancement manuel seulement (`workflow_dispatch`) tant qu'aucun serveur n'est en service (ADR-0021). Les images restent construites et passées à Trivy dans la pile complète de chaque PR. Avec le VPS, remettre le déclenchement à la fusion sur `main`.
- **Inchangé** : jobs rapides à chaque push (tests backend avec base, typage, lint, frontend, gitleaks, Bandit, Semgrep) ; passage complet avant chaque fusion (Playwright, ZAP, Trivy, audits de dépendances) ; scan complet du lundi sur `main`, avec ticket d'alerte en cas d'échec.
- **Façon de travailler** : des PR moins nombreuses et plus complètes. Chaque PR coûte au moins un passage complet (environ 15 minutes en comptant l'arrondi à la minute de chaque job).

## Conséquences

- Une fusion coûte environ 1 minute sur `main` au lieu d'environ 20.
- Une régression qui n'apparaîtrait que sur `main` sans être visible dans la PR à jour (dépendance externe disparue, par exemple) est détectée au plus tard au scan du lundi.
- Le déploiement (`deploy.yml`, déclenché par « Images ») ne part plus de lui-même ; il reste désactivé jusqu'au VPS (ADR-0021).
