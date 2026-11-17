# Import du classeur réel avec des paramètres choisis à l'import

Le classeur Excel « COMPTA » de TaxiPay ne contient ni la valeur d'une action, ni le prix des actions par phase, ni la date des apports, ni la nature des versements pour les charges fixes. L'import ne doit rien deviner.

## Décision

Décisions du porteur du 17 novembre 2026 :

- **Paramètres saisis à l'import**, montrés dans l'aperçu avant toute écriture :
  - la valeur d'une action (Feuil1) ;
  - le prix de l'action de chaque phase (Feuil3) ;
  - la nature des versements des charges fixes (Feuil2) : don, compte courant d'associé, prêt, apport au capital ou autre, avec un pourquoi ;
  - la date des apports, absente du classeur.

  On peut changer un paramètre et revoir le résultat.
- **Calculs** :
  - actions souscrites = montant à apporter ÷ valeur ; libération = montant apporté, dans la limite du dû ;
  - actions promises = apport de la phase ÷ prix de la phase ;
  - un apport au capital (Feuil2) donne des actions à la valeur choisie.
- **Une division qui ne tombe pas juste bloque la ligne**, sans jamais arrondir.
- **Un excédent versé** au-delà du montant à apporter attend un choix ligne par ligne, avec un pourquoi : souscription complémentaire, compte courant d'associé, prêt à l'entreprise, don, erreur de versement à rembourser, ou autre.
- **Promesses (Feuil3) et prêts (Feuil4)** : jamais au registre. Ils sont gardés avec l'import, en attendant une augmentation de capital et le module des prêts.

Choix prudents de l'agent :

- **Tout ou rien** : la moindre ligne bloquée, un total du fichier qui ne correspond pas à la somme des lignes, ou une personne inconnue de Jini qui recevrait des actions refusent l'import entier.
- **Pas de second import du même classeur** : l'empreinte porte sur le contenu lu (feuilles, lignes, montants), pas sur les octets du fichier, pour qu'un classeur simplement réenregistré soit reconnu.
- **Le serveur relit le fichier et refait tous les calculs** à l'enregistrement : le client n'envoie que des paramètres.
- Les souscriptions et libérations sont des **propositions du circuit 5.2** (validation, délai d'opposition, vérification par chaque associé).
- **Registre des traitements** : une personne connue est désignée par son identifiant, une personne inconnue par son nom tel qu'écrit dans le classeur.

## Conséquences

- Tables `capital_imports` et `capital_import_lines` (migration 0020), en ajout seul.
- Les promesses et les prêts gardés serviront aux programmes d'investissement et au module des prêts (capital, tranches 2b à 2d).
