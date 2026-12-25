# Jini

Outil interne de gestion de TaxiPay (SAS gabonaise) : capital, finances, documents, décisions. Ce lexique fixe le vocabulaire du code, des tickets, des tests et de l'interface.

## Personnes et pouvoirs

**Qualité** :
Statut lié au capital : `founder` ou `external_shareholder`. Ouvre des droits tant que la personne détient au moins une action effective.
_Avoid_ : statut d'associé, type d'actionnaire (sauf pour le prix de référence)

**Fonction** :
Poste daté et transmissible, rattaché à une décision : `president`, `general_manager` (optionnel), `finance`, `department_head`, `employee`, `tech_admin`, `hr` (futur).
_Avoid_ : rôle (terme générique pour qualité ou fonction), poste

**Président** :
Fonction de représentant légal de la SAS (`president`).
_Avoid_ : PDG

**Finance** :
Fonction exercée par les membres du pôle finance, dont le comptable interne.
_Avoid_ : comptable (comme rôle distinct), trésorier

**Pouvoir** :
Fonction qui donne un pouvoir de validation : `president`, `finance`, `department_head`, `general_manager`.

**Permission** :
Droit élémentaire d'appeler une route (par exemple lire son propre compte). Chaque route en déclare exactement une, ou se déclare publique ; les permissions d'une personne découlent de ses qualités et fonctions (RG-01).
_Avoid_ : pouvoir (réservé au pouvoir de validation), rôle

**Pôle** :
Unité de l'organisation (technique, communication, finance…), configurable.
_Avoid_ : département, service

**Compte** :
Accès d'une personne à Jini, relié à son identité Zitadel (`idp_subject`) ; actif ou désactivé. Jini ne stocke ni mot de passe ni second facteur.
_Avoid_ : profil (réservé aux données personnelles de la personne)

**Session** :
Connexion en cours d'un navigateur, portée par un cookie opaque ; se termine à la déconnexion, après 8 heures d'inactivité (2 heures pour un rôle sensible) ou 12 heures après la connexion.
_Avoid_ : jeton (Jini n'expose aucun jeton au navigateur)

**Initialisation** :
Commande à usage unique qui crée les premiers comptes, pôles, qualités et fonctions. Ses droits restent en attente jusqu'à la **confirmation** du Président et d'un fondateur ; une **contestation** motivée la bloque (ADR-0022).

## Circuits

**Proposition** / **Validation** :
Les deux temps d'un circuit : une personne propose, une autre valide.
_Avoid_ : approbation, accord

**Délai d'opposition** :
Période après validation pendant laquelle tout fondateur peut suspendre une opération sensible. Une opposition levée ouvre un nouveau délai, plus court.

**Opposition** :
Suspension motivée d'une opération pendant son délai d'opposition, renvoyée au registre des décisions.
_Avoid_ : veto, blocage

**Effectif** :
Se dit d'une opération validée dont le délai d'opposition est écoulé sans opposition.

**Bloqué** :
État d'une opération pour laquelle aucun valideur éligible n'existe ; une alerte est envoyée.

## Capital

**Mouvement** :
Opération sur le capital : `subscription`, `capital_payment`, `share_transfer`, `cash_contribution`, `in_kind_contribution`, `correction`.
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

**Demande de dépense** :
Accord demandé avant d'acheter ; une fois accordée, chaque versement devient une dépense liée.

**Avance de frais** :
Argent versé à un employé avant un achat ou une mission, à justifier ensuite.
_Avoid_ : avance (seul ; l'avance sur salaire relève de la paie)

**Engagé** :
Montant accordé et pas encore versé : il réduit le reste du budget.

**Bénéficiaire extérieur** :
Société ou personne sans compte Jini, payée par l'entreprise.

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

## Messagerie

**Conversation** :
Suite de messages entre des participants : **message privé** (deux personnes), **groupe** ou **canal**.
_Avoid_ : chat, discussion (réservée au fil d'un signalement)

**Équipe** :
Ensemble de personnes qui partagent des canaux ; chaque pôle a la sienne, toute personne interne peut en créer d'autres (équipes communes).
_Avoid_ : pôle (l'unité de l'organisation)

**Équipe automatique** :
Équipe dont les membres suivent une règle (tout le monde, employés, associés, pôles) ; sinon elle est **manuelle**. Une **exclusion**, décidée par la direction, en écarte une personne qui correspond pourtant à la règle.

**Canal** :
Conversation d'une équipe, ouverte à tous ses membres, ou **privée** : lisible de ses seuls membres.

**Propriétaire** (d'une équipe, d'un canal privé) :
Personne qui le gère ; déduit des fonctions pour un pôle et Toute l'entreprise.
_Avoid_ : administrateur (rôle technique de Jini)

**Fermer** (un canal, une équipe) :
Passer en lecture seule, sans rien effacer ; un propriétaire peut rouvrir.
_Avoid_ : supprimer, archiver

**Masquer** (un canal) :
Le retirer de sa propre liste, sans rien changer pour les autres.

**Bandeau** :
Message d'information générale gardé en haut d'un canal ou d'un groupe, un seul à la fois.
_Avoid_ : annonce, sujet

**Activité** :
Ce qui s'est passé dans la messagerie et me concerne, sur 30 jours.
_Avoid_ : à faire (la cloche de Jini)

**Carte** :
Aperçu cliquable d'un objet de Jini dans un message ; ne donne aucun droit sur l'objet.

**Onglet** (d'un canal) :
Vue d'un module de Jini (budget, dépenses, documents) dans le canal d'un pôle ; visible seulement par qui y a déjà droit.

**Citation** :
Réponse à un message précis, qui le rappelle dans la conversation.
_Avoid_ : fil

**Fil** :
Suite de réponses rattachée à un message d'un canal, à part du canal.

**Sourdine** :
Réglage personnel qui coupe les notifications d'une conversation.

**Sondage** :
Question rapide dans une conversation ; ni vote de la société, ni décision.
_Avoid_ : vote, consultation (module K)

**Statut** (d'une personne) :
Texte qu'une personne affiche sur elle-même, avec une date de fin.
_Avoid_ : présence (« En ligne », calculée par Jini)

## Identifiants dans le code

Règle (CLAUDE.md) : **le code est en anglais** (modules, classes, fonctions, variables, paramètres, constantes, noms des tests, tables, colonnes, routes, clés JSON et de journal, variables d'environnement, valeurs stockées). **Les commentaires, les docstrings et les textes affichés restent en français.** Chaque terme métier a un identifiant anglais, pris dans le vocabulaire standard du droit des sociétés et de la finance. On l'emploie partout dans le code. Un nouveau terme reçoit son identifiant ici avant d'être codé.

### Termes

| Terme métier (interface) | Identifiant (code) |
|---|---|
| Qualité | `capacity` |
| fondateur, associé extérieur | `founder`, `external_shareholder` |
| Fonction | `function` (table `function_assignments`) |
| président, directeur général, finance | `president`, `general_manager`, `finance` |
| responsable de pôle, employé | `department_head`, `employee` |
| administrateur technique, RH | `tech_admin`, `hr` |
| Pouvoir (de validation) | `approval_power` |
| Permission, route publique | `permission`, `PUBLIC` |
| Pôle | `department` |
| Compte | `user` (table `users`) |
| Profil (données personnelles) | `person_profile` |
| Session, demande de connexion | `session`, `login_request` |
| Initialisation, exécution de l'initialisation | `bootstrap`, `bootstrap_run` |
| Confirmer, contester (l'initialisation) | `confirm`, `contest` |
| Inscription, lien d'inscription | `signup`, `signup_link` |
| Proposition, validation | `proposal`, `approval` |
| Délai d'opposition, opposition | `objection_period`, `objection` |
| Effectif, bloqué | `effective`, `blocked` |
| Registre du capital (des mouvements) | `share_register` (table `capital_events`) |
| Mouvement (de capital) | `capital_event` |
| Souscription | `subscription` |
| Libération (mouvement) | `capital_payment` |
| Capital souscrit, capital libéré, reste à libérer | `subscribed_capital`, `paid_up_capital`, `unpaid_capital` |
| Cession | `share_transfer` |
| Apport en numéraire, apport en nature | `cash_contribution`, `in_kind_contribution` |
| Levée, prix de référence | `funding_round`, `reference_price` |
| Valorisation | `valuation` |
| Programme d'investissement, phase | `investment_program`, `program_phase` |
| Catégorie d'actions | `share_class` |
| Droits de vote | `voting_rights` |
| Paramètre statutaire | `articles_parameter` (statuts = *articles of association* ; « statutory » est un faux ami) |
| Inaliénabilité | `lock_up` |
| Agrément | `approval_clause` |
| Préemption | `pre_emption_right` |
| Sortie conjointe | `tag_along` |
| Sortie forcée | `drag_along` |
| Réserve légale | `legal_reserve` |
| Dividende | `dividend` |
| Prêt d'associé (compte courant) | `shareholder_loan` |
| Réglage courant | `setting` |
| Décision (registre des décisions), procès-verbal | `decision`, `minutes` |
| Consultation écrite | `written_resolution` |
| Dépense, recette | `expense`, `revenue` |
| Correction d'une dépense payée | `expense_correction` |
| Demande de dépense | `expense_request` |
| Avance de frais (versée avant l'achat) ; jamais « avance » seule, qui désigne l'avance sur salaire | `advance` |
| Bénéficiaire extérieur | `external_payee` |
| Échéancier, versement prévu | `installments`, `installment` |
| Surplus d'une demande | `surplus` |
| Engagé (accordé, pas encore versé) | `engaged` |
| Annuler sa dépense (auteur) | `withdraw` |
| Distribution corrigée ; elle en corrige une autre | `corrected` ; `corrects_id` |
| Note de frais | `expense_claim` |
| Engagement récurrent | `recurring_commitment` |
| Rapprochement (bancaire) | `bank_reconciliation` |
| Clôture (mensuelle) | `period_close` |
| Rapport mensuel | `monthly_report` |
| Signalement | `report` |
| Écriture de correction | `correcting_entry` |
| Pourquoi | `rationale` |
| Journal d'audit | `audit_log` (table `audit_events`) |
| Chaîne, ancrage | `chain`, `anchor` |
| Alerte d'intégrité | `integrity_alert` |
| Conservation, purge | `retention`, `purge` |
| Analyse des menaces | `threat_analysis` |
| Conversation, participant | `conversation`, `participant` |
| Message privé, groupe, canal | `direct`, `group`, `channel` |
| Équipe | `team` |
| Règle d'une équipe ; exclure, réintégrer | `rule` ; `exclude`, `readmit` |
| Message, mention, carte | `message`, `mention`, `card` |
| Message signalé | `message_report` |
| Citation, réaction | `reply`, `reaction` |
| Épinglé, sourdine, non lu | `pinned`, `muted`, `unread` |
| Propriétaire, canal privé | `owner`, `private channel` |
| Fermer, fermé ; masquer un canal | `close`, `closed` ; `hide`, `hidden` |
| Activité ; bandeau | `activity` ; `banner` |
| Présence, « Vu », « est en train d'écrire » | `presence`, `read_receipt`, `typing` |
| Coche : envoyé, arrivé, lu par tous ; « Vu par » | `tick` : `sent`, `arrived`, `read` ; `message_reads` |
| Statut personnalisé | `custom_status` |
| Transférer, message enregistré | `forward`, `saved_message` |
| Important, urgent | `important`, `urgent` |
| Sondage, onglet | `poll`, `channel_tab` |
| Envoi différé, rappel | `scheduled_message`, `message_reminder` |

### Valeurs (statuts et types de la SPEC)

| Domaine | Libellé (interface) → valeur (code) |
|---|---|
| Mouvement de capital | souscription → `subscription` ; libération → `capital_payment` ; cession → `share_transfer` ; apport en numéraire → `cash_contribution` ; apport en nature → `in_kind_contribution` ; correction → `correction` |
| Cession (étapes) | intention → `intent` ; inaliénabilité → `lock_up` ; agrément → `approval_clause` ; préemption → `pre_emption_right` ; expertise → `expert_valuation` ; sortie conjointe → `tag_along` ; acquéreur désigné → `buyer_designated` ; documents générés → `documents_generated` ; signé → `signed` ; proposé au registre → `register_proposed` ; en opposition → `in_objection` ; inscrit → `registered` ; formalités → `formalities` ; terminé → `completed` ; annulé → `cancelled` |
| Dépense (validation) | brouillon → `draft` ; soumise → `submitted` ; validée → `approved` ; refusée → `rejected` ; bloquée → `blocked` ; annulée par l'auteur → `cancelled` |
| Demande de dépense | à valider → `submitted` ; à valider par le Président → `partially_approved` ; accordée → `approved` ; en cours de paiement → `paying` ; à justifier → `to_justify` ; clôturée → `closed` ; refusée → `rejected` ; annulée → `cancelled` ; expirée → `expired` ; bloquée → `blocked` |
| Dépense (paiement) | à payer → `to_pay` ; payée → `paid` ; en retard → `overdue` ; annulée → `cancelled` |
| Paie (élément du mois) | prime → `bonus` ; heures supplémentaires → `overtime` ; absence → `absence` ; congé → `leave` ; avance → `advance` |
| Contrat d'une personne | CDI → `permanent` ; CDD → `fixed_term` ; stage → `internship` ; autre → `other` |
| Modèle de document | provisoire → `provisional` ; validé → `validated` |
| Engagement récurrent | actif → `active` ; suspendu → `suspended` ; arrêté → `stopped` |
| Bien (état) | neuf → `new` ; bon → `good` ; à réparer → `needs_repair` ; hors service → `out_of_service` ; vendu → `sold` |
| Bien (origine) | achat → `purchase` ; don → `donation` ; apport en nature → `in_kind_contribution` |
| Étape d'un objectif (« déclinaison » dans la SPEC) | `objective_item` |
| Objectif (statut) | à faire → `to_do` ; en cours → `in_progress` ; bloqué → `blocked` ; atteint → `achieved` ; abandonné → `abandoned` |
| Objectif (priorité) | basse → `low` ; moyenne → `medium` ; haute → `high` ; urgente → `urgent` |
| Confidentialité | tous → `all` ; direction et associés → `management_and_shareholders` ; fondateurs → `founders` |
| Signalement (type) | contestation → `dispute` ; erreur → `error` ; oubli → `omission` ; anomalie → `anomaly` |
| Signalement (statut) | ouvert → `open` ; en examen → `under_review` ; résolu → `resolved` ; rejeté → `rejected` |
| Modèle de document | provisoire → `provisional` ; validé → `validated` |
| Partenariat | visé → `targeted` ; en discussion → `in_discussion` ; à signer → `to_sign` ; signé → `signed` ; terminé → `ended` |
| Action sur un document | signer → `sign` ; démarche → `procedure` ; information → `information` |
