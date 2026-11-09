# Modèles de mail typés : aucune donnée en texte libre, variables au format strict

La première interface de mail (#9) n'acceptait qu'un titre pris dans une liste fermée et un lien. C'est sûr, mais cela empêche des envois déjà décidés : l'empreinte d'ancrage envoyée aux fondateurs (D4, D13), le code à usage unique d'un signataire externe et la copie du PDF signé avec son certificat (D8, D15). Chaque mail est donc désormais un **modèle typé** (`jini.mail.templates`). Ses variables ont un **type au format strict, validé à la construction** (`jini.mail.variables`) :
- empreinte : 64 caractères hexadécimaux ;
- code : 6 chiffres ;
- code de vérification : `XXXX-XXXX-XXXX-XXXX` ;
- chemin : interne à Jini ;
- horodatage : en UTC ;
- pièce jointe : PDF vérifié sur son contenu, taille bornée, nom régénéré ;
- et les listes fermées (`StrEnum`).

Le modèle revérifie à l'exécution le type de chaque variable, et l'interface d'envoi n'accepte **qu'un modèle** : aucun chemin du code ne transporte de texte libre. Une variable mal formée est refusée avant tout envoi, ce que des tests prouvent pour chaque type (complète D26, SPEC §4.10).

**Conséquences** :
- Ajouter un mail, c'est ajouter un modèle et ses tests de refus, revus en PR.
- Les pièces jointes seront construites à partir du stockage de fichiers (ticket « Fichiers ») ; elles sont revérifiées au moment d'être jointes.
- Les modèles du lot 7 (code de signature, copie signée) existent dès maintenant pour figer leur format ; ils ne sont pas encore utilisés.
