# Paramètres statutaires, dividendes et export chiffré du registre

Fin du lot 2 (capital), PR groupée (ADR-0033).

## Décision

Décisions du porteur du 18 novembre 2026 :

- **Paramètres statutaires** : « tu prends tout en compte et c'est nous qui allons définir les paramètres ».
  - Le catalogue reprend toute la SPEC §7.1, sauf la liste des fondateurs, qui découle des décisions (§5.4).
  - Aucune valeur n'est imposée par le code. La valeur provisoire de la SPEC n'est qu'une suggestion affichée à la saisie.
  - Une valeur suit le circuit 5.5 : elle est liée à une décision effective, proposée par la finance (recours : le Président) et validée par le Président (jamais l'auteur). Les fondateurs peuvent s'y opposer pendant le délai. Elle est ancrée à la validation et à l'effet.
  - La valeur en vigueur est la dernière valeur effective. Tant qu'un paramètre n'a pas de valeur, le mécanisme qui en dépend reste bloqué.
- **Dividendes, sans conception figée** : « c'est calculé en fonction des actions, ça ne doit pas être une conception figée ».
  - Trois paramètres statutaires gouvernent la distribution : le taux de la réserve légale (% du bénéfice), son plafond (% du capital social) et la règle de répartition.
  - Deux règles sont prévues au départ : au prorata des actions (par défaut dans la SPEC) et au prorata du capital libéré. Une autre règle s'ajoute dans `policies.dividends`, sans toucher aux données.
  - La dotation et le montant distribué sont ceux votés en assemblée. Jini vérifie :
    - que la dotation atteint le minimum légal (taux × bénéfice, dans la limite du plafond) et ne dépasse pas le plafond ;
    - que le montant ne dépasse pas le distribuable (bénéfice + report − dotation).
  - Les parts se calculent d'après les mouvements effectifs datés au plus tard du jour de la décision. La date du mouvement fait foi, pas celle de sa saisie dans Jini.
  - Une part qui ne tombe pas juste au franc près bloque la distribution. Jamais d'arrondi : la même règle que pour l'import (porteur, 17/11/2026). Jini propose le montant exact le plus proche sans dépasser le vote.
  - Même circuit que le capital (§5.2) : la finance propose, le Président valide, les fondateurs peuvent s'opposer. Les taux et la règle appliqués sont copiés dans la distribution et ne sont jamais recalculés.
  - Un associé ne voit que les distributions effectives et sa propre part.
- **Droits de vote** : hors du cœur de Jini, à reprendre avec les nouveaux statuts. Rien n'est construit.
- **Engagements** : le délai de 15 jours avant l'échéance est validé (« 15 jours c'est pas mal »).
- **Interface** : moderne, sobre, blanche, avec une couleur primaire. Une barre de navigation commune aux pages.

**Export Excel du registre** (SPEC §6.B) :
- Il est réservé aux fondateurs (`capital.export`) et exige une authentification récente.
- Le fichier est protégé par un vrai chiffrement Excel (ECMA-376, « agile »), avec un mot de passe d'au moins 12 caractères. Le fondateur le choisit à l'export. Jini ne le stocke, ne le journalise et ne le renvoie jamais.
- Le fichier contient son auteur et sa date. L'export est audité dans la chaîne « capital » et ancré immédiatement.
- Le fichier est téléchargé sans cache, jamais envoyé par mail.
- Les textes sont écrits comme du texte, jamais interprétés comme des formules.

## Dépendance

`msoffcrypto-tool` (6.1, licence MIT, maintenue, sans service externe) chiffre le classeur. Écrire ce chiffrement nous-mêmes reviendrait à fabriquer de la cryptographie, ce que CLAUDE.md interdit. La bibliothèque s'appuie sur `cryptography`, déjà présente, et ajoute `olefile`.

## Limites et points ouverts

- Une proposition suspendue par une opposition reste suspendue. Une nouvelle proposition peut la remplacer. La levée par une décision du registre, comme pour les mouvements, reste à brancher.
- Les mécanismes qui liront les autres paramètres viennent avec leurs modules : cessions, préemption, consultations et élection (lots 4 et 5). Le délai d'opposition reste pour l'instant le réglage `capital_objection_days`.
- La réserve légale constituée avant Jini est saisie à la distribution, pré-remplie avec les dotations enregistrées dans Jini.
- La qualification comptable de la réserve, du report et du distribuable est à confirmer avec le comptable.
- Le paiement des dividendes n'est pas suivi dans ce lot.
