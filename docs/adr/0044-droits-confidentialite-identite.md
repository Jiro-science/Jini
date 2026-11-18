# Droits des rôles, confidentialité, objectifs, identité TaxiPay

## Contexte

Décisions et demandes du porteur, le 18 novembre 2026 :

- « les infos personnelles doivent le rester ; certaines sont sensibles et ne doivent pas être vues par n'importe qui ; des infos ne concernent que certaines personnes » ;
- « les documents sensibles à l'entreprise ne doivent pas être accessibles à tout le monde » ;
- capital : garder les noms et le nombre d'actions visibles des associés ; dépenses : les fondateurs gardent le détail complet ;
- objectifs : « l'objectif global, c'est bon que tout le monde le voie ; dans les détails, non » ; pas d'objectifs par pôle pour l'instant ;
- graphes et indicateurs visuels là où c'est cohérent, sans perdre la lisibilité ;
- logo TaxiPay et couleurs du site taxipay-gabon.ga, sans abuser, le blanc restant dominant ;
- « des trucs scalables qui peuvent supporter l'évolution » : un rôle comme le directeur général n'est pas encore formalisé ;
- les statuts et le pacte du 28/10/2025 sont fournis ; « les statuts seront modifiés et améliorés ».

## Décision

- **Coffre-fort** :
  - un document **personnel** (`concerns_user_id`, catégories `official_id` et `employment_contract`) est vu par la personne concernée, son public et qui l'a ajouté ; les fondateurs ne le voient pas d'office ;
  - un document **sensible** (`sensitive`, coché par défaut selon la catégorie) n'est jamais ouvert à « tout le monde » ni à « tous les employés ».
- **Objectifs** :
  - détails réservés au porteur, à la direction et aux fondateurs ;
  - modification par le porteur et la direction ; les pôles concernés ne donnent plus de droit.
- **Droits des rôles en données** (`policies/role_rights.py`) :
  - une décision du registre accorde ou retire un droit à un rôle ; elle est toujours confirmée par un autre fondateur ;
  - à l'effet de la décision, une ligne `role_right_changes` est ajoutée (ajout seul) ; `roles_of` charge les changements et `permissions_for` les applique, sans changer ses appelants.
  - **Garde-fous fixes** :
    - l'administrateur technique n'a jamais de droit métier (aussi par une contrainte de la base) ;
    - les droits de base ne se retirent pas ;
    - le Président et les fondateurs gardent le registre des décisions ;
    - `payout.read` (RIB, mobile money) reste à la finance seule ;
    - un changement invalide ne s'applique jamais.
- **Statuts** : le catalogue reprend les valeurs des statuts et du pacte du 28/10/2025 comme **suggestions**, jamais appliquées : majorités et quorums, libération, caution, héritiers, non-concurrence, durée du pacte, réserve légale, sortie conjointe. Aucun nom réel n'entre dans le dépôt.
- **Interface** :
  - le logo TaxiPay dans la barre, l'icône d'onglet et un filet vert de la marque ;
  - les couleurs : bleu du site pour les actions, vert TaxiPay pour « en vigueur », contrastes AA sur blanc ;
  - une jauge commune (`components/Meter.tsx`) : avancement des objectifs, budgets des pôles (teinte d'état), remboursement des prêts, capital libéré ; la valeur reste toujours écrite.
- **Revue de confidentialité** : `docs/security/2026-11-18-revue-confidentialite.md`.

## Divergences signalées au porteur

- **Agrément d'un tiers** : les statuts (art. 11) demandent deux tiers du capital, le pacte (art. 2.1) l'unanimité.
- **Inaliénabilité** : le pacte prévoit 5 ans sauf accord unanime, alors que la cession entre associés est déclarée libre.

## Plus tard

Le circuit des nominations (§5.4) reste fixe. Le rendre réglable par une décision confirmée par les fondateurs viendra avec les nouveaux statuts.
