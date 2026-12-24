# ADR-0061 : pages sans rechargement, et un seul geste pour joindre un fichier

- Statut : accepté par le porteur (24 décembre 2026, ticket #242, `docs/agents/MESSAGERIE-BULLES.md`, points 6, 8, 9, 11 et 12)
- Complète : ADR-0053 (messagerie), SPEC §4.7 (fichiers)

## Contexte

Chaque clic dans le menu rechargeait toute l'application (826 Ko) puis montrait « Chargement… ». Au
téléphone, le clavier s'ouvrait seul et cachait le bouton du bas. Chaque écran avait sa façon de
joindre un fichier.

## Décisions

1. **Passer d'une page à l'autre sans recharger** (`navigation.ts`). Les liens restent des liens
   ordinaires ; la page de connexion, la signature d'une personne extérieure, l'inscription et la
   fenêtre de la messagerie restent à part. Pas de bibliothèque de plus. Après une heure, la page
   suivante se recharge vraiment, pour prendre une éventuelle nouvelle version.
2. **Une page déjà lue se remontre aussitôt**, puis se relit (`memory.ts`). La réponse du serveur
   remplace toujours ce qui est montré : un droit retiré se voit donc à cette relecture. Mémoire vive
   seulement, jamais écrite dans le navigateur, gardée dix minutes au plus, vidée à chaque
   enregistrement, à la déconnexion, à la fin de session et au changement de compte, dans tous les
   onglets (`session.ts`).
3. **Le code des pages arrive à la demande**, et se prépare après la première page.
4. **Un seul composant pour joindre un fichier** (`FileDrop.tsx`). Téléphone : Appareil photo, Photos,
   Document, selon ce que l'écran accepte. Ordinateur : un bouton et le dépôt. Le serveur garde ses
   contrôles.
5. **Le clavier ne s'ouvre jamais seul au téléphone** ; ouvert, il laisse visibles le champ et le bouton
   du bas (`keyboard.ts`).

## Mesures

Sur la version construite, téléphone simulé, réseau 4G et serveur répondant en 300 ms :

| | Avant | Après |
|---|---|---|
| Première page | 2,6 s | 2,1 s |
| Page jamais ouverte | 2,1 s | 0,8 s |
| Page déjà ouverte | 2,1 s | moins de 0,05 s |

Le réveil du service gratuit de Render, après un moment sans visite, s'y ajoute : il ne dépend pas de
Jini et n'existera pas sur le serveur définitif.
