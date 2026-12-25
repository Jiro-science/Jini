# ADR-0064 : rien n'attend le serveur quand ce n'est pas nécessaire

- Statut : accepté par le porteur (25 décembre 2026, ticket #247)
- Complète : ADR-0053 (messagerie), ADR-0061 (pages sans rechargement)

## Contexte

Le porteur veut une application aussi fluide que WhatsApp Web, Linear ou Notion, mesures à l'appui.
Trois causes de lenteur : tout le code de Jini se téléchargeait dès la première page, chaque geste
attendait la réponse du serveur, et le serveur relisait les mêmes règles plusieurs fois par demande.

## Décisions

1. **Préparer au survol ou au toucher** (`preload.ts`) : le code et les données d'une page partent
   quand la souris s'arrête sur son lien, ou dès que le doigt le touche. Seules les pages du bas de
   l'écran du téléphone se préparent d'avance. Rien si la personne économise ses données. Ces lectures
   portent `X-Jini-Passive` : elles ne prolongent pas la session. Aucune ne laisse de trace au journal
   d'audit, donc une page préparée n'y paraît jamais consultée.
2. **L'ancienne page reste jusqu'à la nouvelle**, 600 ms au plus ; ensuite, la forme de la page. Fondu
   de 160 ms, coupé si l'appareil réduit les animations. Pas de View Transitions : essayées, elles
   coûtaient environ 80 ms par page sur un téléphone lent, car le navigateur y photographie l'écran.
3. **Le retour arrière retrouve la hauteur et les choix** (recherche, filtre), en mémoire vive.
4. **Montré avant la réponse, seulement ce qui se défait sans conséquence** : envoyer un message,
   réagir, épingler, enregistrer, voter, marquer lu, cocher une étape. Refusé, le geste revient et la
   raison s'affiche ; un message pas parti revient dans la zone d'écriture, dans l'ordre. **Jamais**
   pour une validation, un paiement, le capital, une signature ou un réglage : le bouton montre qu'il
   travaille.
5. **Une liste longue ne dessine que ce qui est proche de l'écran** (`steady.ts`), sans bibliothèque.
6. **Une demande de lecture ne relit pas deux fois la même règle** (`db/reading.py`). Ce qui est lu sert
   jusqu'à la fin de cette demande, jamais à la suivante. Une demande qui écrit relit toujours la base,
   et toute écriture oublie ce qui était gardé : une validation ne s'appuie jamais sur un droit ancien.
   Un cache partagé entre demandes a été écarté : un droit retiré doit cesser aussitôt.
7. **Un budget permanent** (`frontend/perf`, passage complet de la CI) : 170 Ko de JavaScript au plus
   par page, Lighthouse téléphone à 95 au moins. Lighthouse est appelé à une version fixe, sans entrer
   dans les dépendances ni dans le code livré. Côté serveur, `test_demo_seed.py` borne le nombre de
   requêtes SQL de chaque page.

## Mesures

Lighthouse au format téléphone (processeur quatre fois plus lent, 4G rapide, données fictives) :

| Page | Performance | Affichage principal (LCP) | Décalage (CLS) | JavaScript |
|---|---|---|---|---|
| Accueil | 79 → 100 | 0,4 → 0,9 s | 0,49 → 0,006 | 334 → 118 Ko |
| Messagerie | 99 → 99 | 1,3 → 1,1 s | 0,006 → 0,007 | 334 → 156 Ko |
| Dépenses | 99 → 99 | 1,2 → 0,9 s | 0,006 → 0,006 | 334 → 124 Ko |
| Capital | 99 → 99 | 1,2 → 1,0 s | 0,006 → 0,006 | 334 → 126 Ko |

Accessibilité et bonnes pratiques : 100 partout. Le LCP de l'accueil augmente parce que la page attend ses chiffres au lieu de sauter sous les yeux. JavaScript : ce qu'il faut pour afficher la page. Avant, tout Jini se téléchargeait à chaque ouverture ; maintenant, trois pages courantes se préparent ensuite, au repos, sauf pour qui économise ses données.

Changement de page, processeur quatre fois plus lent : réaction au clic (INP) 104 à 176 ms avant, 80 ms après. Page déjà ouverte : 65 à 150 ms, comme avant (38 à 195). **Première ouverture de Dépenses : 330 à 430 ms, pas mieux qu'avant (260 à 305), au-dessus des 300 ms visés** : c'est le premier dessin de la liste, sur un processeur ralenti.

Serveur, jeu de démonstration, médiane. Chaque requête SQL traverse ici Docker sous Windows (environ 2 ms), donc c'est surtout leur nombre qui compte :

| Page | Requêtes SQL | Temps |
|---|---|---|
| Messagerie | 70 → 51 | 205 → 152 ms |
| Patrimoine | 61 → 30 | 160 → 87 ms |
| Dividendes (finance) | 58 → 24 | 148 → 67 ms |
| À faire | 56 → 42 | 152 → 121 ms |
| Statuts (finance) | 49 → 18 | 126 → 57 ms |
| Dépenses (employé) | 44 → 27 | 118 → 78 ms |
| Modèles | 21 → 9 | 213 → 35 ms |

**La messagerie reste au-dessus des 150 ms visés à p95 (182 à 196 ms)** sur ce poste ; toutes les autres pages mesurées sont au-dessous, sauf un pic isolé sur le patrimoine.
