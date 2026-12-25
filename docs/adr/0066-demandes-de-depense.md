# ADR-0066 : demandes de dépense, avances de frais et bénéficiaires extérieurs

- Statut : accepté (porteur, 25 décembre 2026, ticket #249 et son commentaire)
- Complète : ADR-0031, ADR-0034, ADR-0038, ADR-0040, ADR-0046, ADR-0055, ADR-0062

## Contexte

Jini ne connaissait que la dépense **déjà faite**. Personne ne pouvait demander un accord avant
d'acheter, recevoir l'argent avant une mission, ou suivre un acompte puis un solde. Tous les
employés ne peuvent pas avancer l'argent de l'entreprise.

## Décision

1. **Un seul parcours** : demande, accord, réservation, paiement(s), justificatifs, clôture. La
   demande est une table à part (`expense_requests`), avec ses événements en ajout seul, chaînés avec
   ceux des dépenses. Son statut se **calcule** ; il n'est jamais écrit.
2. **Un versement est une dépense liée** à sa demande, déjà accordée avec elle : rapport mensuel,
   export et rapprochement ne changent pas. Tant qu'il n'est pas versé, le montant est « engagé »
   au budget ; ensuite il est « dépensé ». Il ne compte donc jamais deux fois.
3. **Même circuit qu'une dépense** (§5.3). Le Président valide en plus au-dessus du seuil **ou** quand
   le budget du mois est dépassé, demande comme dépense déjà payée (RG-61).
4. **Plafond** : montant accordé, plus la marge réglable. Au-delà, un **surplus** est une demande
   liée, jugée sur le **total**. Les paiements simultanés passent un par un (verrou sur la demande).
5. **Bénéficiaires extérieurs** : table dédiée, coordonnées lisibles par la seule finance, vérifiées
   par une autre personne que celle qui les a saisies, avant le premier paiement et à chaque
   changement. Le changement exige une authentification récente et prévient finance et Président.
6. **« Avance de frais »** n'est pas l'avance sur salaire (§6.J) : aucune retenue automatique.

7. **Deux questions qu'on ne peut pas manquer** (porteur, 25/12/2026, après essai sur téléphone) :
   « J'ai déjà payé » ou « Demander une dépense » occupe seul le premier écran ; « un bien qui reste »
   ou « une dépense courante » est obligatoire, sans réponse proposée. Une fois l'achat clôturé,
   « L'ajouter au patrimoine » compte parmi ce qui attend la personne.

## Choix faits sans le porteur, à confirmer

- Le dépassement du budget est **figé à la saisie** et compte les demandes encore en attente : le
  circuit d'une demande ne change pas pendant qu'on la valide.
- Une personne en conflit d'intérêts, ou le collègue à qui l'argent est destiné, ne valide **ni ne
  paie**.
- Le seuil se compare au **total** d'un partage entre pôles ou d'un surplus : découper une demande ne
  l'évite pas. Un seul surplus à la fois.
- Un reste d'avance rendu est enregistré par la finance, sans décision du Président ; jamais par la
  personne qui le rend.
- L'expiration ne tombe jamais avant la date souhaitée ; on prolonge dans la dernière semaine, ou
  après l'expiration.
- La finance peut clôturer une avance alors qu'il manque de l'argent à l'employé, avec un pourquoi.
- La finance voit dans « À faire pour moi » toute demande accordée qui attend son paiement : dès
  l'accord, une semaine avant chaque versement d'un échéancier, jamais pour un remboursement (il
  attend l'achat).
- Un échéancier ne se combine ni avec un partage entre pôles, ni avec un abonnement.
- « Poste budgété » du ticket : la phase d'un programme, seul poste que Jini connaisse aujourd'hui.
- La trésorerie prévisionnelle, reportée (#168), comptera l'engagé quand elle existera.

## Conséquences

- Migration 0062, additive : le code précédent fonctionne avec elle.
- Le seuil réglé par le Président est désormais lu aussi par « À faire pour moi » et les budgets, qui
  prenaient à tort la valeur de départ.
- La démonstration contient une demande par cas de figure (`jini/demo/requests.py`), ajoutée aussi à
  une démonstration déjà remplie.
