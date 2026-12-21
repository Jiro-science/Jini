# Démo Render : le jeu complet du local, au nom des personnes fictives

Contexte : l'ADR-0050 limitait la démo Render à des comptes et à des données d'état, sans aucune action préchargée au nom d'une personne. Le 21 décembre 2026, le porteur a demandé une démo Render « peuplée avec les mêmes infos qu'en local ». Informé que le jeu local ouvre des sessions avec un second facteur et une passkey déclarés, et agit au nom des personnes fictives (validations, signatures, paiements), il a choisi explicitement cette option.

## Décision

Sur la seule démo Render (branche `test/render-demo`, jamais fusionnée dans `main`), le jeu complet du local (`jini.demo.seed.seed`) peut remplir Jini au démarrage du service, par l'API, au nom des dix personnes fictives.

Cette décision remplace l'ADR-0050 sur un point : les actions préchargées au nom des personnes fictives. Le reste de l'ADR-0050 tient : comptes Zitadel réels créés par le compte de service de l'API, comptes Jini importés en une transaction, traces sans acteur humain pour l'import technique.

## Garde-fous

- Deux interrupteurs explicites : `JINI_DEMO_ACCOUNTS=true` (comptes) et `JINI_DEMO_DATA=true` (jeu complet).
- Refus en production, refus si le nom de la base ne contient pas « demo », refus d'un mot de passe de démonstration de moins de 12 caractères. Ces contrôles passent avant tout appel à Zitadel ou à la base.
- Le jeu ne tourne qu'au démarrage du service (`start-render.sh`), en arrière-plan de l'API, sur `127.0.0.1`. Aucune route ne l'expose. Les sessions qu'il ouvre sont fermées à la fin.
- Il ne tourne qu'une fois : il s'arrête si ses pôles existent déjà.
- `python -m jini.demo.seed` garde son refus hors du local : seul `jini.demo.remote`, avec les garde-fous ci-dessus, appelle le jeu sur Render.
- L'événement `demo.fixture.imported` (jeu `render-demo-data`) marque dans le journal d'audit que l'historique a été généré par l'import.
- Toutes les personnes et données sont fictives. Les adresses sont sur `demo.example.com` (domaine réservé) : aucun mail n'arrive chez une vraie personne.

## Conséquences

- Les tableaux de bord de la démo sont pleins dès l'ouverture, comme en local.
- L'historique de la démo montre des validations et des signatures que personne n'a réellement authentifiées. C'est acceptable parce qu'il s'agit d'une démo fictive et isolée. Ce n'est **jamais** transposable à `main` ni à une instance réelle.
- Le jeu n'est pas atomique. Une interruption (redémarrage de l'instance pendant le remplissage) laisse un jeu partiel que la relance ne complète pas : il faut alors réinitialiser la base de démo (procédure dans `docs/DEPLOIEMENT-DEMO-RENDER.md`).
- Aucun mail n'est envoyé vers un domaine réservé (`make_sender` les retire) : ni le remplissage ni les actions des testeurs sur les comptes fictifs ne consomment le quota de Resend.

## Statut

Retenue le 21 décembre 2026, à la demande explicite du porteur, pour la seule démo Render.
