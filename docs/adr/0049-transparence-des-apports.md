# Transparence des apports : phase par phase, avec justificatifs

La transparence du capital est le premier pilier de Jini (ADR-0021). Les données existaient (levées, phases, libérations, justificatifs), mais aucune page ne répondait à « qui a apporté quoi, dans quelle phase, avec quelle preuve », et l'interface ne permettait ni d'inscrire un versement ni d'ouvrir son justificatif.

## Décision

- La page « Capital » commence par les **apports, phase par phase** : pour chaque personne, le montant versé, sa part des apports de la phase, ce qui reste à verser et les justificatifs, qui s'ouvrent depuis sa ligne.
- **Périmètre inchangé** (SPEC §3.2, question posée au porteur le 20 décembre 2026, réponse « garder la règle actuelle ») : fondateurs, Président et finance voient les apports de chacun ; un associé extérieur voit la répartition en pourcentages et **ses** apports seulement. Il ne reçoit ni le total ni les pourcentages d'une phase, qui révéleraient ceux des autres.
- Les justificatifs d'un mouvement suivent la même règle, revérifiée au téléchargement : lien à usage unique, lecture auditée.
- La finance inscrit un **versement** depuis « Nouveau mouvement », rattaché à l'engagement de la personne, justificatif joint.
- Chaque personne garde **une couleur**, fixée par son rang d'enregistrement ; son nom est toujours écrit à côté.
- « Mes fiches de paie » ne s'affiche que pour qui est, ou a été, salarié (fonction, contrat ou fiche).
