# ADR-0052 : réinitialisation des facteurs d'une personne qui les a tous perdus

- Statut : accepté pour les règles écrites dans la SPEC (§10.3, ADR-0014) ; **choix prudents en attente du porteur** (ci-dessous)
- Complète : ADR-0014, ADR-0050, SPEC §10.3, ticket #70

## Contexte

Depuis ADR-0050, une passkey suffit pour un rôle sensible. Une personne qui perd son seul appareil
(téléphone volé, ordinateur changé) ne peut plus ouvrir ses droits : il faut un déblocage tracé,
confirmé par deux personnes, avant la première mise en service réelle (#70).

## Décision (règles de la SPEC, dans `policies.factor_resets`)

- **L'administrateur technique ouvre** la demande, avec un pourquoi, puis **l'exécute**. Jamais la
  personne concernée, ni pour elle-même.
- **L'identité est confirmée** en face à face ou en visio : par le **Président** pour une personne
  sans rôle sensible ; par **deux fondateurs non concernés** pour un rôle sensible ou pour le
  Président.
- **Exécution, dans cet ordre** : toutes les sessions de Jini fermées, puis toutes celles de
  Zitadel ; passkeys, clés U2F, TOTP et codes par SMS ou mail retirés ; puis mail à la personne et
  **mail à tous les fondateurs** (modèles typés, ADR-0008). Chaque étape est au journal de sécurité,
  ancrée pour un rôle sensible.
- Personne d'éligible pour confirmer : la demande est **bloquée** et le dit, jamais de
  réinitialisation automatique (§5.1).

## Choix prudents (non écrits dans la SPEC, questions au porteur)

1. **Une demande vaut 24 heures.** Après, il faut en ouvrir une nouvelle et confirmer de nouveau.
2. **Jamais une seule personne** : celui qui ouvre n'est jamais compté parmi ceux qui confirment ;
   celui qui exécute n'a pas confirmé. Comme pour les décisions (ADR-0017), un administrateur
   technique ne confirme pas, même s'il est aussi Président ou fondateur.
3. **Le mot de passe reste**, et la personne reçoit un **code pour en choisir un nouveau** (page de
   Zitadel), puis enregistre une nouvelle passkey dans « Mon compte ». Le compte de service de
   l'API (`ORG_USER_MANAGER`, ADR-0020) ne peut pas créer de lien d'enregistrement de passkey pour
   quelqu'un d'autre (403 vérifié sur Zitadel 4) : on n'élargit pas ses droits pour cela.
4. **Rien n'est annoncé comme fait à tort** : après le retrait, Jini relit les méthodes du compte ;
   s'il reste un facteur, l'exécution échoue (502) et la demande reste « prête ». Les sessions de
   Jini, déjà fermées, le restent.
5. Le mail aux fondateurs ne porte ni le nom de la personne ni le code : un titre et un lien vers
   « Réinitialisations ». Les personnes qui doivent confirmer reçoivent le même genre de mail et
   une tâche dans « À faire pour moi ».

## Conséquences

- Trois tables en ajout seul (migration 0043) : demandes, confirmations, exécutions. Verrou de
  transaction (`pg_advisory_xact_lock`) par demande et par personne, faute de `FOR UPDATE`.
- Permission `factor_resets.use` : administrateur technique, Président, fondateurs ; qui ouvre,
  confirme ou exécute est décidé par la règle. Le test permanent « l'administrateur technique n'a
  aucun droit métier » l'autorise nommément : c'est un droit de sécurité.
- Page « Réinitialisations » (annuaire et pôles), section du mode d'emploi, registre des
  traitements.
