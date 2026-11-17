# RG-02 : le fondateur a ses droits dès le départ, l'associé extérieur après sa première action effective

ADR-0018 reportait RG-02 (« une qualité n'ouvre de droits qu'avec au moins une action effective ») au lot 2, avec le registre du capital. Appliquée telle quelle, elle aurait retiré leurs droits aux fondateurs jusqu'à ce que l'import du capital soit effectif, après le délai d'opposition de 7 jours. Ils n'auraient donc pas pu s'opposer à ce même import.

## Décision

Décision du porteur du 17 novembre 2026 (complète RG-02 et ADR-0018) :

- **Fondateur** : sa qualité ouvre ses droits **dès le départ**, dès qu'elle est en cours, sans condition d'action effective.
- **Associé extérieur** : RG-02 s'applique. Sa qualité n'ouvre de droits (voir la répartition et ses lignes) qu'à partir de **sa première action effective**.

## Conséquences

- `jini.identity.permissions.roles_of` retire la qualité d'associé extérieur tant que `jini.capital.holdings.effective_shares` vaut zéro. Le calcul est en SQL, à chaque requête.
- Un associé extérieur enregistré dont la souscription n'est pas encore effective ne voit pas le capital. C'est conforme : rien n'est encore à lui.
- SPEC §9, RG-02, mise à jour.
