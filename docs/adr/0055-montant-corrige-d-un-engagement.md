# ADR-0055 : montant corrigé d'un engagement récurrent

- Statut : accepté par le porteur (23 décembre 2026, ticket #213)
- Complète : ADR-0036, SPEC §6.D et RG-15

## Contexte

Deux montants pouvaient avoir la même date de début, par exemple pour corriger une erreur de saisie.
RG-15 ne disait pas lequel compte, et Jini gardait en pratique l'ancien, sans prévenir.

## Décisions du porteur

- **Le dernier enregistré gagne.** La correction est une écriture liée ; l'ancien montant reste dans
  l'historique avec son pourquoi.
- À la saisie, Jini affiche « Ce montant remplace X XAF à partir du … » ; le pourquoi est obligatoire.
- Les dépenses déjà créées avec l'ancien montant **ne sont pas modifiées**. Jini les signale à la
  finance, qui les corrige par le circuit habituel : correction liée, ou refus si la dépense est
  encore à valider.

## Choix de mise en œuvre

- La règle est dans `policies/commitments.py`. L'heure d'un nouveau montant est prise sous le verrou de
  l'engagement, toujours après la précédente : « le dernier » a un sens même au même instant.
- Le signalement est **calculé à la lecture**, sans table : une dépense dont le montant diffère du
  montant en vigueur à son échéance, ni refusée ni annulée. Il disparaît donc seul une fois réglé.
- Il apparaît dans « À faire pour moi » de la finance (du Président sans finance), dans la fiche de
  l'engagement pour qui la gère, et par un mail sans montant aux autres membres de la finance.

## Reste ouvert

Une dépense **déjà payée** au mauvais montant est montrée dans la fiche, sans tâche : Jini n'a pas
encore d'écriture de correction pour une dépense payée. À décider par le porteur.
