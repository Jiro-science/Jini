# Audit de sécurité de la messagerie après l'étape F (23 décembre 2026)

Audit par un agent distinct, sans le contexte de développement (SPEC §10.6). Code audité : commit `49d41bf`, étapes A à F et corrections de la PR #203. Essais sur la base de test locale seulement, et ancien code (`56d8d46`) lancé sur la nouvelle base.

Bilan : **0 critique, 0 élevée, 2 moyennes, 7 faibles**. Aucun essai n'a permis à une personne jamais admise dans un canal privé d'en lire un message ou d'en déduire l'existence.

Tests permanents : `backend/tests/db/test_messaging_audit_f.py`, `test_photos.py`, `backend/tests/test_policies_messaging.py`.

| Faille | Constat | Suite |
|---|---|---|
| **G1, moyenne** | Une date « tout lu » de l'an 1 s'enregistrait sans pouvoir se relire. Avec un statut en cours, elle rendait l'accueil de la messagerie inutilisable (500) pour toute l'entreprise. Une associée extérieure pouvait le faire. | **Corrigée** : date bornée à 30 jours en arrière ; l'accueil ne lit que le statut des autres ; la base refuse une date impossible (migration 0052) |
| **G2, moyenne** | Une personne sans fonction, ou bloquée puis retirée de l'équipe, n'était datée partie d'un canal privé qu'à son retour. Elle relisait alors 30 jours de messages écrits en son absence. | **Corrigée** : la sortie suit l'appartenance réelle à l'équipe, rôle actif ou non. Un compte seulement bloqué garde sa place |
| G3 | Un tiers du groupe pouvait ouvrir à d'autres l'historique d'une conversation à deux, contre RG-39 | **Corrigée** : seules les deux personnes d'origine ajoutent avec cet historique |
| G4 | Retour à l'ancien code sur la nouvelle base : accueil en erreur pour un membre d'un canal privé, retraits d'équipe sans effet sur les canaux privés, historique partagé mal borné | **Consigne écrite** dans `deploy/README.md` : messagerie coupée pendant un tel retour. Aucun serveur n'a encore l'ancienne version |
| G5 | Corriger, épingler ou voter pendant qu'on répond, dans un canal privé : blocage mutuel, une demande perdue (500) | **Corrigée** : verrou de la conversation avant celui du message, partout |
| G6 | Nombre d'équipes sans limite, chargé par tous à chaque requête | **Corrigée** : seules les équipes de la personne sont chargées ; 20 équipes et 100 canaux créés par personne sur 30 jours, fermés compris |
| G7 | Dans une équipe fermée, un auteur clôt encore son sondage et supprime son message | **Sondage : corrigé** (lecture seule, SPEC §6.L). **Suppression de son propre message : gardée**, à confirmer par le porteur |
| G8 | Contrôle des métadonnées d'une photo ou d'un logo contournable en appelant l'API à la main | **Corrigée** : seuls les blocs de l'image sont acceptés, rien après la fin |
| G9 | Registre des traitements incomplet : UUID des membres dans l'audit, carte de profil, durée du logo | **Corrigée** dans le registre |

## Observations, sans faille

- Citer en personne une centaine de collègues contourne la réserve de @tous. À limiter si l'abus apparaît.
- Rien n'empêche de nommer une équipe commune « Direction » ou « Toute l'entreprise ».
- Groupe ordinaire : une personne sans fonction pendant un temps retrouve à son retour ce qui s'y est dit (elle garde sa place).
- L'identifiant de la dernière conversation ouverte dans le panneau reste dans l'onglet après la déconnexion. Il ne donne aucun droit.

## Corrections de la PR #203

Toutes tiennent (tests relancés, code relu), sauf trois points repris ci-dessus : M3 et N3 pour un canal privé (G2), M4 selon le nombre d'équipes (G6). F10 reste un risque accepté.

## Non contrôlé

Pile complète et Caddy, vrai navigateur (fenêtre à part, panneau), vrais téléphones et services de notification, charge réelle, sauvegarde et restauration : à voir sur le staging. Les corrections de ce rapport sont couvertes par leurs tests ; elles n'ont pas fait l'objet d'un second contrôle.
