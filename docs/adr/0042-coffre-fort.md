# Coffre-fort documentaire

Début du lot 6 (SPEC §6.F), dans la PR groupée de #23, #18 et #27 (ADR-0033).

## Décision

La SPEC demande un niveau de confidentialité par document et des droits par rôle, sans fixer les niveaux. **Choix prudent de l'agent, à valider par le porteur (journal #83)** :

- **Niveaux** :
  - `all` : toute personne connectée ;
  - `management_and_shareholders` : direction, fondateurs et associés ;
  - `management` : Président, directeur général, finance et fondateurs ;
  - `founders` : fondateurs seulement.
- **Pièce d'identité** (`official_id`, D47) : toujours au niveau `founders`. Le code l'impose, et une contrainte de la base aussi.
- **Ajout** : la finance et le Président, à un niveau qu'ils voient eux-mêmes, à partir d'un fichier qu'ils ont téléversé (liste blanche, type réel vérifié, empreinte).
- **Rien ne s'efface** : une nouvelle version remplace un document (`replaces_id`, une seule fois, même catégorie) ; l'ancienne reste consultable.
- **Consultation** : un lien temporaire, personnel et à usage unique. La consultation et le téléchargement sont audités. Les droits sont revérifiés au téléchargement, et l'empreinte du fichier aussi.
- **Échéances** : réglage courant `vault_expiry_alert_days` (30 jours par défaut, modifiable par le Président). Chaque jour, le worker prévient la finance et le Président par un mail sans donnée, une fois quand l'échéance approche et une fois quand elle est passée.
- Jini n'est **jamais la seule copie** des documents fondamentaux : la page le rappelle.

## Plus tard

- Documents à signer (moteur de documents, Gotenberg, signature) : suite du lot 6.
- Durée de conservation par type de document : [À DÉFINIR] au registre des traitements.
