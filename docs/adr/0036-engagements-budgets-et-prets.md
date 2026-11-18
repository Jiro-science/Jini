# Engagements récurrents, budgets mensuels et prêts à l'entreprise

Suite du lot 3 (dépenses) et du lot 2 (capital) : plusieurs règles manquaient à la SPEC.

## Décision

Décisions du porteur du 17 novembre 2026 :

- **Budgets par pôle, mensuels** :
  - comparés aux dépenses approuvées du mois ;
  - alerte à 80 % puis au dépassement, au responsable du pôle et à la finance, une fois par niveau et par mois.
- **Prêts à l'entreprise par des associés et par des tiers** : RG-38 élargie, toujours dans le sens prêteur → entreprise.
- **Dividendes** : distribution impossible tant que le taux et le plafond de la réserve légale ne sont pas saisis comme paramètres statutaires.
- **Droits de vote** : « à revoir avec les statuts ». La SPEC (§2, §6.G) dit déjà « % du capital = % des droits de vote ». L'écart est signalé au porteur, et rien n'est construit en attendant. Précisé le 18/11/2026 : hors du cœur de Jini, à reprendre avec les nouveaux statuts (ADR-0037).

Choix prudents de l'agent, en attente du porteur (journal #83) :

- **Engagements** :
  - la finance et le Président les gèrent ; les fondateurs les voient ; le référent voit les siens et répond à « Toujours utile ? » ;
  - les salaires sont exclus (paie, lot 5) : une dépense générée serait visible du responsable du pôle ;
  - la dépense d'une échéance est créée 15 jours avant (réglage `commitment_lead_days`, validé par le porteur le 18/11/2026), au nom du référent, et suit le circuit 5.3 ;
  - sans montant en vigueur à la date d'une échéance, rien n'est généré ;
  - la date limite de résiliation se répète à chaque période ;
  - un arrêt est définitif.
- **Budgets** : fixés par la finance et le Président, avec un pourquoi. Le dernier saisi fait foi, dans l'ordre donné par la base.
- **Prêts** :
  - enregistrés par la finance, sans circuit de validation ;
  - le taux convenu est gardé, et aucun intérêt n'est calculé (intérêts simples ou composés, base de calcul : à fixer) ;
  - le nom d'un tiers n'entre jamais au journal d'audit.
- **Dépenses à venir** : une échéance facultative, jamais avant la date de la dépense. Approuvée, non payée et échéance passée : « en retard », toujours payable.

## Conséquences

- Migrations 0021 (échéance des dépenses), 0022 (engagements), 0023 (budgets) et 0024 (prêts), toutes en ajout seul.
- Le worker crée les dépenses des échéances et pose « Toujours utile ? » chaque jour, et vérifie les budgets chaque heure.
