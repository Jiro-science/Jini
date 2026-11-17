# Dépenses : seuil de double validation et rappels de justificatif manquant

La SPEC (§5.3, §6.C, §7.2) laissait deux réglages « à définir » : le seuil au-dessus duquel une dépense exige une seconde validation, et les délais des rappels de justificatif manquant (« alerte à l'auteur après quelques jours, puis au valideur »).

## Décision

Décision du porteur du 17 novembre 2026 :

- **Seuil de double validation : 1 000 000 XAF.** Une dépense **au-dessus** de ce montant (en XAF, après conversion d'un montant en EUR au taux fixe) exige la seconde validation du circuit §5.3. À 1 000 000 XAF ou moins, la première validation suffit.
- **Rappels de justificatif manquant** (proposés par Claude à la demande du porteur, « quelque chose de cohérent ») :
  - **J+3** après la saisie, sans aucun justificatif : un rappel à l'auteur ;
  - **J+7** : un rappel à l'auteur et une alerte au valideur attendu ; si la dépense est déjà approuvée, à la finance (qui paie et rapproche) ; si elle est bloquée, au Président et à la finance ;
  - **un seul mail par étape**, jamais répété ; aucun rappel pour une dépense refusée, ni dès qu'un justificatif est joint ;
  - vérification chaque jour à 7 h UTC (8 h à Libreville) par le worker ;
  - mails sans donnée (modèle typé, lien vers Jini), comme les autres notifications (ADR-0008).
- L'auteur peut **joindre un justificatif après la saisie** (ajout seul, ses propres fichiers).

## Conséquences

- Réglages `JINI_EXPENSE_DOUBLE_VALIDATION_XAF` (1000000), `JINI_EXPENSE_RECEIPT_AUTHOR_DAYS` (3) et `JINI_EXPENSE_RECEIPT_VALIDATOR_DAYS` (7). Ce sont des réglages courants : à terme, le Président les modifie avec un « pourquoi », audité et ancré (RG-18). D'ici là, ils se changent par configuration.
- Table `expense_reminders` en ajout seul : une ligne par étape envoyée.
- Le rappel n'empêche jamais une validation : un valideur décide en connaissance de cause, puisque la liste affiche « justificatif manquant ».
- SPEC §7.2 mise à jour.
