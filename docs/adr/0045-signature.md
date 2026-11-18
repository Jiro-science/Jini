# Signature électronique maison

Lot 6 (SPEC §6.H, D8, D15, D46). Porteur, 18/11/2026 : « fais quelque chose de très bien, comme les meilleures applications du marché ».

## Décision

- **Demande** : un PDF que l'émetteur a téléversé, figé par son empreinte SHA-256. Les signataires sont internes (comptes) ou externes (nom et adresse). Ils signent chacun son tour ou en parallèle, avant une échéance. L'envoi est réservé au Président et à la finance (`signatures.send`), réglable par décision (ADR-0044).
- **Identification** :
  - un signataire interne s'est authentifié avec second facteur depuis moins de 5 minutes (passkey via Zitadel) ;
  - un signataire externe reçoit un lien personnel (jeton conservé par son empreinte), puis un code à 6 chiffres par mail, lié à lui ; la durée de validité et le nombre d'essais sont réglables (10 minutes et 5 essais par défaut) ; chaque essai est enregistré.
- **Consentement explicite** au texte exact, qui cite l'empreinte du document. On ne signe que si l'empreinte vue est celle du document.
- **Preuve** :
  - chaque étape est un événement en ajout seul, inscrit au journal d'audit (IP et appareil hors de la chaîne) ;
  - chaque signature est ancrée immédiatement hors du serveur.
- **Clôture** (tous ont signé) :
  - un certificat de preuve (PDF généré sans dépendance) donne pour chaque signataire la date, la méthode et l'empreinte du consentement ;
  - le document et le certificat sont **scellés en PAdES** par pyHanko avec le certificat de l'entreprise, et horodatés RFC 3161 par une autorité tierce si `JINI_SIGNATURE_TSA_URL` est réglé ;
  - une copie part immédiatement à chaque signataire, avec le **code de vérification** (`XXXX-XXXX-XXXX-XXXX`) ;
  - un tiers vérifie le document avec ce code (page publique `/verifier`, débit limité).
- **Refus** motivé par un signataire (la demande est close) ; **annulation** motivée par l'émetteur ; **expiration** à l'échéance.
- **Certificat d'entreprise** : en variables d'environnement (secret). En local et en CI seulement, un certificat de test éphémère, nommé comme tel. Sur un serveur, sans certificat, le scellement est refusé : les signatures restent valables et la demande reste « terminée, à sceller », avec une alerte au journal.

## Dépendance

**pyHanko** : signature PDF standard (PAdES) et client d'horodatage RFC 3161, maintenu. Quelques lignes ne suffiraient pas sans risque.

## Limites et à faire

- **Valeur juridique** : elle repose sur la traçabilité jusqu'à la personne (D8). Elle **doit être confirmée par un avocat** au regard de l'OHADA et du droit gabonais avant tout usage réel. L'audit de sécurité par agent est aussi exigé avant usage réel (§10.6).
- **[À DÉFINIR]** :
  - le fournisseur du certificat de l'entreprise ;
  - l'autorité d'horodatage ;
  - la durée de conservation des documents signés.
- **Plus tard** :
  - les relances automatiques avant échéance ;
  - la reprise automatique d'un scellement échoué ;
  - le moteur de modèles (docxtpl, Gotenberg) ;
  - la cession complète.
