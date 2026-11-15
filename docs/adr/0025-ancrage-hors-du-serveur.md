# Ancrage hors du serveur : bucket verrouillé, demandes d'ancrage, vérification autonome

Ticket #14 (D4, D13, RG-32, SPEC §10.4). La vérification des chaînes (ADR-0016) détecte une modification isolée, mais pas une réécriture complète et cohérente faite par quelqu'un qui contrôle la base. L'ancrage place hors du serveur une preuve de l'état de chaque chaîne, que personne ne peut ensuite modifier.

## Décision (choix techniques)

- **Contenu d'un ancrage** : pour chaque chaîne, le numéro et l'empreinte de sa dernière entrée, et l'instant. C'est un petit document JSON canonique, sans aucune donnée personnelle.
- **Deux copies hors de la base** :
  - un **bucket compatible S3 verrouillé** (R2 en production : juridiction UE, verrouillage du bucket réglé chez Cloudflare, rétention de 10 ans, identifiants distincts). Jini **écrit et lit seulement** : le verrou est une propriété du bucket, pas un appel de Jini. R2 ne prend d'ailleurs pas en charge l'appel S3 `PutObjectLockConfiguration` ;
  - un **mail court à chaque fondateur** (modèle typé `IntegrityAnchor`, ADR-0008) : chaîne, numéro, empreinte, date.
  La table `integrity_anchors` (en ajout seul) garde aussi la liste des ancrages, mais elle ne sert pas de preuve : la vérification la confronte au bucket.
- **Pas d'ancrage d'une chaîne cassée** : l'ancrage vérifie d'abord les chaînes. En cas d'écart, il n'ancre rien et alerte.
- **Ancrage quotidien** par le worker, et **ancrage immédiat** par une **demande d'ancrage** (`anchor_requests`, en ajout seul) écrite dans la même transaction que l'événement concerné (RG-32 : validation de capital, signature, export du registre, réglage ou paramètre ; initialisation, SPEC §3.4). Le worker traite les demandes en attente chaque minute. La requête de l'utilisateur ne dépend donc ni du bucket ni du serveur de mail, et la demande ne se perd pas si l'envoi échoue : elle reste en attente jusqu'à un ancrage plus récent.
- **Vérification quotidienne** : chaînes recalculées (ADR-0016), puis chaque ancrage du bucket comparé à l'entrée de même numéro en base. Une entrée manquante ou une empreinte différente révèle une réécriture. Une alerte (mail typé sans donnée) part aux fondateurs **seulement en cas d'écart**.
- **Vérification hors du serveur** : `python -m jini.integrity.export` écrit chaque chaîne en JSONL depuis une base, par exemple une sauvegarde restaurée (#25). Le vérificateur autonome `jini/integrity/offline.py` (bibliothèque standard seulement, un seul fichier) recalcule les chaînes sur le poste d'un fondateur et les compare aux empreintes reçues par mail ou aux ancrages téléchargés.
- **Bibliothèque S3 : `boto3`**, maintenue par AWS et documentée par Cloudflare pour R2. Signer les requêtes S3 (SigV4) à la main serait de la cryptographie maison (sécurité n°2). Elle servira aussi aux fichiers (#21).
- **Stockage local : RustFS** à la place de MinIO, qui ne publie plus d'images. Vérifié le 15 novembre 2026 avec RustFS 1.0.5 :
  - en mode conformité, la suppression d'un objet sous rétention est refusée ;
  - une réécriture crée une nouvelle version, et l'original reste lisible ;
  - Trivy n'y trouve aucune vulnérabilité élevée ni critique.
  SeaweedFS gère aussi le verrouillage, mais il embarque la CVE-2026-78661 et aurait demandé une exception de plus. Le service `storage-config` (image de l'API) crée en local le bucket verrouillé, sur le modèle de `zitadel-config`.

## Conséquences

- Une réécriture complète de la base est détectée dès que la vérification compare la base aux ancrages : au plus tard le lendemain, ou par un fondateur à tout moment depuis son poste.
- Si le bucket est indisponible, l'ancrage échoue (journalisé) et est retenté au passage suivant. La demande d'ancrage immédiat reste en attente.
- En production, le verrou du bucket R2 est à poser avant la première mise en service (`deploy/README.md`). Jini ne peut pas le vérifier lui-même.
