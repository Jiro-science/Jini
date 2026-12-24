# ADR-0062 : simplification du quotidien, sans baisser la sécurité

- Statut : accepté par le porteur (24 décembre 2026, ticket #243, `docs/agents/SIMPLIFICATION.md`)
- Complète : ADR-0017 (pouvoirs), ADR-0050 (passkeys), ADR-0052 (déblocage), ADR-0056 (équipes)
- Remplace les durées de session validées les 9 et 10 novembre 2026

## Contexte

Se reconnecter souvent, refaire l'action après, ouvrir chaque dépense pour la valider, passer par le
Président pour ce qui est technique : beaucoup de gestes qui ne protègent rien de plus.

## Décisions

1. **Sessions.** Authentification récente : 15 minutes. Inactivité : 2 heures pour un rôle sensible,
   8 heures pour les autres. Durée totale : 12 heures, comme avant. Une action refusée faute
   d'authentification récente ouvre une petite fenêtre, puis repart une seule fois. Si un autre compte
   se connecte dans cette fenêtre, la page se recharge et rien ne repart. Une bannière prévient deux
   minutes avant la fin.
2. **Une dépense se décide sur sa ligne** (accueil et cloche). Tout le reste s'ouvre d'abord (RG-22).
   Une dépense décidée garde sa ligne : la suivante ne vient jamais sous le doigt.
3. **Validation groupée des dépenses**, sous le seuil de double validation seulement, cinquante au plus.
   Un récapitulatif, puis une règle, un verrou et un événement d'audit par dépense. Hors de portée ou
   inconnue : la même réponse.
4. **Administrateur technique élargi** : inscrire un employé sans pouvoir, changer le pôle d'un employé
   qu'il a inscrit, renvoyer une invitation jamais utilisée, tenir les équipes communes manuelles,
   changer `file_max_mb` et `signup_link_days`. Trois permissions à lui, qu'aucune décision n'accorde
   à un autre rôle.
5. **Réglages rares sous « Avancé »**, replié ; la recherche les trouve. Dans un formulaire, le
   facultatif rare passe sous « Plus d'options ».

## Garde-fous de l'administrateur technique

- Il ne s'ajoute à aucune équipe et ne s'en nomme pas propriétaire ; aucune de ses routes ne renvoie un
  canal ni un message.
- Les propriétaires d'une équipe apprennent par mail chaque ajout qu'il fait : un compte fantôme ne
  s'y glisse pas sans bruit.
- Le Président et les fondateurs apprennent par mail, sans nom, chaque inscription, changement de pôle
  et réglage.
- Un rattachement venu d'une décision ou de l'initialisation ne se change que par le registre.
- Une invitation ne repart que si la personne ne s'est jamais connectée, à l'adresse enregistrée.

## Conséquences

- Une session de huit heures reste ouverte plus longtemps sur un poste oublié. Limites : la durée
  totale de 12 heures, et l'authentification récente pour chaque action sensible.
- iPhone, application installée : pas de petite fenêtre possible. La connexion revient à la page, mais
  l'action se refait à la main.
