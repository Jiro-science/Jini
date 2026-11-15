# Initialisation : fichier TOML, droits en attente de la confirmation du Président et d'un fondateur

L'initialisation (D34, SPEC §3.4, RG-35) crée les premiers comptes, pôles, qualités et fonctions à partir d'un fichier « relu par le Président et au moins un fondateur ». À ce moment-là, personne n'a encore de compte : Jini ne peut pas savoir, au lancement, que la relecture a bien eu lieu, ni que le fichier exécuté est celui qui a été relu.

## Décision

Le porteur a décidé le 15 novembre 2026 (complète D34, D52 et RG-35) :

- **La relecture est confirmée dans Jini, par chacun.** Après l'exécution, le **Président** et **un fondateur**, deux personnes différentes toutes deux listées dans le fichier, confirment à leur première connexion que le contenu affiché correspond à ce qu'ils ont relu.
- **Droits en attente.** Les comptes existent et peuvent se connecter, mais **aucune fonction ni qualité issue de l'initialisation n'ouvre de droit** tant que ces deux confirmations ne sont pas faites.
- **Contestation.** Le Président ou un fondateur du fichier peut contester, avec un motif obligatoire. L'initialisation est alors **bloquée définitivement**, et une alerte part à tous les comptes du fichier. Ses fonctions et qualités n'ouvriront jamais de droit. On repart d'une nouvelle initialisation, et la tentative contestée reste dans la trace.
- **RG-35 précisée** : il n'existe qu'**une seule initialisation non contestée**. Tant qu'une initialisation est en attente ou confirmée, toute nouvelle exécution est refusée.
- **Dates réelles.** Chaque fonction et qualité porte dans le fichier sa date de début réelle (par exemple la date du procès-verbal qui a nommé le Président). Une date dans le futur est refusée.

Choix techniques (sans décision du porteur requise) :

- **Fichier TOML**, lu par la bibliothèque standard de Python (`tomllib`) : aucune dépendance. Le fichier reste hors de Jini, qui ne garde que son **empreinte SHA-256**.
- **Commande** `python -m jini.bootstrap <fichier>` : sans option, elle valide le fichier et affiche une prévisualisation, sans rien écrire ; avec `--execute`, elle crée tout.
- **Comptes Zitadel** créés par le compte de service de l'API (ADR-0020). Un compte qui existe déjà avec la même adresse mail est réutilisé, ce qui permet de relancer après une contestation.
- **Invitation** : Zitadel génère le code d'invitation, et Jini l'envoie dans un mail typé (ADR-0008). Zitadel n'a pas de serveur de mail à configurer, et le code n'est jamais écrit ni journalisé par Jini.
- **Trace** : la table `bootstrap_runs`, en ajout seul, garde chaque exécution (empreinte du fichier, instant). Les confirmations et contestations s'ajoutent sans jamais modifier l'exécution. Le journal d'audit chaîné reçoit l'exécution, avec l'empreinte, les nombres et les UUID seulement. L'ancrage immédiat (RG-32) s'y branchera avec #14, avant toute mise en service réelle.
- **Contrôles du fichier**, avant toute écriture : un seul Président ; au moins un fondateur autre que le Président, sans quoi l'initialisation ne pourrait jamais être confirmée ; une fonction `finance` (D30) ; des adresses mail uniques ; des pôles cités qui existent dans le fichier ; aucune date future.

## Conséquences

- Le calcul des droits ignore les fonctions et qualités d'une initialisation qui n'est pas confirmée.
- La confirmation et la contestation (écran, routes, alertes) font l'objet de la deuxième PR de #16. L'activation (deux passkeys pour les rôles sensibles, codes de secours) fait l'objet de la troisième.
- Confirmer ou contester est une action sensible : elle exige une connexion par passkey et une authentification récente (RG-22), même si les droits du compte sont encore en attente.
