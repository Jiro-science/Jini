# Attaque red team de Jini (23 décembre 2026)

Passe d'attaque offensive sur la copie **locale** de Jini (worktree de travail,
commit `660a8fa`, qui inclut déjà les correctifs de l'audit du 22/12/2026, PR #181). Objectif :
casser l'application **après** l'audit, en cherchant ce qu'il a manqué et en essayant de
contourner ses correctifs (E1–E4, M1–M3, F1–F7).

Méthode : lecture approfondie des routes, des `policies` et des migrations, plus des exploits
en processus avec `TestClient` contre la base de test jetable (`127.0.0.1:55433`, `jini_test`).
Aucune cible hors de la machine n'a été touchée, aucun `.env` réel lu, le dépôt n'a pas été
modifié. Les fichiers d'exploit sont dans
un dossier temporaire hors dépôt ; ils sont devenus les tests permanents ci-dessous.

**Bilan : 0 critique, 1 élevée, 1 moyenne, 1 faible.** Les circuits de validation, l'intégrité
en ajout seul, la signature externe, les montants, le flux OIDC et le frontend ont résisté
(voir « Chaînes tentées qui ont tenu »).

---

## Élevée

### H1. Deux fondateurs nomment un officier (finance, directeur général, responsable) en court-circuitant le Président, via un changement de droits « cheval de Troie »

- **Où** : `backend/src/jini/policies/decisions.py:127-136` (`may_record`, en particulier la
  ligne 131) ; déclenché par `backend/src/jini/decisions/routes.py:523-531` (le `DecisionRecord`
  mêle `appointments` et `changes_rights`) et `:539` (`may_record`).
- **La règle visée** : SPEC §5.4 et l'en-tête de `policies.decisions` : une nomination à une
  **fonction de direction** (`finance`, `general_manager`, `department_head`) est inscrite par le
  **Président** (effet immédiat) ou par la **finance** (confirmée par le Président). Un simple
  fondateur n'inscrit que la **présidence** ; il ne peut pas nommer à une fonction opérationnelle.
- **Le problème** : `may_record` examine le `DecisionRecord` **entier** d'un seul tenant. La
  branche `elif not author.records_decisions and not (record.changes_rights and author.is_founder)`
  a été ajoutée pour laisser un fondateur inscrire un **changement de droits** (porteur,
  18/11/2026). Mais rien n'exige qu'une décision inscrite par un fondateur ne contienne **que** des
  droits : des `appointments` arbitraires « montent dans le train ». Un fondateur joint donc une
  nomination à la finance à un changement de droits anodin, et le garde-fou laisse passer. La
  confirmation requise (`changes_rights` ⇒ True) est fournie par **un second fondateur** ; le
  Président n'intervient jamais et n'est **pas** alerté (seuls les fondateurs le sont).
- **Scénario** : deux fondateurs qui s'entendent installent un compte « finance » de paille qu'ils
  contrôlent. Ce compte lit alors **tous les RIB** (`payout.read`), **paie des dépenses**
  (`expenses.pay`), accède à la **paie** et peut **proposer/valider des mouvements de capital** —
  tout cela sans l'accord ni l'information du Président, en violation de la séparation des pouvoirs
  de §5.4. La même faille permet de joindre `grant_capacity: founder` pour **fabriquer un
  troisième fondateur** de paille.
- **Vérifié par un exploit** (base de test) :
  `test_founder_appointment_bypass.py`
  - `test_founder_cannot_appoint_finance_alone` : sans le cheval de Troie, le fondateur est bien
    refusé (403 `decision_record_refused`).
  - `test_two_founders_appoint_finance_bypassing_president` : avec le changement de droits joint, la
    décision est acceptée (201), un second fondateur confirme (200), et l'employé ciblé gagne
    `expenses.pay` et `payout.read` (droits réservés à la finance).
- **Correction** : dans `may_record`, dissocier les deux pouvoirs. Un fondateur qui n'est ni
  Président ni finance ne peut inscrire **que** des changements de droits (et la présidence) :
  si `record.effects` contient la moindre nomination/fin de fonction/qualité, exiger que l'auteur
  soit Président ou finance (ou fondateur pour la présidence), indépendamment de `changes_rights`.
  Autrement dit : `changes_rights` n'autorise que les droits, jamais les `appointments`.
- **Test permanent** : tableau de cas dans `tests/test_policies_decisions.py` : un auteur fondateur
  (non Président/finance) avec `effects` non vide **et** `changes_rights=True` ⇒ `may_record`
  bloque. Plus un test de route `tests/db/test_decisions...` : une décision mêlant nomination et
  droits inscrite par un fondateur renvoie 403.

---

## Moyenne

### M1. Le tableau de bord `/api/todo` révèle l'activité capital/dépenses/signalements à un rôle sensible connecté sans passkey (résidu E1/D25)

- **Où** : `backend/src/jini/todo/routes.py:92` (`roles = roles_of(...)` — rôles **bruts**),
  `:109-168` (tâches `capital_validate`, `capital_oppose_possible`, `report_escalated` pour les
  Présidents) et `:169-256` (`_expense_tasks` : `expense_validate`, `expense_pay`). Ces tâches
  s'appuient sur `may_validate`/`may_oppose`/`may_decide`/`may_settle` et sur `holders(db, ...)`,
  c'est-à-dire sur l'appartenance **réelle** aux rôles, et non sur les rôles **effectifs** filtrés
  par la passkey.
- **La règle visée** : D25 / correctif E1 — un rôle sensible connecté **sans passkey** (mot de
  passe + TOTP seulement, exactement le scénario d'hameçonnage que la passkey doit couper) ne doit
  garder que le périmètre d'un **employé sans rôle**. Les modules coffre-fort, objectifs et
  patrimoine ont été corrigés avec `session_roles` ; `/api/todo` (permission de base
  `OWN_ACCOUNT_READ`) ne l'a pas été. Seul `dashboard.total_shares` (`:189-195`) applique
  correctement `effective_permissions`.
- **Le problème / scénario** : un attaquant qui a hameçonné le mot de passe et un TOTP d'un
  Président, d'une personne finance ou d'un fondateur voit son `/api/me` réduit aux 11 permissions
  de base, mais son `/api/todo` lui révèle encore : les **mouvements de capital en attente de
  validation** (avec leur identifiant), les **oppositions possibles**, les **signalements
  escaladés** (Président), et les **dépenses à valider ou à payer** (finance), avec leurs
  identifiants. Un employé sans rôle n'en voit aucune. La fuite reste de l'ordre de l'existence et
  des identifiants (pas de contenu ni de montant, et les routes d'action gardent bien le 403
  `passkey_required`) — d'où la gravité « moyenne » plutôt qu'« élevée ».
- **Vérifié par un exploit** : `test_todo_passkey_leak.py`
  (`test_todo_leaks_capital_validation_without_passkey`). Le Président sans passkey a un `/api/me`
  neutralisé (`capital.validate` absent) mais son `/api/todo` contient toujours
  `capital_validate` ; un employé ne l'a pas.
- **Correction** : dans `todo`, calculer un `Roles` neutralisé avec `session_roles(db, session,
  instant)` et ne produire les tâches fondées sur les rôles que si les permissions effectives les
  portent (p. ex. n'évaluer les tâches capital/dépense/escalade que si `effective_permissions`
  contient la permission correspondante, ou n'inclure `me` dans les pools de valideurs que si la
  passkey est présente). Les tâches réellement personnelles (signature, lecture de coffre,
  justificatif manquant, paiement d'appel de fonds) restent, elles, légitimes pour tout le monde.
- **Test permanent** : `tests/db/test_todo...` — un rôle sensible connecté en mot de passe + TOTP
  obtient le même `tasks` qu'un employé pour les tâches fondées sur les rôles (ni `capital_*`, ni
  `expense_validate`/`expense_pay`, ni `report_escalated`).

---

## Faible

### L1. `/api/todo` confirme indirectement les rôles d'un compte sans passkey

- **Où** : même code que M1 (`todo/routes.py:124` `may_oppose`, `:158` `me in presidents`).
- **Le problème** : indépendamment du contenu, la simple présence des tâches
  `capital_oppose_possible` (réservée aux fondateurs) ou `report_escalated` (réservée aux
  Présidents) permet à un attaquant disposant d'une session sans passkey de **confirmer le rôle**
  du compte volé (fondateur ? Président ?), information utile pour cibler la suite. Corrigé en même
  temps que M1.
- **Test permanent** : couvert par le test de M1 (aucune tâche fondée sur un rôle sensible sans
  passkey).

---

## Chaînes tentées qui ont tenu (résistances confirmées)

- **Auto-validation du capital / « role change mid-circuit »** : `policies.capital` exclut
  toujours le proposeur et les parties (`parties()` = bénéficiaire + cédant), et
  `_act`/`_movement` sérialisent les actions par `pg_advisory_xact_lock`
  (`capital/routes.py:665-704`). Pas de double validation ni d'auto-validation trouvée.
- **Double paiement / double validation de dépense (course)** : `decide` et `settle` prennent un
  `pg_advisory_xact_lock` par dépense (`expenses/routes.py:447`, `:631`) ; `may_settle` interdit
  l'auteur et un second règlement. Pas de double-dépense.
- **Moteur de circuits réglable** : `policies.circuits.progress`/`eligible` empêche une même
  personne de valider deux étapes (les validateurs antérieurs entrent dans `involved`) et échoue en
  **blocage** (jamais en validation automatique) quand un pool est trop petit.
- **Signature externe** : jeton de 256 bits, code à 6 chiffres lié au signataire
  (`_code_hash`), comparaison à temps constant (`hmac.compare_digest`,
  `signatures/routes.py:1014`), essais comptés même en échec et plafonnés (`otp_usable`), débit
  limité (5 codes/10 min). Pas de rejeu ni de brute force réaliste.
- **Coffre-fort (`policies.vault.may_see`)** : documents sensibles/personnels jamais ouverts via
  `all`/`employee` (`BROAD_ROLES` retirés en mode `closed`), `tech_admin` restreint à ce qu'il a
  ajouté ou qui le concerne (correctif F4 tient), demandes de lecture bornées à qui voit déjà le
  document.
- **Montants** : `Field(ge=0, max_digits=20, decimal_places=2)` plus `CheckConstraint
  amount_original>=0` ; `amount_xaf` recalculé côté serveur (`to_xaf`, EUR 655,957,
  `ROUND_HALF_UP`), jamais pris de l'entrée. Pas de montant négatif ni d'injection de montant.
- **Dates futures** : décisions refusées si `decided_on > today` ; rapports mensuels refusés pour
  un mois à venir.
- **Mass assignment** : aucun `**body`/`setattr`/`model_dump` vers l'ORM ; modèles construits
  champ par champ ; Pydantic ignore les champs en trop. Réponses via `response_model` explicites.
- **Portée des autres modules de base** : coffre-fort, objectifs, patrimoine (`session_roles`),
  dépenses, budgets, engagements, prêts, dividendes, rapport mensuel, guide, paie (tous via
  `effective_permissions`) neutralisent bien un rôle sensible sans passkey — seul `/api/todo`
  (M1) a été oublié.
- **Frontend (XSS)** : aucun `dangerouslySetInnerHTML`/`innerHTML`/`javascript:` ; les `href` sont
  des chemins internes ou encodés (`encodeURIComponent`).
- **Jetons dans les URL (M1 de l'audit)** : `/sign/`, `/signup/`, `/verify/`, `/download/`
  continuent d'être masqués dans `jini.access`.

## Suites données (23 décembre 2026)

| Faille | Correctif | Test permanent |
|---|---|---|
| H1 | `policies/decisions.py`, `may_record` : sans être Président ni finance, un fondateur n'inscrit que la présidence et les droits des rôles ; toute autre nomination ou qualité dans la même décision est refusée | `test_policies_decisions.py` (quatre cas « red team H1 »), `db/test_role_rights.py::test_a_founder_cannot_slip_an_appointment_into_a_rights_change` |
| M1 et L1 | `todo/routes.py` : un rôle sensible sans passkey (rôles de session vides, D25) ne reçoit que ses tâches personnelles (`PERSONAL_TASKS`) | `db/test_todo.py::test_without_a_passkey_a_sensitive_role_sees_only_personal_tasks` |

Les deux exploits de la passe échouent après correction. Le test `test_role_rights` compte désormais les lignes d'audit ajoutées plutôt que le total : le journal, en ajout seul, n'est jamais vidé entre deux exécutions.
