# Paiement des dépenses et moyen de remboursement (RIB ou mobile money)

La SPEC (§6.C) prévoyait « paiement par la finance » et « remboursement sur le RIB de l'employé, visible par la finance seule », sans dire qui saisit le RIB ni comment le paiement s'inscrit.

## Décision

Décisions du porteur du 17 novembre 2026, avec les choix prudents de l'agent signalés comme tels :

- **Moyen de remboursement saisi par l'employé lui-même** (porteur) : **virement sur RIB** (23 caractères de la zone CEMAC) ou **mobile money**, Airtel Money ou Moov Money, avec un numéro gabonais (porteur).
- Protections (choix prudent) :
  - modification avec authentification récente ;
  - mail à l'employé et à toute la finance, sans aucun numéro : une session détournée qui changerait le RIB se voit aussitôt ;
  - ajout seul : chaque changement ajoute une ligne, la dernière fait foi ;
  - l'employé n'en revoit que les 4 derniers caractères ;
  - la finance le voit en entier, seulement pour une note de frais avancée par un employé et jamais pour la sienne ; chaque consultation est inscrite au journal d'audit, sans le numéro.
- **Paiement** (choix prudent, même principe que les circuits) :
  - la finance marque payée (date, référence facultative du virement) ou annule (motif obligatoire) une dépense approuvée ;
  - personne ne règle sa propre dépense ;
  - aucun membre de la finance éligible → blocage et alerte au Président et à la finance ;
  - paiement et annulation sont définitifs (ajout seul), une erreur se corrige par une écriture liée ;
  - action sensible : authentification récente.
- Statut `overdue` : seulement pour une dépense qui porte une échéance (dépenses à venir).

## Conséquences

- Tables `expense_payments` et `payout_methods` (migrations 0018 et 0019), en ajout seul.
- Le moyen de remboursement est conservé pendant la durée d'emploi, puis purgé par un rôle dédié (registre des traitements).
- La clé du RIB n'est pas recalculée : seul le format est vérifié. La finance contrôle le RIB au premier virement.
