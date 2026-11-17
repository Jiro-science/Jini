# Visibilité des dépenses pour les associés extérieurs et délais des signalements

La SPEC (§4.4, §7.2, RG-17) laissait trois réglages « à définir » : le seuil au-dessus duquel un associé extérieur voit le détail d'une dépense, le délai de réponse à un signalement, et le délai pour signaler une erreur sur un investissement.

## Décision

Décision du porteur du 17 novembre 2026 (propositions de Claude, retenues ou ajustées) :

- **Seuil de visibilité des dépenses pour les associés extérieurs : 5 000 000 XAF.**
  - Au-dessus, l'associé extérieur voit le détail d'une dépense **approuvée** : date, pôle, catégorie, montant, description et pourquoi.
  - Il ne voit **jamais** l'auteur, les justificatifs ni le RIB.
  - En dessous du seuil, il ne voit que des **totaux** des dépenses approuvées, par mois, par catégorie et par pôle (RG-17).
- **Délai de réponse aux signalements** :
  - **7 jours** sans réponse : rappel à la personne chargée du signalement et à son auteur ;
  - **14 jours** sans réponse : **remontée au registre des décisions**, avec une alerte au Président et aux fondateurs ; le Président y voit la tâche « signalement à trancher ».
  - « Sans réponse » : aucun changement de statut ni aucun message de la personne chargée du signalement.
  - Un seul mail par étape.
- **Délai de signalement sur les investissements : 30 jours** après que la ligne est devenue effective (l'associé est prévenu à ce moment-là, puis relancé chaque lundi tant qu'il n'a pas vérifié sa ligne). Ensuite, une erreur se corrige par le circuit 5.2 (proposition puis validation d'une correction), plus par un signalement.

## Conséquences

- Réglages :
  - `JINI_EXPENSE_SHAREHOLDER_DETAIL_XAF` (5000000) ;
  - `JINI_REPORT_REMINDER_DAYS` (7) ;
  - `JINI_REPORT_ESCALATION_DAYS` (14) ;
  - `JINI_CAPITAL_REPORT_WINDOW_DAYS` (30).

  À terme, le Président les modifie avec un « pourquoi » (RG-18).
- Table `report_reminders` en ajout seul : une ligne par étape envoyée.
- `GET /api/expenses/summary` : la vue de l'associé extérieur, filtrée côté serveur.
- SPEC §4.4, §7.2 et RG-17 mises à jour.
