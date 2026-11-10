# Pas de délai d'opposition pour l'attribution des pouvoirs et des qualités

La SPEC (§5.4) et D33 prévoyaient, après la validation d'une attribution de pouvoir ou de qualité (dont la nomination du Président et la fin d'une fonction), un délai d'opposition des fondateurs avant l'effet.

Le porteur a décidé le 10 novembre 2026 de **supprimer ce délai** (modifie D33 et la SPEC §5.4). Ces décisions sont votées **hors de Jini** : nomination du Président, attribution des pouvoirs. Le recrutement du personnel se fait aussi hors de Jini (D33). Jini enregistre ces décisions :
- l'administrateur technique propose l'attribution avec la décision liée ;
- le Président valide, ou la finance pour la présidence ;
- l'attribution **prend effet dès la validation**.

Ce qui ne change pas :
- décision liée obligatoire ;
- validation par une autre personne que l'auteur (§5.1) ;
- l'administrateur technique ne s'attribue jamais une fonction métier ni un pouvoir de validation, et ne valide jamais ;
- trace dans le journal d'audit chaîné et ancrage immédiat ;
- blocage et alerte si personne n'est éligible.

Le délai d'opposition reste en place là où la SPEC l'exige : **mouvements de capital (§5.2, D29)** et **paramètres statutaires (§5.5, D37)**.

**Conséquences** :
- Le circuit §5.4 n'a plus besoin du worker pour prendre effet. Le ticket #18 n'a plus de critère « délai d'opposition ».
- Le filet contre un enregistrement qui ne correspondrait pas au vote réel repose sur la trace chaînée et ancrée. Les fondateurs peuvent la consulter, et le rapport mensuel la montrera.
