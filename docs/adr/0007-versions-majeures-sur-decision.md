# Versions majeures sur décision, failles signalées pour toutes les versions

Dependabot proposait des montées de version majeure (Python 3.13 → 3.15, Node 22 → 26, PostgreSQL 17 → 18) comme de simples mises à jour. Or une version majeure peut casser le code, les dépendances ou les données : PostgreSQL 18 ne lit pas les fichiers de données de la version 17 sans migration. Dependabot ne propose donc automatiquement que les mises à jour **mineures et correctives**. Chaque version majeure devient un ticket `upgrade-majeur`, avec ce qui change, les risques, l'effort et, pour PostgreSQL, un plan de migration des données (sauvegarde, `pg_upgrade` ou export/import, test de restauration). Le porteur décide (complète D50 et ADR-0004).

Les failles restent signalées **pour toutes les versions, majeures comprises**, par deux voies indépendantes de cette règle :
- les **alertes Dependabot**, activées sur le dépôt. Selon GitHub, elles n'ont aucune interaction avec `dependabot.yml` ;
- le **scan « Sécurité » du lundi** (pip-audit, npm audit, Trivy), qui échoue sur toute faille HIGH/CRITICAL corrigeable, quelle que soit la version qui la corrige, et crée alors un ticket `securite`.

**Conséquences** : la documentation de GitHub ne dit pas clairement si la règle `ignore` empêche aussi les PR de sécurité automatiques quand le correctif n'existe que dans une version majeure. Ce cas est couvert par les deux voies ci-dessus : la faille arrive au porteur, et la montée de version passe alors par un ticket `upgrade-majeur` prioritaire.
