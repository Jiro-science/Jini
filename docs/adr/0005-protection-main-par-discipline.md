# Protection de main par discipline et garde-fous locaux sur l'offre GitHub gratuite

Sur l'offre GitHub gratuite, la protection de branche et les rulesets sont indisponibles pour un dépôt privé (l'API répond « Upgrade to GitHub Pro »). Le porteur choisit de rester sur l'offre gratuite : `main` est donc protégée **par discipline** jusqu'à la création de l'organisation GitHub de l'entreprise (D16) ou un passage à une offre payante, date à laquelle la protection de branche (PR obligatoire, CI verte obligatoire, pas de push forcé) est réactivée. D'ici là, trois garde-fous gratuits complètent la discipline (complète D6 et la SPEC §14.2) :

1. un **hook pre-push** (via pre-commit, installé par `pre-commit install`) qui refuse tout push vers `main` ;
2. des **règles d'interdiction dans les paramètres Claude Code du projet** : l'agent ne peut ni pousser vers `main`, ni pousser en force, ni fusionner une PR (`gh pr merge`) ;
3. **seul le porteur fusionne**, après avoir vérifié que la CI est verte.

**Conséquences** : ces garde-fous sont locaux. Un push direct depuis l'interface web de GitHub ou depuis un poste sans hooks installés reste techniquement possible ; la discipline et la relecture de l'historique de `main` couvrent ce risque résiduel.

## Complément du 17 novembre 2026 : protection de `main` par GitHub

Le porteur est passé à **GitHub Pro**. Sur sa décision, la protection de branche est activée sur `main` (ADR-0028) :

- **PR obligatoire** (aucune approbation exigée : le porteur relit seul, et GitHub ne permet pas d'approuver sa propre PR) ;
- contrôle **« Passage complet »** exigé : jobs rapides et job lourd verts, PR sortie du brouillon ;
- **branche à jour** avec `main` avant la fusion ;
- **aucun push direct, aucun push forcé**, aucune suppression de `main` ;
- règle appliquée **aussi aux administrateurs**.

Les trois garde-fous ci-dessus **restent en place en plus** : le hook pre-push, les interdictions des paramètres Claude Code (push vers `main`, push forcé, `gh pr merge`) et la fusion par le seul porteur. Le risque résiduel décrit plus haut (push depuis l'interface web ou un poste sans hooks) est désormais couvert par GitHub.

Vérifier la configuration : `gh api repos/Jiro-science/Jini/branches/main/protection`.

## Complément du 17 novembre 2026 : fusion par Claude pendant le développement en autonomie

Le porteur délègue le développement en autonomie (journal : issue #83) jusqu'à ce qu'il écrive « plus de PR ». Pendant cette période, sur sa décision :

- **Claude fusionne lui-même une PR**, seulement si sa revue est faite et si « Passage complet » est vert. La protection de `main` l'impose de toute façon : PR obligatoire, branche à jour, contrôle exigé.
- Seule l'interdiction de `gh pr merge` est levée dans les paramètres Claude Code du projet. **Le push vers `main`, le push forcé et les ajouts globaux restent interdits**, et le hook pre-push reste en place.
- Chaque fusion est notée dans l'issue #83.
- À la fin de l'autonomie (« plus de PR »), la règle « seul le porteur fusionne » et l'interdiction de `gh pr merge` sont rétablies.
