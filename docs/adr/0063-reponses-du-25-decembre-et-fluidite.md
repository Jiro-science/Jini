# ADR-0063 : réponses du 25 décembre et fluidité

- Statut : accepté par le porteur (25 décembre 2026, ticket #247 et son commentaire)
- Complète : ADR-0050 (passkeys), ADR-0053 et ADR-0054 (messagerie), ADR-0061 (pages sans
  rechargement), ADR-0062 (réglages techniques)

## Réponses du porteur

1. **Pas de centimes en XAF** (RG-58). Avant, 10,55 XAF devenait 11 XAF sans le dire. Le contrôle est
   dans `to_xaf`, par où passe toute saisie convertie, et dans la paie. Le prix d'une action reste
   décimal : c'est un prix, le montant payé, lui, est entier.
2. **Équipes et canaux créés par personne** : deux réglages techniques (20 et 100 par 30 jours).
3. **Un canal fermé est figé** (RG-59) : son auteur ne supprime plus son message. Remplace la
   tolérance notée au contrôle de l'étape F (« effacer ses propres mots reste permis »).
4. **Une passkey suffit** : la SPEC et le guide disaient encore deux.
5. **Litige** (RG-60) : règle inscrite, procédure manuelle, à faire valider par un juriste.
6. **Icône de 512 px** : refaite nette depuis `taxipay-logo.png`, sans changer le dessin.
7. **« Se déconnecter »** remplace « Quitter » dans la barre de la messagerie. Le bouton déconnecte
   vraiment ; pour revenir aux pages, les rubriques de la même barre.

## Les canaux comme un groupe WhatsApp

Le porteur l'a demandé le 25 décembre ; cela remplace la règle du 23 (ADR-0053, ADR-0060 : ni coches
ni « écrit » dans un canal).

- **Une coche** : envoyé. **Deux grises** : arrivé sur un appareil de chacun. **Deux de couleur** :
  lu par **tous**. À deux et en groupe, la règle devient la même : une seule personne ne suffit plus
  à colorer les coches d'un groupe.
- **« Vu par »**, dans le menu : pour l'auteur seulement, avec l'heure. L'heure est une donnée
  personnelle : le rôle de purge l'efface après 30 jours, il reste « lu ». Rien n'a d'heure avant
  cette version.
- **« Arrivé » est un numéro de message, pas une heure** (`received_until`) : « En ligne » reste sans
  historique.
- **Découvrir un canal n'est pas le lire** : `conversation_states` y commence « tout lu ». Les coches
  s'appuient donc sur `message_reads`, écrit seulement quand la personne lit vraiment. Personne n'est
  attendu pour ce qui précède son arrivée.
- **Qui a coupé « Vu »** n'est nommé nulle part et n'est pas attendu. Remis, ce qui a été lu
  entre-temps compte dans les coches sans être dit (`shown`). « … écrit » reçoit le même réglage,
  réciproque lui aussi ; il n'existait pas.
- **Un canal de cent personnes** : une lecture n'est annoncée qu'aux auteurs des messages lus, pas à
  tout le canal ; la page ne relit ses coches que s'il lui en reste à changer ; les limites de débit
  sont inchangées.
