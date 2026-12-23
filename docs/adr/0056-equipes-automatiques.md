# ADR-0056 : messagerie, équipes manuelles ou automatiques

- Statut : accepté par le porteur (23 décembre 2026, ticket #231 et réponses du même jour) ; prend
  effet à la fusion de sa PR
- Complète : ADR-0054, SPEC §6.L, RG-44

## Contexte

Une équipe commune se tenait à la main : à chaque arrivée ou départ, un propriétaire devait y penser.
Seules les équipes créées par Jini (pôles, Toute l'entreprise) suivaient les fonctions.

## Décisions du porteur

| Sujet | Décision |
|---|---|
| Deux modes | Chaque équipe commune est **manuelle** (ses propriétaires ajoutent les personnes) ou **automatique** (une règle). |
| Règles | Tout le monde dans Jini (associés extérieurs compris) ; tous les employés ; tous les associés ; un ou plusieurs pôles. |
| Tous les employés | Toute personne qui a une fonction en cours, et les fondateurs même sans fonction, comme Toute l'entreprise. |
| Associé seulement extérieur | Entre par « tout le monde » ou « tous les associés », jamais par « employés » ni par un pôle. |
| Qui choisit la règle | La **direction**, ici Président, directeur général et finance. Un **responsable de pôle** : seulement son propre pôle. |
| Ajout à la main | Possible en plus de la règle ; la personne ajoutée reste, même si elle ne correspond pas. |
| Historique | Qui entre lit tout l'historique des canaux **ouverts** ; jamais d'entrée automatique dans un canal privé. |
| Changer de mode | Vers manuel : les membres du moment restent. Vers automatique : ceux de la règle entrent, ceux ajoutés à la main restent. |
| Partir | Qui correspond à la règle ne part pas et n'est pas retiré ; il peut masquer les canaux et couper les notifications. Il sort dès qu'il ne correspond plus. |
| Exclure | Cas de force majeure : la direction seule, avec un « pourquoi » obligatoire au journal d'audit. Jini ne fait plus entrer la personne jusqu'à ce que la direction la réintègre. Pour un cas grave, le blocage du compte reste la voie normale. |

## Choix faits

- **L'accès se juge sur la règle, à chaque lecture**, jamais sur une liste copiée : une fonction qui se
  termine ferme l'équipe aussitôt. Les lignes marquées `by_rule` ne sont qu'une trace, pour dater et
  auditer les entrées et sorties ; le worker les met à jour chaque minute, et les gestes sur l'équipe
  aussi.
- **Équipes créées par Jini** : même règle, sans nouvelle ligne. Leurs entrées et sorties sont déjà au
  journal par les fonctions. L'exclusion par la direction y vaut aussi.
- **Changer la règle demande d'être propriétaire de l'équipe et d'avoir droit à l'ancienne règle comme
  à la nouvelle** : un responsable ne défait pas une règle posée par la direction.
- **Exclure demande d'être membre de l'équipe** (RG-39 : aucun rôle n'ouvre une équipe où l'on n'est
  pas), mais pas d'en être propriétaire. On ne s'exclut pas soi-même, ni le dernier propriétaire.
- L'exclusion vaut dans les deux modes et prime sur un ajout à la main. La réintégration ne rouvre pas
  les canaux privés : on y est invité de nouveau.
- Le « pourquoi » n'est qu'au journal d'audit ; la table des exclusions n'a que des UUID et des dates,
  et l'interface ne montre que qui, et par qui.
- Un compte bloqué garde sa place, sans effet, comme dans l'ADR-0054.
- La règle la plus large n'est jamais proposée d'avance.

## Conséquences

- Migration 0057. Annulée, une équipe automatique devient manuelle avec ses membres du moment. L'ancien
  code relancé sans l'annuler ne met plus les entrées et sorties à jour et **ignore les exclusions**.
- La règle de lecture des canaux change : le prochain contrôle de sécurité par un agent distinct la
  relit, avec F4, F5 et l'interface.
