# Audit de sécurité avant le staging (24 décembre 2026)

Audit par un agent distinct, sans le contexte de développement (SPEC §10.6). Code audité : commit `9c2779e`, comparé à `642d80a` : messagerie F4 et F5, correction d'une dépense payée (#227), interface (#228), équipes automatiques (#231), et corrections des essais (PR #235 à #238). Essais sur la base de test locale seulement.

Bilan : **0 critique, 0 élevée, 1 moyenne, 3 faibles, 1 information**. Ni fuite entre rôles, ni contournement de circuit, ni injection dans une page. La correction de H1 a révélé une seconde faille moyenne (H6), corrigée aussi.

Tests permanents : `backend/tests/db/test_audit_december_24.py`.

| Faille | Constat | Suite |
|---|---|---|
| **H1, moyenne** | Une personne connectée ouvrait quinze envois de fichiers très lents : chacun gardait sa place et sa connexion à la base, et Jini ne répondait plus à personne (503) | **Corrigée** : un envoi rend sa place et sa connexion pendant la lecture ; trois envois lus à la fois par personne, les suivants attendent ; abandon après 30 s de silence ou 15 min en tout |
| **H6, moyenne** (trouvée en testant H1) | L'enregistrement d'un fichier attendait la chaîne d'audit sur le fil principal du serveur. Deux envois au même instant pouvaient se bloquer l'un l'autre et figer tout Jini, sans malveillance | **Corrigée** : tout ce qui suit la lecture passe dans un fil à part, pour les fichiers comme pour les pièces jointes |
| H2 | Zitadel lent juste après un redémarrage : des connexions anonymes répétées attendaient une par une et ralentissaient tout Jini | **Corrigée** : une seule tentative, de 5 s au plus, puis refus immédiat pendant 10 s |
| H3 | Une erreur imprévue de la base recopiait dans les journaux les valeurs saisies (motif, nom) | **Corrigée** : paramètres cachés sur tous les moteurs (un test refuse tout oubli) et détail de la base masqué dans les journaux |
| H4 | Le refus du caractère nul se contournait par un autre type de contenu (`Application/JSON`, `application/x+json`) et par le motif d'exclusion d'une équipe : erreur 500, sans corruption | **Corrigée** : même lecture du type que le serveur, UTF-16 compris ; motif nettoyé comme les autres textes |
| H5, information | La finance peut exclure le Président d'une équipe « tout le monde » ; l'exclu ne peut pas se réintégrer lui-même | Conforme à l'ADR-0056, action auditée. **Question au porteur** |

## Reste accepté

- H2 : pendant une panne de Zitadel, le retour de connexion (`/auth/callback`) garde encore une place le temps de l'échange du code, 10 s au plus. Il faut une demande de connexion valable à chaque fois, et la limite de débit s'applique.
- H3 : une valeur refusée par PostgreSQL peut encore figurer dans le message principal de l'erreur (« syntaxe invalide pour… »). Les types sont vérifiés avant la base.

## Vérifié correct

Exclusion d'une équipe réservée à la direction et immédiate ; correction d'une dépense payée (proposant, auteur, autre dépense, authentification récente, ajout seul) ; gestes opposés simultanés (un seul réussit) ; vingt flux temps réel ouverts ; expressions régulières de la mise en forme face à environ 4 000 textes hostiles. À la lecture seule : aucun HTML brut, titres chiffrés, votes et « est en train d'écrire » limités aux lecteurs actuels, délais de l'ADR-0057, journal limité aux identifiants et aux codes sauf le « pourquoi », registre des traitements.

## Non contrôlé par l'auditeur

Caddy, vrai navigateur, Zitadel réel, charge réelle, sauvegardes ; lus en partie seulement : `messaging/threads.py`, `messaging/cards.py`, `http/origin.py`, migration 0055 et le frontend hors messages. Les corrections de ce rapport sont couvertes par leurs tests ; elles n'ont pas fait l'objet d'un second contrôle.
