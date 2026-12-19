# Modèles de documents et paie

Le 19 décembre 2026, le porteur n'a pas encore le fichier de son comptable ni de modèles Word : « On peut faire des modèles provisoires, qui peuvent être changés après, au moins c'est pour avoir une base. » **Statut : proposé, à valider par le porteur.**

## Décision

### Modèles (SPEC §6.H, RG-28)

- Un modèle est un **fichier Word** avec des champs `{{ nom_employe }}`. Jini en fait un formulaire, le remplit et rend un PDF. Le changer, c'est le télécharger, le modifier dans Word et le renvoyer : une nouvelle version s'ajoute, l'ancienne reste.
- Six modèles de départ : contrat de travail, attestation de travail, contrat de prestation, ordre de mission, reçu de paiement, fiche de paie. Ce sont des **bases à relire**, sans clause juridique inventée.
- Toute version est provisoire, et le PDF porte « PROVISOIRE, à valider » en filigrane, tant que le Président ne l'a pas validée (connexion récente exigée).
- Créer un document : Président et finance. Valider : Président.
- **Actes remplis depuis un registre** : acte de cession, ordre de mouvement et procès-verbal sont aussi des fichiers Word modifiables. Jini les remplit avec la cession ou la décision choisie et l'identité de la société (Réglages). Ce qu'il ne sait pas est écrit « [à compléter] », jamais deviné. Ce moteur remplace les modèles en texte de l'ADR-0046.

### Paie (SPEC §6.J, RG-25 à RG-27)

- Jini fournit le **fichier Excel type**, rempli avec les personnes, les salaires de base et les éléments du mois. Le comptable y ajoute brut, retenues et net. Les colonnes se reconnaissent à leur titre, dans n'importe quel ordre ; toute colonne de montants ajoutée apparaît sur la fiche. Si le comptable impose son propre format plus tard, seul `payroll/workbook.py` change.
- Contrôles avant création : bon mois, personne connue et sous contrat, rien qui manque, net égal au brut moins les retenues. Une fiche par ligne, toutes ou aucune.
- Un PDF fait ailleurs se dépose aussi. Une erreur se corrige par une fiche rectificative liée, avec son pourquoi.
- **Aucune cotisation ni aucun impôt n'est calculé.**
- Une fiche s'ouvre par un lien à usage unique, pour l'employé, la finance et le Président. Le droit de gérer la paie ne s'accorde à aucun autre rôle.

## Menaces

- **Modèle piégé** (exécution de code par le moteur de gabarits) : l'arbre de chaque gabarit est lu avant d'être accepté ; seuls un champ simple et la boucle des lignes passent, partout dans le fichier. Le rendu se fait en plus dans l'environnement restreint de Jinja, qui échappe les valeurs.
- **Fiche d'un collègue** : périmètre vérifié à la liste, au lien et au téléchargement, avec les droits effectifs (sans passkey, un rôle sensible n'ouvre que la sienne).
- **Formule dans le classeur** : un texte qui commence comme une formule est neutralisé.
- **Salaires dans les traces** : aucun montant au journal d'audit ni dans les mails.

## Dépendance

**docxtpl** (LGPL-2.1, avec python-docx et Jinja2) : prévu par D45. Remplir un DOCX à la main casserait dès que Word découpe un champ en plusieurs morceaux.

## Écarts avec la SPEC, à trancher

- La SPEC §12 réserve l'appel à Gotenberg au worker. L'API l'appelle directement, pour rendre le PDF tout de suite. Un import est limité à 100 fiches.
- Les types d'éléments « entrée » et « sortie » du mois se déduisent des dates du contrat.

## Pas encore fait

- Masse salariale par pôle pour les fondateurs, et remise d'une copie des fiches au départ d'une personne.
- Accusé de réception d'une fiche (**[À DÉFINIR]** dans la SPEC).
- Image de Gotenberg à épingler, et conversion à essayer avec le vrai service.
