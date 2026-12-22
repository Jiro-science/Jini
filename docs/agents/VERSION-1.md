# Finir la première version (20 décembre 2026)

À lire par tout agent qui reprend Jini **sans contexte**, après `CLAUDE.md` et `REPRISE.md` (§1, le mandat). Ce document remplace `REFONTE.md` comme point d'entrée : la refonte est livrée.

## 1. Où en est Jini

- `main` contient le Jini complet, dans l'interface de la refonte : PR #161 (Jini réuni, spec #137), #164 (graphiques), #165 (transparence des apports phase par phase, dépenses filtrables). Journal : issue #83.
- **Première version** (porteur, 20/12/2026) : ce qui est dans `main`, plus les trois tickets ci-dessous. Rien d'autre.
- Spec : issue **#166**. Tickets : **#167** partenaires, **#169** tâches sur un document, **#170** paie. **Une seule PR** pour les trois (2000 minutes de CI par mois), branche `feat/version-1`, ouverte en brouillon.
- **Reporté par le porteur, à ne pas coder** : #168 trésorerie à 3 mois (« laisse d'abord la trésorerie ») ; la messagerie (version suivante) ; tout ce qui est hors du périmètre de #166.

## 2. Décisions du porteur (20/12/2026), inscrites dans l'ADR-0051

| Sujet | Décision |
|---|---|
| Partenaires | La direction crée les fiches : Président, directeur général, finance, responsables de pôle. |
| Tâches sur un document | Peuvent demander une lecture : Président, finance, responsables de pôle (pour leur pôle) et la personne qui a ajouté le document. |
| Masse salariale | Visible des fondateurs, des associés, du Président et de la finance ; jamais le salaire d'une personne (SPEC §3.3). |
| Associé extérieur | Voit les pourcentages de tous, seulement ses propres apports et justificatifs (règle actuelle gardée). |

## 3. Choix prudents pris sans réponse du porteur

Appliqués en attendant, **sans les écrire dans la SPEC**, dits dans la PR et notés comme questions dans #83 (REPRISE §1) :

- Un pôle de moins de 2 personnes n'est pas détaillé dans la masse salariale : il rejoint « Autres pôles ».
- Relance d'une tâche de lecture 2 jours avant l'échéance, puis le demandeur est prévenu à l'échéance passée.
- Un partenaire `ended` peut revenir à `in_discussion`, avec un pourquoi.

## 4. Où brancher le code

| Besoin | Où regarder |
|---|---|
| Permissions et rôles | `backend/src/jini/identity/permissions.py` (`Permission`, matrice par `Function` et `Capacity`, `requires(...)`), `identity/roles.py` |
| Règles pures, tableaux de cas | `backend/src/jini/policies/*.py`, tests `backend/tests/test_policies_*.py` |
| Routes avec vraie base | `backend/tests/db/test_*.py` ; la session base est `Depends(db_session, scope="function")` (test `test_db_session_scope.py`) ; chaque route déclare sa permission (`test_route_permissions.py`) |
| Coffre-fort et qui voit un document | `vault/`, `policies/vault.py` (`may_see`) |
| Signature | `signatures/` ; une demande peut être liée à un partenaire (`partner_signatures`) ; à la fin du scellement, `partners.service.on_sealed` passe la fiche à `signed` et range le contrat au coffre-fort |
| « À faire pour moi » | `todo/routes.py` (une fonction par famille de tâches) |
| Notifications et mails | `capital/notify.py` (`notify`), `mail/templates.py` (modèles typés, ADR-0008) |
| Tâches planifiées | `worker/__main__.py` |
| Paie | `payroll/` (fiches contrat avec `department_id`, dépôt d'une fiche, `status.py`) ; limite d'envoi de fichiers dans `files/routes.py` (30 par minute) |
| Interface | `frontend/src/components` (voir le tableau de `REFONTE.md` §2), `menu.ts`, `pages/` ; tests `frontend/e2e/*.spec.ts` avec l'API simulée |
| Démonstration | `backend/src/jini/demo/seed.py` (au-delà de 30 envois de fichiers par minute, le jeu attend une minute et reprend) |
| Mode d'emploi | `backend/src/jini/guide/content.py` (chaque libellé cité doit exister à l'écran) |
| Données personnelles | `docs/REGISTRE_TRAITEMENTS.md`, dans la même PR |

Prochaine migration : `0044`. Prochain ADR : `0054` (0050 : une passkey suffit ; 0051 : la première version ; 0052 : réinitialisation des facteurs, #70 ; 0053 : la messagerie interne, #185).

## 5. Interface validée (ne pas y revenir)

`REFONTE.md` §2 reste la référence : lignes légères avec détail au clic, création dans une fenêtre, pas d'image, textes courts en français simple sans tiret long. Le type d'actionnaire (fondateur, associé) n'est pas mis en avant (SPEC §6.B). Chaque page est regardée sur ordinateur et sur téléphone avant d'être acceptée.
