# ADR-0050 : une passkey suffit pour un rôle sensible

- Statut : accepté (porteur, 21 décembre 2026)
- Remplace en partie : ADR-0023 (seconde passkey exigée), D19

## Contexte

Depuis l'ADR-0023, un rôle sensible (fondateur, Président, finance, administrateur technique)
n'ouvre ses droits qu'avec **deux** passkeys enregistrées sur deux appareils, pour qu'un appareil
perdu ne bloque personne. À l'essai (démonstration du 21/12/2026), le porteur juge cette exigence
trop lourde : « c'est compliqué finalement deux passkeys, on va faire 1 ».

## Décision

- Un rôle sensible ouvre ses droits avec **une** passkey enregistrée (`REQUIRED_PASSKEYS = 1`),
  et toujours une passkey utilisée à la connexion (`amr`, D25, RG-23 inchangés).
- Chacun peut ajouter d'autres passkeys sur ses autres appareils ; « Mon compte » et le mail
  d'invitation le recommandent, sans l'exiger.
- Un nombre de passkeys inconnu (Zitadel injoignable) reste un refus : droits de base seulement.
- Le mot de passe avec un code TOTP ne remplace pas la passkey pour un rôle sensible : la
  personne se connecte, mais ne garde que ses droits de base.

## Conséquences

- Perdre son unique passkey bloque un rôle sensible jusqu'à la réinitialisation tracée (#70,
  confirmée par deux personnes) : elle devient indispensable avant la mise en service.
- La tâche « À faire pour moi » et l'avis de « Mon compte » ne parlent plus de seconde passkey ;
  ils ne restent que si Jini n'a pas encore pu compter la passkey.
