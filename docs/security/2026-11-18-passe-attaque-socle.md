# Passe d'attaque du socle (#27) : 18 novembre 2026

**Cible** : la pile locale et la base de test jetable (`jini_test`, 127.0.0.1:55433). Le staging n'existe pas encore (VPS à la fin, ADR-0021), et la production n'a pas été visée. Ce rapport ne contient ni secret ni donnée réelle ; les comptes sont fictifs.

**Méthode** : l'attaque est automatisée et gardée comme test permanent (`backend/tests/db/test_attack_pass.py`). Elle parcourt **toutes** les routes déclarées de l'API, ce qui couvre d'office une route ajoutée plus tard. Au 18/11, elle couvre 97 routes protégées, dont 38 avec un identifiant et 66 en écriture. Elle s'appuie sur les tests ciblés existants, cités par point.

## Résultat

**Aucune faille critique, élevée, moyenne ni faible n'a été trouvée.** Chaque point de #27 est désormais couvert par un test permanent.

| Point de #27 | Attaque | Résultat | Test |
|---|---|---|---|
| Accès non authentifié | Chaque route protégée appelée sans session | 401 ou 403 partout | `test_nothing_is_served_without_a_session` |
| CSRF | Chaque écriture, session valide, sans jeton | Refusée partout | `test_no_write_without_the_csrf_token`, `test_http_security.py` (origine étrangère) |
| Élévation de privilèges | Administrateur technique seul, sur chaque route métier (lecture et écriture, avec jeton) | 403 partout | `test_the_tech_admin_gets_no_business_permission`, `test_tech_admin_never_records_a_decision` |
| IDOR / BOLA | Employé et associé extérieur, identifiants devinés, sur chacune des 38 routes à identifiant | 403, 404, 409 ou 422 ; jamais servi, jamais d'erreur interne | `test_guessed_identifiers_reveal_nothing`, `test_someone_else_cannot_reach_my_file`, tests de périmètre de chaque module |
| Contournement du circuit §5.4 | Auto-confirmation ; présidence inscrite par le Président ; confirmation par la finance | Refusé | `test_policies_decisions.py`, `test_presidency_is_recorded_and_confirmed_by_founders` |
| Délai d'opposition | Effet avant la fin du délai, opposition d'un fondateur | Mouvement non effectif, suspendu | `test_opposition_suspends_and_needs_a_reason` |
| Injection | Entrées libres partout ; SQL uniquement via l'ORM ou paramétré | Rien d'exploitable ; Bandit et Semgrep propres | `test_validation_error_does_not_echo_input`, analyses statiques |
| Fichiers piégés | Exécutable nommé `.pdf`, fichier trop gros, chemin dans le nom, contenu altéré dans le stockage | Refusé ou non servi | `test_files.py` |
| Rejeu de session | Callback OIDC rejoué ; session après déconnexion | Refusé | `test_replayed_callback_refused`, `test_logout_ends_session_and_zitadel` |
| Jetons et cookies | Cookie inconnu, ID token falsifié ; jetons jamais journalisés | Refusé ; masqués dans les logs | `test_unknown_session_cookie_refused`, `test_tampered_id_token_refused`, `test_tokens_are_redacted_in_logs` |
| Exercice d'intégrité | Modification directe en base du journal ; réécriture complète | Écart détecté ; vérification hors du serveur concordante | `test_direct_tampering_is_detected`, `test_complete_rewrite_is_detected_by_the_anchors`, `test_offline_verification_from_an_export` |
| Ajout seul | UPDATE ou DELETE par le rôle applicatif | `permission denied` | Un test par table en ajout seul (dont `test_acknowledgements_are_append_only`) |

## Limites

- La passe tourne en local. Elle sera **refaite sur le staging** dès qu'il existera, avant la première mise en service. L'**audit de sécurité par un agent distinct** (SPEC §10.6) reste exigé à ce moment-là.
- Les attaques avec un corps vide vérifient le refus, pas toutes les combinaisons de champs. Les règles métier sont couvertes par les tableaux de cas de `policies`.
