# ADR-0057 : nouveau délai après une levée, catégorie d'une correction, limites de dates

- Statut : accepté par le porteur (24 décembre 2026)
- Complète : D29, ADR-0029, SPEC §5.2, RG-45

## Contexte

Trois points restaient ouverts après les essais sur la démo en ligne :

- après la levée d'une opposition, le délai comptait toujours depuis la validation : un mouvement
  levé tard devenait effectif aussitôt, sans que personne puisse vérifier la levée ;
- une correction de recette pouvait changer de catégorie, et rendre une catégorie négative ;
- la paie et les biens acceptaient des dates d'avant l'entreprise.

## Décisions du porteur

- **Opposition levée** : un nouveau délai de **3 jours** court à partir de la levée. Il se règle à part
  du délai principal de 7 jours. Tous les fondateurs sont notifiés de nouveau, et une nouvelle
  opposition motivée reste possible pendant ce délai. Raison : la levée est inscrite par le Président,
  qui a aussi validé le mouvement ; les autres fondateurs doivent pouvoir vérifier la décision. Le
  délai d'opposition est un garde-fou de Jini (D29), pas une règle des statuts.
- **Correction d'une recette** (RG-48) : elle garde la catégorie d'origine. Si la catégorie était
  fausse, on annule toute la recette par une correction jusqu'à zéro, puis on la ressaisit.
- **Paie** (RG-49) : le mois choisi va de janvier 2025 (création de TaxiPay) à douze mois d'avance.
- **Biens** (RG-49) : la date d'achat va du 1er janvier 2025 au jour même. Un bien apporté par un associé
  entre dans l'entreprise à la date de l'apport : même limite.

## Choix de mise en œuvre

- `policies/capital.py` reçoit les deux délais ensemble (`ObjectionPeriod`). La même règle sert aux
  paramètres statutaires et aux dividendes, qui suivent le circuit 5.2.
- Le nouveau délai **ne raccourcit jamais le premier** : la fin retenue est la plus tardive des deux.
  Une opposition levée au 2e jour laisse courir les 7 jours de départ.
- Le nouveau délai est un réglage courant du Président (`capital_lift_objection_days`, 1 à 60 jours,
  3 par défaut), avec pourquoi et trace, comme les autres. Un changement vaut aussi pour les
  délais en cours, comme pour le délai principal (ADR-0038).
- La notification part une fois la levée enregistrée, donc après la confirmation du Président quand
  la finance a inscrit la décision.
- La catégorie comparée est celle de la recette d'origine, même pour la correction d'une correction.
- Les écritures déjà faites ne changent pas.
