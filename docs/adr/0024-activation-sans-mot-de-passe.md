# Activation des fondateurs : deux passkeys, mot de passe facultatif (corrige D52)

D52 décrit l'activation d'un fondateur ou d'un associé connu par « mot de passe et deux passkeys ». Depuis ADR-0023, la passkey est proposée en premier, et une personne activée par passkey n'a pas de mot de passe. Jini ne lui en impose pas.

## Décision

Le porteur a décidé le 15 novembre 2026 (corrige D52, le reste de D52 est inchangé) :

- **Activation d'un fondateur ou d'un associé connu = deux passkeys.** Le mot de passe est **facultatif**. Une passkey seule est plus sûre qu'un mot de passe : elle ne s'hameçonne pas et ne se réutilise pas d'un site à l'autre.
- Jini ne demande jamais de mot de passe. La règle des deux passkeys (D19) reste vérifiée par Jini (ADR-0023).

## Conséquences

- SPEC §3.4 : la ligne « Fondateur ou associé connu » dit « deux passkeys, mot de passe facultatif ».
- `docs/DECISIONS.md` reste figé : cet ADR fait foi pour l'activation.
- Une personne qui choisit quand même un mot de passe à l'activation n'en tire aucun droit : un rôle sensible connecté sans passkey ne garde que les permissions de base (ADR-0019).
