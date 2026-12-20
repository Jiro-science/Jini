# Cœur de Jini terminé : inscription, registre complet, modèles, cession, signature enrichie

> **Modifié le 19 décembre 2026** par la réunion des deux branches (porteur : « la qualité du front-end, c'est celle de la branche refonte »). Restent valables : l'inscription, le registre des décisions, le réglage des paiements, le suivi des signatures, les types de champs et « pour qui ». Sont remplacés : l'interface et le placement sur le document (ADR-0047), les modèles en texte et leur validation par une décision (ADR-0048 : modèles Word, validés par le Président). La cession inscrit le mouvement et remplit l'acte ; l'envoi se fait ensuite dans la salle de signature, où les deux parties sont déjà choisies, pour que leurs signatures soient posées sur l'acte.

Porteur, 18/11/2026 : « fini le cœur de Jini à 100 % sur la partie développement ». Puis : « Jini doit être simple à utiliser, agréable, pro, avec des calculs automatiques si nécessaire, scalable, avec du visuel quand c'est nécessaire, dans le contexte gabonais ».

## Décision

- **Inscription (#19)** :
  - un lien à usage unique, valable `signup_link_days` jours (7 par défaut), créé par la finance ou le Président depuis l'annuaire ;
  - le compte créé est **en attente** (`pending`) : connexion refusée, aucun droit ; une décision qui lui donne une qualité ou une fonction l'active ;
  - les doublons d'adresse et les liens servis, expirés ou inconnus sont refusés avec un motif ;
  - l'administrateur technique inscrit un employé sans pouvoir, dans un pôle (D52).
- **Registre des décisions complet (#17)** : forme (assemblée, consultation écrite, acte unanime, décision du Président), motifs, participants (comptes ou noms) et liens vers un objectif, un bien, une signature ou un document du coffre-fort.
- **« Pas de paiement sans saisie »** (lot 3) : réglage `payment_requires_receipt`, désactivé par défaut. Quand il est activé, une dépense ne se marque payée qu'avec un justificatif joint.
- **Signature** :
  - suivi horaire : relance des signataires internes `signature_reminder_days` jours avant l'échéance (un externe : l'émetteur est prévenu) ; avis d'expiration ; reprise automatique d'un scellement échoué ;
  - **signature dessinée** au doigt ou à la souris, visuelle seulement (SPEC §6.H) : les tracés sont gardés en coordonnées et redessinés en vecteurs sur une page du document scellé, sans image ni dépendance ; la date est en heure de Libreville (UTC+1, sans heure d'été).
- **Documents remplis par Jini** (D45, RG-28) :
  - modèles versionnés (acte de cession, ordre de mouvement, procès-verbal), remplis avec les données de Jini ;
  - calculs automatiques : capital effectif, prix total = actions fois prix unitaire ;
  - identité de la société en réglages (raison sociale, siège, RCCM) ;
  - une version n'est **validée** que si elle cite une décision du registre ; sinon chaque page porte « PROVISOIRE, à valider » ;
  - le document est généré depuis le formulaire d'envoi à la signature.
  - **Écart à la SPEC** : la SPEC prévoyait des modèles Word convertis par Gotenberg. Des modèles texte rendus en PDF par Jini évitent un service et deux dépendances, et suffisent aux actes actuels. L'import Word pourra venir plus tard si un avocat fournit des modèles Word.
- **Cession d'actions de bout en bout** (page Capital, finance et Président) :
  - une seule action : proposition du mouvement au registre (circuit §5.2), acte rempli par Jini, envoi à la signature du cédant et du cessionnaire ;
  - calcul du total, de la part du capital, et plafond des actions du cédant ;
  - la cession est libre aujourd'hui : agrément, préemption et inaliénabilité ne s'appliquent que si les paramètres statutaires les prévoient.

- **Champs et signatures placés sur le document** (porteur, 18/11/2026 : « placer des champs dans un endroit précis sur le PDF », « pense à tous les cas », « ça ne doit pas être long »). Les pratiques de référence du marché, adaptées :
  - l'émetteur voit les pages du PDF et **touche** l'endroit voulu : l'élément choisi s'y pose, puis le suivant encore à placer est sélectionné tout seul ; une zone se **glisse** pour la déplacer, s'**agrandit** par son coin, s'ajuste aux flèches du clavier, se retire par × ; même geste au doigt sur téléphone ;
  - à la fin, les valeurs et la signature dessinée sont **écrites à leur emplacement sur les pages d'origine** (écriture incrémentale avant le scellement, coordonnées vérifiées contre les pages réelles) ; un élément non placé va, comme avant, sur une page ajoutée ; le placement reste facultatif ;
  - **pour qui** : chaque champ est pour un signataire, pour **tous les signataires** (chacun le sien), ou **pour l'émetteur** ; les valeurs de l'émetteur sont saisies à l'envoi et écrites dans le document **avant** toute signature : les signataires signent un document qui les contient déjà (nouveau fichier, empreinte de la demande, événement d'audit `document.filled_by_sender`) ;
  - **types** : date du jour **écrite par Jini** ; nom et prénom et adresse mail **pré-remplis** : depuis le profil pour une personne de Jini (aucune saisie possible) ; pour une personne extérieure, Jini ne connaît que ce que l'émetteur a saisi : son adresse est prouvée par le code reçu, son nom est **déclaré** (pré-rempli, elle le confirme ou le corrige en signant) ; une couleur par personne sur l'aperçu ; adresse, téléphone, numéro (pièce, contrat), nombre, **montant en FCFA** (entier, écrit en chiffres et en toutes lettres comme dans un acte, orthographe traditionnelle : « deux cents millions », « quatre-vingt mille »), date, case à cocher, mention à recopier, texte libre ; chacun contrôlé côté serveur et doté du bon clavier sur téléphone ;
  - ajouts en un geste (Nom, Date, Adresse, Montant, Téléphone, « Lu et approuvé ») ; l'intitulé se remplit selon le type ;
  - les coordonnées sont des décimaux exacts (`NUMERIC(5,4)`, aucune colonne flottante dans Jini), arrondies à l'entrée puis vérifiées ;
  - **dépendance** : `pdfjs-dist` 6.5.438 (visionneuse PDF de Mozilla, la référence, maintenue ; version corrigeant GHSA-hq66-cqwq-w95j), chargée seulement à l'ouverture du placement (le paquet principal ne grossit pas ; utile sur les connexions lentes) ; elle n'exécute pas de script du PDF et ne sert qu'à afficher les pages.

## Plus tard

- Import de modèles Word.
