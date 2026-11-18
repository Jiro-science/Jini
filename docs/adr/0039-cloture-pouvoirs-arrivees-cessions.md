# Clôture mensuelle, pouvoirs par décision, arrivées, départs et cessions libres

PR groupée (ADR-0033) : lot 3 (clôture, rapport mensuel, départ), lot 2a (#18 second temps) et capital.

## Décision

- **Clôture calendaire** (SPEC §4.5, D17) :
  - Le mois M est figé à la fin du mois M + `closing_lag_months`. C'est un réglage courant, à 1 par défaut, ce qui donne « fin du mois M+1 ».
  - Une recette d'un mois figé est refusée. Sa correction porte sur le premier mois ouvert, si bien que les totaux d'un mois figé ne bougent plus.
  - Une dépense approuvée après la clôture de son mois est rattachée au premier mois ouvert à la date de son approbation. Le budget du pôle reste calculé sur la date de la dépense.
- **Rapport mensuel** (SPEC §6.C), page `/rapport-mensuel` :
  - contenu : dépenses approuvées par mois de rattachement, recettes, catégories, douze mois en graphique ;
  - statut : « provisoire » tant que le mois est ouvert, « définitif » ensuite ;
  - lecteurs : les associés voient les totaux et les catégories. Les fondateurs, le Président et la finance voient aussi les pôles et les titres des décisions du mois ;
  - avis : le 1er du mois, un mail typé ne contient que le lien, une fois par mois.
  - Les objectifs viendront avec leur module.
- **Décisions qui nomment** (#18, second temps, ADR-0017) :
  - Une décision prévoit des nominations, des fins de fonction ou des qualités. À son effet, les fonctions et qualités en découlent, datées.
  - Les règles sont celles de `policies.decisions` :
    - le Président ou la finance inscrivent ;
    - la présidence est inscrite par un fondateur et confirmée par un autre fondateur ;
    - personne ne confirme sa propre inscription ni sa propre nomination ;
    - l'administrateur technique est toujours exclu.
- **Lever ou annuler par une décision** une valeur statutaire ou une distribution suspendue, comme un mouvement de capital (table `decision_effects`).
- **Nouvel actionnaire** :
  - La finance ou le Président l'invitent. Jini crée le compte Zitadel sans mot de passe, le profil et la ligne d'actionnaire, puis envoie l'invitation par un mail typé.
  - Aucun droit n'est donné : la qualité découle d'une décision ou des actions effectives (RG-02).
  - Une adresse déjà connue est refusée.
- **Départ d'un collaborateur** (#24) :
  - Le Président voit ce qu'il faut réattribuer : fonctions, qualités, engagements dont la personne est référente.
  - Les fonctions de direction prennent d'abord fin par une décision.
  - Jini désactive ensuite le compte dans Zitadel puis dans Jini. Les sessions tombent à la requête suivante. Tracé, avec authentification récente.
- **Cessions libres** (porteur, 18/11/2026 : « c'est cession libre ») :
  - Aucune décision n'est exigée par défaut.
  - Une décision effective n'est demandée que si un paramètre statutaire en vigueur le prévoit : agrément, inaliénabilité en cours, ou majorité d'agrément pour une cession à un tiers.
  - Si l'adhésion au pacte est exigée, l'acquéreur nouveau joint son adhésion.
  - Le cédant ne cède jamais plus que ses actions effectives.
- **Levée dans le formulaire de souscription** : sans prix saisi, le serveur copie le prix de la levée applicable à l'actionnaire (RG-07, RG-08).

## Limites

- La fin d'une qualité, par exemple un associé qui sort du capital, n'est pas encore prévue par la règle des décisions.
- Les biens et les partenariats viendront avec leurs modules dans la liste du départ.
- Le lien d'inscription libre d'un associé non listé (§3.4) reste à faire. Le ticket #19 garde sa durée de validité [À DÉFINIR].
