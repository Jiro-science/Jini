# Jini

Outil interne de gestion de TaxiPay (SAS gabonaise) : capital, finances, documents, décisions. Ce lexique fixe le vocabulaire du code, des tickets, des tests et de l'interface.

## Personnes et pouvoirs

**Qualité** :
Statut lié au capital : `fondateur` ou `associe_exterieur`. Ouvre des droits tant que la personne détient au moins une action effective.
_Avoid_ : statut d'associé, type d'actionnaire (sauf pour le prix de référence)

**Fonction** :
Poste daté et transmissible, rattaché à une décision : `president`, `directeur_general` (optionnel), `finance`, `responsable_pole`, `employe`, `admin_technique`, `rh` (futur).
_Avoid_ : rôle (terme générique pour qualité ou fonction), poste

**Président** :
Fonction de représentant légal de la SAS (`president`).
_Avoid_ : PDG

**Finance** :
Fonction exercée par les membres du pôle finance, dont le comptable interne.
_Avoid_ : comptable (comme rôle distinct), trésorier

**Pouvoir** :
Fonction qui donne un pouvoir de validation : `president`, `finance`, `responsable_pole`, `directeur_general`.

**Pôle** :
Unité de l'organisation (technique, communication, finance…), configurable.
_Avoid_ : département, service

**Compte** :
Accès d'une personne à Jini, relié à son identité Zitadel (`idp_subject`) ; actif ou désactivé. Jini ne stocke ni mot de passe ni second facteur.
_Avoid_ : profil (réservé aux données personnelles de la personne)

**Session** :
Connexion en cours d'un navigateur, portée par un cookie opaque ; se termine à la déconnexion, après 30 minutes d'inactivité ou 12 heures après la connexion.
_Avoid_ : jeton (Jini n'expose aucun jeton au navigateur)

**Initialisation** :
Commande à usage unique qui crée les premiers comptes, qualités et fonctions.

## Circuits

**Proposition** / **Validation** :
Les deux temps d'un circuit : une personne propose, une autre valide.
_Avoid_ : approbation, accord

**Délai d'opposition** :
Période après validation pendant laquelle tout fondateur peut suspendre une opération sensible.

**Opposition** :
Suspension motivée d'une opération pendant son délai d'opposition, renvoyée au registre des décisions.
_Avoid_ : veto, blocage

**Effectif** :
Se dit d'une opération validée dont le délai d'opposition est écoulé sans opposition.

**Bloqué** :
État d'une opération pour laquelle aucun valideur éligible n'existe ; une alerte est envoyée.

## Capital

**Mouvement** :
Opération sur le capital : `souscription`, `liberation`, `cession`, `apport_numeraire`, `apport_nature`, `correction`.
_Avoid_ : transaction, opération sur titres

**Souscription** :
Engagement d'acquérir des actions ; donne les actions et les droits de vote.

**Libération** :
Versement effectif d'un montant souscrit, avec justificatif et échéance.
_Avoid_ : paiement, versement (seuls)

**Levée** :
Opération de financement avec son prix de référence par action.

**Programme d'investissement** :
Ce que finance l'argent levé, découpé en phases.

**Paramètre statutaire** :
Valeur issue des statuts ou du pacte (date, délai, majorité, seuil), modifiable seulement par le circuit du capital avec décision liée.
_Avoid_ : réglage (réservé aux réglages courants)

**Réglage courant** :
Seuil ou délai opérationnel (dépenses, rappels), modifiable par le Président avec audit.

**Prêt d'associé** :
Somme prêtée par un associé à l'entreprise, distincte du capital.
_Avoid_ : compte courant (seul)

## Finances

**Engagement récurrent** :
Dépense qui revient ou a une échéance : loyer, abonnement, assurance, salaires.
_Avoid_ : abonnement (comme terme générique)

**Rapprochement** :
Association d'une ligne du relevé bancaire à une dépense ou une recette justifiée.

**Clôture** :
Fin du mois M+1 : le mois M est figé, plus de signalement, seulement des corrections.

**Note de frais** :
Dépense avancée par un employé, remboursée sur son RIB.

## Traçabilité

**Signalement** :
Contestation, erreur, oubli ou anomalie déclaré sur une ligne, examiné sans modifier la donnée.
_Avoid_ : réclamation, litige

**Écriture de correction** :
Nouvelle entrée liée à celle qu'elle corrige, avec pourquoi ; l'ancienne reste.
_Avoid_ : modification, mise à jour

**Pourquoi** :
Phrase obligatoire qui justifie une opération où l'argent bouge ou une décision est prise.
_Avoid_ : commentaire, description

**Journal d'audit** :
Historique chaîné de qui a fait quoi, quand, sur quoi, avant, après, pourquoi.

**Chaîne** :
Suite d'entrées en ajout seul où chaque entrée contient l'empreinte SHA-256 de la précédente.

**Ancrage** :
Copie de l'empreinte de tête d'une chaîne hors du serveur (bucket verrouillé, mail aux fondateurs).

**Alerte d'intégrité** :
Alerte levée quand une chaîne recalculée ne correspond plus à ses ancrages, ou quand un accès de secours est utilisé.

**Analyse des menaces** :
Court examen, avant de coder un module, de qui pourrait voir ou modifier ce qu'il ne doit pas, et comment.

## Identifiants dans le code

Règle (CLAUDE.md) : **le code est en anglais** (modules, classes, fonctions, variables, tables, colonnes, routes, clés JSON, valeurs stockées). **Les textes affichés restent en français.** Chaque terme métier ci-dessus a un identifiant anglais, à employer partout dans le code. Un nouveau terme reçoit son identifiant ici avant d'être codé.

| Terme métier (interface) | Identifiant (code) |
|---|---|
| Qualité | `capacity` |
| fondateur, associé extérieur (qualités) | `founder`, `external_partner` |
| Fonction | `function` (table `function_assignments`) |
| président, directeur général, finance | `president`, `general_manager`, `finance` |
| responsable de pôle, employé | `department_head`, `employee` |
| administrateur technique, RH | `tech_admin`, `hr` |
| Pouvoir (de validation) | `approval_power` |
| Pôle | `department` |
| Compte | `user` (table `users`) |
| Profil (données personnelles) | `person_profile` |
| Session | `session` (table `sessions`) |
| Demande de connexion | `login_request` |
| Initialisation | `bootstrap` |
| Inscription, lien d'inscription | `signup`, `signup_link` |
| Proposition, validation | `proposal`, `approval` |
| Délai d'opposition, opposition | `objection_period`, `objection` |
| Effectif, bloqué | `effective`, `blocked` |
| Mouvement (de capital) | `capital_event` |
| Souscription, libération, cession | `subscription`, `paying_up`, `transfer` |
| Apport en numéraire, apport en nature | `cash_contribution`, `in_kind_contribution` |
| Levée, prix de référence | `funding_round`, `reference_price` |
| Programme d'investissement, phase | `investment_program`, `program_phase` |
| Paramètre statutaire | `statutory_parameter` |
| Réglage courant | `setting` |
| Prêt d'associé | `shareholder_loan` |
| Décision (registre des décisions) | `decision` |
| Dépense, recette | `expense`, `revenue` |
| Note de frais | `expense_claim` |
| Engagement récurrent | `recurring_commitment` |
| Rapprochement | `reconciliation` |
| Clôture (mensuelle) | `month_closure` |
| Rapport mensuel | `monthly_report` |
| Signalement | `report` |
| Écriture de correction | `correction` |
| Pourquoi | `rationale` |
| Journal d'audit | `audit_log` (table `audit_events`) |
| Chaîne, ancrage | `chain`, `anchor` |
| Alerte d'intégrité | `integrity_alert` |
| Conservation, purge | `retention`, `purge` |
| Analyse des menaces | `threat_analysis` |
