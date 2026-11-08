# Journal des décisions : Jini

Issu de la séance de cadrage du 8 novembre 2026 (questions Q1 à Q49 → décisions D1 à D49, plus D50 à D52 ajoutées à la validation). Le numéro Dn correspond à la question Qn.

**Ce journal est figé** : il reste l'historique de la séance de cadrage. Les décisions suivantes sont des ADR dans [`docs/adr/`](adr/), qui citent les Dxx concernées.
Ce journal garde le **pourquoi** des choix. La SPEC (`SPECIFICATION.md`) décrit l'état courant et fait foi pour le développement ; en cas d'écart, la SPEC est mise à jour par une PR qui cite la décision concernée.

**Statuts**
- **Définitive** : à respecter tel quel ; la changer exige une nouvelle décision dans ce journal.
- **Provisoire** : appliquée maintenant, révision attendue (circuits de validation, valeurs statutaires, choix en l'absence d'avocat). Le code doit la rendre facile à changer (voir D24).
- **Remplacée** : conservée pour l'historique, voir la décision qui la remplace.

---

## 1. Périmètre et méthode

| # | Décision | Statut |
|---|---|---|
| D1 | Outil **développé sur mesure**, sans abonnement à un logiciel tiers. On peut s'inspirer d'outils existants (Odoo, logiciels de notes de frais) pour l'ergonomie et les modèles de données, sans les intégrer. | Définitive |
| D2 | Un seul développeur (le porteur du projet) ; le code est écrit par Claude Code. Priorité à la **qualité**, avec des livraisons régulières pour ne pas laisser les associés des mois sans rien. | Définitive |
| D3 | La règle « pas de paiement ni de remboursement sans saisie dans l'outil » est obtenue par le porteur auprès de la direction (hors outil). | Définitive |
| D5 | Les anciens documents (SPECIFICATION, solution fonctionnelle, infrastructure, CLAUDE.md du dossier `Outil_interne_TaxiPay`) servent de **contexte**. Une nouvelle SPEC unique est rédigée dans ce dépôt. **Tout ce qui a été validé dans les anciens documents et n'est pas contredit par D1 à D50 reste valable et figure dans la nouvelle SPEC** (notamment le « pourquoi » obligatoire, la saisie minimale, les engagements récurrents, le rapport mensuel, le tableau de bord par rôle, le guide filtré par permission, les modules et leurs fonctionnalités). En cas de doute, on demande au porteur. | Définitive |
| D6 | **Sécurité dès la conception**, pas seulement en fin de lot : chaque fonctionnalité est conçue et codée de façon sécurisée dès la première ligne (refus par défaut, contrôle de périmètre, réponses filtrées, validation des entrées, audit, secrets hors du code, dépendances justifiées). Avant de coder un module : courte analyse des menaces. Pendant : tests de permissions et de périmètre écrits en même temps que le code. Les tests d'intrusion (D50) **vérifient**, ils ne servent pas à corriger après coup. | Définitive |
| D51 | **Conformité légale dès la conception** : données personnelles (loi gabonaise 001/2011 modifiée en 2023, niveau RGPD, D47) : pour chaque nouvelle donnée, sa finalité, qui y accède et sa durée de conservation, et mise à jour du registre des traitements **dans la même PR** ; droit des sociétés (OHADA, statuts et pacte, D31, D37) : les règles statutaires restent des paramètres ; comptabilité et paie : conservation des pièces (D47), aucun calcul de cotisation ni d'impôt (D9) ; documents juridiques : l'outil remplit des modèles, il ne rédige pas le droit, filigrane « PROVISOIRE » tant qu'un modèle n'est pas validé (D45). Une question juridique non tranchée est **signalée explicitement** (PR et points ouverts), jamais supposée. | Définitive |
| D7 | **Tout le périmètre** est construit (10 modules) ; pas d'arrêt au MVP. | Définitive |
| D12 | Ce journal est la base de la nouvelle SPEC, dans `C:\Users\jiroa\Jini`, poussée sur GitHub. | Définitive |
| D14 | Ordre des lots : socle → capital → dépenses et engagements → pilotage → patrimoine, coffre-fort et paie → objectifs et décisions → signature et cession → partenaires. **Mise en service réelle du capital dès qu'il est prêt**, puis livraison à la fin de chaque lot. Le module « Consultations » (D38) vient après les objectifs et décisions. | Définitive |
| D16 | Le dépôt reste pour l'instant sur le compte personnel `Jiro-science` (privé). Une organisation GitHub de l'entreprise sera créée plus tard. | Provisoire |

## 2. Rôles et pouvoirs

| # | Décision | Statut |
|---|---|---|
| D40 | La fonction s'appelle **`president`** partout (SAS : Président, pas PDG). Fonction optionnelle `directeur_general` prévue si les nouveaux statuts la créent. | Définitive |
| D21 | Pas de fonction « comptable » séparée : le comptable fait partie du **pôle finance** (interne uniquement, pas d'externe). La fonction `finance` voit le registre du capital et ses justificatifs et peut proposer ou valider des mouvements ; aucun accès aux objectifs ni aux documents « fondateurs ». D'autres postes pourront s'ajouter au pôle finance. | Définitive |
| D30 | La fonction finance a un titulaire **dès la mise en service** (nommé via l'initialisation, D34). Poste vacant : recours au Président ou à un autre membre du pôle finance ; personne d'éligible → opération bloquée et alerte. | Provisoire |
| D33 | Jini **ne gère pas le recrutement** : le Président recrute (plus tard une fonction RH, prévue dans le modèle), l'outil inscrit les personnes. **Inscription d'un employé sans pouvoir de validation** : par l'administrateur technique à la demande du Président (ou de la future fonction RH), invitation par mail, rattachement à un pôle, audit ; pas de double validation. **Attribution d'un pouvoir** (Président, finance, responsable de pôle) **ou d'une qualité d'associé** : lien obligatoire vers une décision, proposée par l'administrateur technique, validée par le Président (par la finance pour la nomination du Président), ancrage immédiat, délai d'opposition des fondateurs. Mode d'élection et durée de mandat du Président = paramètres (actuellement : élu par les cofondateurs, pondéré par les actions non diluables, 4 ans) ; l'outil enregistre la décision et la fin de mandat. **L'administrateur technique ne peut jamais s'attribuer une fonction métier ni un pouvoir de validation.** | Provisoire (circuit) |
| D34 | **Commande d'initialisation à usage unique** : crée les premiers comptes et rôles à partir d'un fichier relu par le Président et au moins un fondateur ; entièrement tracée et ancrée ; ensuite désactivée définitivement (la base garde la trace de son exécution). | Définitive |
| D52 | **Inscription des fondateurs et associés**, deux voies : (1) ceux qui sont connus sont listés dans le fichier d'initialisation (D34) : compte créé avec leur qualité, invitation par mail, activation par la personne elle-même (mot de passe et deux passkeys) ; (2) les autres s'inscrivent via un **lien d'inscription à durée limitée** partagé par le Président : le compte créé n'a **aucun droit** et reste en attente, puis il est rattaché à sa ligne d'actionnaire du registre et la qualité est attribuée selon le circuit D33 (proposition, validation par une autre personne, délai d'opposition, ancrage). Inscriptions en double ou inconnues : signalées et rejetées avec motif. | Définitive |
| D19 | Menaces par priorité : (b) un utilisateur interne qui cherche à sortir de son périmètre, (a) le hameçonnage d'un compte sensible, (c) une collusion de deux personnes (risque résiduel couvert par l'audit et le rapport mensuel), (d) un attaquant externe opportuniste. **Passkeys imposées** aux comptes à accès sensible (fondateurs, Président, finance, administrateur technique), **au moins deux passkeys par personne** ; TOTP accepté pour les autres ; pas de SMS. | Définitive |
| D25 | L'obligation de passkey est **vérifiée par l'application** (champ `amr` du jeton Zitadel) à chaque connexion : une session sans passkey est refusée pour un rôle sensible. Un test le prouve. Valeurs exactes de `amr` à vérifier au lot 1. | Définitive |

## 3. Circuits de validation (tous provisoires)

Principe commun, **définitif** : personne ne valide sa propre opération ; deux validations viennent toujours de deux personnes différentes de l'auteur ; personne d'éligible → opération bloquée et alerte.

| # | Décision | Statut |
|---|---|---|
| D20 | **Import initial du capital** : la finance propose, le Président valide (deux personnes différentes). Puis chaque associé vérifie ses lignes avec les justificatifs et peut contester ou signaler. Sans réponse : relances, la ligne reste « non vérifiée ». **Jamais de confirmation automatique.** | Provisoire |
| D22 | **Un seul circuit pour tous les mouvements de capital** (import, souscription, libération, cession, apport, correction) : la finance propose, le Président valide, l'associé concerné vérifie sa ligne. Chacun voit ce qu'il a à faire dans « À faire pour moi ». | Provisoire |
| D29 | Un mouvement de capital n'est **effectif qu'après un délai d'opposition** de 7 jours (réglable). Tous les fondateurs sont notifiés ; chacun peut **suspendre** avec un motif ; la suspension renvoie au registre des décisions. | Provisoire |
| D23 | **Dépenses** : premier valideur = responsable de pôle ; si l'auteur est le responsable de pôle ou si le pôle n'a pas de responsable → le pôle finance. **Au-dessus du seuil**, seconde validation par le Président ; si le Président est l'auteur ou a déjà validé → la finance. Pas de fondateur dans le circuit des dépenses. | Provisoire |
| D18 | (Seconde validation des dépenses par un fondateur.) | Remplacée par D23 |
| D32 | **Correction après clôture** : même circuit que l'objet corrigé (dépense : la finance propose, le Président valide ; capital : D22 + D29). | Provisoire |
| D39 | **Signalements** : traités par une personne qui n'a **ni proposé ni validé** l'opération. Capital : un fondateur non concerné, désigné à tour de rôle par l'outil. Dépense : un membre du pôle finance qui n'a pas validé, sinon le Président s'il n'a pas validé. Personne d'éligible → le signalement remonte au registre des décisions. Les fondateurs sont notifiés des signalements visant la finance ou le Président. Remplace la partie « signalements » de Q32. | Provisoire |
| D24 | Tous les circuits sont codés dans **un seul module de politiques** (qui peut proposer, valider, quand bloquer), avec des **tests en tableau** (un test par cas). Pas de moteur de règles configurable depuis l'interface. Changer un circuit = une PR avec ses tests. Les seuils et délais sont des réglages audités. | Définitive |

## 4. Capital et règles statutaires

| # | Décision | Statut |
|---|---|---|
| D31 | **Cessions** : mécanismes à prévoir, valeurs actuelles entre parenthèses et à revoir. Période d'**inaliénabilité** avec accord unanime (jusqu'au 28/10/2030). Cession entre actionnaires libre ou non ; cession à un tiers avec **majorité d'agrément** (divergence actuelle entre statuts et pacte, à clarifier) et adhésion de l'acquéreur au pacte. **Préemption** par ordre de priorité (fondateurs d'abord, puis autres actionnaires), au même prix, délai réglable ; désaccord sur le prix → statut « expertise ». **Sortie conjointe** (totale ou proportionnelle) et **sortie forcée** au-delà d'un seuil (80 %). Formalités : acte écrit déposé, signification à la société, suivi de l'enregistrement au RCCM jusqu'au récépissé. Inscription au registre : circuit D22 + D29 ; si le Président ou la personne finance est partie à la cession, l'autre valide avec un second membre du pôle finance s'il existe. | Mécanismes : définitive ; valeurs : provisoire |
| D37 | **Mécanismes codés** dans le module de politiques et testés (inaliénabilité, préemption par priorité, sortie conjointe, sortie forcée, réserve légale, consultation écrite). **Valeurs en réglages** (dates, délais, majorités, seuils). Modifier un **paramètre statutaire** exige : lien vers une décision, circuit D22, délai d'opposition D29, ancrage immédiat. Les seuils courants (dépenses, rappels) restent de simples réglages audités. | Définitive |
| — | Le modèle doit aussi permettre, sans figer les valeurs : qualités `fondateur` (4 aujourd'hui, liste modifiable) et `associe_exterieur` ; statut éventuel de « Fondateur principal » ; catégories ou attributs d'actions (actions « non diluables » qui pondèrent l'élection du Président) ; règle de décision réglable pour l'augmentation de capital (unanimité) ; prêts **uniquement dans le sens associé → entreprise** ; dividendes après **réserve légale** (taux et plafond réglables), puis répartition selon les statuts ; consultations écrites avec délai minimal et règle de non-réponse (15 jours, abstention) ; future fonction RH. | Provisoire (valeurs) |
| D41 | **Capital souscrit et capital libéré sont distincts** : nouveau type de mouvement `liberation`, rattaché à la souscription, avec justificatif bancaire. Le registre affiche pour chaque associé le capital souscrit, le capital libéré et le reste à libérer avec son échéance ; alerte à l'associé avant chaque échéance. C'est la libération qui alimente « l'utilisation de mon argent par programme ». | Définitive |
| D38 | Au lot 2, Jini **enregistre** les décisions et les procès-verbaux et **calcule les droits de vote** ; les votes ont lieu hors de l'outil. Le module **« Consultations »** (organiser les votes dans l'outil) vient après les objectifs et décisions, quand les nouveaux statuts autoriseront la consultation électronique. | Définitive |
| D27 | **XAF** est la seule devise de référence et d'affichage. Saisie en EUR possible : conversion automatique au **taux fixe de 655,957**, montant d'origine conservé (pour correspondre au justificatif). Aucune autre devise pour l'instant. | Définitive |

## 5. Finances et paie

| # | Décision | Statut |
|---|---|---|
| D17 | **Clôture calendaire** : le mois M est clôturé à la fin du mois M+1 (délai réglable). Avant la clôture, une dépense du mois M peut être signalée ; après, le mois est figé et seule une écriture de correction est possible (circuit D32). Rapport mensuel **provisoire**, puis **définitif** à la clôture. Une dépense validée après la clôture est rattachée au mois ouvert. | Définitive |
| D28 | Associé extérieur : **refus par défaut**. Il ne voit que les totaux tant que la direction n'a pas fixé le seuil de visibilité des dépenses. Le changement de seuil est tracé et ancré. | Définitive |
| D9 | Paie : étapes 1 (dépôt et consultation des fiches), 2 (préparation : fiches contrat, éléments variables du mois, export) et 3 (import des montants du comptable et génération des bulletins à partir de modèles) toutes construites ; mise en usage une fois l'ensemble en place. L'outil ne calcule aucune cotisation ni aucun impôt. | Définitive |

## 6. Intégrité et preuve

| # | Décision | Statut |
|---|---|---|
| D4 / D11 | Le compte root ne doit rien modifier : tout passe par l'application. Cette règle est **contrôlée techniquement** (détection, pas prévention) : (1) l'application se connecte avec un rôle de base **sans UPDATE ni DELETE** sur le journal d'audit et le registre du capital ; une validation est une **nouvelle ligne d'événement**, le statut est calculé ; (2) le journal d'audit et le registre sont **chaînés par empreintes SHA-256**, et les insertions dans une même chaîne sont sérialisées (verrou) pour éviter les bifurcations ; (3) **ancrage externe quotidien** de l'empreinte de tête (bucket séparé, identifiants distincts) et mail court aux fondateurs ; (4) un **outil de vérification** (une commande et une tâche quotidienne) recalcule la chaîne et alerte les fondateurs en cas d'écart ; (5) SSH : comptes nominatifs, clé uniquement, root direct interdit, sudo journalisé, journaux exportés hors du serveur au fil de l'eau, nombre de personnes avec accès root réduit au minimum ; (6) une alerte d'intégrité est traitée par **au moins deux fondateurs**. Découpage : lot 1 (rôle de base, audit chaîné, ancrage, outil de vérification, SSH) ; lot 2 (chaînage du registre du capital). | Définitive |
| D13 | Les trois failles restantes sont fermées : (1) la vérification est **possible hors du serveur**, par un fondateur, à partir d'une sauvegarde ; (2) **verrouillage des objets** sur le bucket des ancrages (rétention alignée sur la conservation légale, 10 ans par défaut) ; (3) **ancrage immédiat** pour les validations de capital, les signatures, les exports du registre et les modifications de seuils. | Définitive |
| D42 | **Ajout seul et chaînage** pour le registre du capital, le journal d'audit, les validations (dépenses, rôles, paramètres statutaires) et les signatures. **Tables classiques** pour le reste, avec historique automatique dans l'audit (avant et après) et suppression interdite par les droits de la base. | Définitive |
| D48 | Les entrées chaînées ne contiennent **que des identifiants internes (UUID)**, jamais de nom, d'adresse mail ni de RIB. Les données personnelles vivent dans une table séparée, hors de la chaîne, anonymisable par une opération tracée. **L'interface affiche toujours les noms** : elle relie, au moment de l'affichage, l'identifiant stocké dans la chaîne à la personne correspondante. L'anonymisation n'intervient **qu'après la durée de conservation** et remplace le nom par un libellé stable (« Ancien employé n°X »), pour qu'on sache toujours que plusieurs actions viennent de la même personne. Les **actionnaires et fondateurs ne sont jamais anonymisés**. La rectification passe par une écriture de correction. Les champs libres chaînés (motifs, « pourquoi ») affichent un rappel de ne pas y mettre de données personnelles. | Définitive |
| D8 | **Signature électronique maison**, gratuite, sans prestataire. Prémisse retenue : la signature est valable tant qu'on peut remonter à la personne (horodatage, IP, appareil, second facteur ou code par mail). | Provisoire (prémisse juridique non vérifiée par un avocat) |
| D15 | Preuve de signature renforcée : consentement explicite (texte exact horodaté), empreinte du PDF inscrite dans la chaîne d'audit ancrée, envoi immédiat du PDF signé et du certificat de preuve à **chaque** signataire par mail. | Définitive |
| D46 | **Scellement** du PDF final avec pyHanko (certificat de l'entreprise) et **horodatage RFC 3161** par une autorité tierce gratuite. Si l'autorité ne répond pas : la signature est enregistrée, l'horodatage est retenté automatiquement, alerte en cas d'échec prolongé. | Définitive |

## 7. Architecture et exploitation

| # | Décision | Statut |
|---|---|---|
| D10 | **Zitadel auto-hébergé** (OIDC), version figée, configuration versionnée ; restauration de Zitadel testée au lot 1. | Définitive |
| D43 | **VPS OVHcloud en France, 8 Go.** Staging et production séparés sur le même serveur : deux Zitadel, deux bases, deux API, deux workers. Surveillance de la mémoire, Gotenberg compris. | Définitive |
| D44 | **Accès de secours** : clé SSH, accès aux comptes fournisseurs et clé de déchiffrement des sauvegardes dans un coffre de mots de passe partagé, accessible à deux fondateurs, avec une copie scellée hors ligne. Procédure de reconstruction écrite et **testée une fois par une autre personne** que le porteur. Toute utilisation d'un accès de secours déclenche une alerte d'intégrité. | Définitive |
| D45 | Modèles de documents en **DOCX** remplis avec `docxtpl` ; conversion en PDF par **Gotenberg** (conteneur isolé, sans accès à internet, appelé uniquement par le worker) ; filigrane « PROVISOIRE » ajouté après la conversion. Même moteur pour la paie et les cessions. | Définitive |
| D26 / D35 | Mails envoyés par l'**hébergement mail Netim** (adresse `noreply@`), derrière une interface dans le code qui permet de changer de service. Pas de SMS. Les associés peuvent utiliser leur adresse personnelle au début. Configuration (DKIM, tests de délivrabilité) traitée avant la première mise en service réelle. | Provisoire |
| D36 | État DNS de `taxipay-gabon.ga` (vérifié le 08/11/2026) : DNS chez Cloudflare, MX chez Netim, **DMARC `p=none`** (pas de blocage des mails actuels), **SPF présent** (`ip4:185.26.104.0/22 ~all`, a priori la plage Netim), **DKIM absent** (clé à obtenir auprès de Netim, enregistrement à ajouter dans Cloudflare). | Constat |
| D49 | Cloudflare est conservé (DNS, Tunnel, proxy, R2). Buckets R2 (fichiers et ancrages) créés en **juridiction UE**. Seconde copie des sauvegardes chez **Scaleway, en France, avec verrouillage des objets**. | Définitive |

## 8. Données personnelles

| # | Décision | Statut |
|---|---|---|
| D47 | Décision prise **sans avocat**, avec une approche prudente, révisable si un avocat est consulté. Hébergement en France (UE), le plus défendable comme transfert « adéquat » au sens de la loi gabonaise 001/2011 (modifiée en 2023). **Niveau RGPD appliqué partout** : minimisation, finalités définies, accès restreints, durées de conservation, droits d'accès et de rectification. **Avant la première mise en service réelle** : notification à la CNPDCP (en mentionnant l'hébergement en France et le possible transfert aux États-Unis via Cloudflare, qui déchiffre le HTTPS au passage), registre des traitements tenu dans le dépôt, notice d'information affichée à la première connexion, contrat de sous-traitance d'OVHcloud accepté. Durées de conservation (réglages) : pièces comptables et justificatifs 10 ans ; registre du capital et décisions pendant toute la vie de la société ; fiches de paie 10 ans ; comptes désactivés anonymisés ensuite (D48). Aucune pièce d'identité hors des documents officiels du coffre-fort ; RIB d'un employé conservé uniquement pour les remboursements, visible par la finance seule. **Sous-traitants déclarés** : OVHcloud, Cloudflare, Netim, Scaleway. | Provisoire (sans avocat) |

## 9. Sécurité offensive

| # | Décision | Statut |
|---|---|---|
| D50 | **Tests d'intrusion (« mode pirate »)**, en vérification de D6 : (1) **dans chaque lot**, passe d'attaque manuelle sur les nouveaux points d'entrée : IDOR/BOLA d'un rôle à l'autre, élévation de privilèges (y compris administrateur technique → fonction métier), contournement des circuits de validation et du délai d'opposition, injection, fichiers piégés, CSRF, rejeu de session, manipulation des jetons et des cookies ; chaque faille trouvée devient un **test automatisé permanent** ; (2) **en CI** : analyse dynamique automatisée (OWASP ZAP), analyse des dépendances, des images et du code ; (3) **audit de sécurité obligatoire mené par un agent auditeur distinct** de celui qui développe (nouvelle session sans le contexte de développement, consigne d'attaquant : « trouver un moyen de voir, modifier ou valider ce qui ne devrait pas l'être », accès au code, à la SPEC et au staging), **avant chaque mise en service réelle et avant l'usage réel de la signature et des cessions (lot 7)** ; il suit OWASP ASVS niveau 2 et le Top 10 API, utilise ZAP en mode actif, sqlmap, nuclei et ffuf, couvre l'application, l'**infrastructure** (exposition réseau, tunnel, en-têtes, configuration de Zitadel, SSH) et l'**exercice d'intégrité** (modification directe en base par root : l'alerte doit se déclencher et la vérification hors du serveur la confirmer), et produit un **rapport classé par gravité** dans `docs/security/`, sans secrets. **L'usage réel n'est autorisé qu'après correction des failles critiques et élevées**, et chaque faille devient un test permanent. **Aucun test d'intrusion contre la production sans l'accord explicite du porteur.** _Modifiée après la séance : l'audit externe recommandé est remplacé par cet audit obligatoire par agent (ADR-0004)._ | Définitive |

---

## Points en attente

| Point | Échéance | Responsable |
|---|---|---|
| Refonte des statuts et du pacte (4 fondateurs ; divergence sur la majorité d'agrément ; valeurs statutaires à mettre à jour dans les réglages) | Avant l'usage réel des cessions | Fondateurs |
| Configuration DKIM (clé Netim, enregistrement dans Cloudflare) et tests de délivrabilité vers Gmail et Outlook | Avant la première mise en service réelle | Porteur |
| Notification du traitement à la CNPDCP, registre des traitements, notice d'information, contrat de sous-traitance OVHcloud | Avant la première mise en service réelle | Porteur |
| Création de l'organisation GitHub de l'entreprise (deux propriétaires, double authentification imposée) et transfert du dépôt | Plus tard | Porteur |
| Réactiver la protection de `main` dès la création de l'organisation GitHub (ADR-0005) | À la création de l'organisation | Porteur |
| Règle « pas de paiement sans saisie » décidée par la direction | Avant la mise en service des dépenses | Porteur |
| Seuils et délais : double validation des dépenses, visibilité pour les associés extérieurs, rappels de justificatif, délai de réponse aux signalements, délai de signalement sur les investissements, taille maximale des fichiers, durée de ré-authentification | À chaque lot concerné | Direction |
| Format d'export des relevés BGFI ; format d'échange avec le comptable | Lots 4 et 5 | Finance |
| Avis d'un avocat (signature, cessions, ANPI, données personnelles) : facultatif, révise D8 et D47 | Si consulté | Fondateurs |
| Commande du VPS OVHcloud (8 Go, France) | Fin du lot 1 | Porteur |
| Liste des fondateurs (4 après la refonte des statuts) à répartir entre initialisation (D34) et inscription par lien (D52) | Avant la mise en service du capital | Président |
