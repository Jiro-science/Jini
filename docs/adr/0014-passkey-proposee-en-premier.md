# Passkey proposée en premier à tout le monde, TOTP en secours

Avec le second facteur obligatoire (SPEC §10.2), la façon de se connecter pèse directement sur l'adoption, principal risque du projet (SPEC §1.2) :
- mot de passe + code TOTP à recopier : plusieurs étapes à chaque connexion, et à chaque reconnexion après 30 minutes d'inactivité ;
- **passkey** : un seul geste (empreinte, visage ou code du téléphone), qui remplace le mot de passe et le second facteur ;
- la passkey est aussi plus sûre : elle ne peut pas être hameçonnée (menace (a), D19).

Décision du porteur du 9 novembre 2026 (complète D19, D25 et D52 ; **les règles de D19 sont inchangées**) :

## Règle

- **La passkey est proposée en premier à tout le monde** : à l'activation du compte (initialisation, invitation, lien d'inscription) et sur la page de connexion.
- **Le TOTP reste le secours** pour les comptes non sensibles.
- **Inchangé (D19)** : passkey **imposée** aux rôles sensibles (fondateur, Président, finance, administrateur technique), **au moins deux par personne**, vérifiée par Jini via `amr` (D25) ; pas de SMS.

## Récupération

- **Codes de secours remis à l'activation**, à tout le monde (SPEC §6.A).
- **Compte non sensible avec une seule passkey** : le TOTP ou les codes de secours servent de repli.
- **Compte sensible** : la seconde passkey (D19) puis les codes de secours servent de repli.
- **Perte de tous les facteurs** : **procédure de réinitialisation tracée** :
  - **avant** la réinitialisation, toutes les sessions de la personne sont fermées : sessions Jini révoquées, sessions Zitadel terminées ;
  - les facteurs sont réinitialisés dans Zitadel ;
  - la personne enregistre de nouveaux facteurs à sa connexion suivante ;
  - l'opération est inscrite au journal d'audit, et ancrée pour un rôle sensible ;
  - **après** la réinitialisation, un mail part à la personne **et à tous les fondateurs**, quel que soit son rôle. Si c'était un imposteur, la vraie personne et les fondateurs le voient aussitôt. Ce mail est un modèle typé sans donnée sensible (ADR-0008) : un lien vers Jini, rien de plus ;
  - **Confirmation de l'identité par deux personnes** (décision du porteur du 9 novembre 2026), car c'est le point le plus exposé à l'ingénierie sociale :
    - le Président confirme l'identité, en face à face ou en visio ;
    - pour un rôle sensible, ou si la personne est le Président, deux fondateurs non concernés la confirment ;
    - l'administrateur technique exécute la réinitialisation ;
    - jamais la personne elle-même, ni l'administrateur technique seul.

## Appareils partagés

À l'activation et dans le guide (SPEC §4.9), Jini recommande d'utiliser **la passkey de son téléphone**, par la connexion par QR code proposée par le navigateur, plutôt que d'enregistrer une passkey sur un ordinateur commun. Une passkey enregistrée sur un poste partagé est utilisable par quiconque se sert de ce poste.

## Conséquences

- Tickets concernés :
  - #16 (initialisation et activation) et #19 (inscription) : ordre de proposition des facteurs, codes de secours, recommandation pour les appareils partagés ;
  - #15 : refus sans passkey pour un rôle sensible, et valeurs de `amr` d'une connexion par passkey ;
  - #23 (guide) : section sur les appareils partagés.
- La disponibilité des **codes de secours** dans Zitadel v4 (page de connexion « login v2 ») est à vérifier au ticket #16. S'ils manquent, le porteur tranche avant l'implémentation.
- Les confirmations d'identité et la réinitialisation sont des événements de l'audit (ancrés pour un rôle sensible). Les règles « qui confirme » vivent dans le module `policies` et sont testées par tableaux de cas (D24), comme les circuits.

## Complément du 9 novembre 2026

Ajouté après la fusion de cet ADR, à la demande du porteur :
- fermeture de toutes les sessions avant une réinitialisation des facteurs ;
- mail à la personne et à tous les fondateurs après la réinitialisation.

## Complément du 15 novembre 2026 : codes de secours reportés, seconde passkey en secours

Vérification faite au ticket #16 (ADR-0023) : Zitadel v4 sait générer des codes de secours, mais sa page de connexion (login v2) ne permet pas de les saisir. **Le porteur les a reportés** jusqu'à ce que ce soit possible (#75).

Autre constat : dans Zitadel, le TOTP est un **second facteur**. On se connecte avec un mot de passe, puis le code. Une personne activée par passkey seule n'a pas de mot de passe, et Zitadel ne peut pas lui en faire créer un sans serveur de mail (ADR-0022). Un TOTP ne lui servirait donc pas de secours. De plus, il serait souvent sur le même téléphone que sa passkey.

Décision du porteur du 15 novembre 2026, tant que #75 n'est pas résolu :

- **Compte non sensible avec une seule passkey** : Jini lui **recommande une seconde passkey** sur un autre appareil (ordinateur personnel, clé de sécurité), dans « Mon compte » et dans le mail d'invitation. C'est une recommandation, pas une obligation. Sans seconde passkey, sa seule issue en cas de perte est la réinitialisation tracée, confirmée par deux personnes (ci-dessus, #70).
- **Compte sensible** : inchangé, deux passkeys exigées avant l'ouverture de ses droits (D19, ADR-0023).
- Un compte non sensible activé avec un mot de passe garde le TOTP comme second facteur (ADR-0012).

La section « Récupération » ci-dessus se lit donc ainsi : codes de secours reportés ; seconde passkey en secours pour tous, exigée des rôles sensibles et recommandée aux autres ; TOTP pour les comptes non sensibles qui ont un mot de passe ; réinitialisation tracée en dernier recours.
