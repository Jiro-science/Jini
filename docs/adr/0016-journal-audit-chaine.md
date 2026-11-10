# Journal d'audit chaîné : contenu restreint, contexte hors chaîne, verrou par chaîne

Ticket #13 : mise en œuvre du journal d'audit chaîné (complète D4, D11, D42, D48 et ADR-0010).

- **Une table en ajout seul, plusieurs chaînes** : `audit_events` porte une colonne `chain`. La chaîne `audit` sert au journal ; les futures chaînes (capital, validations, signatures) utiliseront le même mécanisme. Le rôle applicatif n'a que SELECT et INSERT : ni UPDATE, ni DELETE, ni TRUNCATE.
- **Empreinte** : SHA-256 de la forme canonique de l'entrée (JSON trié et compact, UTF-8, dates en UTC à la microseconde), qui inclut l'empreinte de l'entrée précédente. La première entrée part de 32 octets nuls. Seule la bibliothèque standard sert (`jini.integrity.hashing`). La forme canonique ne dépend pas de la base : elle se recalcule à partir d'une sauvegarde (#14).
- **Sérialisation par chaîne** : verrou de transaction PostgreSQL (`pg_advisory_xact_lock`) propre à chaque chaîne, pris avant de lire le dernier maillon. Deux écritures simultanées ne peuvent pas produire deux suites du même maillon. La contrainte d'unicité `(chain, sequence)` reste en filet.
- **Que des identifiants dans la chaîne (D48)** : qui, quoi et sur quelle ressource sont des UUID et des codes (`session.opened`, `session`). Les états « avant » et « après » n'acceptent que :
  - des clés en snake_case ;
  - des valeurs scalaires sûres : UUID, nombre, booléen, date avec fuseau, ou code en minuscules.

  Un nom, une adresse mail, un RIB, un texte libre ou une structure imbriquée sont **refusés avant l'écriture**. Seul le « pourquoi » est un texte libre (D48), limité à 500 caractères.
- **Adresse IP et appareil hors de la chaîne** : table `audit_event_contexts`, reliée par l'UUID de l'événement. Leur purge à 12 mois (ADR-0010, #49) ne casse pas la chaîne.
- **Vérification** : `python -m jini.audit.verify` recalcule chaque chaîne (numéros consécutifs, empreinte précédente, empreinte de chaque entrée) et sort avec le code 1 à la première entrée cassée.

**Conséquences** :
- La vérification détecte une modification, une suppression ou une insertion directe en base. Une réécriture complète et cohérente de la chaîne n'est détectable qu'avec l'**ancrage hors du serveur** (#14) : c'est sa raison d'être.
- Premières actions tracées (événements de sécurité) : ouverture de session (avec IP et appareil), déconnexion, révocation d'une session d'un compte désactivé. Chaque nouvelle action sensible s'inscrit au journal dans la PR qui la crée.
