# Recentrage sur le cœur de Jini : socle réduit, puis capital, dépenses, patrimoine, objectifs, signature

Le lot 1 (socle) prévu par la SPEC §13 rassemblait une vingtaine de chantiers : initialisation, liens d'inscription, organigramme, notifications, guide, départ, ancrage, staging. Aucun ne montrait le capital, une dépense ou un bien. Après plusieurs jours de travail, le porteur a constaté le 15 novembre 2026 que le projet s'était dispersé.

Il a rappelé le cœur de Jini :
1. la **transparence financière** pour les actionnaires, dont les fondateurs font partie ;
2. la **traçabilité des dépenses et des charges** ;
3. le **patrimoine** de l'entreprise ;
4. les **objectifs** ;
5. la **signature** de documents, gardée pour la fin du cœur parce qu'elle est longue.

## Décision

Le porteur a décidé le 15 novembre 2026 (modifie l'ordre des lots de D14 et la SPEC §13) :

- **Premier usage réel : la transparence du capital.** Le registre est importé par le circuit 5.2, puis chaque associé consulte et vérifie sa ligne.
- **Le socle est réduit** à ce qu'exige la mise en service du capital. Ce qui ne sert pas le cœur est reporté vers le lot qui en a besoin. L'inscription des employés arrive avec les dépenses, puisque ce sont eux qui les saisissent.
- **Ordre des lots :** socle réduit → capital → dépenses → patrimoine → objectifs et registre des décisions complet → signature et cession → rapprochement et rapports → paie → partenaires. Les dépenses passent avant le patrimoine, à un niveau de priorité proche : un achat de bien crée sa dépense (RG-14).
- **Le lot 2 est découpé en tranches.** La **première mise en service réelle** a lieu à la fin de la **tranche 2a** (import, registre, « ma ligne », vérification). Les autres tranches suivent sur des données déjà en service. D14 le prévoyait déjà : « mise en service réelle du capital dès qu'il est prêt ».
- **Le VPS et le déploiement viennent le plus tard possible** : commande du VPS, staging puis production à la fin de la tranche 2a, juste avant la première mise en service réelle (modifie ADR-0002, qui le plaçait à la fin du lot 1). D'ici là, tout se teste en local avec Docker Compose, et le déploiement reste préparé mais désactivé.
- **Rien ne change** sur la sécurité, la traçabilité, la conformité ni la définition de « terminé ». Les conditions d'une mise en service réelle (SPEC §10.6, §11.2, §13) restent entières : audit par agent, restauration testée, notice d'information, CNPDCP, DKIM.

## Correspondance des anciens lots

| Ancien lot | Nouveau lot |
|---|---|
| 1 Socle | 1 Socle réduit ; reports : VPS et staging à la fin de la tranche 2a, ancrage, notifications minimales, notice et décisions en version légère au lot 2, inscription des employés et départ au lot 3 |
| 2 Capital | 2 Capital, en tranches 2a à 2d |
| 3 Dépenses | 3 Dépenses |
| 4 Rapprochement, budgets, rapports | 7 |
| 5 Patrimoine, coffre-fort, moteur de documents, paie | Patrimoine au **4** ; coffre-fort et moteur de documents (Gotenberg) au **6** avec la signature ; paie au **8** |
| 6 Objectifs et décisions | 5 |
| 7 Signature et cession | 6 |
| 8 Partenaires | 9 |
| K Consultations | K, après le lot 5 (registre des décisions complet) |

## Conséquences

- Les ADR antérieures qui citent un numéro de lot gardent leur sens d'origine. Elles se lisent avec cette correspondance : Gotenberg arrive au lot 6 (et non plus au lot 5, ADR-0009), et la signature au lot 6 (et non plus au lot 7, ADR-0004 et ADR-0008).
- Les tickets du lot 1 sont renommés vers leur nouveau lot une fois cet ADR fusionné. Ce qui est reporté sort de la file `ready-for-agent` du moment.
- Avant de proposer un ticket, l'agent vérifie qu'il rapproche du capital, des dépenses, du patrimoine, des objectifs ou de la signature. Sinon, il le reporte ou le réduit au strict nécessaire.
