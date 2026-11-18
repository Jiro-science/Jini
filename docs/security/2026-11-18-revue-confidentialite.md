# Revue de confidentialité : qui voit quoi (18 novembre 2026)

**Principe du porteur, 18/11/2026** : « les infos personnelles doivent le rester ; certaines sont sensibles et ne doivent pas être vues par n'importe qui ; des infos ne concernent que certaines personnes ; les documents sensibles à l'entreprise ne doivent pas être accessibles à tout le monde ».

**Méthode** : chaque module est relu du point de vue d'une personne qui n'a pas besoin de l'information. Le serveur seul décide (`policies`, réponses filtrées par rôle). La passe d'attaque (`test_attack_pass.py`) vérifie que rien n'est servi hors des droits.

## Conforme au principe

| Module | Ce qui est protégé |
|---|---|
| Moyen de remboursement (RIB, mobile money) | La finance seule, pour une note de frais à rembourser ; chaque consultation est auditée ; l'employé n'en revoit que les 4 derniers caractères. |
| Coffre-fort | **Document personnel** : la personne concernée et les personnes choisies, pas d'office les fondateurs. **Document sensible** : jamais ouvert à tous ni à tous les employés. Lien personnel à usage unique, audité. |
| Dividendes | Chaque associé ne voit que sa part. |
| Rapport mensuel | Un associé voit les totaux et les catégories, sans le détail par pôle ni les décisions. |
| Dépenses (associé extérieur) | Les totaux, et le détail au-dessus du seuil seulement, sans auteur, justificatif ni RIB (RG-17). |
| Capital (associé) | Les montants souscrits, libérés et restants des **autres** associés sont masqués ; chacun voit les siens. |
| Annuaire | Prénom, nom, fonctions et pôle des personnes actives, nécessaires pour savoir qui fait quoi ; l'adresse mail n'est jamais affichée. |
| Journal d'audit | Uniquement des identifiants (UUID) et des codes, jamais un nom, un montant libre ni un texte personnel. IP et appareil hors de la chaîne, purgés à 12 mois. |
| Mails | Un titre générique et un lien, jamais de donnée. |
| Objectifs | Un objectif invisible renvoie 404, jusque dans les modifications. |
| Patrimoine | Un responsable de pôle voit les biens de son pôle ; chacun voit les biens qui lui sont confiés. |

## À trancher par le porteur

Ces points suivent la SPEC validée, mais ils montrent des informations à un rôle entier. Ils sont posés dans le journal #83 :

1. **Répartition du capital** : tout associé voit le **nom** et le **nombre d'actions** des autres associés (pas les montants).
2. **Dépenses** : les fondateurs voient toutes les dépenses en détail, y compris les notes de frais des employés (auteur, description).
3. **Objectifs** : un objectif est visible par tous par défaut (`all`). Un objectif stratégique est une information sensible de l'entreprise.
4. **Prêts** : le Président et les fondateurs voient le nom d'un prêteur tiers.

## Suite

Chaque nouveau module reprend ce principe dès sa conception : d'abord la personne concernée et ceux qui en ont strictement besoin, jamais un rôle qui voit tout par défaut.
