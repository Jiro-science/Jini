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

## Dépense déjà payée

Décidé par le porteur le 23 décembre 2026, selon le circuit déjà écrit en SPEC §5.3.

- **La finance propose** le montant exact et son pourquoi, **le Président valide** ou refuse avec un
  motif. L'auteur de la dépense n'agit jamais ; personne d'éligible → blocage et alerte.
- La dépense et son paiement ne changent pas. Une écriture liée (`expense_corrections`) porte la
  différence, une autre (`expense_correction_decisions`) la décision ; les deux sont en ajout seul
  et inscrites dans la chaîne « validations ». Une correction à la fois.
- Seule une correction **validée** compte : dans la fiche, le budget du pôle, les totaux des associés
  et le rapport mensuel. Mois clos : elle compte dans le premier mois ouvert.
- Le signalement d'un engagement quitte la liste de la finance dès que la correction est proposée,
  et disparaît une fois validée.
- Jini n'enregistre pas le versement ou le remboursement de la différence : le pourquoi le dit
  (choix prudent, la trésorerie #168 étant reportée).
- Un bien déjà inscrit au patrimoine à partir de cette dépense garde sa valeur d'achat : la
  correction ne la change pas. À revoir avec le porteur si le cas se présente.
