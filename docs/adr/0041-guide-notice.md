# Guide filtré, visite guidée et notice d'information

Ticket #23 (SPEC §4.9, §11.2, D47).

## Décision

- **Un seul guide**, écrit dans `jini/guide/content.py`. Chaque section est liée à une permission. Le serveur (`GET /api/guide`) ne renvoie que les sections des permissions réellement ouvertes à la session. Les rôles cumulés forment un seul ensemble de permissions, donc chaque section apparaît une fois.
- **Aide « ? »** : le titre de chaque page renvoie à `/guide#<section>`.
- **Visite guidée** : quatre étapes, les premières de `TOUR_ORDER` que la personne peut voir. Les étapes d'action passent d'abord (valider, payer), puis l'essentiel.
- **Notice d'information** : versionnée et marquée **provisoire**, car rédigée sans avocat (D47). Elle s'affiche à la connexion tant que la version en vigueur n'est pas lue. « J'ai lu » ajoute une ligne en ajout seul (`notice_acknowledgements`, une par personne et par version), auditée. Une nouvelle version la fait relire à tout le monde.

## À valider par le porteur

- La notice désigne le Président comme contact pour l'accès et la rectification.
- Le texte doit être relu avant la première mise en service (SPEC §11.2).
