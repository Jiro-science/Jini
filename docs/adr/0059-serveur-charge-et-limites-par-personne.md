# ADR-0059 : serveur chargé, et limites de débit par personne

- Statut : limite de connexion acceptée par le porteur (24 décembre 2026) ; le reste, choix technique
- Complète : ADR-0053, SPEC §10.5

## Contexte

Le porteur demande que Jini reste solide avec mille demandes au même instant. Le premier essai
(`tests/db/test_thousand_calls.py`) n'a rien perdu ni cassé, mais plus de la moitié des demandes
recevaient « réessayez », et la page montrait une erreur.

## Décisions

1. **La page renvoie d'elle-même** une demande refusée parce que le serveur est chargé (503 avec
   `Retry-After`, `frontend/src/busy.ts`), après un délai différent pour chacun. Ce refus tombe avant
   tout traitement : aucun doublon possible. Les autres erreurs ne sont jamais renvoyées.
   **Conséquence pour le code** : seul `request_slot` répond 503 avec `Retry-After`.
2. **Les lectures d'une même session se font ensemble.** Seules les écritures gardent le verrou de la
   session (double clic). Une lecture note l'activité au plus toutes les 30 secondes : une session
   peut finir 30 secondes plus tôt, jamais plus tard.
3. **Les limites de débit des routes connectées se comptent par personne** (messages, saisie en cours,
   recherches, transferts, signalements, fichiers, passkeys), aux mêmes seuils : tout un bureau
   partage la même adresse. Les routes publiques restent comptées par adresse.
4. **Connexion : 60 appels par minute et par adresse** au lieu de 20 (porteur), soit trente personnes
   par minute dans un même bureau. Les essais de mot de passe sont freinés par Zitadel.
   Réglable sans toucher au code : `JINI_LOGIN_CALLS_PER_MINUTE`, 60 par défaut (porteur).

## Reporté

Un seul processus sert l'API : la vitesse dépend du processeur. En lancer plusieurs demanderait de
sortir de la mémoire les limites et la présence. À décider sur les mesures du staging, si besoin.
