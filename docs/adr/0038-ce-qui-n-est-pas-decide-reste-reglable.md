# Ce qui n'est pas encore décidé reste réglable

## Contexte

Plusieurs règles bloquaient faute d'information, et le porteur ne pouvait pas encore trancher. Il a répondu le 18 novembre 2026 : « ce qui est bloquant parce qu'il manque certaines informations et je t'ai dit je ne sais pas, mets les paramétrables ». Il a aussi précisé qu'il n'était pas sûr de ses deux réponses (méthode de valorisation, validation des intérêts) : elles servent donc de valeurs de départ, réglables ensuite.

## Décision

- **Réglages courants en données** (SPEC §7.2, RG-18) :
  - Les seuils et délais suivants se règlent dans Jini, page « Réglages » :
    - seuils des dépenses ;
    - rappels de justificatif ;
    - délai des engagements ;
    - rappels et remontées des signalements ;
    - délai pour signaler une ligne du capital ;
    - taille des fichiers ;
    - validation des intérêts.
  - Le Président seul les change, avec un pourquoi et une authentification récente. Chaque changement est audité et ancré, puis s'applique aussitôt, au worker comme aux routes.
  - Sans valeur saisie, la configuration (variables d'environnement) s'applique. Les bornes sont celles de la configuration, et deux règles croisées s'ajoutent : la remontée vient après le rappel, et le rappel au valideur après celui de l'auteur.
  - La table `setting_changes` est en ajout seul : la dernière ligne fait foi.
  - Les durées de session et de réauthentification restent dans la configuration, car ce sont des paramètres de sécurité déjà validés.
- **Intérêts des prêts** :
  - La méthode se choisit par prêt :
    - aucun intérêt (par défaut) ;
    - intérêts simples, sur le capital restant dû ;
    - intérêts composés, capitalisés à chaque date anniversaire mensuelle.
  - La base de jours se choisit aussi : 30/360 européenne ou jours réels sur 365.
  - La finance propose la méthode. Le Président la valide, jamais l'auteur, si le réglage `loan_interest_needs_president` l'exige, ce qui est le cas par défaut (réponse du porteur).
  - Le montant affiché (intérêts courus non versés) est un calcul indicatif arrondi au franc, jamais une écriture.
- **Valorisation des apports en nature** :
  - Paramètre statutaire `in_kind_valuation` (circuit 5.5). La suggestion est l'accord unanime des associés ; les autres méthodes sont le rapport du commissaire aux apports, l'expertise indépendante, ou la facture ou le devis.
  - Selon la méthode, un apport saisi exige la décision effective qui constate l'accord, ou un justificatif.
  - Sans méthode en vigueur, aucun apport en nature n'est proposé, faute de rien supposer. L'import de l'historique n'est pas concerné.
  - La méthode appliquée est copiée dans `in_kind_valuations`.
- **Délai d'opposition** : le paramètre statutaire `founders_objection_days` remplace le réglage `capital_objection_days` dès qu'il est en vigueur, partout (routes et worker).

## Conséquences

- Aucune de ces règles n'attend plus le porteur pour être construite. Il suffit de saisir une valeur, et l'historique garde qui l'a changée et pourquoi.
- Un délai d'opposition modifié s'applique aussi aux mouvements déjà validés et pas encore effectifs. Les mouvements déjà effectifs ne changent pas.
- Restent à décider, sans module construit pour l'instant :
  - le format du relevé BGFI ;
  - le format d'export comptable ;
  - la règle « pas de paiement sans saisie » ;
  - la durée du lien d'inscription.
