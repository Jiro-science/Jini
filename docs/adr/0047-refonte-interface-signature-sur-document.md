# Refonte de l'interface, photo et signature sur le document

Retours du porteur des 18 et 19 décembre 2026 : des pages légères, le détail au clic, les justificatifs visibles, un organigramme « comme les vraies entreprises » avec photo, des réglages par catégorie avec une recherche, et une signature où l'on charge « n'importe quel document ». **Statut : proposé, à valider par le porteur.**

## Décision

- **Pages** : une ligne par élément (nom, pourquoi, date, état, montant) ; un clic ouvre un volet avec le détail et les gestes. Une création se fait dans une fenêtre ouverte par le bouton du haut. Palette « Océan », police Inter servie par Jini.
- **Justificatifs** : qui voit une dépense ou un bien peut ouvrir ses pièces. Le périmètre est vérifié à la création du lien et au téléchargement ; chaque lien sert une fois et chaque lecture est auditée.
- **Organigramme** : Président, directeur général, puis une branche par pôle et la finance. Il se déduit des fonctions en cours ; rien de nouveau n'est saisi.
- **Photo** : facultative, choisie et retirée par la personne seule (`person_photos`, ajout seul). Recadrée et réencodée dans le navigateur ; le serveur refuse un JPEG qui porte des métadonnées (lieu, appareil).
- **Réglages** : par catégorie, avec une recherche ; le menu principal a aussi sa recherche (pages et réglages). Tout se cherche dans le navigateur ; aucune valeur réglable n'a changé.
- **Signature** (complète l'ADR-0045) :
  - PDF, Word, Excel, JPG ou PNG ; tout ce qui n'est pas un PDF est converti par **Gotenberg**, prévu par la SPEC §6.H ;
  - l'émetteur pose les champs sur la page (signature, date, texte, case, mention) ; leur place est une page et un rectangle en fractions de page ;
  - le signataire remplit sur le document et dessine sa signature ;
  - à la clôture, champs et signatures sont gravés sur le document avant le scellement PAdES.

## Menaces

- **Document piégé** : type réel vérifié et macros refusées au téléversement ; Gotenberg n'est joint que par l'API, sur un réseau interne sans internet ni base.
- **Signature forgée** : le tracé n'accepte que des entiers dans un cadre, jamais d'image ni de texte, donc aucun opérateur PDF ne passe. Il reste visuel : la preuve est l'identification, le consentement et la chaîne d'audit (ADR-0045).
- **Document modifié** : on signe l'empreinte du document d'origine ; la gravure est une écriture incrémentale qui le laisse intact.
- **Champ impossible à graver** : essayé à l'envoi, refusé avant toute signature.

## Dépendance

**pdf.js** (`pdfjs-dist`, Mozilla, Apache-2.0) : afficher un PDF dans la page, sur téléphone compris. Chargé seulement à la signature, servi par Jini, compatible avec la politique de contenu actuelle.

## À faire

- **Gotenberg** : figer l'image par son empreinte et essayer la conversion dans la pile (fait ici seulement avec un service simulé), puis l'ajouter au déploiement.
- **[À DÉFINIR]** : durée de conservation d'une photo retirée.
- **SPEC** : reporter la photo (§6.A) et la lecture des justificatifs (§4.7) après validation du porteur.
