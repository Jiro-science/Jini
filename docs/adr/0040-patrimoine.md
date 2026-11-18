# Patrimoine, objectifs et fin d'une qualité

Lots 4 et 5 (SPEC §6.E, §6.G), dans une PR groupée (ADR-0033).

## Décision

Décisions du porteur du 18 novembre 2026 :

- **Qui enregistre et gère les biens** : « paramétrable par le Président ». Le réglage courant `asset_managers` prend trois valeurs :
  - `finance_president` (par défaut) : la finance et le Président enregistrent et gèrent tous les biens ;
  - `department_heads` : en plus, un responsable de pôle gère les biens de son pôle ;
  - `everyone_declares` : en plus, chacun déclare un bien. La finance ou le Président confirment la fiche d'un don déclaré par quelqu'un qui ne gère pas, jamais le déclarant.
- **Achat** : la dépense est créée dans la même transaction (RG-14) et suit le circuit normal (5.3). Le bien reste « en attente », puis il est confirmé dès que la dépense est approuvée (« elle se valide seule quand l'achat est validé »). Si la dépense est refusée, la fiche est annulée.

Choix de l'agent, conformes à la SPEC :

- **Apport en nature** : la fiche se rattache au mouvement de capital `in_kind_contribution` et prend sa valeur. Elle est confirmée quand le mouvement est effectif.
- **Don** : la fiche porte une valeur estimée et ne crée aucune dépense.
- **États** : `new`, `good`, `needs_repair`, `out_of_service`, `sold`.
  - Un pourquoi est obligatoire pour « hors service » et « vendu ».
  - « Vendu » est définitif.
  - L'historique des états et des attributaires est en ajout seul : la dernière ligne fait foi.
- **Qui voit** :
  - la finance, le Président et les fondateurs voient tout ;
  - un responsable de pôle voit les biens de son pôle ;
  - chacun voit les biens qui lui sont attribués et ceux qu'il a déclarés.
- **Départ** (#24) : les biens attribués apparaissent dans la liste à réattribuer.
- **Fin d'une qualité par décision** (`end_capacity`) : une décision du registre retire une qualité, par exemple à un associé qui sort du capital ou à un fondateur qui part. Elle suit les mêmes règles d'inscription et de confirmation que les autres décisions (§5.4).

## Objectifs (lot 5)

- Statut (`to_do`, `in_progress`, `blocked`, `achieved`, `abandoned`) et priorité (`low` à `urgent`), affichés tous les deux. L'abandon exige un pourquoi ; un objectif atteint ou abandonné est figé.
- Pôles concernés et déclinaisons. L'avancement est la part des déclinaisons atteintes, sans compter les déclinaisons abandonnées.
- Confidentialité :
  - `all` : toute personne connectée ;
  - `management_and_shareholders` : direction, fondateurs et associés ;
  - `founders` : fondateurs seulement.

  Le porteur voit toujours son objectif. Un objectif invisible reste introuvable (404).
- **Choix prudent de l'agent (journal #83)** :
  - la direction crée les objectifs (Président, directeur général, finance, responsables de pôle) ;
  - seuls le porteur et les membres des pôles concernés modifient, comme le veut la SPEC.
- Historique de chaque modification : la table `objective_events` est en ajout seul.
- Restent pour plus tard : les liens d'un objectif vers une décision ou un bien, et le registre des décisions complet (participants, motifs).

## Plus tard

- Lien vers un objectif (module G).
- Véhicules et équipements de l'activité : entretien, assurance, kilométrage (§6.E « plus tard »).
- Photos et justificatifs d'une fiche existante : la table `asset_files` est prête, l'ajout après coup viendra avec le coffre-fort documentaire.
