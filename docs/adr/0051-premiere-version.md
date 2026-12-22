# ADR-0051 : première version, partenaires, lectures demandées et masse salariale

- Statut : accepté (porteur, 20 décembre 2026, spec #166)
- Complète : SPEC §3.3, §6.H (« Actions assignées »), §6.I, §6.J

## Contexte

La première version de Jini est ce qui est dans `main`, plus trois tickets (#167, #169, #170).
Le porteur a tranché le 20/12/2026 les questions de qui fait quoi ; trois autres points, restés
sans réponse, sont appliqués avec un choix prudent (VERSION-1.md §3).

## Décisions du porteur

| Sujet | Décision |
|---|---|
| Partenaires | La **direction** crée les fiches : Président, directeur général, finance, responsables de pôle. Le **référent** change le statut, avec un pourquoi ; `signed` ne vient que de la signature électronique, et le contrat signé est rangé au coffre-fort (document sensible, public : la direction). La direction et les fondateurs voient tout, un membre d'un pôle voit les partenaires de son pôle ; l'associé extérieur ne voit pas ce module. |
| Lectures demandées | Peuvent demander de lire un document (`procedure` ou `information`, avec échéance) : le Président, la finance, les responsables de pôle pour les personnes de leur pôle, et la personne qui a ajouté le document. On ne vise que des personnes qui voient déjà le document : la tâche ne donne aucun droit. « J'ai lu » n'est accepté qu'après avoir ouvert le document. La signature reste le module H, sans doublon ici. |
| Masse salariale | Totale et par pôle, quel que soit le nombre de personnes du pôle, visible de la direction (Président, directeur général), de la finance et des fondateurs (`payroll.mass_read`, verrouillé à ces rôles ; porteur, 22/12/2026) ; jamais le nom ni le poste d'une personne. |
| Dépôt des fiches de paie | La finance dépose les fiches du mois en une fois : chaque fichier est associé à une personne par son matricule ou par son nom, puis vérifié avant l'envoi ; tout ou rien. |

## Choix tranchés par le porteur (22 décembre 2026)

- Masse salariale : **refusé** le regroupement des pôles de moins de 2 personnes. Le total et
  chaque pôle sont toujours montrés ; « Autres pôles » ne réunit que les personnes sans pôle. En
  contrepartie, l'associé extérieur ne la voit plus ; le directeur général la voit.
- **Validé** : une lecture demandée est relancée 2 jours avant l'échéance ; une fois l'échéance passée, le
  demandeur est prévenu (une seule fois chacun, mails sans titre ni contenu).
- **Validé** : un partenaire `ended` peut revenir à `in_discussion`, avec un pourquoi.

## Conséquences

- Migrations 0041 (lectures demandées) et 0042 (partenaires) : tables en ajout seul ;
  l'historique d'un partenaire est ordonné par un numéro d'inscription, pas par la date.
- Une demande de signature peut être liée à un partenaire (`partner_id`) : seul le référent la
  lie, et la fiche passe à `to_sign` ; la fin du scellement la passe à `signed`.
- Le registre des traitements gagne deux lignes : lectures demandées et partenaires (contacts).
