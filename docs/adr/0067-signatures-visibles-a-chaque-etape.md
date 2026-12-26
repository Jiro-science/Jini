# ADR-0067 : les signatures déjà posées se voient à chaque étape

- Statut : accepté (porteur, 26 décembre 2026)
- Complète : ADR-0045, ADR-0046, ADR-0047

## Contexte

Le porteur a signé un document à deux signataires, l'a rouvert, et n'y a pas vu sa signature. Ce
n'était ni un bug ni le modèle fictif : Jini ne gravait les signatures sur le document qu'une fois,
quand tous avaient signé, juste avant de le sceller. Rien ne le disait à l'écran. Montrer à chacun sa
seule signature ne suffit pas : « la personne qui signe doit voir ce que la personne précédente a
fait et ainsi de suite jusqu'à la fin », comme dans les applications de signature.

## Décision

1. Tant que tous n'ont pas signé, **l'émetteur et chaque signataire**, personne extérieure comprise,
   ouvrent le document avec **toutes les signatures et tous les champs déjà posés**, avant de signer
   comme après. Rien n'y est écrit au nom de qui n'a pas encore signé.
2. « EN ATTENTE » barre la copie, sauf pour la personne qui doit encore signer : elle lit un texte
   net.
3. La copie est produite à la demande et **n'est pas gardée**. L'original, son empreinte (celle que
   chacun accepte) et le scellement final ne changent pas : seul le document scellé fait foi.
4. Le lien reste celui des documents : à usage unique, à sa personne, vérifié et journalisé. Dès que
   tous ont signé, le document scellé remplace la copie ; une demande refusée, annulée ou expirée ne
   montre que l'original.
5. Si la gravure échoue, l'original s'ouvre et l'erreur va dans les journaux internes : personne
   n'est empêché de lire ce qu'il signe.

## Conséquences

- Les signataires se voient mutuellement plus tôt. Ce sont les mêmes personnes et les mêmes données
  que dans le document final, déjà remis à chacune : aucune donnée nouvelle, aucune migration.
- L'adresse contient `/download/` : le journal d'accès y masque le jeton, comme pour les autres.
