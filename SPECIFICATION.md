# Jini : spécification fonctionnelle et technique

> **Document de référence** de l'outil interne de TaxiPay. Il décrit ce qu'il faut construire. Le **pourquoi** de chaque choix est dans [`docs/DECISIONS.md`](docs/DECISIONS.md) (séance de cadrage, D1 à D52) puis dans les ADR de [`docs/adr/`](docs/adr/) ; chaque règle cite sa décision (`Dxx` ou `ADR-NNNN`). Vocabulaire : [`GLOSSARY.md`](GLOSSARY.md).
>
> Statuts des exigences :
> - **[VALIDÉ]** : décidé, à respecter tel quel.
> - **[PROVISOIRE]** : appliqué maintenant, révision attendue ; le code doit rendre le changement facile (D24).
> - **[RECOMMANDÉ]** : choix technique proposé, ajustable si une meilleure solution est justifiée dans une PR.
> - **[À DÉFINIR]** : information manquante. **Ne jamais inventer** : poser la question avant d'implémenter.
>
> Dernière mise à jour : 25 décembre 2026 (§6.C : demandes de dépense, ADR-0066).

---

## Sommaire

1. Contexte et objectifs
2. Lexique
3. Acteurs et pouvoirs
4. Règles transverses
5. Circuits de validation
6. Modules fonctionnels (A à L)
7. Paramètres statutaires et réglages
8. Modèle de données
9. Règles de gestion
10. Sécurité
11. Données personnelles et conformité
12. Architecture et exploitation
13. Lots
14. Définition de « terminé » et workflow
15. Points ouverts

---

## 1. Contexte et objectifs

### 1.1 Constat
Les associés de TaxiPay, fondateurs compris, n'ont pas de visibilité réelle sur ce qui se passe dans l'entreprise : flux financiers, acquisitions, part de chacun, investissements, dépenses.

### 1.2 Objectif [VALIDÉ]
Un outil interne de gestion, **Jini**, qui apporte :
- **transparence** : chacun voit ce qu'il doit voir selon son rôle ;
- **traçabilité** : qui a fait quoi, quand, pourquoi, avant / après, de façon **vérifiable** (D4, D13) ;
- **meilleure gestion et structuration** de l'entreprise ;
- **sans ingérence ni désordre** : des droits limités et cohérents avec les responsabilités.

L'outil doit être **pratique, agréable, simple** et réellement adopté. Le principal risque du projet est l'adoption, pas la technique : si saisir une dépense prend plus de temps qu'un message WhatsApp, l'outil restera vide.

### 1.3 Contexte de l'entreprise [VALIDÉ]
- **SAS de droit gabonais** (droit OHADA). Formalités : ANPI, RCCM.
- Certains fondateurs et associés **résident en France**.
- **Devise de référence et d'affichage : XAF**. Saisie en EUR possible (D27).
- **Moins de 100 utilisateurs**, croissance incertaine.
- **Pôles actuels** : technique, communication, finance. Juridique et autres possibles plus tard. Les pôles sont des données configurables.
- **Un compte bancaire** : BGFI Gabon.
- **4 fondateurs** après la refonte des statuts et du pacte, en cours (points ouverts).
- **Pas d'avocat** : les choix juridiques sont prudents et révisables (D47, D51).
- Pas de droits de vote différenciés hors des mécanismes statutaires : **% du capital = % des droits de vote**, sauf pondérations prévues par les statuts (actions « non diluables » pour l'élection du Président, section 7).

### 1.4 Stratégie produit [VALIDÉ]
- **Développement sur mesure**, sans abonnement à un logiciel tiers (D1).
- **Web d'abord**, responsive, utilisable sur téléphone via le navigateur.
- **Application mobile ensuite** (React Native + Expo envisagé) sur **la même API**. Toutes les règles métier vivent dans le backend, jamais uniquement dans le frontend.
- **Tout le périmètre** est construit (D7), lot par lot, avec une mise en service réelle du capital dès qu'il est prêt puis une livraison à la fin de chaque lot (D14).

### 1.5 Conditions de réussite [VALIDÉ]
- L'outil est plus rapide que l'habitude actuelle (photo du justificatif depuis le téléphone, pré-remplissage).
- La direction décide la règle « pas de paiement ni de remboursement sans saisie dans l'outil » (D3).
- Chaque livraison est réellement utilisée avant d'élargir.

---

## 2. Lexique

Le vocabulaire du projet est dans [`GLOSSARY.md`](GLOSSARY.md). Il s'applique au code, aux tickets, aux tests et à l'interface.

---

## 3. Acteurs et pouvoirs

### 3.1 Qualités et fonctions [VALIDÉ]
Une personne cumule des **qualités** (liées au capital) et des **fonctions** (liées à un poste). **Ses droits sont la somme de ses qualités actives et de ses fonctions en cours**, calculés côté serveur à chaque requête (RG-01).

- Les fonctions sont **datées** (début, fin) et rattachées à la **décision de nomination**. L'historique garde qui occupait quelle fonction à quelle date : on sait toujours à quel titre une validation a été faite.
- Le **Président n'est pas forcément un fondateur** et peut changer. Un Président fondateur cumule les deux ensembles de droits.
- Le **comptable fait partie du pôle finance** et exerce la fonction `finance` ; il est **interne uniquement** (D21). D'autres postes pourront s'ajouter au pôle finance.
- `general_manager` : fonction optionnelle, droits **[À DÉFINIR selon les nouveaux statuts]** (D40).
- `hr` : fonction future, qui pourra demander l'inscription d'employés (D33).
- **Fin de mandat** : les droits de la fonction disparaissent, les validations en attente passent au nouveau titulaire, la personne garde ses qualités.
- **Sortie du capital** : un associé ou fondateur qui cède **toutes** ses actions perd ses droits liés à la qualité ; s'il n'a aucune fonction, son compte est désactivé. L'historique reste intact (« ancien associé », « ancien fondateur »). Il reçoit une copie des documents qui le concernent. La sortie est déclenchée automatiquement quand la cession de ses dernières actions devient effective (RG-29).

### 3.2 Matrice de visibilité [VALIDÉ]

| Rôle | Voit | Peut faire |
|---|---|---|
| **Fondateur** | Tout, en détail, **sauf** le détail des salaires par poste, les fiches contrat et les fiches de paie | Inscrire ou confirmer la nomination et la fin de la présidence (§5.4, ADR-0017) ; S'opposer à une opération sensible pendant le délai d'opposition (D29) ; traiter, à tour de rôle, les signalements sur le capital (D39) ; exporter le registre du capital ; voir les objectifs et documents de niveau « fondateurs » ; recevoir les ancrages et traiter les alertes d'intégrité (à deux) |
| **Associé extérieur** | Répartition du capital ; **ses** investissements en détail (souscrit, libéré, reste à libérer, justificatifs) ; finances **en totaux** (mois, catégorie, pôle) ; utilisation de son argent par programme ; dépenses **au-dessus du seuil de visibilité** (totaux seulement tant que le seuil n'est pas fixé, D28) ; rapport mensuel | Consulter ; vérifier ses lignes ; signaler sur **ses propres** lignes d'investissement |
| **Président** | Finances en détail (tous les pôles), postes et rémunérations en détail, fiches contrat et fiches de paie, capital (répartition, mouvements, justificatifs) | Valider les mouvements de capital (D22) ; inscrire ou confirmer les décisions du registre, dont découlent fonctions et qualités (ADR-0017) ; seconde validation des dépenses au-dessus du seuil (D23) ; modifier les réglages courants (tracé, avec pourquoi) ; demander l'inscription d'employés ; **n'accède pas** aux objectifs et documents « fondateurs » ni à l'export du registre, sauf s'il est fondateur |
| **Finance** | Dépenses, recettes, relevés, budgets, postes et rémunérations, fiches contrat et fiches de paie, registre du capital et justificatifs, RIB des employés (D47) | Proposer et valider les mouvements de capital (D21, D22) ; inscrire les décisions du registre, confirmées ensuite par le Président (ADR-0017) ; valider des dépenses en recours (D23) ; payer, marquer payé, importer le relevé, rapprocher, saisir les recettes ; préparer la paie ; traiter les signalements sur les dépenses (D39) ; proposer les corrections après clôture (D32) |
| **Responsable de pôle** | Dépenses et budget **de son pôle**, objectifs visibles | Valider ou refuser (avec motif) les dépenses de son pôle, sauf les siennes |
| **Employé** | **Ses propres** dépenses, ses fiches de paie, objectifs visibles selon confidentialité, ses documents et actions | Saisir ses dépenses et notes de frais, signer, réaliser ses actions assignées, signaler une anomalie sur ce qu'il voit |
| **Administrateur technique** | État technique des comptes (dernière connexion, passkeys, invitation en attente), nom et membres des équipes communes manuelles, quatre réglages techniques (taille des fichiers, durée d'un lien d'inscription, équipes et canaux créés par personne) | Inscrire un employé sans pouvoir, changer le pôle d'un employé qu'il a inscrit, renvoyer une invitation jamais utilisée ; créer, renommer, fermer les équipes communes manuelles, tenir leurs membres et propriétaires **sans lire leurs messages ni s'y ajouter** ; changer ses quatre réglages ; Président et fondateurs prévenus (ADR-0062) ; aucun rôle dans les pouvoirs et qualités (ADR-0017) ; **aucun accès automatique aux données métier** ; **ne peut jamais s'attribuer une fonction métier ni un pouvoir de validation** (D33) |

**Demandes de dépense** (#249, ADR-0066) : les mêmes personnes que pour une dépense ; en plus, la personne pour qui la demande est faite. **Coordonnées d'un bénéficiaire extérieur** : la finance seule, chaque lecture auditée ; les autres voient son nom et s'il est vérifié.

### 3.3 Salaires [VALIDÉ]
- **Jamais nominatifs** dans les vues partagées.
- Direction (Président, directeur général), finance et fondateurs : masse salariale **totale et par pôle**, quel que soit le nombre de personnes du pôle, budget comparé au réel ; ni nom ni poste (porteur, 22/12/2026).
- Détail par poste, fiches contrat, fiches de paie : uniquement le **Président** et la fonction **finance** (et l'employé pour les siennes). Raison : dans une petite équipe, un poste correspond à une personne identifiable.

### 3.4 Inscription des personnes [VALIDÉ]
Jini **ne gère pas le recrutement** : le Président (plus tard la fonction RH) recrute, l'outil inscrit (D33).

| Cas | Comment | Contrôle |
|---|---|---|
| **Initialisation** (une seule fois) | Commande à usage unique, à partir d'un fichier relu par le Président et au moins un fondateur : premiers comptes, qualités et fonctions (dont la fonction finance, D30) | Entièrement tracée et ancrée, puis désactivée définitivement (D34) ; les droits restent **en attente** jusqu'à la confirmation, dans Jini, du Président et d'un fondateur (deux personnes différentes) ; une contestation motivée la bloque et permet une nouvelle initialisation (ADR-0022) |
| **Fondateur ou associé connu** | Listé dans le fichier d'initialisation ; invitation par mail ; la personne active elle-même son compte (**une passkey**, d'autres au choix, mot de passe facultatif) | D52, ADR-0024, ADR-0050 |
| **Fondateur ou associé non listé** | S'inscrit via un **lien d'inscription à durée limitée** partagé par le Président ; le compte n'a **aucun droit** et reste en attente ; rattaché ensuite à sa ligne d'actionnaire, la qualité découle d'une décision du registre (§5.4) | D52 ; inscriptions en double ou inconnues signalées et rejetées avec motif |
| **Employé sans pouvoir** | Inscrit directement par l'administrateur technique, Président et fondateurs prévenus (ADR-0062) ; invitation par mail ; rattachement à un pôle | Tracé ; pas de double validation ni de délai d'opposition |
| **Pouvoir ou qualité** | Découle d'une décision votée hors de Jini, inscrite au registre (§5.4) | Inscrite par le Président (effet immédiat) ou par la finance (confirmée par le Président) ; trace chaînée, ancrage |

Pas d'inscription libre en dehors du lien à durée limitée. La désactivation d'un compte se fait dans Zitadel **et** dans l'application.

### 3.5 Départ d'un collaborateur [VALIDÉ]
Avant la fermeture du compte, l'outil liste ses **biens attribués**, ses **validations en attente**, ses **partenariats** (référent) et ses **actions assignées** pour réattribution. L'employé reçoit une copie de toutes ses fiches de paie. Le compte est désactivé ; ses données personnelles sont anonymisées à l'issue de la durée de conservation (D48).

---

## 4. Règles transverses

### 4.1 Le « pourquoi » [VALIDÉ]
- **Obligatoire** (une phrase suffit) partout où l'argent bouge ou une décision est prise : dépense, dépense à venir, acquisition de bien, poste budgété, engagement récurrent, programme d'investissement, levée et prix de référence, prêt d'associé, refus d'une validation, opposition, écriture de correction, changement de réglage ou de paramètre statutaire, passage d'un bien à « hors service » ou « vendu », abandon d'un objectif, intérêt d'un partenariat, prime et avance sur salaire.
- **Optionnel** ailleurs.
- **Exception** : les dividendes n'ont pas de pourquoi libre ; ils portent un **lien obligatoire vers la décision** qui les a votés.
- Une dépense ou un achat peut être rattaché à un **objectif** ou à un **programme d'investissement** (« à quoi a servi l'argent ? »).
- Un pourquoi qui ne change pas (engagement récurrent) est saisi **une seule fois** et réutilisé.
- L'interface propose des **suggestions** tirées de l'historique.
- Les champs libres inscrits dans une chaîne (motifs, pourquoi) affichent un rappel : **pas de données personnelles** (D48).

### 4.2 Rien ne s'efface [VALIDÉ]
- Aucune donnée métier n'est supprimée ni réécrite. Une erreur se corrige par une **écriture de correction** liée, avec pourquoi (RG-03).
- La suppression est **interdite par les droits de la base**, pas seulement par le code (D42).
- Le capital fonctionne comme un **registre d'événements** : la répartition est **calculée** à partir des mouvements effectifs, jamais stockée comme un nombre modifiable.
- La rectification de données personnelles passe aussi par une correction (D48).
- **Seule exception : la messagerie** (§6.L, ADR-0053). Le contenu d'un message supprimé par son auteur est effacé après 30 jours, par le rôle de purge ; la ligne reste, vidée de son contenu.

### 4.3 Journal d'audit [VALIDÉ]
- Toute action sensible est tracée : **qui, quoi, quand, sur quelle ressource, état avant, état après, pourquoi**, adresse IP, appareil.
- Inclut les **consultations et téléchargements** de documents confidentiels, de fiches de paie et les exports.
- **Chaîné** et **ancré** (section 10.4) ; ne contient que des identifiants internes (D48).
- Trois catégories séparées : événements métier, événements de sécurité, journaux techniques (ces derniers hors chaîne).

### 4.4 Signalements [VALIDÉ]
- Bouton **« Signaler »** :
  - sur les **lignes d'investissement** : `dispute` (montant, prix, date, nombre d'actions), `error`, `omission` ;
  - sur les **dépenses et recettes** : `anomaly` (doublon, montant différent du justificatif, justificatif manquant ou incohérent).
- **Qui peut signaler** : chaque actionnaire sur ses propres lignes d'investissement, les fondateurs sur toutes ; pour les finances, les personnes qui voient la ligne.
- **Pourquoi obligatoire**, justificatif possible.
- Statuts : `open` → `under_review` → `resolved` ou `rejected` (motif obligatoire). Fil de discussion.
- **La donnée n'est pas modifiée pendant l'examen** ; badge « contestée » visible par ceux qui la voient.
- **Qui traite** : section 5.6 (D39).
- Résolution acceptée → **écriture de correction** par le circuit de l'objet corrigé.
- Un **oubli** ne s'enregistre jamais tout seul : il suit le circuit normal d'un nouveau mouvement.
- Sans réponse : rappel à **7 jours**, puis remontée au registre des décisions à **14 jours** (ADR-0032).
- **Hors périmètre** : contester l'**opportunité** d'une dépense. Ce désaccord se traite en direction ou en assemblée et peut finir au registre des décisions.

### 4.5 Clôture mensuelle [VALIDÉ] (D17)
- **Clôture calendaire** : le mois M est clôturé à la **fin du mois M+1** (délai réglable : réglage `closing_lag_months`, ADR-0039). Une correction d'un mois figé porte sur le premier mois ouvert.
- Avant la clôture, une dépense ou une recette du mois M peut être signalée ; après, le mois est **figé** et seule une écriture de correction est possible (circuit 5.3).
- Rapport mensuel **provisoire**, puis **définitif** à la clôture.
- Une dépense validée après la clôture de son mois est rattachée au **mois ouvert**.
- Délai de signalement sur les **investissements** : **30 jours** après que la ligne est effective ; ensuite, correction par le circuit 5.2 (ADR-0032).

### 4.6 Saisie minimale [VALIDÉ]
Principe : **l'utilisateur ne saisit que ce qui varie ou ce que lui seul peut savoir.**
- Pré-remplissage : date du jour, auteur, pôle de l'utilisateur, devise XAF, catégorie suggérée d'après l'historique.
- Une saisie, plusieurs effets : un achat crée la dépense **et** le bien ; un engagement récurrent génère seul ses dépenses.
- **Brouillons** : commencer sur téléphone, terminer plus tard.
- Chaque champ obligatoire justifie sa présence, sinon il disparaît.
- Plus tard : lecture automatique des factures pour pré-remplir montant et date.

### 4.7 Fichiers et justificatifs [VALIDÉ]
- Téléversables depuis ordinateur et téléphone (photo).
- Formats : **PDF, JPG, PNG, HEIC, DOCX, XLSX** ; tout le reste est refusé.
- Vérification du **type réel** (magic bytes), taille maximale **20 Mo** (validée par le porteur le 15 novembre 2026, réglage modifiable par le Président, ADR-0026), nom régénéré, jamais exécutés, stockage privé, aperçu direct pour PDF et images.
- Servis par **liens temporaires** après vérification des droits ; chaque téléchargement de document confidentiel est audité (RG-19).

### 4.8 Interface par rôle [VALIDÉ]
- Le **menu n'affiche que les modules accessibles**.
- **Accueil** = **« À faire pour moi »** (validations, oppositions possibles, justificatifs manquants, documents à signer, démarches, signalements à traiter, lignes à vérifier, confirmations de renouvellement, échéances de libération) + **tableau de bord court adapté au rôle** :
  - Employé : mes dépenses en attente, mes justificatifs manquants, objectifs de mon pôle.
  - Responsable de pôle : dépenses à valider, budget du pôle, objectifs.
  - Associé extérieur : répartition du capital, mes investissements (souscrit, libéré, reste), dernières décisions, rapport mensuel.
  - Fondateur : trésorerie, alertes (dont intégrité), opérations en délai d'opposition, signalements ouverts.
  - Président : trésorerie, validations en attente, budgets des pôles, alertes, avancement des objectifs, signalements ouverts.
  - Finance : paiements à faire, rapprochements, mouvements de capital à proposer ou valider, paie du mois.
- Vue simple par défaut, détail en un clic. Interface en **français**, montants en XAF avec séparateurs de milliers.
- **Fluidité** (#247, ADR-0064) : une page se prépare quand on s'apprête à l'ouvrir, et l'ancienne reste affichée jusqu'à elle. Un geste sans conséquence (message, réaction, vote, épingle, lecture, étape cochée) se voit aussitôt et revient s'il est refusé, sans rien perdre ; **jamais** une validation, un paiement, le capital, une signature ou un réglage. Rien de ce que Jini a lu n'est écrit sur l'appareil. Au téléphone : moins de 170 Ko de code par page et 95 sur 100 au moins à Lighthouse, vérifiés par la CI.

### 4.9 Mode d'emploi par rôle [VALIDÉ]
- **Un seul guide**, découpé par fonctionnalité ; chaque section est associée à une **permission** ; l'application n'affiche que les sections correspondant aux droits, sans doublon pour les rôles cumulés.
- **Visite guidée** à la première connexion (3 ou 4 étapes, adaptée au rôle), avec la **notice d'information** sur les données personnelles (section 11).
- **Aide contextuelle** : icône « ? » ouvrant la bonne section.
- Une fonctionnalité n'est **pas terminée** tant que sa section du guide n'est pas écrite.

### 4.10 Notifications [VALIDÉ]
- Dans l'outil et par mail, via une **interface d'envoi remplaçable** (Netim au départ, D26).
- Les mails ne contiennent **pas de données sensibles** : un lien vers l'outil. Exceptions : le code de signature des externes, l'empreinte d'ancrage envoyée aux fondateurs, la copie du document signé envoyée à chaque signataire (D15).
- **Aucun texte libre** : chaque mail est un **modèle typé** dont les variables ont un format strict validé (empreinte = 64 caractères hexadécimaux, code = 6 chiffres, chemin interne à Jini, pièce jointe PDF vérifiée sur son contenu) ; une variable mal formée est refusée avant tout envoi (ADR-0008).
- **Messagerie** (§6.L) : la notification sur l'appareil montre l'expéditeur et le début du message ; un mail n'en contient jamais le texte (ADR-0053).

---

## 5. Circuits de validation [PROVISOIRE]

> Tous les circuits sont **provisoires** et vont évoluer. Ils sont codés dans **un seul module de politiques**, testés par **tableaux de cas** (D24). Un changement de circuit = une PR qui met à jour cette section, le module et ses tests.

### 5.1 Principe commun [VALIDÉ, définitif]
1. **Personne ne valide sa propre opération.**
2. Quand deux validations sont exigées, elles viennent de **deux personnes différentes**, toutes deux différentes de l'auteur.
3. **Personne d'éligible** → l'opération est **bloquée** et une **alerte** est envoyée. Jamais de validation automatique.
4. Chaque proposition, validation, refus, opposition est une **entrée d'événement chaînée** (D42) ; le statut est calculé.
5. Chaque validation sensible exige une **authentification récente avec second facteur** (RG-22).
7. **Droits des rôles réglables** (porteur, 18/11/2026, ADR-0044) : une décision du registre, toujours confirmée par un fondateur (jamais par le Président seul), accorde ou retire un droit à un rôle. Garde-fous fixes : l'administrateur technique sans droit métier ; les droits de base ; le registre des décisions toujours accessible au Président et aux fondateurs ; les moyens de remboursement à la finance seule.
6. **Circuits réglables** (porteur, 18/11/2026, ADR-0043) : pour les dépenses (§5.3) et les mouvements de capital (§5.2), le Président règle dans Jini, avec un pourquoi, qui valide à chaque étape (rôles par ordre de recours), combien de personnes différentes, et quelles étapes ne s'appliquent qu'au-dessus du seuil. Les circuits décrits ci-dessous sont les valeurs de départ. Les points 1 à 5 ne se règlent pas.

### 5.2 Capital (D20, D22, D29, D31)
Un seul circuit pour **tous** les mouvements : import initial, souscription, libération, cession, apport, correction.

| Étape | Qui |
|---|---|
| Proposition | Fonction `finance` |
| Validation | `president` |
| Opposition | Tout fondateur, pendant **7 jours** (réglable) ; suspension avec motif → renvoi au registre des décisions |
| Effectif | À l'issue du délai sans suspension ; ancrage immédiat |
| Vérification | L'associé concerné vérifie sa ligne avec les justificatifs ; peut contester ou signaler. Sans réponse : relances, la ligne reste « non vérifiée ». **Jamais de confirmation automatique.** |

**Cas particuliers**

| Situation | Règle |
|---|---|
| Le Président ou la personne finance est **partie** au mouvement (cession, souscription…) | L'autre valide, avec un **second membre du pôle finance** s'il existe ; sinon blocage et alerte |
| Fonction finance vacante | Recours au Président ou à un autre membre du pôle finance, dans le respect de 5.1 ; sinon blocage et alerte (D30) |
| Opération suspendue | Reste suspendue jusqu'à une décision inscrite au registre, qui la lève ou l'annule |
| Opposition levée | Un nouveau délai de **3 jours** (réglable, séparé du délai de 7 jours) court à partir de la levée, sans raccourcir le premier ; tous les fondateurs sont notifiés de nouveau ; une nouvelle opposition motivée reste possible pendant ce délai (porteur, 24/12/2026, ADR-0057) |

### 5.3 Dépenses (D23) et corrections (D32)

| Situation | Premier valideur | Second valideur (au-dessus du seuil) |
|---|---|---|
| Cas normal | Responsable du pôle | Président |
| L'auteur est le responsable du pôle, ou le pôle n'a pas de responsable | Un membre du pôle finance | Président |
| Le Président est l'auteur ou a déjà validé | (selon les lignes ci-dessus) | Un membre du pôle finance |

- Les deux valideurs sont toujours deux personnes différentes de l'auteur. Personne d'éligible → blocage et alerte.
- **Pas de fondateur** dans le circuit des dépenses.
- Refus : **motif obligatoire**.
- **Annulation par l'auteur**, avec un pourquoi, tant que la validation n'est pas finie (RG-52). Ensuite, la finance seule annule, avant le paiement.
- Seuil de double validation : réglage courant, 1 000 000 XAF (ADR-0031).
- **Budget du mois dépassé** : le Président valide aussi, même sous le seuil, pour une demande comme pour une dépense déjà payée (RG-61, porteur, 25/12/2026, ADR-0066).
- **Demande de dépense** : même circuit, avant l'achat. Une personne liée au bénéficiaire ne décide pas ; le circuit passe au suivant (RG-62). Les versements d'une demande accordée ne se valident pas une seconde fois (RG-63).
- **Correction après clôture** : même circuit que l'objet corrigé. Dépense : la finance propose, le Président valide. Capital : circuit 5.2. Une dépense **déjà payée** au mauvais montant se corrige de la même façon, mois clos ou non : une écriture liée porte la différence et son pourquoi, et ne compte qu'une fois validée, dans le mois de la dépense ou, s'il est clos, dans le premier mois ouvert (porteur, 23/12/2026, ADR-0055).

### 5.4 Pouvoirs et qualités (D33, D52, ADR-0017)

**Le pouvoir ne s'attribue pas dans Jini.** Il se décide hors de l'outil (vote, assemblée, procès-verbal). Jini enregistre la décision au **registre des décisions**, et **les fonctions et qualités en découlent** : il n'existe pas d'opération séparée d'attribution.

| Opération | Inscription | Confirmation | Délai d'opposition | Ancrage |
|---|---|---|---|---|
| Inscription d'un employé sans pouvoir | Administrateur technique (Président et fondateurs prévenus, ADR-0062) | — | — | — |
| **Nomination ou fin de la présidence** (`president`) | Un **fondateur**, y compris pour lui-même, avec le procès-verbal | Un **autre fondateur** | Non | Immédiat |
| Décision qui nomme ou met fin à une autre fonction (`finance`, `department_head`, `general_manager`) ou qui attribue une qualité (fondateur, associé, dont le rattachement d'un compte inscrit par lien), inscrite par le **Président** | `president`, avec le procès-verbal | Aucune : **effet immédiat** | Non | Immédiat |
| La même décision, inscrite par la **finance** | `finance`, avec le procès-verbal | `president` | Non | Immédiat |

- La **présidence** (nomination, fin de mandat, révocation) est inscrite par un fondateur et prend effet à la **confirmation d'un autre fondateur**. Une autre décision inscrite par le Président prend effet **tout de suite** ; inscrite par la finance, elle prend effet **à la confirmation du Président** (décisions du porteur du 10 novembre 2026).
- Personne ne confirme sa propre inscription, ni une décision qui le nomme ou met fin à sa fonction (§5.1). Personne d'éligible pour confirmer → blocage et alerte.
- **Tous les fondateurs sont prévenus** (mail sans nom) quand l'auteur d'une décision se nomme lui-même, ou qu'une décision donne ou retire un rôle sensible (fondateur, Président, finance, administrateur technique) ; l'effet reste celui du tableau (porteur, 22/12/2026, audit E4).
- L'administrateur technique n'a **aucun rôle** dans les pouvoirs et qualités. Il ne s'attribue jamais une fonction métier ni un pouvoir de validation.
- Exception unique : l'**initialisation** (§3.4, D34) crée les premières fonctions et qualités, à partir d'un fichier relu par le Président et au moins un fondateur ; elles n'ouvrent de droit qu'après la confirmation des deux dans Jini (ADR-0022).
- Le mode d'élection et la durée du mandat du Président sont des **paramètres statutaires** (section 7) ; l'outil enregistre la décision et la fin de mandat.

### 5.5 Paramètres statutaires (D37)
Modifier un paramètre statutaire (section 7.1) exige : **lien vers une décision**, circuit 5.2 (finance propose, Président valide), **délai d'opposition**, **ancrage immédiat**. Les **réglages courants** (section 7.2) sont modifiés par le Président, avec pourquoi, audités et ancrés.

### 5.6 Traitement des signalements (D39)
Un signalement est traité par une personne qui **n'a ni proposé ni validé** l'opération visée.

| Objet | Qui traite | Recours |
|---|---|---|
| Capital | Un **fondateur non concerné**, désigné par l'outil à tour de rôle | Personne d'éligible → registre des décisions |
| Dépense ou recette | Un membre du pôle finance qui n'a pas validé, sinon le Président s'il n'a pas validé (**pas de fondateur**) | Personne d'éligible → registre des décisions |

Les fondateurs sont notifiés des signalements visant la finance ou le Président.

---

## 6. Modules fonctionnels

Chaque module applique les règles transverses (section 4) et les circuits (section 5). Chaque module commence par une **analyse des menaces** (D6) et indique, pour chaque nouvelle donnée personnelle, sa finalité, qui y accède et sa durée de conservation (D51).

### A. Socle commun [VALIDÉ]
- Connexion via **Zitadel** (section 10.2) : double authentification obligatoire ; **une passkey imposée aux rôles sensibles** (une suffit, plusieurs sont possibles, ADR-0050), TOTP accepté pour les autres ; pas de SMS ; codes de secours reportés tant que la page de connexion de Zitadel ne permet pas de les saisir (ADR-0023).
- **Passkey proposée en premier à tout le monde** (activation et connexion), une passkey exigée des rôles sensibles, d'autres passkeys sur ses autres appareils au choix de chacun, en secours (ADR-0050), par « Ajouter un appareil » dans « Mon compte » : téléphone par QR code, appareil utilisé, ou autre ordinateur ouvert avec le téléphone (ADR-0065), TOTP pour les comptes non sensibles qui ont un mot de passe ; recommandation d'utiliser la passkey de son téléphone (QR code) plutôt qu'un ordinateur commun ; réinitialisation tracée si une personne perd tous ses facteurs (ADR-0014).
- Initialisation, invitations, lien d'inscription à durée limitée (section 3.4).
- Annuaire et organigramme (personnes, pôles, rôles).
- « À faire pour moi », tableau de bord par rôle, notifications (sections 4.8, 4.10).
- Guide filtré par permission, visite guidée, notice d'information.
- Départ d'un collaborateur (section 3.5) et sortie du capital (section 3.1).
- Fichiers (section 4.7), audit chaîné et ancrage (section 10.4).

### B. Capital et associés [VALIDÉ]
**Actionnaires**
- Liste et **fiche par actionnaire** : investissements (dates, prix, montants, justificatifs), **capital souscrit, libéré, reste à libérer avec échéance** (D41), part actuelle, programmes financés, dividendes reçus. (Droits de vote : hors du cœur, à reprendre avec les nouveaux statuts, porteur 18/11/2026.)
- Le type d'actionnaire (fondateur, associé extérieur) est saisi à l'enregistrement (il détermine le prix de référence applicable) mais n'est pas mis en avant dans les vues principales. Statut éventuel de « Fondateur principal » si les nouveaux statuts le conservent **[À DÉFINIR]**.

**Registre des mouvements**
- Types : `subscription`, `capital_payment` (rattachée à une souscription, avec justificatif bancaire), `share_transfer`, `cash_contribution`, `in_kind_contribution` (technologique ou matériel), `correction`.
- Chaque mouvement : actionnaire(s), nombre d'actions, catégorie d'actions éventuelle, **prix unitaire figé**, montant d'origine, devise, montant XAF, levée et programme liés, justificatifs, pourquoi.
- Circuit : section 5.2. La répartition ne change que quand le mouvement devient **effectif**.
- Un apport en nature **matériel** crée la fiche du bien dans le patrimoine. Valorisation des apports en nature : **paramètre statutaire** (accord unanime des associés suggéré ; rapport du commissaire aux apports, expertise indépendante, facture ou devis) ; l'apport porte la décision ou le justificatif exigé par la méthode en vigueur, et sans méthode aucun apport en nature n'est proposé (porteur, 18/11/2026, ADR-0038).
- **Alerte** à l'associé (et à la finance) avant chaque échéance de libération.
- Registre **chaîné et ancré** (section 10.4).

**Programmes d'investissement**
- Ce que finance l'argent levé, découpé en **phases**, avec pourquoi. L'utilisation de l'argent d'un associé par programme est calculée à partir des **libérations**.

**Levées et prix de référence**
- Une levée a un **prix de référence par action**, fixé par une **décision**. Catégorie optionnelle (`founder`) ; catégorie vide = « s'applique à tous » (RG-08).
- Valorisation de l'entreprise optionnelle.
- Règle de décision pour l'augmentation de capital : paramètre statutaire (section 7).

**Prêts à l'entreprise** (comptes courants d'associés et prêts de tiers, porteur 17/11/2026, ADR-0036)
- Uniquement dans le sens **prêteur → entreprise** (RG-38). Prêteur : un associé (compte courant) ou un tiers sans compte Jini (son nom). Montant, date, échéance, taux convenu, conditions, remboursements (capital, intérêts), pourquoi. **Distincts du capital.**
- Le capital restant dû se calcule sur les remboursements de capital ; un remboursement au-delà est refusé. Le taux convenu est gardé ; la **méthode d'intérêts se choisit par prêt** (aucune par défaut, simples ou composés mensuels ; base 30/360 ou jours réels) : la finance la propose, le Président la valide si le réglage l'exige ; le montant affiché est indicatif (porteur, 18/11/2026, ADR-0038).

**Dividendes**
- Saisis en **choisissant la décision** d'assemblée (procès-verbal joint).
- Dotation à la **réserve légale** d'abord (taux et plafond : paramètres statutaires ; **tant qu'ils ne sont pas saisis, aucune distribution n'est possible**, porteur 17/11/2026), puis répartition selon la **règle des statuts, elle-même paramètre** (au prorata des actions ou du capital libéré, **à la date de la décision** ; rien de figé, porteur 18/11/2026, ADR-0037).
- Dotation et montant sont **ceux votés** : Jini vérifie le minimum légal, le plafond et le distribuable (bénéfice + report − dotation). Une part qui ne tombe pas juste au franc près **bloque**, sans arrondi, avec le montant exact le plus proche.
- Même circuit que le capital (§5.2) : la finance propose, le Président valide, opposition des fondateurs. Un associé ne voit que ses dividendes effectifs.
- **Une seule distribution par décision et par exercice** ; une erreur se corrige par une distribution liée (RG-51). L'associé voit alors les deux, la première marquée « Corrigée ».

**Graphiques** : répartition, évolution dans le temps, souscrit et libéré.

**Import / export**
- **Import de l'Excel existant** : prévisualisation ligne par ligne, détection des problèmes (montant manquant, actionnaire inconnu), correction avant enregistrement. Les lignes importées sont des **mouvements proposés** qui suivent le circuit 5.2 ; chaque associé vérifie ensuite ses lignes (D20).
- **Export Excel** du registre : à la demande, **réservé aux fondateurs**, **chiffré par mot de passe** (vrai chiffrement Excel), auteur et date dans le fichier, audité et **ancré immédiatement**. Pas d'envoi par mail.

**Cession** : workflow complet au module H et section 7.1 ; au lot 2, une cession peut être inscrite comme mouvement avec ses justificatifs.

### C. Finances [VALIDÉ]
**Dépenses**
- Champs : pôle, catégorie, montant, devise (XAF ou EUR), date, description, **pourquoi**, justificatif(s), lien optionnel objectif / programme.
- Deux cas : **payée par l'entreprise** ou **avancée par un employé** (note de frais, remboursement par **virement sur le RIB** ou par **mobile money** (Airtel Money, Moov Money), selon le moyen **saisi par l'employé lui-même** ; visible en entier par la finance seule ; modification avec authentification récente, l'employé et la finance prévenus, ADR-0034).
- **Paiement** : la finance marque payée (date, référence du virement) ou annule (motif) une dépense approuvée ; jamais sa propre dépense ; personne d'éligible → blocage et alerte ; définitif, une erreur se corrige par écriture liée (ADR-0034).
- Circuit : section 5.3, puis paiement et rapprochement par la finance.
- Statuts de validation : `draft`, `submitted`, `approved`, `rejected`, `blocked`. Statuts de paiement : `to_pay`, `paid`, `overdue`, `cancelled`.
- **Dépenses à venir** : échéance et pourquoi.

**Demandes de dépense** (porteur, 25/12/2026, #249, ADR-0066)
- Parcours : demande → accord → réservation → paiement(s) → justificatifs → clôture. « Nouvelle dépense » demande d'abord, seul à l'écran, « J'ai déjà payé » ou « Demander une dépense » ; une demande dit ensuite, sans réponse proposée, si c'est un bien qui ira au patrimoine ou une dépense courante.
- Champs : description, montant estimé, devise, pôle, catégorie, pourquoi, date souhaitée, bénéficiaire (soi, un collègue, une société ou une personne extérieure), devis facultatif, lien facultatif avec un objectif, un programme ou une phase, lien avec quelqu'un de l'entreprise. Le budget restant et l'effet de la demande s'affichent aussitôt.
- **Qui paie** (`company`, `advance`, `refund`) : l'entreprise directement (proposé d'abord) ; une avance de frais ; la personne, remboursée ensuite.
- **Échéancier** accordé avec la demande ; plusieurs achats possibles ; deux pôles → deux demandes liées, chacune dans son circuit.
- Statuts, calculés : `submitted`, `partially_approved`, `approved`, `paying`, `to_justify`, `closed`, `rejected`, `cancelled`, `expired`, `blocked`.
- **Budget** : Dépensé, Engagé, Reste. L'engagé quitte le budget au versement, à la clôture, à l'annulation ou à l'expiration.
- **Avance de frais** : versée avant la date souhaitée, sinon alerte la veille au demandeur et à la finance ; justifiée ensuite (rappels J+3 et J+7 après l'achat) ; le reste est rendu, le manque complété. Jamais justifiée, elle reste visible de la finance et des fondateurs. Aucune retenue sur salaire.
- **Clôture** au montant réel. Achat durable → fiche de patrimoine préremplie, sans seconde dépense. Dépense qui revient → engagement récurrent créé à l'accord.
- **Bénéficiaires extérieurs** : nom, société ou personne, coordonnées (banque ou mobile money), à vérifier avant le premier paiement et après chaque changement ; archivés, jamais supprimés (RG-65).

**Règles automatiques**
- Seuil de double validation : 1 000 000 XAF (ADR-0031).
- **Justificatif manquant** : rappel à l'auteur à J+3, puis à l'auteur et au valideur à J+7 (ADR-0031).
- **Dépassement de budget** : alerte quand un pôle approche ou dépasse son budget.
- Réglages modifiables par le Président, **chaque modification tracée avec pourquoi** (RG-18).

**Recettes** : saisie **mensuelle** du chiffre d'affaires par la finance : montant, catégorie (chiffre d'affaires, levée de fonds, autre), période, justificatif. Une erreur se corrige par une écriture liée, qui ne peut pas rendre la recette négative (RG-45) et garde sa catégorie (RG-48).

**Relevé bancaire et rapprochement**
- **Import manuel** du relevé BGFI ; format **[À DÉFINIR]** : import **adaptable** (correspondance des colonnes configurable) pour CSV / Excel ; PDF seul → saisie manuelle.
- **Rapprochement assisté** : proposition par montant et date, confirmation en un clic par la finance.
- Chaque sortie d'argent est **justifiée** ou **non justifiée** ; les non justifiées sont mises en évidence pour les fondateurs.

**Pilotage**
- **Trésorerie prévisionnelle à 3 mois** : solde + recettes attendues − engagements − dépenses à venir ; alerte si le solde estimé devient négatif.
- **Budget mensuel par pôle** (porteur 17/11/2026), comparaison budget / réel (dépenses approuvées du mois) ; alerte au responsable du pôle et à la finance à **80 %** puis au **dépassement**.
- **Postes budgétés** avec pourquoi ; visibilité section 3.3.
- Graphiques par jour, mois, année.
- **Export comptable** (dépenses et recettes par période, avec justificatifs).
- **Rapport mensuel** pour les associés : dépenses, recettes, décisions, avancement des objectifs ; provisoire puis définitif à la clôture ; notification avec lien le 1er du mois, pas de données sensibles en pièce jointe.

### D. Engagements récurrents [VALIDÉ]
- Tout ce qui revient ou a une échéance : loyer, salaires, assurances, téléphonie, logiciels, hébergement, nom de domaine, contrats de service, location de matériel, adhésions.
- Champs : nom, type, référent, pôle, **pourquoi** (saisi une fois), périodicité, prochaine échéance, renouvellement automatique ou non, date limite de résiliation, délai de rappel, statut (`active`, `suspended`, `stopped`).
- **Montants datés** ; une occurrence utilise le montant en vigueur à sa date (RG-15). Une **correction** à la même date de début remplace le montant précédent, qui reste dans l'historique avec son pourquoi ; Jini l'annonce à la saisie. Les dépenses déjà créées avec l'ancien montant ne changent pas : Jini les **signale à la finance**, qui les corrige par le circuit habituel (porteur, 23/12/2026, ADR-0055).
- Génère automatiquement les dépenses `to_pay` (qui suivent le circuit 5.3) et alimente la trésorerie prévisionnelle.
- **Avant chaque renouvellement**, le référent reçoit « Toujours utile ? » : oui → renouvelé ; non → arrêté avant la date limite de résiliation.

### E. Patrimoine [VALIDÉ]
- Fiche par bien : nom, catégorie, photos, justificatifs, valeur, date, **état** (`new`, `good`, `needs_repair`, `out_of_service`, `sold`), **personne attributaire**, **pourquoi de l'acquisition**, lien optionnel vers un objectif.
- **Origine** : `purchase` (crée la dépense, même transaction, RG-14) ; `donation` (valeur estimée, pas de dépense) ; `in_kind_contribution` (lié au mouvement de capital) ; autres **[À DÉFINIR si nécessaire]**.
- Passage à `out_of_service` ou `sold` : pourquoi obligatoire ; historique des états.
- **Qui enregistre et gère** : réglage du Président (`asset_managers` : finance et Président, plus les responsables de pôle, ou déclaration par tous avec confirmation) ; un achat crée sa dépense, qui suit le circuit 5.3 ; le bien est confirmé quand elle est approuvée, annulé si elle est refusée (porteur, 18/11/2026, ADR-0040).
- Plus tard : véhicules et équipements liés à l'activité (entretien, assurance, kilométrage).

### F. Coffre-fort documentaire [VALIDÉ]
- Documents de l'entreprise (statuts, pacte, RCCM, contrats, assurances, pièces officielles), téléversés progressivement.
- **Public** de chaque document (porteur, 18/11/2026 : « les personnes appropriées », ADR-0043, ADR-0044) : rôles, pôles et personnes précises, pré-remplis selon la catégorie.
  - **Document de l'entreprise** : son public et les fondateurs.
  - **Document sensible** (statuts, pacte, contrats… par défaut) : jamais ouvert à tous ni à tous les employés (« les documents sensibles à l'entreprise ne doivent pas être accessibles à tout le monde »).
  - **Document personnel** (pièce d'identité, contrat de travail, ou toute personne concernée) : la personne concernée, son public et qui l'a ajouté, **pas d'office les fondateurs** (« les infos personnelles doivent le rester »).
  - Dates d'expiration et **alertes** (délai réglable).
- Chaque consultation et téléchargement est audité.
- Seul endroit où des pièces d'identité peuvent être conservées, et uniquement comme documents officiels à accès restreint (D47).
- L'application n'est **jamais la seule copie** des documents fondamentaux.

### G. Objectifs et décisions [VALIDÉ]
**Objectifs**
- Objectifs globaux avec **pôles concernés** ; déclinaisons optionnelles ; avancement calculé si elles existent.
- **Statut** : `to_do`, `in_progress`, `blocked`, `achieved`, `abandoned`. **Priorité** : `low`, `medium`, `high`, `urgent`. Les deux affichés.
- **Pourquoi** (impact attendu) ; abandon : pourquoi obligatoire ; historique de chaque modification.
- **Confidentialité** : `all` (par défaut), `management_and_shareholders`, `founders`.
- **L'objectif global** (titre, statut, priorité, avancement) est visible selon sa confidentialité ; **ses détails** (pourquoi, déclinaisons, historique) ne le sont que du porteur, de la direction et des fondateurs (porteur, 18/11/2026, ADR-0044).
- Le porteur et la direction modifient ; la direction (Président, directeur général, finance, responsables de pôle) crée les objectifs (ADR-0040). **Objectifs par pôle : non développés pour l'instant** (porteur, 18/11/2026).

**Registre des décisions** (D38)
- Date, participants, décision, **motifs**, documents (procès-verbal), liens vers objectifs, mouvements, levées, dividendes, nominations, paramètres statutaires, oppositions.
- Jini **enregistre** les décisions ; les votes ont lieu hors de l'outil. Une décision est **inscrite** par le Président (effet immédiat) ou par la finance (effet à la confirmation du Président) ; la présidence est inscrite par un fondateur et confirmée par un autre fondateur ; un fondateur qui n'est ni Président ni finance n'inscrit que la présidence et les droits des rôles, jamais une autre nomination dans la même décision (passe red team, 23/12/2026) ; les nominations et qualités prévues en découlent (§5.4, ADR-0017). Le calcul des droits de vote est **reporté** : hors du cœur de Jini, à reprendre avec les nouveaux statuts (porteur, 18/11/2026).
- Version légère au lot 2 (prix de référence, dividendes, nominations, suspensions), complète au lot 5 (ADR-0021).

### H. Documents, signature et cession [VALIDÉ]
**Documents et modèles**
- Import **Word ou PDF** ; Word converti en PDF pour signature (Gotenberg, D45).
- **Modèles DOCX** remplis avec `docxtpl`, versionnés, statut `provisional` / `validated` ; filigrane **« PROVISOIRE, à valider »** ajouté après conversion tant que le modèle n'est pas validé (RG-28). L'outil remplit des modèles, il ne rédige pas le droit.

**Signature électronique maison** (D8, D15, D46 ; réalisée selon ADR-0045 : PAdES par pyHanko, code par mail réglable, vérification publique par code)
- Signataires **internes** (comptes) ou **externes** (mail, sans compte). Invitation par mail et dans l'outil ; une seule signature suffit.
- Preuve :
  - interne : **ré-authentification récente avec second facteur via Zitadel** ;
  - externe : **code à usage unique envoyé par mail** ;
  - **consentement explicite**, texte exact horodaté ;
  - **empreinte SHA-256** du PDF, horodatage, IP, appareil, inscrites dans la **chaîne d'audit** et ancrées immédiatement ;
  - **scellement** du PDF final avec `pyHanko` (certificat de l'entreprise) et **horodatage RFC 3161** par une autorité tierce gratuite ; si l'autorité ne répond pas, la signature est enregistrée et l'horodatage retenté automatiquement, alerte en cas d'échec prolongé ;
  - **certificat de preuve** joint ;
  - **copie du PDF signé et du certificat envoyée immédiatement à chaque signataire**.
- La signature dessinée est purement visuelle.
- **Actions assignées** sur un document : `sign`, `procedure`, `information` ; personne, échéance, statut.
- **Code de vérification** permettant à un tiers de contrôler qu'un document est authentique et non modifié.
- Limite assumée : la valeur juridique repose sur la prémisse de D8 (traçabilité jusqu'à la personne), non vérifiée par un avocat **[PROVISOIRE]**.

**Cession** (D31) : workflow configuré par les paramètres statutaires (section 7.1)
1. Déclaration d'intention par le cédant (nombre d'actions, prix).
2. Contrôle de l'**inaliénabilité** : pendant la période, accord unanime requis.
3. **Agrément** si cession à un tiers (majorité paramétrable) et adhésion de l'acquéreur au pacte ; cession entre actionnaires libre ou non selon paramètre.
4. **Préemption** par ordre de priorité (fondateurs, puis autres actionnaires), au même prix, délai réglable ; désaccord sur le prix → statut `expert_valuation`.
5. **Sortie conjointe** (totale ou proportionnelle) et **sortie forcée** au-delà du seuil.
6. Désignation de l'acquéreur ; génération de l'acte de cession et de l'ordre de mouvement à partir des modèles.
7. Signature.
8. Inscription au registre : circuit 5.2 (cas particuliers si le Président ou la finance est partie).
9. Formalités : acte écrit déposé, **signification à la société**, suivi de l'enregistrement au **RCCM** jusqu'au récépissé (dépôt ANPI).
10. Sortie automatique du capital si le cédant n'a plus d'actions.

Statuts : `intent`, `lock_up`, `approval_clause`, `pre_emption_right`, `expert_valuation`, `tag_along`, `buyer_designated`, `documents_generated`, `signed`, `register_proposed`, `in_objection`, `registered`, `formalities`, `completed`, `cancelled`.

### I. Partenaires [VALIDÉ]
- Statuts : `targeted`, `in_discussion`, `to_sign`, `signed`, `ended`.
- **Pourquoi** : intérêt du partenariat.
- Un **référent** (met à jour le statut) ; les autres suivent et commentent.
- La signature passe par le module H ; une fois signé, le partenariat passe à `signed` et le document est rangé dans le coffre-fort.
- Visibilité : fondateurs et direction voient tout ; les pôles voient ce qui les concerne.

### J. Paie [VALIDÉ] (D9)
**Principe** : l'outil **ne calcule aucune cotisation ni aucun impôt** (RG-27). Le comptable (fonction finance) calcule avec son propre outil. Jini prépare, met en forme, distribue et archive. Les trois étapes sont construites ; l'usage commence quand l'ensemble est en place.

**Étape 1 : distribution et archivage**
- Dépôt par la finance : un PDF par employé et par mois, ou un lot associé automatiquement à chaque employé.
- Chaque employé consulte et télécharge **uniquement ses propres** fiches ; notification à chaque dépôt.
- Accès : l'employé, la finance, le Président (RG-25). Pas les fondateurs ni les associés.
- Dépôts, consultations et téléchargements audités. Accusé de réception : **[À DÉFINIR]**.
- **Correction** : fiche rectificative liée, jamais de remplacement (RG-26).
- **Départ** : copie de toutes ses fiches à l'employé.
- Conservation : 10 ans par défaut (réglage, D47).

**Étape 2 : préparation**
- **Fiche contrat** par employé : poste, pôle, date d'embauche, type de contrat, salaire de base ; accès comme les fiches de paie.
- **Éléments variables du mois** : primes, heures supplémentaires, absences, congés, avances, entrées et sorties ; saisis par la finance ou le Président, **sans circuit de validation au début**, tracés, avec pourquoi pour les primes et avances.
- **Export mensuel** vers le comptable (Excel, format **[À DÉFINIR]**), audité.
- Les montants alimentent la masse salariale et le budget comparé au réel.

**Étape 3 : génération des bulletins**
- Import des **montants calculés** par le comptable (Excel, correspondance des colonnes configurable).
- Contrôles : employé inconnu, période incorrecte, champ obligatoire manquant, total incohérent (net ≠ brut − retenues selon les colonnes fournies) ; **prévisualisation**.
- Génération d'un PDF par employé à partir d'un **modèle de bulletin** (moteur commun, D45) ; chaque bulletin enregistre la version du modèle ; filigrane « PROVISOIRE » tant que le modèle n'est pas validé.
- Les PDF produits par l'outil du comptable peuvent aussi être déposés directement (étape 1).

**Point d'attention** : la remise d'un bulletin de paie est très probablement obligatoire au Gabon ; à confirmer avec le comptable.

### K. Consultations [VALIDÉ] (D38)
- Organisation des votes dans l'outil : lancement d'une consultation écrite, collecte des votes, pondération statutaire, **délai minimal** et **règle de non-réponse** (paramètres, section 7.1), résultat inscrit au registre des décisions.
- Construit après le module G, **uniquement quand les nouveaux statuts autorisent la consultation électronique**. D'ici là : **[À DÉFINIR]** dans le détail.

### L. Messagerie interne [VALIDÉ] (porteur, 22/12/2026, ADR-0053, ADR-0054)
Messagerie d'équipe du type Teams, construite dans Jini, pour remplacer WhatsApp dans le travail.

**Conversations**
- **Message privé** entre deux personnes, **groupe**, **équipe avec canaux**.
- **Groupe** : nom facultatif ; sans nom, il s'affiche avec les prénoms des autres participants (trois, puis « et N autres »).
- **Ajouter des personnes à une conversation à deux** crée un nouveau groupe ; la conversation à deux ne change pas. Celui qui ajoute choisit « sans l'historique » (par défaut) ou « avec l'historique » : en lecture seule, jusqu'à l'instant du partage, annoncé à tous en tête du groupe, audité.
- Chaque pôle est une équipe avec un canal « Général » ; ses membres y entrent et en sortent avec leur rattachement au pôle. Un canal général réunit toute l'entreprise, sauf les personnes **seulement** associées extérieures. Ces équipes ne se ferment pas, ne se renomment pas, et leurs membres ne se changent pas à la main.
- Un nouveau membre voit tout l'historique d'un canal ; dans un groupe, la personne qui l'ajoute choisit.

**Équipes communes et propriétaires**
- Toute personne interne en crée une et en devient **propriétaire**. Les propriétaires gèrent nom, logo, membres, propriétaires, réglages, et la fermeture des canaux et de l'équipe.
- Le dernier propriétaire ne quitte pas l'équipe sans en nommer un autre. S'il perd l'accès à la messagerie, le Président devient propriétaire (audité).
- Propriétaires **déduits**, sans enregistrement : responsable du pôle et direction pour une équipe de pôle ; direction pour Toute l'entreprise.
- **Équipe manuelle ou automatique** (porteur, 23/12/2026, ADR-0056), au choix pour chaque équipe commune :
  - *manuelle* : ses propriétaires ajoutent les personnes ;
  - *automatique* : tout le monde dans Jini (associés extérieurs compris), tous les employés (une fonction en cours, ou fondateur), tous les associés, ou un ou plusieurs pôles. Qui correspond entre seul et lit l'historique des canaux ouverts, jamais un canal privé ; qui ne correspond plus sort seul. On peut ajouter quelqu'un à la main en plus.
  - La règle est choisie par le Président, le directeur général ou la finance ; un responsable de pôle ne choisit que son propre pôle.
  - Changer de mode garde les membres présents. Règle posée, entrées et sorties sont auditées.
  - Qui correspond à la règle ne part pas et n'est pas retiré. **Exclusion exceptionnelle** : Président, directeur général ou finance, « pourquoi » obligatoire au journal d'audit, jusqu'à ce que la direction réintègre la personne. Elle vaut aussi pour les équipes créées par Jini. Le blocage du compte reste la voie normale.
- **Fermer, jamais supprimer** : un canal (sauf « Général ») ou une équipe commune passe en lecture seule, reste lisible de ses membres, et peut rouvrir. Audité.
- Logo : PNG ou JPG, règles de fichiers du §4.7 ; sinon l'initiale sur une couleur.

**Canaux privés**
- Un canal est **ouvert** à l'équipe ou **privé**, lisible de ses seuls membres, choisis dans l'équipe ; choix fait à la création, définitif. « Général » n'est jamais privé. Un nom ne sert qu'une fois par équipe (RG-50).
- Dans une équipe commune, tout membre crée un canal, sauf si les propriétaires se le réservent. Dans une équipe de pôle, seuls ses propriétaires en créent.
- Le créateur en est propriétaire. Si le dernier propriétaire part, le membre le plus ancien le devient ; sans membre, le canal se ferme.
- **Rien n'en paraît à un non-membre** : ni nom, ni existence, ni compteur, ni notification, ni recherche, ni activité (RG-43).
- Retiré de l'équipe, on perd aussi ses canaux privés, avec la même relecture de 30 jours que pour un groupe quitté.

| Qui | Peut |
|---|---|
| Toute personne qui a une fonction en cours ou la qualité de fondateur, **même si elle est aussi associée extérieure** | Écrire à ses collègues, créer un groupe ou une équipe commune |
| Propriétaire d'une équipe commune | Gérer l'équipe, ses membres et ses réglages ; fermer ses canaux, privés compris, **sans lire** les canaux privés dont il n'est pas membre |
| Responsable de pôle, direction | Ajouter des canaux, ouverts ou privés, à l'équipe du pôle |
| Personne **seulement** associée extérieure (aucune fonction en cours) | Écrire à la direction et aux fondateurs, dans les groupes où on l'ajoute et dans les **équipes communes où on l'invite**, sans jamais en être propriétaire ; elle ne voit aucune autre équipe |

Les droits s'additionnent (RG-01) : la qualité d'associé extérieur n'enlève rien à un employé (RG-42).

**Messages**
- Texte mis en forme (gras, italique, listes, liens), images avec aperçu, fichiers (§4.7), mentions, recherche, messages non lus. Vocaux : plus tard.
- **Mentions de tous** : @tous dans un groupe ; @canal (qui lit le canal) et @équipe (membres de l'équipe qui lisent ce canal, sauf dans un canal privé). Réservées aux propriétaires dans Toute l'entreprise et les équipes de pôle ; réglables par les propriétaires d'une équipe commune.
- **Discussion en bulles**, la même à deux, en groupe et dans un canal : mes messages à droite en vert, ceux des autres à gauche en blanc, le nom sur le premier d'une série (jamais à deux). Sur mes messages, à deux, en groupe et dans un canal : une coche quand il est envoyé, deux grises quand il est arrivé chez tous, deux de couleur quand **tous** l'ont lu ; dans le menu du message, « Vu par », pour son auteur seulement : qui, et quand, l'heure s'effaçant après 30 jours (porteur, 25/12/2026, ADR-0063).
- **Canal simple** : une discussion comme une autre, sans réponses repliées ni sujets avec titre. Répondre cite le message. Les anciennes réponses et les anciens titres restent lisibles, à leur date.
- **Bandeau** : information générale en haut d'un canal ou d'un groupe, 280 caractères au plus.
  - Qui le publie : dans un canal, ses propriétaires et ceux de l'équipe (la direction pour Toute l'entreprise et les équipes de pôle) ; dans un groupe, tout membre. Jamais dans une conversation à deux.
  - Un seul à la fois : le nouveau remplace l'ancien, qui reste dans la discussion. Il notifie comme un message important, compte dans l'activité et s'épingle.
  - Le retirer du haut : son auteur ou un propriétaire. Rien n'est supprimé.
  - C'est un message : mêmes droits de lecture, chiffrement, versions, signalement et effacement.
- **Joindre** : un seul bouton, le trombone. Appareil photo (téléphone seulement), Photos, Document, **Depuis Jini** (un document du coffre-fort que la personne voit déjà, envoyé en carte), Sondage, Bandeau (à qui peut en publier). Sur ordinateur, un fichier se glisse aussi dans la conversation.
- **Documents** et **Épinglés** : deux onglets dans chaque conversation. Un fichier est visible exactement comme son message.
- **Activité** : mentions, réponses, réactions, arrivées et messages mis en avant, sur **30 jours**. Le fil se déduit et se relit avec les droits ; seul le repère « lu jusqu'à » s'enregistre. Séparé de la cloche de Jini.
- **Carte de profil** : rien de plus que l'annuaire, la présence et le statut ; « En commun » ne montre que ce que les deux personnes lisent.
- Réactions, réponse à un message précis (citation), message épinglé dans la conversation.
- **Pas d'aperçu automatique des liens** pour l'instant : le serveur n'ouvre jamais une adresse envoyée par un utilisateur.
- **Mise en forme** : gras, italique, liste et citation, visibles pendant qu'on écrit. Un collage ne garde que le texte brut.
- **Priorité** écrite en toutes lettres : Normal, Important ou Urgent, visible avant l'envoi.
- **Sondage** : résultats toujours visibles, une réponse par personne, à changer ou à retirer jusqu'à la fermeture. Seules apparaissent et comptent les personnes qui lisent encore la conversation.
- **Carte** d'une dépense, d'un document ou d'un objectif : elle ne donne **aucun droit**, le détail n'apparaît qu'à qui le voit déjà (RG-40).
- L'auteur corrige son message (« modifié ») ou le supprime (« message supprimé ») : caché tout de suite, contenu effacé après 30 jours. **Dans un canal, une équipe ou un pôle fermé, ni l'un ni l'autre** : il reste tel qu'il est (RG-59).
- « Vu », désactivable par chacun ; « En ligne », **sans aucun historique** ; « … écrit », jamais enregistré, à deux, en groupe et dans les canaux (porteur, 25/12/2026, remplace la règle du 23/12), désactivable aussi. Les deux réglages sont réciproques : qui ne montre pas ses lectures n'est nommé nulle part, n'est pas attendu pour les coches, et ne voit pas celles des autres.
- **Préférences** personnelles, gardées dans le compte et valables sur tous les appareils : touche Entrée, densité, ouverture au dernier message lu ou au plus récent, aperçu et heure dans la liste. Au téléphone, Entrée va toujours à la ligne et le bouton envoie ; sur ordinateur, elle envoie, sauf autre choix (porteur, 23/12/2026).
- Notifications sur l'appareil (§4.10), réglées par conversation : tout, mentions et réponses (défaut d'un canal), ou rien. Chacun peut masquer un canal pour soi, épingler une conversation en haut ou la marquer comme non lue.
- Conservation sans limite par défaut, durée réglable plus tard par le Président (§7.2).
- **En cas de litige** (porteur, 25/12/2026, à faire valider par un juriste, §15) : accès au seul message concerné et à quelques messages autour, jamais à toute la conversation ; il faut une décision écrite, l'accès est inscrit au journal d'audit et la personne est prévenue (RG-60). Procédure, pas encore un écran.
- **Créations** : nombre d'équipes et de canaux par personne en 30 jours, fermés compris, réglé par l'administrateur technique (§7.2).

**Affichages** : plein écran (menu réduit à des icônes), panneau à côté d'une page de Jini, ou fenêtre à part ; le choix est retenu sur l'appareil. Un seul affichage au téléphone.

**Confidentialité**
- Une conversation privée ou de groupe n'est lisible que de ses participants, ni du Président ni de l'administrateur technique (RG-39).
- L'administrateur technique tient les équipes communes **manuelles** (nom, membres, propriétaires, fermeture) sans en être membre, sans voir ni canal ni message, et ne s'y ajoute jamais lui-même ; les propriétaires sont prévenus de chaque ajout. Ni équipe automatique, ni équipe de pôle, ni « Toute l'entreprise » (ADR-0062).
- Texte **chiffré dans la base**, clé hors de la base et au coffre de secours. Limite assumée : cela ne protège pas d'une personne qui contrôle le serveur en marche.
- **Signaler un message** : ce message et les quelques messages autour sont transmis au Président, ou à un fondateur si le Président est concerné ; signalement et lecture audités (RG-41). Les textes remplacés par une correction dans les 30 jours d'avant le signalement sont transmis avec ces messages.
- **Groupe quitté** : pendant 30 jours, la personne relit les seuls messages du temps où elle y était et peut les signaler ; rien d'après son départ, aucune écriture.
- **Appareils** : la déconnexion coupe les notifications de l'appareil, l'expiration automatique d'une session non ; un compte bloqué ou désactivé n'en reçoit plus aucune.
- **Historique partagé** (seule exception à RG-39) : décidé par l'une des deux personnes, visible de l'autre, lisible des seuls membres du groupe, fermé à qui le quitte.
- Aucun compteur global de messages dans Jini.

**Étapes** (testées et utilisables seules)

| Étape | Contenu |
|---|---|
| A, le cœur (#191) | Tout ce qui précède, sauf les cartes (étape B) |
| B, le confort (#192) | Statut personnalisé (« Absent jusqu'au… »), transférer un message, l'enregistrer, message important ou urgent ; cartes d'une dépense, d'un document ou d'un objectif |
| C, l'organisation (#193) | Fils de discussion dans les canaux (retirés, #242), sondage rapide (ni vote, ni décision, ni consultation au sens du §6.K) |
| D, l'avantage Jini (#194) | Onglets dans le canal d'un pôle (budget, dépenses à valider, documents) ; un onglet ne donne aucun droit (RG-40) |
| E, le temps (#195) | Envoyer plus tard et « me le rappeler », par le `worker` ; droits revérifiés à l'envoi |
| F0, petites corrections (#207) | Groupe sans nom, ajouter à une conversation à deux, télécharger une image |
| F1, les affichages (#208) | Plein écran, panneau, fenêtre à part |
| F2, les équipes (#209) | Propriétaires, canaux privés, logo, fermer, masquer, notifications par conversation, @tous, @canal, @équipe |
| F3, le confort (#210) | Recherche, activité, carte de profil, documents et épinglés |
| F4, l'écriture (#218) | Sondages lisibles, mise en forme visible, zone d'écriture avec Aa, « + » et priorité |
| Équipes automatiques (#231) | Règle d'appartenance par équipe, exclusion par la direction |
| F5, les canaux mixtes (#222) | Discussion et sujets avec titre ; **remplacés par les canaux simples** (#242) |
| Bulles et bandeaux (#242) | Discussion en bulles, canaux simples, bandeaux, zone d'écriture au repos, trombone (ADR-0060) |

Contrôle de sécurité à la fin de l'étape E (fait), puis un nouveau après F3 (fait) ; les étapes F4, F5 et les bandeaux entrent dans le suivant. Jini peut être mis en service après n'importe quelle étape ; le contrôle précède alors cette mise en service (§10.6).

**Évolution** : appels audio et vidéo et calendrier dans **une autre version**, rattachés aux conversations. Site installable d'abord, sur le téléphone et l'ordinateur (Chrome, Edge) ; ensuite application mobile sur la même API, et application de bureau autour du même site. Préparées, pas construites (ADR-0053).

---

## 7. Paramètres statutaires et réglages

### 7.1 Paramètres statutaires [PROVISOIRE pour les valeurs] (D31, D37)
Les **mécanismes** sont codés dans le module de politiques et testés. Les **valeurs** ci-dessous sont des données, modifiables uniquement par le circuit 5.5. Toutes sont **à revoir** après la refonte des statuts et du pacte. **Aucune n'est imposée par le code** : la société les saisit (page « Paramètres statutaires ») ; la colonne ci-dessous n'est qu'une suggestion provisoire, et un mécanisme sans valeur reste bloqué (porteur, 18/11/2026, ADR-0037).

| Paramètre | Valeur actuelle |
|---|---|
| Liste des fondateurs | 4 (liste modifiable) |
| Statut de « Fondateur principal » | **[À DÉFINIR]** selon les nouveaux statuts |
| Catégories ou attributs d'actions | Actions « non diluables » (pondèrent l'élection du Président) |
| Fin de la période d'inaliénabilité | 28/10/2030 (accord unanime pendant la période) |
| Cession entre actionnaires | **Libre** (porteur, 18/11/2026 ; une décision n'est exigée que si un paramètre le prévoit, ADR-0039) |
| Majorité d'agrément pour une cession à un tiers | **[À DÉFINIR]** : statuts du 28/10/2025 art. 11, deux tiers du capital ; pacte art. 2.1, unanimité (divergence) |
| Adhésion de l'acquéreur au pacte | Obligatoire |
| Ordre de priorité de la préemption | Fondateurs, puis autres actionnaires |
| Délai de préemption | **[À DÉFINIR]** |
| Sortie conjointe | Totale ou proportionnelle : **[À DÉFINIR]** |
| Seuil de sortie forcée | 80 % |
| Règle de décision pour l'augmentation de capital | Unanimité |
| Réserve légale | Taux et plafond **[À DÉFINIR]** |
| Règle de répartition des dividendes | Au prorata des actions à la date de la décision (choix : actions ou capital libéré, ADR-0037) |
| Consultation écrite : délai minimal | 15 jours |
| Consultation écrite : règle de non-réponse | Abstention |
| Élection du Président | Par les cofondateurs, pondérée par les actions non diluables |
| Durée du mandat du Président | 4 ans |
| Délai d'opposition des fondateurs | 7 jours (remplace le réglage dès qu'il est en vigueur, ADR-0038) |
| Valorisation des apports en nature | Accord unanime des associés (suggestion, à confirmer, ADR-0038) |

### 7.2 Réglages courants [À DÉFINIR sauf mention]
Modifiables par le Président **dans Jini** (page « Réglages »), avec pourquoi, audités et ancrés (RG-18) ; sans valeur saisie, la configuration s'applique ; ce qui n'est pas encore décidé reste réglable (porteur, 18/11/2026, ADR-0038).

| Réglage | Valeur |
|---|---|
| Seuil de double validation des dépenses | **1 000 000 XAF** : au-dessus, seconde validation (ADR-0031) |
| Seuil de visibilité des dépenses pour les associés extérieurs | **5 000 000 XAF** : au-dessus, détail sans auteur, justificatifs ni RIB ; en dessous, totaux (D28, ADR-0032) |
| Rappels de justificatif manquant | **J+3** : l'auteur ; **J+7** : l'auteur et le valideur attendu (la finance si approuvée) ; un mail par étape (ADR-0031) |
| Délai de réponse aux signalements | Rappel à **7 jours**, remontée au registre des décisions à **14 jours** (ADR-0032) |
| Délai de signalement sur les investissements | **30 jours** après l'effet de la ligne (ADR-0032) |
| Engagements : dépense créée avant l'échéance | **15 jours** (porteur, 18/11/2026) |
| Intérêts d'un prêt : validation du Président | **Oui** (porteur, 18/11/2026 ; réglable) |
| Nouveau délai d'opposition après une levée (§5.2) | **3 jours**, 1 jour au moins ; fondateurs notifiés de tout changement (porteur, 24/12/2026, ADR-0057, ADR-0058) |
| Délai de clôture | Fin du mois M+1 |
| Demandes de dépense : marge au-dessus du montant accordé | **10 %** (`expense_request_margin_percent` ; porteur, 25/12/2026, ADR-0066) |
| Demandes de dépense : expiration sans paiement | **90 jours**, 0 = jamais (`expense_request_expiry_days` ; porteur, 25/12/2026) |
| Demandes de dépense : acompte maximal | **50 %** (`expense_request_deposit_max_percent` ; porteur, 25/12/2026) |
| Taille maximale des fichiers | **20 Mo** (porteur, 15 novembre 2026) |
| Durée de validité de la ré-authentification | 15 minutes (porteur, 24/12/2026, ADR-0062) |
| Fin de session après inactivité | 2 heures pour un rôle sensible (fondateur, Président, finance, administrateur technique), 8 heures pour les autres ; prévenu 2 minutes avant (porteur, 24/12/2026, ADR-0062) |
| Durée maximale d'une session | 12 heures après la connexion (validé le 9 novembre 2026) |
| Équipes créées par personne en 30 jours (§6.L) | **20** (réglage technique ; porteur, 25/12/2026) |
| Canaux créés par personne en 30 jours (§6.L) | **100** (réglage technique ; porteur, 25/12/2026) |
| Conservation des messages (§6.L) | Sans limite par défaut ; durée réglable plus tard (porteur, 22/12/2026, ADR-0053) |
| Durée de validité d'un lien d'inscription | **[À DÉFINIR]** |
| Durées de conservation | Section 11.3 |

---

## 8. Modèle de données [RECOMMANDÉ]

> Proposition de départ, affinée à chaque lot par des migrations Alembic. Toutes les tables ont `id` (UUID) et `created_at` ; montants en **NUMERIC**, jamais en float ; montant d'origine + devise + montant XAF.

### 8.1 Deux familles de tables (D42)
- **Zones chaînées, en ajout seul** : journal d'audit, événements du registre du capital, événements de validation (dépenses, rôles, paramètres statutaires), événements de signature. Chaque entrée porte un numéro de séquence, l'empreinte de l'entrée précédente et la sienne. Le rôle de base de l'application n'a **ni UPDATE ni DELETE** sur ces tables. Les statuts sont **calculés** à partir des événements.
- **Tables classiques** pour le reste, avec historique automatique dans l'audit (avant et après) et **DELETE refusé** par les droits de la base.

### 8.2 Identité et données personnelles (D48)
- Les entrées chaînées ne contiennent **que des UUID**, jamais de nom, d'adresse mail ni de RIB.
- `users` : `idp_subject` (Zitadel, unique), statut, dernière connexion. **Aucun mot de passe ni secret de second facteur.**
- `person_profiles` (hors chaîne) : nom, prénom, email, téléphone éventuel, RIB (accès finance seule), libellé d'anonymisation ; anonymisable par une opération tracée, **jamais** pour un actionnaire ou un fondateur.
- L'interface relie au moment de l'affichage l'UUID à la personne ; après anonymisation, elle affiche un libellé stable (« Ancien employé n°X »).

### 8.3 Tables principales
- **Identité et droits** : `users`, `person_profiles`, `departments`, `shareholders` (person_id, type, statut), `function_assignments` (user, fonction, pôle, début, fin, décision) et ses événements chaînés, `signup_links`, `bootstrap_runs` (une seule ligne possible).
- **Transverse** : `audit_events` (chaîné), `integrity_anchors` (chaîne, séquence, empreinte, date, destination), `files` (clé R2, nom d'origine, MIME vérifié, taille, SHA-256, confidentialité), `reports` et `report_messages`, `notifications`, `settings` et `articles_parameters` (valeurs versionnées, décision liée).
- **Capital** : `decisions`, `investment_programs`, `program_phases`, `funding_rounds`, `reference_prices`, `share_classes`, `capital_events` (chaîné : proposition, validation, opposition, suspension, effet, vérification par l'associé), `share_transfers` (workflow de cession), `shareholder_loans`, `loan_repayments`, `dividend_distributions`, `dividend_lines`.
- **Finances** : `expense_categories`, `expenses`, `approval_events` (chaîné), `revenues`, `bank_imports`, `bank_transactions`, `bank_reconciliations`, `budgets`, `budget_positions`, `recurring_commitments`, `commitment_amounts`, `period_closes`.
- **Demandes de dépense** (migration 0062) : `expense_requests`, `expense_request_events` (chaîné avec les dépenses), `expense_request_installments`, `expense_request_files` ; `external_payees`, `external_payee_methods` (une ligne par changement), `external_payee_events`. Toutes en ajout seul. Un versement est une ligne d'`expenses` avec `request_id`.
- **Patrimoine, documents, objectifs, partenaires** : `assets`, `asset_state_history`, `company_documents`, `objectives`, `objective_departments`, `objective_items`, `document_templates` (type, version, fichier, statut), `signature_requests`, `signers`, `signature_events` (chaîné), `signature_evidence`, `document_actions`, `partners`.
- **Paie** : `employment_contracts`, `payroll_periods`, `payroll_items`, `payroll_imports`, `payslips` (rectifie_payslip_id, template_version_id, accusé de réception nullable).
- **Consultations** (module K) : à définir au lot concerné.

---

## 9. Règles de gestion

| ID | Règle | Décision |
|---|---|---|
| RG-01 | Les droits d'un utilisateur sont la somme de ses qualités actives et de ses fonctions en cours, vérifiés côté serveur à chaque requête. | D5 |
| RG-02 | Une qualité d'associé extérieur n'ouvre des droits que si l'actionnaire détient au moins une action effective ; un fondateur a ses droits dès le départ (ADR-0030). | D5, ADR-0018, ADR-0030 |
| RG-03 | Aucune donnée métier n'est supprimée ; toute correction est une nouvelle écriture liée, avec pourquoi ; la suppression est refusée par la base. | D42 |
| RG-04 | Personne ne valide sa propre opération ; deux validations viennent de deux personnes différentes de l'auteur ; personne d'éligible → blocage et alerte. | D22, D23 |
| RG-05 | Un mouvement de capital est proposé par la finance, validé par le Président, et effectif seulement après le délai d'opposition sans suspension. | D22, D29 |
| RG-06 | La répartition du capital est calculée à partir des mouvements effectifs. | D5, D29 |
| RG-07 | Le prix unitaire est copié dans le mouvement ; modifier une grille ne change jamais l'historique. | D5 |
| RG-08 | Une levée sans prix de catégorie applique le prix « tous » ; une ligne `founder` prévaut pour les fondateurs. | D5 |
| RG-09 | Les dividendes exigent une décision liée ; la réserve légale est dotée d'abord ; la répartition suit la règle statutaire à la date de la décision. | D5, D37 |
| RG-10 | Une dépense suit le circuit de la section 5.3. | D23 |
| RG-11 | Un refus de validation exige un motif ; une opposition exige un motif. | D5, D29 |
| RG-12 | Le mois M est clôturé à la fin du mois M+1 ; ensuite seule une correction par le circuit de l'objet est possible. | D17, D32 |
| RG-13 | Un signalement ne modifie jamais la donnée ; il est traité par une personne qui n'a ni proposé ni validé l'opération. | D39 |
| RG-14 | Un achat de bien crée la dépense et la fiche du bien dans une seule transaction. | D5 |
| RG-15 | Les montants d'un engagement récurrent sont datés ; une occurrence utilise le montant en vigueur à sa date ; à la même date de début, le dernier enregistré gagne. Une dépense déjà créée n'est jamais modifiée : elle est signalée à la finance. | D5, ADR-0055 |
| RG-16 | Le détail des salaires par poste n'est visible que par le Président et la fonction finance. | D5 |
| RG-17 | Un associé extérieur ne voit que des totaux, et le détail des dépenses au-dessus du seuil fixé (5 000 000 XAF, ADR-0032) ; seuil non fixé → totaux seulement. | D28 |
| RG-18 | Toute modification d'un réglage courant est tracée avec auteur et pourquoi ; toute modification d'un paramètre statutaire suit le circuit 5.5. | D37 |
| RG-19 | Un document confidentiel n'est servi qu'après vérification des droits, par lien temporaire ; chaque téléchargement est audité. | D5 |
| RG-20 | Une signature n'est enregistrée qu'après ré-authentification récente avec second facteur (interne) ou code à usage unique par mail (externe) ; le PDF est scellé et horodaté ; chaque signataire en reçoit une copie. | D15, D46 |
| RG-21 | Toute route de l'API est refusée par défaut ; elle déclare explicitement sa permission. | D6 |
| RG-22 | Les actions sensibles (validations de capital, de pouvoirs et de paramètres, opposition, export du registre, signature, modification de réglage) exigent une authentification récente avec second facteur. | D6 |
| RG-23 | Un rôle sensible (fondateur, Président, finance, administrateur technique) n'ouvre une session qu'avec une passkey, vérifiée par l'application. | D19, D25 |
| RG-24 | Fonctions et qualités découlent des décisions du registre : inscrites par le Président, ou par la finance et confirmées par le Président ; la présidence, inscrite par un fondateur et confirmée par un autre (§5.4) ; l'administrateur technique n'y a aucun rôle et ne s'attribue jamais une fonction métier ni un pouvoir de validation. | D33, D52, ADR-0017 |
| RG-25 | Une fiche de paie et une fiche contrat ne sont visibles que par l'employé concerné, la fonction finance et le Président. | D5 |
| RG-26 | Une fiche de paie n'est jamais remplacée ; une correction est une fiche rectificative liée. | D5 |
| RG-27 | L'outil ne calcule aucune cotisation ni aucun impôt. | D9 |
| RG-28 | Les modèles de documents sont des données versionnées ; un document généré avec un modèle non validé porte le filigrane « PROVISOIRE ». | D45 |
| RG-29 | La cession effective de toutes les actions d'un actionnaire déclenche sa sortie du capital. | D5 |
| RG-30 | L'export du registre du capital est réservé aux fondateurs, chiffré, audité et ancré immédiatement. | D5, D13 |
| RG-31 | Les entrées chaînées ne contiennent que des identifiants internes ; les actionnaires et fondateurs ne sont jamais anonymisés. | D48 |
| RG-32 | L'empreinte de tête de chaque chaîne est ancrée chaque jour, et immédiatement après une validation de capital, une signature, un export du registre ou une modification de réglage ou de paramètre. | D13 |
| RG-33 | Un montant en EUR est converti au taux fixe de 655,957 XAF ; le montant d'origine est conservé. | D27 |
| RG-34 | Une libération est rattachée à une souscription ; le reste à libérer et son échéance sont affichés et rappelés. | D41 |
| RG-35 | Il n'existe qu'une seule initialisation non contestée : tant qu'une initialisation est en attente de confirmation ou confirmée, toute nouvelle exécution est refusée. | D34, ADR-0022 |
| RG-36 | Un compte créé par lien d'inscription n'a aucun droit tant qu'une décision du registre ayant pris effet ne lui attribue pas une qualité (§5.4). | D52, ADR-0017 |
| RG-37 | Une cession respecte les mécanismes statutaires (inaliénabilité, agrément, préemption, sortie conjointe, sortie forcée). | D31 |
| RG-38 | Un prêt va uniquement du prêteur (associé ou tiers) vers l'entreprise. | D31, ADR-0036 |
| RG-39 | Une conversation privée ou de groupe n'est lisible que de ses participants ; aucun rôle n'y donne accès. Seule exception : l'historique que l'une des deux personnes partage avec un groupe, annoncé à l'autre. | ADR-0053, ADR-0054 |
| RG-40 | Une carte ou un onglet de Jini dans la messagerie ne donne aucun droit sur ce qu'il montre. | ADR-0053 |
| RG-41 | Un message signalé n'est transmis qu'au Président, ou à un fondateur si le Président est concerné, avec les seuls messages voisins ; la lecture est auditée. | ADR-0053 |
| RG-42 | Dans la messagerie, les limites de l'associé extérieur ne visent que la personne sans fonction en cours ; un employé associé garde ses droits d'employé et ceux d'associé. | RG-01, ADR-0053 |
| RG-43 | Un canal privé ne laisse rien paraître à qui n'en est pas membre ; seuls les propriétaires de son équipe en voient le nom, dans les réglages, sans lire ses messages. | ADR-0054 |
| RG-44 | L'accès à une équipe automatique suit sa règle à chaque lecture ; une personne exclue par la direction n'y revient que par la direction. Personne n'exclut le Président. | ADR-0056, ADR-0058 |
| RG-45 | Une correction ne rend jamais une recette négative : la recette d'origine plus toutes ses corrections reste supérieure ou égale à zéro ; une correction à la hausse reste permise. | RG-03, porteur (23/12/2026) |
| RG-46 | Un mouvement de capital ne peut pas avoir une date future. | porteur (23/12/2026) |
| RG-47 | Quand le prix par action d'un mouvement de capital est rempli, son montant est calculé (nombre d'actions × prix) et tout autre montant est refusé ; quand il ne l'est pas (cession gratuite, prix inconnu), le montant reste libre. | RG-07, porteur (23/12/2026) |
| RG-48 | Une correction de recette garde toujours la catégorie de la recette d'origine. Si la catégorie était fausse, on annule toute la recette par une correction jusqu'à zéro, puis on la ressaisit dans la bonne catégorie. | RG-03, RG-45, porteur (24/12/2026) |
| RG-49 | Le mois de paie choisi va de janvier 2025 (création de TaxiPay) à douze mois après le mois en cours. La date d'achat d'un bien va du 1er janvier 2025 au jour même ; un bien apporté par un associé entre dans l'entreprise à la date de l'apport, avec la même limite. | ADR-0057, porteur (24/12/2026) |
| RG-50 | Deux équipes peuvent porter le même nom ; deux canaux de la même équipe non, canaux fermés compris. Le refus ne révèle jamais un canal privé à qui n'en est pas membre (RG-43). | ADR-0058, porteur (24/12/2026) |
| RG-51 | Une décision d'assemblée donne une seule distribution de dividendes par exercice. Une erreur se corrige par une distribution liée, avec un pourquoi, qui suit le circuit §5.2 et remplace la première une fois effective. Une distribution refusée ou annulée peut être proposée de nouveau. | RG-03, ADR-0058, porteur (24/12/2026) |
| RG-52 | L'auteur d'une dépense peut l'annuler, avec un pourquoi, tant qu'elle n'est ni validée ni payée. Elle passe à « annulée » et reste visible. | RG-03, ADR-0058, porteur (24/12/2026) |
| RG-53 | Le délai d'opposition après une levée ne descend jamais sous 1 jour. Chaque changement est notifié aux fondateurs, avec le pourquoi à lire dans Jini. | ADR-0057, ADR-0058, porteur (24/12/2026) |
| RG-54 | Des actions déjà comprises dans une cession en cours ne peuvent pas être cédées une seconde fois. | ADR-0058, porteur (24/12/2026) |
| RG-55 | Un bandeau est publié dans un canal par ses propriétaires, dans un groupe par tout membre, jamais dans une conversation à deux. Un seul à la fois ; le remplacer ou le retirer ne supprime rien. | ADR-0060, porteur (24/12/2026) |
| RG-56 | Une dépense se valide ou se refuse depuis « À faire pour moi » ; les autres familles s'ouvrent d'abord. | ADR-0062, porteur (24/12/2026) |
| RG-57 | Plusieurs dépenses se valident d'un seul geste, seulement sous le seuil de double validation ; chacune passe par sa règle et garde sa propre trace ; un refus n'arrête pas les autres. | ADR-0062, porteur (24/12/2026) |
| RG-58 | Un montant en XAF est entier : les centimes sont refusés à la saisie, jamais arrondis. En EUR, ils sont permis. Le prix d'une action peut en avoir. | ADR-0063, porteur (25/12/2026) |
| RG-59 | Dans un canal, une équipe ou un pôle fermé, aucun message ne se modifie ni ne se supprime. | ADR-0063, porteur (25/12/2026) |
| RG-60 | En cas de litige, seul le message concerné et quelques messages autour se consultent, sur décision écrite, avec une trace au journal d'audit, la personne prévenue. | ADR-0063, porteur (25/12/2026), à valider par un juriste |
| RG-61 | Une dépense ou une demande qui dépasse le budget du mois de son pôle demande aussi l'accord du Président, même sous le seuil. Sans budget fixé, la règle ne joue pas. | ADR-0066, porteur (25/12/2026) |
| RG-62 | La personne liée au bénéficiaire d'une demande, ou à qui l'argent est destiné, ne la valide pas et ne la paie pas ; personne d'autre → blocage et alerte. | ADR-0066, porteur (25/12/2026) |
| RG-63 | Un versement hérite de l'accord de sa demande : il ne se valide pas une seconde fois, et n'existe jamais sans elle. | ADR-0066, porteur (25/12/2026) |
| RG-64 | Les versements d'une demande ne dépassent jamais le montant accordé plus la marge. Au-dessus du montant accordé, un pourquoi ; au-delà de la marge, un surplus repasse par le circuit, jugé sur le total. | ADR-0066, porteur (25/12/2026) |
| RG-65 | Les coordonnées d'un bénéficiaire extérieur sont vérifiées par la finance, jamais par qui les a saisies, avant le premier paiement et après chaque changement. | ADR-0066, porteur (25/12/2026) |
| RG-66 | Un échéancier est accordé avec la demande et ne change plus ; l'acompte ne dépasse pas la part réglée par le Président ; le total fait exactement le montant. | ADR-0066, porteur (25/12/2026) |
| RG-67 | Le demandeur annule tant que rien n'est payé ; ensuite, la finance clôture au montant réel et ce qui reste est libéré. | ADR-0066, porteur (25/12/2026) |
| RG-68 | Une demande accordée et jamais payée expire après le délai réglé, jamais avant sa date souhaitée ; un valideur la prolonge avec un pourquoi. | ADR-0066, porteur (25/12/2026) |

---

## 10. Sécurité

### 10.1 Principes et modèle de menaces [VALIDÉ] (D6, D19)
- **Sécurité dès la conception** : chaque fonctionnalité est conçue et codée de façon sécurisée dès la première ligne. Les tests d'intrusion **vérifient**, ils ne corrigent pas après coup.
- Référence : **OWASP ASVS niveau 2**, OWASP Top 10, OWASP API Security Top 10.
- Menaces par priorité : (b) utilisateur interne qui sort de son périmètre ; (a) hameçonnage d'un compte sensible ; (c) collusion de deux personnes (risque résiduel couvert par l'audit, le délai d'opposition et le rapport mensuel) ; (d) attaquant externe opportuniste.
- Avant chaque module : **analyse des menaces** notée dans la PR.

### 10.2 Identité : Zitadel [VALIDÉ] (D10, D19, D25)
| Zitadel gère (authentification) | Jini gère (autorisation et métier) |
|---|---|
| Comptes, mots de passe, TOTP, passkeys, codes de secours | Qualités, fonctions datées, pôles |
| Blocage après tentatives, réinitialisation, politique de mot de passe | Permissions par route (refus par défaut), contrôle de périmètre |
| Sessions d'identité, émission et rotation des jetons | Journal d'audit métier chaîné |
| Historique des événements d'identité | Exigence de passkey pour les rôles sensibles (`amr`), ré-authentification des actions sensibles (`auth_time`, `amr`) |

- **Web** : Authorization Code + PKCE ; le backend agit en **BFF** : il échange le code, garde les jetons côté serveur, pose un cookie de session `HttpOnly`, `Secure`, `SameSite=Lax`. Aucun jeton dans le navigateur. Même origine ; protection CSRF.
- **Mobile** (phase 2) : Authorization Code + PKCE natif, jetons dans le stockage sécurisé du téléphone ; l'API valide signature, émetteur, audience, expiration ; même dépendance `requires` et mêmes permissions que le site, dont la protection CSRF reste exigée pour toute connexion par cookie (ADR-0053).
- Lien : `sub` Zitadel → `users.idp_subject`.
- **Une passkey imposée aux rôles sensibles** (une suffit, plusieurs sont possibles, ADR-0050) : l'application lit `amr` à chaque connexion et refuse sinon ; valeurs exactes de `amr` à vérifier au lot 1 ; un test le prouve.
- **Passkey proposée en premier à tous** (ADR-0014). Récupération : une passkey sur un autre appareil, au choix de chacun et recommandée (ADR-0050 ; un compte sensible n'en doit qu'une pour ouvrir ses droits) (« Mon compte », mail d'invitation) ; TOTP pour un compte non sensible qui a un mot de passe (le TOTP est un second facteur et ne remplace pas une passkey perdue) ; codes de secours reportés (ADR-0023, #75). Perte de tous les facteurs : **toutes ses sessions fermées avant** (Jini et Zitadel), réinitialisation dans Zitadel, inscrite au journal d'audit (ancrée pour un rôle sensible), puis **mail à la personne et à tous les fondateurs** (modèle typé, ADR-0008) ; **le Président ou un fondateur** vérifie lui-même l'identité en face à face ou en visio, puis débloque la personne en une fois ; jamais la personne elle-même ; l'administrateur technique n'y a pas de rôle ; l'ancien mot de passe est rendu inutilisable, la personne en choisit un nouveau avec le lien du mail (porteur, 22/12/2026, ADR-0052, module `policies`). Un mot de passe faux ne verrouille jamais un compte (déni de service) : les tentatives sont freinées devant la page de connexion ; les codes de second facteur restent limités à 5 essais.
- Exploitation : conteneur dédié, base dédiée (utilisateur distinct), version figée, configuration versionnée dans le dépôt, alertes de sécurité du projet suivies, mises à jour testées sur le staging ; console d'administration derrière **Cloudflare Access** ; restauration testée au lot 1. Si Zitadel tombe, plus personne ne se connecte : surveillé comme la base.

### 10.3 Contrôle d'accès dans le code [VALIDÉ]
- **Refus par défaut** : chaque route déclare sa permission via une dépendance FastAPI centralisée ; une route sans déclaration est bloquée, un test le vérifie (RG-21).
- **Contrôle de périmètre systématique** (anti IDOR/BOLA) : toute lecture ou écriture vérifie que la ressource appartient au périmètre de l'utilisateur (son pôle, ses dépenses, ses lignes, ses fiches).
- **Réponses filtrées** : schémas `response_model` explicites par rôle ; jamais d'objet ORM brut ; un champ non autorisé n'est jamais sérialisé.
- **Circuits** dans le module de politiques (D24), jamais dispersés dans les routes.

### 10.4 Intégrité vérifiable [VALIDÉ] (D4, D11, D13, D42, D44)
- **Rôle de base minimal** : l'application n'a ni UPDATE ni DELETE sur les zones chaînées, ni DELETE sur les autres tables ; un utilisateur distinct exécute les migrations.
- **Chaînage SHA-256** ; insertions sérialisées par chaîne (verrou) pour éviter les bifurcations.
- **Ancrage** : quotidien, et immédiat pour les événements de RG-32 ; copie dans un bucket R2 dédié (juridiction UE, **verrouillage des objets**, rétention 10 ans, identifiants distincts) et mail court aux fondateurs.
- **Vérification** : commande et tâche quotidienne qui recalculent les chaînes et les comparent aux ancrages ; alerte aux fondateurs seulement en cas d'écart. La vérification est **aussi possible hors du serveur**, par un fondateur, à partir d'une sauvegarde et des empreintes reçues par mail.
- **Réaction** : une alerte d'intégrité est traitée par **au moins deux fondateurs**.
- **SSH** : comptes nominatifs, clé uniquement, root direct interdit, sudo journalisé, journaux exportés hors du serveur au fil de l'eau, nombre de personnes avec accès root minimal.
- **Accès de secours** : clé SSH, accès aux comptes fournisseurs, clé de déchiffrement des sauvegardes dans un coffre de mots de passe partagé (deux fondateurs) avec une copie scellée hors ligne ; toute utilisation déclenche une alerte d'intégrité ; procédure de reconstruction testée une fois par une autre personne que le porteur.
- Limite assumée : **détection, pas prévention**.

### 10.5 Sécurité du code et de la chaîne de livraison [VALIDÉ]
- Validation stricte des entrées (Pydantic) ; SQL via l'ORM ou paramétré, jamais concaténé.
- Gestionnaire d'erreurs global : messages génériques côté client, détails dans les journaux internes.
- En-têtes : HSTS, Content-Security-Policy stricte, `X-Content-Type-Options: nosniff`, `frame-ancestors 'none'`, `Referrer-Policy`.
- CORS fermé (même origine) ; CSRF sur les requêtes modifiantes ; **limitation de débit** sur les routes sensibles (Cloudflare et application).
- Téléversements : section 4.7.
- **Alerte sur comportement anormal** (exemple : nombreux téléchargements en peu de temps).
- Journaux sans secrets, jetons ni données personnelles inutiles ; horodatages en UTC.
- **Aucun secret** dans le code, Git, les images, les logs ; variables d'environnement différentes par environnement ; `.env.example` seul versionné.
- Clés R2 limitées au bucket et aux opérations nécessaires ; clés de sauvegarde distinctes.
- Outillage : détection de secrets (pre-commit et CI, ex. gitleaks), analyse des dépendances (pip-audit, npm audit, Dependabot), des images (Trivy), analyse statique (Bandit, Semgrep), fichiers de verrouillage, versions figées, branche principale protégée.
- Toute nouvelle dépendance est justifiée, maintenue et passe l'analyse de vulnérabilités. Pas de dépendance pour quelques lignes de code.
- Pas de chiffrement applicatif supplémentaire pour le MVP, **sauf le texte des messages** (§6.L, ADR-0053) (HTTPS + chiffrement au repos des fournisseurs) ; chiffrement par enveloppe envisageable plus tard pour les documents très sensibles.

### 10.6 Tests d'intrusion [VALIDÉ] (D50)
| Quand | Quoi |
|---|---|
| **Chaque lot** | Passe d'attaque manuelle sur les nouveaux points d'entrée : IDOR/BOLA d'un rôle à l'autre, élévation de privilèges (y compris administrateur technique → fonction métier), contournement des circuits et du délai d'opposition, injection, fichiers piégés, CSRF, rejeu de session, manipulation des jetons et des cookies. **Chaque faille trouvée devient un test automatisé permanent.** |
| **CI** | Analyse dynamique automatisée (OWASP ZAP) contre la pile Docker Compose lancée en CI, puis contre le staging dès qu'il existe ; analyse des dépendances, des images et du code. |
| **Avant chaque mise en service réelle, et avant l'usage réel de la signature et des cessions (lot 6)** | **Audit de sécurité obligatoire mené par un agent auditeur** (voir ci-dessous). |

**Audit de sécurité par agent** [VALIDÉ] (D50, ADR-0004)
- Mené par un **agent auditeur distinct** de celui qui développe : nouvelle session, **sans le contexte de développement**.
- Consigne d'attaquant : « trouver un moyen de voir, modifier ou valider ce qui ne devrait pas l'être ».
- Accès : le code, la SPEC et le staging (ou la pile locale tant que le staging n'existe pas) ; **jamais la production sans l'accord explicite du porteur**.
- Méthode : OWASP ASVS niveau 2 et Top 10 API ; outils ZAP en mode actif, sqlmap, nuclei, ffuf.
- Couvre l'**application**, l'**infrastructure** (exposition réseau, tunnel, en-têtes, configuration de Zitadel, SSH) et l'**exercice d'intégrité** (modification directe en base par root : l'alerte doit se déclencher et la vérification hors du serveur la confirmer).
- Produit un **rapport classé par gravité** dans `docs/security/`, sans secrets.
- **L'usage réel n'est autorisé qu'après correction des failles critiques et élevées.**
- Chaque faille trouvée devient un **test automatisé permanent**.
- **Aucun test d'intrusion contre la production sans l'accord explicite du porteur.**

### 10.7 Réponse à incident [RECOMMANDÉ]
- **Compte compromis** : désactivation dans Zitadel et dans Jini, révocation des sessions, revue de l'audit de la période, notification des fondateurs.
- **Alerte d'intégrité** : gel des validations sensibles, examen par deux fondateurs, comparaison avec les ancrages et la dernière sauvegarde saine, décision inscrite au registre.
- **Fuite de secret** : rotation immédiate, revue des accès, rapport dans `docs/security/`.
- **Violation de données personnelles** : procédure de notification **[À DÉFINIR]** (autorité gabonaise, personnes concernées).

---

## 11. Données personnelles et conformité

### 11.1 Cadre [PROVISOIRE, sans avocat] (D47, D51)
- Loi gabonaise **001/2011** sur les données personnelles (modifiée en 2023), autorité **CNPDCP** ; **niveau RGPD appliqué partout**, qu'il soit strictement obligatoire ou non.
- Droit des sociétés : **OHADA**, statuts et pacte (règles en paramètres, section 7).
- Comptabilité et paie : conservation des pièces ; aucun calcul de cotisation ni d'impôt.
- Documents juridiques : l'outil remplit des modèles, il ne rédige pas le droit.
- Toute question juridique non tranchée est **signalée explicitement** dans la PR et dans les points ouverts, jamais supposée.

### 11.2 Obligations avant la première mise en service réelle
- Notification du traitement à la **CNPDCP**, mentionnant l'hébergement en France et le **possible transfert aux États-Unis** (Cloudflare déchiffre le HTTPS au passage).
- **Registre des traitements** tenu dans le dépôt : [`docs/REGISTRE_TRAITEMENTS.md`](docs/REGISTRE_TRAITEMENTS.md), mis à jour **dans la même PR** que toute nouvelle donnée personnelle.
- **Notice d'information** affichée à la première connexion.
- Contrat de sous-traitance d'OVHcloud accepté.
- **Sous-traitants déclarés** : OVHcloud, Cloudflare, Netim, Scaleway.

### 11.3 Durées de conservation (réglages)
| Données | Durée |
|---|---|
| Pièces comptables et justificatifs | 10 ans |
| Registre du capital et décisions | Toute la vie de la société |
| Fiches de paie | 10 ans |
| Messages de la messagerie | Sans limite par défaut, durée réglable plus tard (**durée légale à vérifier**, §15) ; contenu d'un message supprimé ou texte remplacé : effacé après 30 jours ; motif et suite d'un signalement : un an après sa clôture (**à vérifier**, §15) ; appareil retiré : 30 jours (ADR-0053) |
| Ancrages d'intégrité | 10 ans (verrouillage des objets) |
| Comptes désactivés | Anonymisés à l'issue de la conservation nécessaire (sauf actionnaires et fondateurs) |
| Journaux techniques, adresses IP de l'audit, sessions de connexion terminées | **12 mois**, puis suppression par un rôle de purge dédié (ADR-0010) ; les adresses IP de l'audit sont conservées hors de la chaîne |

### 11.4 Minimisation
- Aucune pièce d'identité hors des documents officiels du coffre-fort (accès restreint).
- Moyen de remboursement d'un employé (RIB ou mobile money) conservé uniquement pour les remboursements, visible en entier par la finance seule.
- Droits d'accès et de rectification des personnes ; rectification par écriture de correction.

---

## 12. Architecture et exploitation

### 12.1 Stack [VALIDÉ]
- **Backend** : Python, FastAPI, Pydantic, SQLAlchemy, Alembic. **Monolithe modulaire** : un module par domaine (`identity`, `capital`, `finance`, `commitments`, `assets`, `documents`, `objectives`, `signature`, `partners`, `payroll`, `consultations`, `audit`, `integrity`, `policies`). Couches : routes → services → accès aux données. Les circuits vivent dans `policies` (D24).
- **Frontend** : React + TypeScript (Vite). Interface en français.
- **Base** : PostgreSQL (une base pour l'application, une pour Zitadel, utilisateurs distincts).
- **Tâches planifiées** : conteneur `worker` (même image que l'API) : engagements récurrents, rappels, alertes, clôture, délais d'opposition, ancrages, vérification d'intégrité, rapport mensuel, horodatages à retenter.
- **Documents** : `docxtpl` + **Gotenberg** (conteneur isolé, sans internet, appelé uniquement par l'API, au moment où l'on dépose ou crée le document ; ADR-0047, validé par le porteur le 20 décembre 2026) ; `pyHanko` pour le scellement (D45, D46).
- **Fichiers** : Cloudflare R2, buckets en **juridiction UE** (fichiers ; ancrages avec verrouillage des objets).
- **Mails** : interface d'envoi remplaçable ; **Netim** au départ (`noreply@taxipay-gabon.ga`) ; DKIM et tests de délivrabilité avant la première mise en service (D26, D35, D36).

### 12.2 Infrastructure [VALIDÉ] (D43, D49)
- **VPS OVHcloud en France, 8 Go**. Aucun port web ouvert : **Cloudflare Tunnel**.
- Conteneurs : `proxy` (Caddy : sert le frontend, route `/api`, en-têtes, compression), `api`, `worker`, `zitadel`, `db` (réseau interne uniquement), `gotenberg`, `cloudflared`. Conteneurs non root, versions figées.
- **Staging et production séparés** sur le même serveur : deux Zitadel, deux bases, deux API, deux workers, identifiants distincts.
- Sous-domaines : `app.` (production), `auth.` (connexion Zitadel ; console derrière Cloudflare Access), `staging.` (protégé par Cloudflare Access). Cloudflare Access sur la production : **[À DÉFINIR]**.
- Surveillance de la mémoire (Gotenberg compris), de la disponibilité, du disque et des sauvegardes, avec alertes.

### 12.3 Sauvegardes et maintenance [VALIDÉ]
- Base sauvegardée chaque nuit, chiffrée, vers un bucket R2 séparé + **seconde copie chez Scaleway (France), avec verrouillage des objets** ; bucket de fichiers versionné.
- **Test de restauration chaque trimestre**, et avant la première mise en service réelle.
- Procédure de reconstruction écrite, testée une fois par une autre personne que le porteur (D44).
- Chaque mois : vérifier les alertes et les sauvegardes, mettre à jour les composants.

### 12.4 Environnements et livraison [VALIDÉ]
- Local (Docker Compose), staging, production ; identifiants distincts.
- CI GitHub Actions : formatage, linting, typage, tests unitaires et d'intégration, **tests navigateur Playwright** des parcours critiques, **tests de migration** (appliquer puis annuler chaque migration), analyses de sécurité (section 10.5), ZAP (section 10.6) ; images construites et poussées dans le registre privé GitHub.
- **Avant le VPS** (ADR-0002) : le VPS est commandé **à la fin**, au moment choisi par le porteur, juste avant la première mise en service réelle (ADR-0021). D'ici là, la CI est complète, les images sont construites, le **déploiement est préparé mais désactivé**, et les tests se font en local avec Docker Compose.
- **Ensuite** : déploiement automatique sur le staging après fusion ; **déploiement en production manuel** et validé, avec sauvegarde préalable, migration, vérification et retour arrière possible.

---

## 13. Lots

Ordre : D14, recentré sur le cœur de Jini par ADR-0021 (capital, dépenses, patrimoine, objectifs, signature) ; découpage des conteneurs : ADR-0009, Gotenberg arrivant désormais au lot 6. Chaque lot se termine par une version testée, déployée sur le staging dès que le VPS existe (à la fin, ADR-0021) ; une **mise en service réelle** exige en plus l'**audit de sécurité par agent** avec failles critiques et élevées corrigées (10.6), une restauration testée, et les obligations de la section 11.2 pour la première.

| Lot | Contenu | Critère de fin |
|---|---|---|
| 0 | Dépôt, structure `backend/` et `frontend/`, Docker Compose (PostgreSQL, API, proxy Caddy, Mailpit), squelettes FastAPI et React, formatage, linting, typage, **outillage de sécurité** (secrets, dépendances, images, analyse statique), CI, gestion des secrets, interface d'envoi de mails | `docker compose up` lance la pile du lot 0 ; CI verte avec contrôles de sécurité |
| 1 | **Socle réduit** (ADR-0021) : Zitadel dans Docker Compose (base et utilisateur dédiés), OIDC via Zitadel (BFF, cookie), passkeys imposées (`amr`), ré-authentification, qualités et fonctions datées, pouvoirs et qualités découlant du registre des décisions (§5.4, ADR-0017), module de politiques, refus par défaut, **audit chaîné et vérification**, rôle de base minimal, pôles, purge planifiée, **initialisation** (premiers comptes : fondateurs, associés connus, Président, finance), **fichiers** (R2 UE), **sauvegarde et restauration testées en local** (dont Zitadel), navigation minimale ; CI complète, images construites, déploiement préparé mais désactivé (VPS et déploiement à la fin, ADR-0021) | Les comptes initiaux se connectent avec passkey ou TOTP selon leur rôle et ne voient que leur périmètre ; tests de permissions et d'intégrité verts ; restauration testée ; passe d'attaque du lot faite |
| 2 | **Capital, en tranches.** **2a** : actionnaires, import Excel du registre par le circuit 5.2 (proposition, validation, délai d'opposition), registre chaîné, **ancrage et vérification hors du serveur**, « ma ligne » et vérification par chaque associé avec justificatifs, signalements, décisions en version légère (suspensions), « À faire pour moi » et notifications minimales (validations, oppositions, vérifications), notice d'information, RG-02 (ADR-0018). **2b** : souscription et libération, corrections, paramètres statutaires (7.1), calcul des droits de vote. **2c** : programmes et phases, levées et prix, fiches actionnaires, graphiques, EUR, export chiffré. **2d** : prêts, dividendes. Lien d'inscription d'un associé non listé (§3.4) si l'initialisation ne couvre pas tout le monde. | Chaque tranche testée en local, de l'import à la vérification de sa ligne par chaque associé ; RG-02 branchée (ADR-0018) |
| 3 | Dépenses (2 cas), justificatifs ordinateur et téléphone, circuit 5.3, règles automatiques, dépenses à venir, engagements récurrents, recettes, signalements, clôture calendaire, graphiques ; **inscription des employés** (§3.4) et rattachement à un pôle ; départ d'un collaborateur (version simple, §3.5) | Règle « pas de paiement sans saisie » activable |
| 4 | Patrimoine (module E) : fiches, états, attributaire, origine (un achat crée sa dépense, RG-14) | |
| 5 | Objectifs et registre des décisions complet | |
| 6 | Moteur de documents (docxtpl, Gotenberg dans Docker Compose, filigrane), coffre-fort documentaire, signature maison (scellement, horodatage, copies), actions sur documents, code de vérification, **cession complète** (mécanismes statutaires), modèles provisoires | Usage réel de la signature et des cessions seulement après l'audit de sécurité par agent (10.6) et la correction des failles critiques et élevées |
| 7 | Import du relevé et rapprochement assisté, trésorerie prévisionnelle, budgets et postes, export comptable, rapport mensuel (provisoire puis définitif) | |
| 8 | **Paie étapes 1, 2 et 3** | Les employés consultent leurs fiches de paie |
| 9 | Partenaires | Fin de la phase web |
| 10 | **Messagerie interne** par étapes, A à F (§6.L, ADR-0053, ADR-0054), avant la première mise en service réelle, qui reste possible après n'importe quelle étape ; appels et calendrier dans une autre version | Contrôle de sécurité du module passé, failles critiques et élevées corrigées |
| K | Consultations (module K) | Dès que les nouveaux statuts autorisent la consultation électronique, après le lot 5 |

**Déploiement et première mise en service réelle** (ADR-0021) : **à la fin**, au moment choisi par le porteur. Commande du VPS OVHcloud (8 Go, France), staging, puis production. Conditions : données du capital importées et validées, chaque associé vérifie ses lignes ; audit de sécurité par agent passé (failles critiques et élevées corrigées) ; restauration testée ; obligations de la section 11.2 (DKIM, CNPDCP, notice). Jusque-là, tout se teste en local avec Docker Compose.

Phase 2 : application mobile sur la même API.

---

## 14. Définition de « terminé » et workflow

### 14.1 Définition de « terminé » [VALIDÉ]
Une fonctionnalité est terminée quand :
- son **analyse des menaces** est notée dans la PR ;
- ses tests unitaires et d'intégration passent, **dont tests de permissions, de périmètre, d'accès non authentifié, de circuits (tableaux de cas)** et cas limites ;
- les **tests navigateur Playwright** couvrent les parcours critiques qu'elle touche (connexion avec passkey, saisie d'une dépense sur téléphone, validation d'un mouvement de capital, signature) ;
- chaque nouvelle migration est **testée dans les deux sens** (appliquer puis annuler) ;
- sa **passe d'attaque** est faite et chaque faille trouvée est devenue un test ;
- ses actions sensibles sont auditées (et chaînées ou ancrées selon les sections 8.1 et 10.4) ;
- sa section du **guide utilisateur** est écrite ;
- toute nouvelle donnée personnelle est au **registre des traitements** (finalité, accès, conservation) ;
- toute question juridique non tranchée est signalée dans la PR et en section 15 ;
- formatage, linting, typage, analyses de sécurité et CI sont au vert.

### 14.2 Workflow [VALIDÉ]
- Dépôt GitHub **privé** sur l'offre gratuite : la protection de branche y est indisponible, donc `main` est protégée **par discipline** (ADR-0005) : PR obligatoire, CI verte obligatoire, **seul le porteur fusionne**. Garde-fous : hook pre-push qui refuse tout push vers `main`, et règles d'interdiction dans les paramètres Claude Code du projet (push vers `main`, push forcé, `gh pr merge`). La protection de branche est réactivée dès la création de l'organisation GitHub de l'entreprise (D16).
- Une branche par tâche (`feat/`, `fix/`, `chore/`, `docs/`, `security/`) ; Conventional Commits.
- Pas de `push --force` sur une branche partagée, pas de contournement des hooks.
- PR : objectif, changements, analyse des menaces, tests, migrations, points juridiques, points à vérifier.
- Toute modification de schéma par migration Alembic, non destructive par défaut.
- Règles pour l'agent de développement : [`CLAUDE.md`](CLAUDE.md).

---

## 15. Points ouverts

- **Messagerie** (§6.L), avant la mise en service : durée de conservation des messages, et des signalements clos (un an), au regard de la loi 001/2011 ; information des employés ; accès en cas de litige (règle du porteur, RG-60, **à faire valider par un juriste**).
- **Avance de frais jamais justifiée** (§6.C, ADR-0066) : peut-on la retenir sur le salaire, et à quelles conditions ? **Question de droit du travail** ; Jini ne retient rien.
- **Prestataire personne physique** : obligations fiscales et sociales de l'entreprise (retenue à la source, déclaration) à confirmer avec le comptable ; Jini ne calcule rien.
- **Droits de vote** : hors du cœur de Jini, à reprendre avec les nouveaux statuts (porteur, 18/11/2026).
- **Refonte des statuts et du pacte** : 4 fondateurs, majorité d'agrément (divergence actuelle), valeurs de la section 7.1, statut de Fondateur principal, droits du `general_manager`, autorisation de la consultation électronique.
- **Liste des fondateurs** à répartir entre initialisation et inscription par lien.
- **DKIM** (clé Netim, enregistrement Cloudflare) et tests de délivrabilité, avant la première mise en service.
- **Notification CNPDCP**, notice d'information, contrat de sous-traitance OVHcloud, avant la première mise en service.
- **Règle « pas de paiement sans saisie »** décidée par la direction.
- **Réglages courants** de la section 7.2.
- Procédure de notification d'une violation de données.
- Format d'export des relevés BGFI ; format d'échange avec le comptable ; accusé de réception des fiches de paie.
- Valorisation des apports en nature ; autres origines de biens.
- Cloudflare Access sur la production ou non ; choix du coffre de mots de passe partagé.
- Organisation GitHub de l'entreprise ; **réactiver la protection de `main` dès sa création** (ADR-0005).
- Avis d'un avocat (facultatif) : signature (D8), cessions, ANPI, données personnelles (D47).
- **Commande du VPS OVHcloud (8 Go, France) à la fin**, au moment choisi par le porteur, juste avant la première mise en service réelle (ADR-0021).
- Temps disponible pour planifier les lots.
