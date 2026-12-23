# ADR-0052 : débloquer une personne qui a perdu tous ses facteurs

- Statut : accepté (porteur, 22/12/2026)
- Complète : ADR-0014, ADR-0050, SPEC §10.3, ticket #70

## Contexte

Depuis ADR-0050, une passkey suffit pour un rôle sensible. Une personne qui perd son seul appareil
(téléphone volé, ordinateur changé) ne peut plus ouvrir ses droits : il faut un déblocage tracé
avant la première mise en service réelle (#70).

Une première version (PR #178) suivait la SPEC d'alors : l'administrateur technique ouvrait une
demande valable 24 heures, le Président (ou deux fondateurs pour un rôle sensible) confirmait
l'identité, puis l'administrateur exécutait. Le porteur l'a jugée trop compliquée.

## Décision (porteur, 22/12/2026)

- **Le Président ou un fondateur** vérifie lui-même l'identité de la personne, en face à face ou en
  visio, puis **la débloque en une fois** (« Débloquer un compte »). Deux personnes restent
  impliquées : la personne bloquée et celle qui débloque.
- **Jamais soi-même.** L'administrateur technique n'y a pas de rôle : il retrouve exactement « aucun
  droit métier » (test permanent).
- **Dans cet ordre** : toutes les sessions de Jini fermées, puis celles de Zitadel ; passkeys, clés
  U2F, TOTP et codes par SMS ou mail retirés, puis relus : s'il en reste un, échec (502), rien
  n'est annoncé comme fait. Ensuite mail à la personne et **mail à tous les fondateurs**, sans nom
  ni code (modèles typés, ADR-0008). Journal de sécurité, ancré pour un rôle sensible.
- **L'ancien mot de passe ne sert plus** (audit E3, porteur 22/12/2026) : Jini le remplace par
  un secret aléatoire jeté aussitôt, puis la personne reçoit un code pour en choisir un nouveau
  (page de Zitadel) et ajoute une passkey dans « Mon compte ». Celui qui a l'appareil perdu, et
  peut-être le mot de passe enregistré dessus, ne peut donc pas se connecter avant elle.
- **Un seul déblocage à la fois** : le verrou est tenu jusqu'au bout ; un second déblocage de la
  même personne dans les 5 minutes est refusé (audit F2), un seul code part. Le compte de service (`ORG_USER_MANAGER`,
  ADR-0020) ne peut pas créer de lien de passkey pour autrui (403 vérifié) : ses droits ne sont pas
  élargis.

## Conséquences

- Les trois tables de la migration 0043 restent (ajout seul) : un déblocage écrit sa ligne, sa
  vérification (méthode, par qui) et son exécution dans la même transaction.
- Permission `factor_resets.use` : Président et fondateurs seulement.
- Plus de demande en attente, de délai de 24 heures ni de tâche « À faire pour moi ».
- Risque accepté par le porteur : un fondateur ou le Président trompé, ou malhonnête, peut
  débloquer un compte seul ; la trace au journal, l'ancrage et le mail à tous les fondateurs le
  rendent visible aussitôt.
