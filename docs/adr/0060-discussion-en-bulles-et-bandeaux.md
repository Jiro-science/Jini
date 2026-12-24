# ADR-0060 : discussion en bulles, canaux simples et bandeaux

- Statut : accepté par le porteur (24 décembre 2026, ticket #242, `docs/agents/MESSAGERIE-BULLES.md`)
- Remplace : la présentation des canaux de l'ADR-0054 (« Canaux mixtes », étape F5)
- Complète : ADR-0053, ADR-0054

## Contexte

Le porteur a trouvé les canaux de l'étape F5 déroutants : réponses repliées sous leur message, sujets
avec titre, lignes de rappel. Il veut une discussion simple, comme dans les messageries que tout le
monde connaît, et un moyen de mettre une information en avant.

## Décisions

1. **Une seule présentation, en bulles**, à deux, en groupe et dans un canal.
2. **Canaux simples** : plus de réponses rangées ni de sujets. Le serveur refuse désormais d'en créer
   (`threads_closed`, `titles_closed`). Rien n'est supprimé ni transformé : une ancienne réponse
   s'affiche à sa date avec ce à quoi elle répondait, un ancien titre en gras au-dessus du texte.
3. **Bandeau** (RG-55) : un message comme un autre, marqué `banner` et épinglé. Droits de lecture,
   chiffrement, versions, signalement et effacement sont donc ceux des messages, sans règle nouvelle.
   Le bandeau en cours est le dernier encore épinglé ; le remplacer ou le retirer le désépingle.
4. **Envoyer depuis Jini** passe par la carte existante (RG-40) : aucun fichier n'est copié, et la carte
   ne dit rien à qui n'a pas le droit de voir le document.

## Choix faits pendant la réalisation

- Une carte sans droit affiche « Élément réservé », et non « Document réservé » comme sur la maquette :
  RG-40 interdit de dire même le type.
- Pas de coches « lu » dans les canaux : la règle de l'ADR-0053 demeure.
- Un bandeau n'appelle personne (pas de mention) : il prévient déjà toute la conversation.
- L'ancien titre ne se modifie plus ; une correction du texte le garde.

## Conséquences

- Migration 0060 : colonne `messages.banner`, droit de mise à jour sur cette seule colonne. Les
  colonnes `thread_id` et `title` restent, en lecture.
- Bandeaux et envoi depuis le coffre-fort : à relire au prochain contrôle de sécurité.
