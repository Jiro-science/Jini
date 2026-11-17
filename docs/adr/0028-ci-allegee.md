# CI allégée : jobs rapides à chaque push, passage complet avant la fusion

Le 15 novembre 2026, le quota de minutes de GitHub Actions a été atteint. Chaque push sur une PR relançait toute la pile, construite trois fois (Playwright, ZAP, Trivy). Le porteur est passé à GitHub Pro et demande d'alléger la CI **sans retirer aucun contrôle**.

## Décision

Décision du porteur du 17 novembre 2026, mise en œuvre dans un seul workflow (`.github/workflows/ci.yml`, qui absorbe l'ancien `security.yml`) :

- **À chaque push** : les jobs rapides seulement (formatage, lint, typage, tests backend avec base et Mailpit, frontend, gitleaks, Bandit, Semgrep).
- **Filtres par chemin** (`.github/changes.sh`) :
  - documentation seule (`docs/`, fichiers Markdown) : aucun test ;
  - frontend seul : pas de tests backend, et inversement ;
  - un changement de la CI elle-même vérifie tout ;
  - **gitleaks tourne toujours**.
- **Job lourd « Pile complète »**, seulement sur une PR **prête à relire** (pas en brouillon), sur `main` et dans le scan du lundi. Il construit les images **une seule fois**, avec `docker/bake-action` et le cache des couches de GitHub, puis enchaîne :
  1. Trivy (images et configuration) ;
  2. la pile ;
  3. Playwright, puis ZAP sur cette même pile ;
  4. pip-audit et npm audit.
  Il ne démarre que si les jobs rapides sont verts.
- **Caches** : dépendances Python (`setup-uv`), npm (`setup-node`), couches Docker (cache `gha` par Dockerfile).
- **Annulation** du passage en cours quand un nouveau push arrive sur la même PR (jamais sur `main`).
- **Règle de fusion** : le job **« Passage complet »** échoue si la PR est en brouillon, si un contrôle a échoué ou a été annulé, ou si le job lourd n'a pas tourné alors que du code a changé. Il est le **seul contrôle exigé** par la protection de `main`, désormais possible sur GitHub Pro.

## Conséquences

- Façon de travailler : une PR est ouverte **en brouillon** pendant le développement. Les jobs rapides suffisent à chaque push ; on la marque « prête à relire » une fois terminée, ce qui lance le passage complet.
- Les noms des contrôles changent : la protection de branche exige « Passage complet » ; les anciens noms (« Bout en bout », « Images et configuration »…) ne sont plus exigés.
- `compose.ci.yaml` nomme chaque image construite : un nouveau service construit doit y être ajouté, sinon `up --no-build` échoue (le passage complet le signale aussitôt).
- ADR-0005 reste valable : le hook pre-push et l'interdiction de `gh pr merge` s'ajoutent à la protection de GitHub, ils ne la remplacent pas.
