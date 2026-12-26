# ADR-0067 : voir sa propre signature avant que tous aient signé

- Statut : appliqué (26 décembre 2026), à confirmer par le porteur
- Complète : ADR-0045, ADR-0046, ADR-0047

## Contexte

Le porteur a signé un document à deux signataires, l'a rouvert, et n'y a pas vu sa signature. Ce
n'était ni un bug ni le modèle fictif : Jini ne grave les signatures sur le document qu'une fois,
quand tous ont signé, juste avant de le sceller. Rien ne le disait à l'écran.

## Décision

1. Après sa signature, et tant que d'autres n'ont pas signé, la personne ouvre **une copie avec ce
   qu'elle a mis**, marquée « EN ATTENTE » en travers. La fiche dit qui il reste à attendre.
2. La copie ne montre **jamais ce que les autres ont saisi**, ni ne dit à leur place qu'ils ont
   signé. L'émetteur et les autres signataires lisent toujours l'original.
3. Elle est produite à la demande et **n'est pas gardée**. L'original, son empreinte et le
   scellement final ne changent pas : seul le document scellé fait foi.
4. Le lien reste celui des documents : à usage unique, à la seule personne, vérifié et journalisé.
   Dès que tous ont signé, la copie n'existe plus et le document scellé la remplace.

## Conséquences

- Aucune donnée nouvelle, aucune migration, aucun changement au registre des traitements.
- L'adresse contient `/download/` : le journal d'accès y masque le jeton, comme pour les autres.
