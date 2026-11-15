# Les pouvoirs et qualités découlent du registre des décisions

La SPEC (§5.4) et D33 prévoyaient un **circuit d'attribution** dans Jini. L'administrateur technique proposait d'attribuer un pouvoir ou une qualité, avec une décision liée. Le Président validait, ou la finance pour la présidence. Venait ensuite un délai d'opposition des fondateurs.

Le porteur a décidé les 9 et 10 novembre 2026 (modifie D33, D52 et la SPEC §3.2, §3.4, §5.4, §6.G, RG-24, RG-36) que **le pouvoir ne s'attribue pas et ne se donne pas dans Jini**. Il se décide **hors de l'outil** : vote, assemblée, procès-verbal. Le recrutement aussi (D33). Jini enregistre seulement :

- La décision est **inscrite au registre des décisions** (#17), avec le procès-verbal :
  - par le **Président** : elle prend effet **tout de suite**, sans confirmation (décision du porteur du 10 novembre 2026) ;
  - par la **finance** : elle prend effet à la **confirmation du Président**.
  - la **présidence** (nomination, fin de mandat, révocation) est inscrite par un **fondateur**, y compris pour lui-même, et prend effet à la **confirmation d'un autre fondateur** (décision du porteur du 10 novembre 2026).
- Personne ne confirme sa propre inscription, ni une décision qui le nomme ou met fin à sa fonction (§5.1) : blocage et alerte si personne d'autre ne peut confirmer.
- Les **fonctions et qualités** prévues par la décision (nomination, fin de fonction, qualité de fondateur ou d'associé, rattachement d'un compte inscrit par lien) **en découlent à l'effet**. Il n'y a pas d'opération séparée d'attribution.
- **Pas de délai d'opposition** : la décision a déjà été votée.
- Inscription, confirmation et effets sont **tracés dans une chaîne et ancrés immédiatement** (#13, #14).
- Pas de Président pour confirmer une décision de la finance → blocage et alerte, jamais de confirmation automatique.
- L'**administrateur technique n'a aucun rôle** dans les pouvoirs et qualités. Il inscrit seulement les employés sans pouvoir, à la demande du Président ou de la fonction RH.
- Seule exception : l'**initialisation** (D34) crée les premières fonctions et qualités, à partir d'un fichier relu par le Président et au moins un fondateur.

Le délai d'opposition reste en place pour les **mouvements de capital (§5.2, D29)** et les **paramètres statutaires (§5.5, D37)**.

**Conséquences** :
- Le ticket #18 devient le module `policies` de l'inscription et de la confirmation des décisions. Le #17 (registre) porte les effets d'une décision confirmée. Le #15 calcule les droits à partir des fonctions et qualités ainsi établies.
- **Risque accepté par le porteur** : le Président peut ouvrir seul des droits, y compris à lui-même, par une décision qu'il inscrit. Le filet est la trace chaînée et ancrée, consultable par les fondateurs et reprise dans le rapport mensuel. La finance ne peut jamais ouvrir seule des droits. La présidence elle-même ne s'obtient jamais seul : deux fondateurs différents sont nécessaires.

**Complément (décision du porteur du 10 novembre 2026)** : les décisions sont prises hors de Jini ; le registre n'est pas le cœur de l'outil. L'**associé extérieur ne voit pas le registre des décisions** (SPEC §3.2 alignée). Le registre reste visible du Président, de la finance et des fondateurs.
