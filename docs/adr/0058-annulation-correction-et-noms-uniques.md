# ADR-0058 : dépense annulée par l'auteur, dividende corrigé, noms de canaux, garde-fous

- Statut : accepté par le porteur (24 décembre 2026)
- Complète : ADR-0037, ADR-0054, ADR-0056, ADR-0057, RG-43, RG-44

## Contexte

Les essais sur la démo et le contrôle de sécurité du 24 décembre ont laissé dix questions au porteur.
Ses réponses changent quelques règles.

## Décisions du porteur

- **Président** (RG-44) : personne ne peut l'exclure d'une équipe automatique.
- **Montants** : aucun plafond métier. Seulement une limite technique, avec un message clair.
- **Dividendes** (RG-51) : une seule distribution par décision et par exercice. Une erreur se corrige
  par une correction liée.
- **Noms** (RG-50) : comme dans Teams, deux équipes peuvent porter le même nom, deux canaux de la
  même équipe non.
- **Dépense** (RG-52) : l'auteur l'annule tant qu'elle n'est ni validée ni payée, avec un pourquoi.
- **Délai après une levée** (RG-53) : il reste un réglage courant du Président, avec deux
  protections : 1 jour au moins, fixé dans le code, et une notification aux fondateurs.
- **Cession** (RG-54) : des actions déjà dans une cession en cours ne se cèdent pas deux fois.
- **Typographie** : une espace insécable avant « ? », « ! », « : » et « ; » dans les textes affichés,
  avec un contrôle automatique.

## Choix de mise en œuvre

- L'annulation est un événement `cancelled` de plus dans `expense_events`, en ajout seul et chaîné.
  « Pas encore validée » veut dire que la validation n'est pas finie : une dépense à deux valideurs
  s'annule encore après le premier accord, une dépense bloquée aussi.
- La correction d'un dividende est une distribution complète (`corrects_id`, `correction_reason`), et
  non un écart : les parts de chacun restent exactes et lisibles. Seule une distribution effective se
  corrige ; avant, un refus ou une opposition suffit. La première compte jusqu'à l'effet de la
  correction, puis la réserve légale ne compte que la correction.
- Le nom d'un canal se compare sans égard aux majuscules ni aux espaces. Un canal privé que la
  personne ne connaît pas **ne bloque pas** le nom : le refus lui apprendrait qu'il existe (RG-43).
  Deux canaux du même nom sont donc possibles dans ce seul cas.
- Le mail aux fondateurs ne contient pas le pourquoi : un mail ne porte jamais de texte libre
  (ADR-0008). Il mène à la page des réglages, qui le montre.
- Limite technique des nombres : quinze chiffres à l'écran (`amountLimit.ts`), un peu plus dans la
  base. L'API répond `amount_too_large` au-delà.
- Retour arrière de la migration 0059 : une annulation par l'auteur devient un refus, avec le même
  motif et le même auteur ; le lien entre deux distributions est perdu, les distributions restent.
