# Cœur de Jini terminé : inscription, registre complet, modèles, cession, signature enrichie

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

## Plus tard

- Placement des champs et de la signature à un endroit précis de la page, avec un aperçu du PDF : il demande une visionneuse PDF dans le navigateur (dépendance lourde). Aujourd'hui, les valeurs et la signature dessinée sont sur des pages ajoutées au document.
- Import de modèles Word.
