# Fichiers : envoi brut, type réel, liens temporaires à usage unique servis par l'API

Ticket #21 (SPEC §4.7, RG-19). Les justificatifs viennent d'un ordinateur ou d'un téléphone (photo) : liste blanche PDF, JPG, PNG, HEIC, DOCX, XLSX, type réel vérifié, taille maximale, nom régénéré, stockage privé, liens temporaires, téléchargements confidentiels audités.

## Décision

Le porteur a fixé la **taille maximale à 20 Mo** le 15 novembre 2026 (proposition de la SPEC). C'est un réglage (`file_max_mb`), qui pourra être modifié par le Président (§7.2).

Choix techniques (sans décision du porteur requise) :

- **Envoi brut** : `POST /api/files`, avec le contenu en corps de requête et le nom d'origine dans l'en-tête `X-File-Name` (encodé en URL). Pas de `multipart`, donc pas de dépendance `python-multipart`. La taille est contrôlée en lisant le flux, sans faire confiance à `Content-Length` ; Caddy coupe aussi tout corps de requête au-delà de 25 Mo.
- **Type réel** déterminé par le contenu (magic bytes), jamais par le nom :
  - PDF, JPEG, PNG et HEIC par leur signature ;
  - DOCX et XLSX en lisant **seulement l'index** de l'archive ZIP et le petit fichier `[Content_Types].xml` (taille contrôlée), sans rien décompresser d'autre : pas de bombe ZIP possible ;
  - les documents à **macros** sont refusés ;
  - une extension qui annonce un autre type que le contenu est refusée (extension trompeuse).
- **Nom régénéré** pour le stockage (`files/AAAA/MM/<uuid>`). Le nom d'origine, nettoyé (sans chemin ni caractère de contrôle, 160 caractères au plus), sert seulement à l'affichage et à l'en-tête de téléchargement.
- **Stockage privé** : un bucket propre aux fichiers (R2 sur un serveur, RustFS en local), qui n'est **jamais exposé au navigateur**. L'empreinte SHA-256 est gardée et revérifiée à chaque téléchargement : un contenu altéré dans le stockage n'est pas servi.
- **Lien temporaire** (RG-19) : `POST /api/files/{id}/link` crée un jeton aléatoire (seule son empreinte est gardée), lié à la personne, **valable 60 secondes et servi une seule fois** par `GET /api/files/download/{jeton}`, dans la session de cette même personne. Il n'y a pas d'URL présignée du stockage : le navigateur ne joint que Jini, et les en-têtes de l'API (`default-src 'none'`, `nosniff`, `no-store`) s'appliquent au fichier. Aperçu dans le navigateur pour PDF, JPG et PNG ; DOCX, XLSX et HEIC sont toujours téléchargés.
- **Confidentialité** : les niveaux arriveront avec le coffre-fort (lot 5). D'ici là, **tout fichier est confidentiel** : chaque téléchargement est inscrit au journal d'audit.
- **Périmètre** : au lot 1, chacun ne voit que ses fichiers (404 sinon, sans révéler leur existence). Les modules (dépenses, capital, patrimoine) élargiront ce périmètre selon leurs règles.
- **Ajout seul** : `files` n'admet ni modification ni suppression (« rien ne s'efface ») ; les liens expirés sont purgés avec les données techniques (12 mois, ADR-0010).

## Conséquences

- Un fichier de plus de 20 Mo est refusé. Relever ce plafond au-delà de 25 Mo exige aussi de relever la limite de Caddy.
- Le téléchargement passe par l'API : un fichier est lu en mémoire (20 Mo au plus), ce qui est acceptable au volume de TaxiPay.
- Sur un serveur, l'API refuse de démarrer sans bucket des fichiers en https (`JINI_FILES_S3_*`, `deploy/README.md`).
