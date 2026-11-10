# Registre des traitements : Jini

Tenu au titre de la loi gabonaise 001/2011 (modifiée en 2023) et au niveau RGPD (D47, D51).
**Mis à jour dans la même PR que toute nouvelle donnée personnelle.** Les durées sont des réglages (SPECIFICATION.md, section 11.3).

- **Responsable du traitement** : TaxiPay SAS (Gabon). Contact : **[À DÉFINIR]**.
- **Hébergement** : OVHcloud, France (UE).
- **Sous-traitants** : OVHcloud (serveur), Cloudflare (DNS, tunnel, proxy, stockage R2 en juridiction UE ; société américaine qui déchiffre le HTTPS au passage : **transfert possible vers les États-Unis**), Netim (envoi des mails), Scaleway (seconde copie des sauvegardes, France).
- **Notification CNPDCP** : à faire avant la première mise en service réelle. Statut : **non faite**.

| Traitement | Finalité | Personnes concernées | Données | Qui y accède | Conservation | Lot |
|---|---|---|---|---|---|---|
| Comptes et accès | Authentifier, attribuer les droits | Utilisateurs | Identifiant Zitadel, nom, prénom, email, qualités, fonctions, dernière connexion | Administrateur technique (comptes), la personne elle-même | Durée du compte, puis anonymisation (sauf actionnaires et fondateurs) | 1 |
| Annuaire et organigramme | Savoir qui fait quoi dans TaxiPay (SPEC §6.A, #20) | Utilisateurs actifs | Prénom, nom, fonctions en cours et leur pôle (fiche `person_profiles`, hors de la chaîne) ; l'adresse mail de la fiche n'est jamais affichée par l'annuaire | Toute personne connectée (lecture seule) | Durée du compte ; un compte désactivé disparaît aussitôt de l'annuaire ; fiche ensuite anonymisée (sauf actionnaires et fondateurs) | 1 |
| Sessions de connexion | Garder l'utilisateur connecté de façon sûre, détecter une session anormale, la révoquer (SPEC §10.2) | Utilisateurs | UUID du compte, adresse IP et appareil (navigateur) à la connexion, méthodes d'authentification (`amr`) et instant de l'authentification, horodatages de la session ; empreinte du cookie (jamais le cookie) ; ID token de Zitadel côté serveur pendant la session seulement (effacé dès sa fin, jamais envoyé au navigateur) | Aucun accès humain courant (API) ; administrateur technique en cas d'incident | Session en cours, puis **12 mois** après sa fin (réglage), puis suppression par le rôle de purge, chaque jour par le worker (ADR-0010, #49) | 1 |
| Demandes de connexion | Relier le retour de Zitadel au navigateur qui a lancé la connexion | Utilisateurs, visiteurs | Paramètres techniques du protocole (aucune donnée personnelle ; nonce et vérificateur PKCE effacés dès l'usage) | Aucun accès humain | **12 mois** (réglage), puis suppression par le rôle de purge | 1 |
| Notifications par mail | Prévenir d'une action à faire dans Jini | Utilisateurs | Adresse mail, titre générique, lien vers Jini (aucune donnée métier) | Netim (sous-traitant d'envoi) ; aucune copie conservée par Jini | Non conservé par Jini (journaux techniques : nombre de destinataires seulement) | 0 |
| Limitation de débit | Protéger les routes sensibles contre les abus (SPEC §10.5) | Utilisateurs, visiteurs | Adresse IP et instants des requêtes récentes, en mémoire seulement | Aucun accès humain (compteur interne de l'API) | Durée de la fenêtre (quelques minutes), effacé au redémarrage ; jamais journalisé ni écrit sur disque | 0 |
| Journal d'audit | Traçabilité et preuve | Utilisateurs | UUID de l'acteur, action, ressource, avant/après, pourquoi, IP, appareil | Fondateurs, Président (selon ressource) | IP et appareil : **12 mois**, conservés hors de la chaîne, puis supprimés par le rôle de purge lors du passage quotidien du worker (ADR-0010, #49) ; entrées chaînées : durée de la ressource liée | 1 |
| Registre du capital | Tenue du registre des actionnaires | Actionnaires | Identité, actions, montants, justificatifs, prêts, dividendes | Fondateurs, Président, finance ; l'associé pour ses lignes | Toute la vie de la société | 2 |
| Dépenses et notes de frais | Gestion financière, remboursement | Employés | Dépenses, justificatifs, RIB (remboursement) | Auteur, valideurs, finance ; RIB : finance seule | 10 ans (pièces comptables) ; RIB : durée d'emploi | 3 |
| Paie | Préparation, distribution et archivage des bulletins | Employés | Fiche contrat, éléments variables, fiches de paie | L'employé, finance, Président | 10 ans | 5 |
| Coffre-fort documentaire | Archivage des documents de l'entreprise | Signataires, dirigeants | Documents officiels (dont pièces d'identité si nécessaires) | Selon niveau de confidentialité | Selon document **[À DÉFINIR]** | 5 |
| Signature électronique | Preuve de signature | Signataires internes et externes | Email, IP, appareil, horodatage, empreinte | Personnes autorisées sur le document | Durée de conservation du document signé | 7 |
| Partenaires | Suivi des partenariats | Contacts chez les partenaires | Nom, coordonnées professionnelles | Fondateurs, direction, pôles concernés | **[À DÉFINIR]** | 8 |
