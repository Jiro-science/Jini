# Registre du capital : statut calculé, effet constaté par le worker, chaîne « capital »

Ticket #84 (SPEC §5.2, §6.B, RG-04 à RG-07, RG-11, RG-22, RG-32 à RG-34). Choix techniques, sans décision du porteur requise.

## Décision

- **Ajout seul** : actionnaires, mouvements, justificatifs liés et événements du circuit ne se modifient ni ne se suppriment (le rôle applicatif n'a ni UPDATE ni DELETE). Une erreur se corrige par un mouvement `correction` lié, avec son pourquoi.
- **Statut calculé** à partir des événements (validé, refusé, opposé, effectif), jamais stocké (§5.1). La règle est dans `jini.policies.capital`, testée par tableaux de cas.
- **Éligibilité** :
  - propose : une personne de la finance non partie, sinon le Président non partie (D30) ;
  - valide : un Président ni auteur ni partie, sinon une autre personne de la finance ;
  - personne d'éligible : le mouvement est enregistré mais **bloqué**, et les fondateurs reçoivent une alerte (mail typé sans donnée).
- **Effet** : constaté chaque heure par le worker, une fois le délai d'opposition écoulé sans suspension (`capital_objection_days`, 7 jours par défaut, réglable). La répartition (RG-06) ne compte que les mouvements effectifs.
- **Intégrité** : chaque proposition, validation, refus, opposition et effet entre dans la chaîne d'audit **« capital »**. La validation et l'effet demandent un ancrage immédiat (RG-32).
- **Concurrence** : verrou consultatif PostgreSQL par mouvement. `SELECT … FOR UPDATE` est impossible sans droit UPDATE.
- **Montants** : `Decimal` ; le montant d'origine est conservé, le montant en XAF est arrondi au franc ; l'EUR est converti au taux fixe de 655,957 (RG-33).
- **Visibilité** (§3.2) : fondateurs, Président et finance voient le registre en détail. L'associé extérieur voit la répartition, et seulement le détail de ses propres lignes et mouvements.

## Conséquences

- Une opposition suspend le mouvement jusqu'à une décision du registre (#17), qui le lèvera ou l'annulera. Une levée ouvre un nouveau délai de 3 jours, réglable à part, avec une nouvelle notification des fondateurs ([ADR-0057](0057-regles-du-24-decembre.md)).
- RG-02 (droits d'une qualité seulement avec au moins une action effective) n'est pas encore branchée : question en attente du porteur (#83).
- Import Excel, vérification de sa ligne par l'associé et signalements suivent dans des tickets distincts.
