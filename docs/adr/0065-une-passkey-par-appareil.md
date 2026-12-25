# ADR-0065 : ouvrir Jini sur tous ses appareils de confiance

- Statut : accepté (porteur, 25 décembre 2026, commentaire sur #247)
- Complète : ADR-0014, ADR-0023, ADR-0050

## Contexte

Une passkey créée sur l'ordinateur ne sert pas au téléphone : elle reste sur l'ordinateur, sauf si
elle est enregistrée dans un compte qui la partage. Le porteur veut ouvrir Jini sur tous ses
appareils de confiance, avec la solution la plus simple qui reste chez Zitadel.

Deux défauts de « Mon compte » aggravaient le problème : rien n'expliquait comment ajouter le
téléphone depuis l'ordinateur, et le bouton d'ajout disparaissait dès la deuxième passkey.

## Décision

1. **« Ajouter un appareil »**, toujours présent dans « Mon compte », avec trois réponses :
   - **un téléphone ou une tablette** : la page d'ajout de Zitadel s'ouvre sur l'appareil déjà
     connecté ; son navigateur affiche un QR code, et la passkey se crée **sur le téléphone** ;
   - **l'appareil que j'utilise** : la même page, avec l'empreinte, le visage ou le code. Une
     passkey gardée dans un compte Google ou iCloud vaut aussi pour les autres appareils du compte ;
   - **un autre ordinateur** : rien à enregistrer d'abord, on s'y connecte en scannant le QR code
     avec un téléphone déjà ajouté.
2. **La page de connexion aide** la personne qui arrive sur un appareil neuf, selon ce qu'elle a.
3. **Rien ne change dans les règles** : Zitadel enregistre, Jini compte ; une passkey suffit
   (ADR-0050) ; un rôle sensible se connecte toujours avec une passkey ; aucun ordinateur partagé.

## Écarté

- **Lien d'ajout à code unique**, montré en QR code par Jini : le plus confortable (sans
  Bluetooth), mais Zitadel exige `user.passkey.write`, que seul `ORG_OWNER` possède dans
  l'organisation (revérifié sur la 4.23.1). Le compte de service de Jini y gagnerait tous les droits
  sur l'organisation, contre l'ADR-0020. **Question posée au porteur.**
- **Liste et retrait de ses passkeys** : Zitadel nomme une passkey d'après le navigateur où l'ajout
  a commencé. Celle du téléphone, ajoutée depuis l'ordinateur, porterait le nom de l'ordinateur, et
  l'on retirerait la mauvaise. Un appareil perdu se traite par le déblocage (ADR-0052).

## Conséquences

- Le QR code exige le Bluetooth sur les deux appareils : c'est la preuve qu'ils sont côte à côte,
  ce qui protège de l'hameçonnage. Sans Bluetooth, restent la passkey partagée par Google ou Apple,
  et le mot de passe avec un code pour les comptes qui en ont un.
- Une passkey partagée par Google ou Apple est aussi sûre que ce compte : le guide demande de le
  protéger.
- Aucune donnée nouvelle : Jini ne garde que le nombre de passkeys, comme avant.
