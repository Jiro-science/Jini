# Circuits réglables, public des documents, adresse de la notice

## Contexte

Réponses du porteur du 18 novembre 2026 :

- notice d'information : « adresse dédiée » pour les droits d'accès et de rectification ;
- coffre-fort : « les personnes appropriées » ;
- « je veux qu'il y ait beaucoup plus de choses paramétrables parce que ça peut évoluer, et ça ne doit pas non plus être long ou chiant ; c'est plus sur certains trucs : le mode de validation, combien de personnes ».

## Décision

- **Circuits réglables** (`policies/circuits.py`) :
  - un circuit est une suite d'étapes, de 1 à 4 ;
  - chaque étape donne les rôles qui valident, par ordre de recours (le premier rôle qui a quelqu'un d'éligible valide), et le nombre de personnes différentes, de 1 à 3 ;
  - une étape peut ne s'appliquer qu'au-dessus du seuil.
- **Circuits concernés** : les dépenses (§5.3) et les mouvements de capital (§5.2). Les paramètres statutaires et les dividendes passent par le circuit du capital.
- **Valeurs par défaut** : exactement les circuits de la SPEC. Les tableaux de cas existants passent sans changement, et rien n'est à régler pour démarrer.
- **Capital** : tant que toutes les validations exigées ne sont pas réunies, chacune est un **visa** (`endorsed`). La dernière valide le mouvement et ouvre le délai d'opposition.
- **Réglage du circuit** : par le Président seul, avec un pourquoi et une authentification récente. Le réglage est en ajout seul (`circuit_rule_changes`), audité et ancré immédiatement. Un réglage illisible ne s'applique jamais : le circuit de la SPEC reste en vigueur.
- **Garde-fous non réglables** :
  - personne ne valide sa propre opération, ni deux fois ;
  - personne d'éligible → blocage et alerte ;
  - authentification récente pour valider.
- **Permissions de route** : les fondateurs et le directeur général reçoivent la permission de route « valider » (dépenses ; capital pour les fondateurs). La règle de `policies` ne les laisse valider que si le circuit en vigueur les mobilise ; par défaut, elle ne les mobilise pas. Le directeur général n'entre pas dans le circuit du capital : ses droits sont à préciser avec les nouveaux statuts (§15).
- **Coffre-fort** (remplace les niveaux de l'ADR-0042) :
  - le public de chaque document mélange des rôles, des pôles et des personnes précises ;
  - il est pré-rempli selon la catégorie ;
  - les fondateurs voient tout, et la personne qui a ajouté un document le voit aussi ;
  - une pièce d'identité reste aux fondateurs ;
  - les documents déjà rangés gardent leur niveau.
- **Notice** : réglage `privacy_contact_email`, saisi par le Président. Tant qu'il est vide, la notice indique « adresse à définir ». La version de la notice passe à `2026-11-18.2`, donc chacun la relit.

## Hors réglage

Le registre des décisions (§5.4, ADR-0017) garde son circuit : il découle des statuts et de la nomination des pouvoirs. Il est à reprendre avec les nouveaux statuts si le porteur le souhaite.
