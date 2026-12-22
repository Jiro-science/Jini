# Audit de sécurité avant la première mise en service (22 décembre 2026)

Audit par un agent distinct, sans le contexte de développement (SPEC §10.6, ADR-0004). Code audité : `origin/main` au commit `ece8789` (fusion de la PR #178, réinitialisation des facteurs). Référence : OWASP ASVS niveau 2, Top 10, API Security Top 10.

Méthode : lecture du code (routes, `policies`, migrations, configuration Zitadel, Caddy, Compose), plus des essais ciblés sur la base de test jetable (127.0.0.1:55433). Les fichiers d'essai sont restés hors du dépôt. Aucun `.env` réel n'a été lu, aucune cible hors de la machine n'a été touchée. Le dépôt n'a pas été modifié.

Bilan : **0 critique, 4 élevées, 3 moyennes, 7 faibles**.

---

## Élevée

### E1. Sans passkey, un rôle sensible garde ses droits de rôle dans le coffre-fort, les objectifs et le patrimoine

- **Où** : `backend/src/jini/vault/routes.py:58-78` (`_viewer`), `backend/src/jini/objectives/routes.py:58` (`_viewer`), `backend/src/jini/assets/routes.py:205-212` (`_visible_rows`), et à la source `backend/src/jini/identity/permissions.py:156-170` et `:482-490`.
- **Le problème** : D25 et ADR-0050 disent qu'un rôle sensible connecté sans passkey (mot de passe et TOTP) ne garde que ses droits de base. `requires()` applique bien cette règle, mais seulement aux permissions qui ne sont pas « de base ». Or `vault.use`, `objectives.use` et `assets.use` sont des permissions de base, et ces modules calculent ensuite qui voit quoi avec `roles_of()`, c'est-à-dire avec les rôles bruts et non avec les permissions effectives. Les modules capital, dividendes, prêts, rapport mensuel et paie, eux, passent bien par `effective_permissions()`.
- **Vérifié par un essai** (base de test, comptes d'essai désactivés) : un fondateur connecté par mot de passe et TOTP n'a que les 11 permissions de base dans `/api/me`. Pourtant, `GET /api/vault` lui renvoie un « contrat de bail » réservé au Président et à la finance (les fondateurs voient tout le coffre). Dans la même situation, le Président dépose un document au coffre avec `POST /api/vault` (201).
- **Scénario** : un attaquant obtient le mot de passe et un code TOTP d'un fondateur, par hameçonnage en temps réel (justement ce que la passkey empêche). Il lit les statuts, le pacte, les contrats, les documents « fondateurs » et les objectifs confidentiels. Avec un compte de Président ou de finance, il ajoute ou remplace des documents du coffre et déclare des biens (ce qui crée une dépense).
- **Correction** : centraliser la règle. Par exemple, une fonction `effective_roles(db, session, at)` qui renvoie des rôles vides (fonctions et qualités) tant que `passkey_missing` ou `second_passkey_missing` est vrai. Les `_viewer` et `_visible_rows` de ces trois modules l'utiliseraient, ainsi que tout calcul de périmètre fondé sur les rôles. Il faudrait aussi interdire `roles_of()` dans les routes (règle Semgrep ou test d'architecture).
- **Test permanent** : un tableau de cas « rôle sensible × amr mot de passe et TOTP » sur `/api/vault`, `/api/objectives` et `/api/assets` (lecture et ajout). Le résultat attendu est le même que pour un employé sans rôle, avec ajout refusé. Plus un test qui échoue si une route importe `roles_of` sans passer par la règle effective.

### E2. La masse salariale laisse retrouver des salaires individuels

- **Où** : `backend/src/jini/policies/payroll.py:89` (`MASS_MINIMUM = 2`) et `:110-140`, `backend/src/jini/payroll/routes.py:373-399` (`GET /api/payroll/mass?period=`).
- **Le problème** : SPEC §3.3 et RG-25 disent que les salaires ne sont jamais nominatifs, parce que « dans une petite équipe, un poste correspond à une personne identifiable ». Deux fuites existent :
  1. **Groupe de deux personnes** : un pôle de 2 personnes est montré en détail. Un fondateur qui a lui-même un contrat dans ce pôle soustrait son salaire et obtient celui de son collègue.
  2. **Différence d'un mois à l'autre** : la route accepte n'importe quel mois. Quand une seule personne arrive ou part (ce que l'annuaire montre), la différence du total, ou du pôle, entre deux mois donne exactement son salaire. Vérifié sur la règle : 2 180 000 en février, 2 830 000 en mars après une embauche, soit une différence de 650 000, qui est le salaire de la personne embauchée.
- **Scénario** : l'associé extérieur ou un fondateur (qui ont `payroll.mass_read`) compare deux mois consécutifs autour d'une embauche connue et obtient le salaire de la nouvelle personne.
- **Correction** : un minimum d'au moins 3 personnes par groupe montré (réglable, jamais en dessous de 3). Ne pas montrer un mois dont l'effectif diffère d'une seule personne du mois précédent, ou montrer seulement des montants arrondis ou par tranches. À trancher avec le porteur, qui veut aussi ouvrir la masse totale aux employés : la fuite par différence vaudrait alors pour tout le personnel.
- **Test permanent** : des tableaux de cas sur `payroll_mass` (pôle de 2 non détaillé, pôle de 3 détaillé), et un test de route : deux mois qui diffèrent d'une seule personne ne permettent pas de retrouver un salaire.

### E3. Après une réinitialisation des facteurs, l'ancien mot de passe reste valable : celui qui le connaît enregistre le premier facteur

- **Où** : `backend/src/jini/identity/zitadel_accounts.py:142-176` (`remove_factors` laisse le mot de passe ; `recovery_code` ne l'invalide pas), `backend/src/jini/factor_resets/routes.py:438-460`, et `backend/src/jini/identity/zitadel_config.py:40-55` (`forceMfa: True`, `allowUsernamePassword: True`).
- **Le problème** : l'exécution retire toutes les passkeys, U2F et OTP, mais garde le mot de passe (choix prudent n°3 de l'ADR-0052). Le code envoyé par mail permet d'en choisir un nouveau, mais l'ancien continue de fonctionner. Avec `forceMfa`, Zitadel demande à la prochaine connexion par mot de passe d'enregistrer un facteur, et c'est la première personne qui se connecte qui l'enregistre. Elle peut ensuite ajouter une passkey (`/ui/v2/login/passkey/set`) et obtenir tous les droits du rôle sensible.
- **Scénario** : le téléphone d'un fondateur est volé avec le mot de passe enregistré dans le navigateur (le cas typique qui déclenche une réinitialisation). Deux fondateurs confirment son identité et l'administrateur technique exécute. Le voleur se connecte avec l'ancien mot de passe avant le vrai titulaire, enregistre son TOTP puis sa passkey : il a pris le compte, avec une trace qui a l'air légitime.
- **Correction** : à l'exécution, rendre l'ancien mot de passe inutilisable. Par exemple, poser un mot de passe aléatoire jamais transmis (`POST /v2/users/{id}/password` avec un secret jeté) avant d'émettre le code de récupération, ou supprimer le mot de passe. Il faut vérifier sur Zitadel 4 que l'ancien mot de passe est bien refusé. Mieux encore : remettre le code en main propre (face à face ou visio) plutôt que par mail, puisque la boîte mail peut être sur l'appareil perdu. À soumettre au porteur (ADR-0052 attend sa réponse).
- **Test permanent** : un test du client Zitadel (faux transport) : l'exécution invalide le mot de passe avant d'émettre le code. Plus un test d'intégration sur la pile locale : après exécution, une connexion avec l'ancien mot de passe est refusée.

### E4. Le Président s'attribue seul une qualité ou une fonction, avec effet immédiat

- **Où** : `backend/src/jini/policies/decisions.py:127-147` (`may_record`, `confirmation_required`), `backend/src/jini/decisions/routes.py:512-580` (aucun contrôle sur le bénéficiaire).
- **Le problème** : une décision inscrite par le Président prend effet tout de suite (§5.4). Ni la règle ni la route ne refusent une décision dont le bénéficiaire est l'auteur lui-même. Vérifié sur la règle : le Président qui s'attribue la qualité « fondateur » ou se nomme « finance » obtient `may_record = allow` et `confirmation_required = False`. Les fondateurs ne reçoivent aucune alerte (seules les décisions bloquées les alertent).
- **Scénario** : un Président s'inscrit « fondateur » avec un faux procès-verbal. Il voit aussitôt les documents et objectifs réservés aux fondateurs, exporte le registre du capital, s'oppose aux mouvements, et compte comme l'un des « deux fondateurs non concernés » qui confirment une réinitialisation des facteurs (E3) ou une nomination à la présidence. Cela contredit §5.1.1 (« personne ne valide sa propre opération ») et ruine l'objectif que deux personnes soient toujours nécessaires.
- **Correction** : une décision dont l'auteur est l'un des bénéficiaires exige toujours la confirmation d'une autre personne éligible (un fondateur pour une qualité, sinon le Président ou un fondateur), jamais un effet immédiat. Toute attribution de la qualité « fondateur » devrait aussi alerter tous les fondateurs. Point à faire valider par le porteur (§5.4).
- **Test permanent** : un tableau de cas dans `test_policies_decisions.py` (auteur bénéficiaire, pour chaque fonction ou qualité : confirmation exigée, auteur exclu des confirmateurs), plus un test de route `POST /api/decisions` qui vérifie que rien ne prend effet sans confirmation.

---

## Moyenne

### M1. Des jetons porteurs dans le chemin des URL, écrits dans le journal d'accès

- **Où** : `backend/src/jini/http/request.py:64-72` (`"path": scope["path"]`, non masqué ; `redact()` ne s'applique qu'au message), et les routes `GET/POST /api/sign/{token}…` (`signatures/routes.py:877-1033`), `GET/POST /api/signup/{token}` (`people/signup_routes.py:220-260`), `/api/verify/{code}`, et `/api/*/download/{token}`.
- **Le problème** : `log_config.py:33-34` pose la règle « ne jamais mettre de jeton dans le CHEMIN d'une URL ». Plusieurs routes publiques l'enfreignent. Le jeton d'un signataire externe reste valable jusqu'à la fin de la demande, et le lien d'inscription pendant plusieurs jours.
- **Scénario** : une personne qui lit les journaux (exploitant, administrateur technique, outil de collecte) récupère un jeton de signataire externe. Elle lit le contrat confidentiel (`/api/sign/{token}/document`) et déclenche l'envoi de codes au signataire. Avec un lien d'inscription, elle crée un compte en attente sous une identité inventée.
- **Correction** : masquer les segments de jeton dans `path` avant de journaliser (motif par route : `/api/sign/<masqué>`). À terme, passer ces jetons dans un en-tête ou dans le corps (le frontend lit `/signer/{token}` puis appelle l'API avec un en-tête).
- **Test permanent** : un test du journal : un appel à `/api/sign/<jeton>`, `/api/signup/<jeton>` et `/api/files/download/<jeton>` ne laisse jamais le jeton dans la sortie de `jini.access`.

### M2. L'environnement vaut « local » par défaut : les garde-fous de serveur sont désactivés si la variable manque

- **Où** : `backend/src/jini/config.py:16` (`environment = "local"`), `compose.yaml:35`, `:187` et suivantes (`${JINI_ENVIRONMENT:-local}`), `deploy/deploy.sh` (ne vérifie pas la variable).
- **Le problème** : tous les garde-fous de serveur reposent sur `environment in ("staging", "production")` : comptes d'essai sans passkey (`passkeys_waived`), compte et jeu de démonstration, émetteur OIDC et `APP_URL` en https, SMTP et stockage obligatoires. Un `.env` de serveur sans `JINI_ENVIRONMENT` (copié de `.env.example`, qui contient en plus `JINI_LOCAL_TEST_ACCOUNTS=true`) fait tourner la production en mode local, sans aucune erreur.
- **Scénario** : à la mise en service, l'exploitant part de `.env.example` et oublie la ligne `JINI_ENVIRONMENT`. Les rôles sensibles n'ont plus besoin de passkey, et `demo-seed` crée des comptes connus dans la base réelle.
- **Correction** : pas de valeur par défaut (refus de démarrer si la variable manque), ou la valeur par défaut `production`. `deploy.sh` doit vérifier que `JINI_ENVIRONMENT` vaut bien la cible et que `JINI_LOCAL_TEST_ACCOUNTS` est absent ou à `false`.
- **Test permanent** : un test de configuration : `Settings()` sans `JINI_ENVIRONMENT` refuse de démarrer (ou vaut `production`), et le script de déploiement refuse un `.env` incohérent.

### M3. Cinq essais de mot de passe suffisent à verrouiller un compte : déni de service ciblé

- **Où** : `backend/src/jini/identity/zitadel_config.py:60` (`maxPasswordAttempts: 5`), identifiant de connexion = adresse mail (`zitadel_accounts.py`, `"username": email`).
- **Scénario** : n'importe qui, sur internet, tape cinq mots de passe faux sur la page de connexion pour l'adresse du Président et des fondateurs. Leurs comptes sont verrouillés jusqu'à un déblocage manuel dans la console Zitadel. Les validations du capital, les décisions et les réinitialisations sont alors bloquées.
- **Correction** : limitation de débit par adresse IP et par identifiant devant `auth.<domaine>` (règle Cloudflare sur `/ui/v2/login`), verrouillage temporaire plutôt que définitif si Zitadel le permet, et procédure de déblocage documentée.
- **Test permanent** : un test de configuration qui fige la politique choisie (`test_zitadel_login_policy.py`), plus une vérification de la règle de débit en staging.

---

## Faible

### F1. `GET /api/signatures/download/{jeton}` sert n'importe quel lien de fichier, sans revérifier le périmètre

- **Où** : `backend/src/jini/signatures/routes.py:741-780`.
- **Le problème** : contrairement aux autres routes de téléchargement, celle-ci ne vérifie pas que le fichier appartient à une demande de signature dont la personne est participante. Elle accepte un lien émis par n'importe quel module (dépenses, patrimoine, capital), annonce toujours `application/pdf` et n'est pas auditée avec la confidentialité du fichier. Le gain d'un attaquant est réduit : il garde l'accès pendant la durée du lien après un retrait de droit, et le type affiché est faux.
- **Correction** : revérifier `_participant` d'après `link.file_id` (fichier d'origine ou scellé), ou passer par `serve()`.
- **Test** : un lien émis par `/api/expenses/.../link` puis présenté à `/api/signatures/download/` donne 404.

### F2. Deux exécutions simultanées d'une même réinitialisation

- **Où** : `backend/src/jini/factor_resets/routes.py:438-470`. Le verrou est relâché au premier `commit` (après la fermeture des sessions), pendant qu'une seconde requête peut passer `may_execute`.
- **Effet** : deux appels à Zitadel, deux mails de récupération (deux codes valables), puis une erreur 500 sur la clé de `factor_reset_executions`.
- **Correction** : écrire une ligne « exécution commencée » dans la même transaction que la fermeture des sessions, ou garder le verrou jusqu'au bout.
- **Test** : deux exécutions simultanées donnent un seul appel à Zitadel et une seule réponse 200.

### F3. L'administrateur technique crée seul des employés actifs (employé fantôme)

- **Où** : `backend/src/jini/people/signup_routes.py:302-345`. Pas d'authentification récente, ni de confirmation, ni d'avis au Président.
- **Scénario** : il crée un compte d'employé sur sa propre seconde adresse, qui peut alors saisir des notes de frais et déclarer son moyen de remboursement. Le circuit des dépenses reste un frein, mais le compte voit les partenaires du pôle, les biens, etc. C'est conforme à §3.4 (pas de double validation), mais il manque une trace visible.
- **Correction** : `recent_auth=True`, et un avis au Président à chaque inscription (« demande du Président » tracée).
- **Test** : l'inscription envoie un avis au Président ; elle est refusée sans authentification récente.

### F4. L'administrateur technique et l'associé extérieur atteignent des modules métier par les permissions de base

- **Où** : `backend/src/jini/identity/permissions.py:156-170` (`vault.use`, `objectives.use`, `assets.use`, `signatures.use` pour toute session).
- **Effet** : l'administrateur technique voit les documents du coffre ouverts à « tous » et les objectifs « visibles », alors que SPEC §3.2 dit « aucun accès automatique aux données métier ».
- **Correction** : exclure `tech_admin` du public « all » et des objectifs dans les règles, ou retirer ces permissions de la base pour ce rôle.
- **Test** : un tableau de cas : l'administrateur technique ne voit aucun document ni objectif.

### F5. La conversion en PDF par LibreOffice (Gotenberg) peut incorporer des fichiers du conteneur

- **Où** : `backend/src/jini/signatures/convert.py:39-60`, `compose.yaml:80-95`.
- **Effet** : un DOCX piégé (lien vers une ressource externe ou un fichier local) peut faire inclure dans le PDF un fichier du conteneur Gotenberg, ou appeler `http://api:8000` (même réseau `convert`). L'isolation réseau limite l'effet : réseau `internal`, sans internet, sans base ni stockage.
- **Correction** : enlever l'API du réseau joignable par Gotenberg (conteneur relais) ou désactiver les liens externes de LibreOffice ; conteneur en lecture seule.
- **Test** : un DOCX avec une image liée à `file:///etc/hostname` donne un PDF sans ce contenu.

### F6. La finance lit le RIB de n'importe quel employé, sur n'importe quelle note de frais

- **Où** : `backend/src/jini/expenses/payout.py:198-240`. Aucun contrôle du statut (refusée, déjà payée, ancienne).
- **Correction** : n'ouvrir le RIB que pour une note de frais approuvée et pas encore payée (minimisation, loi 001/2011).
- **Test** : RIB refusé pour une note refusée ou déjà payée.

### F7. Les actions de paie n'exigent pas d'authentification récente

- **Où** : `backend/src/jini/payroll/routes.py:73` (`ManagerWrite` sans `recent_auth`). Concerne les contrats et salaires, l'export du classeur de paie complet et le dépôt des fiches.
- **Correction** : `recent_auth=True` au moins pour l'export du classeur et la modification d'un contrat (données parmi les plus sensibles de Jini).
- **Test** : export et contrat refusés avec `reauthentication_required` après le délai.

---

## Ce qui a été vérifié et tient

- **Refus par défaut** : `check_routes` empêche le démarrage si une route n'a pas de permission déclarée ou de schéma de réponse explicite. Toutes les routes modifiantes exigent le jeton CSRF (relevé complet), et le contrôle d'origine refuse les requêtes venues d'un autre site.
- **Sessions** : cookie `__Host-`, `Secure`, `HttpOnly`, `SameSite=Lax`. Seule l'empreinte SHA-256 du jeton est en base. Expiration après inactivité et en durée absolue, compte désactivé mis à la porte, nouveau jeton à chaque connexion.
- **OIDC** : PKCE S256, `state` lié au navigateur par un cookie, `nonce`, demande à usage unique, vérification de `iss`, `aud`, `exp`, `iat` et des algorithmes, `prompt=login`, émetteur de la découverte contrôlé.
- **Authentification récente** : `mfa` dans `amr` et `auth_time` de moins de 5 minutes, pour les validations de capital, de dividendes et de statuts, les décisions, les réglages, les circuits, l'export du registre, la signature, le moyen de remboursement, le départ et la réinitialisation.
- **Périmètre (IDOR)** : dépenses (auteur, pôle dirigé, ou tout), justificatifs (fichier de l'auteur seulement, vérifié à l'ajout, au lien et au téléchargement), fiches de paie (la sienne, ou celles du Président et de la finance selon les droits effectifs), capital (`effective_permissions` partout), budgets, engagements, partenaires, patrimoine et coffre (règles `policies`), prêts et dividendes (ses lignes seulement).
- **Réponses filtrées** : annuaire minimal (nom, fonctions, photo), associé extérieur sans auteur ni RIB pour les grosses dépenses, rapport mensuel sans détail par pôle pour lui, RIB réservé à la finance (et jamais pour soi), salaires absents des vues partagées (hors E2).
- **Droits réglables** : l'administrateur technique ne reçoit jamais de droit, les droits de base ne se retirent pas, le RIB et les salaires restent bornés, et les décisions sur les droits sont confirmées par un fondateur.
- **Ajout seul et chaînage** : `REVOKE UPDATE, DELETE, TRUNCATE` sur toutes les tables d'événements, de validations, de signatures, de paie, de décisions et de réinitialisations, et pas de DELETE par défaut pour `jini_app`. Le journal d'audit est sérialisé par `pg_advisory_xact_lock` par chaîne. Confirmations de décision uniques en base. Verrous sur les dépenses, le capital, les dividendes, les statuts, les biens, les prêts et les engagements.
- **Réinitialisation des facteurs** : l'administrateur technique ouvre et exécute, ne confirme jamais et n'agit jamais pour lui-même. Deux fondateurs non concernés confirment pour un rôle sensible, et la demande est bloquée s'il n'y a personne d'éligible. La personne concernée ne voit pas la demande, qui expire en 24 heures. Les sessions sont fermées avant Zitadel, la disparition des facteurs est revérifiée, et tout est journalisé et ancré (hors E3 et F2).
- **Fichiers** : liste blanche selon le contenu réel (octets de signature), cohérence avec l'extension, macros refusées, index ZIP borné, taille lue sans faire confiance à `Content-Length` (20 Mo, et 25 Mo dans Caddy), nom régénéré, empreinte revérifiée, lien à usage unique lié à la personne, téléchargement audité, CSP `default-src 'none'` sur les réponses de l'API.
- **Signature externe** : jeton de 256 bits, code à 6 chiffres lié au signataire, essais comptés et enregistrés même en cas d'échec, débit limité, code de vérification public de 80 bits.
- **Comptes de démonstration et d'essai** : refusés par le code hors `local`/`ci` et interdits par le validateur de `Settings` en staging et production (sous réserve de M2), profils Compose « jamais-sur-serveur ».
- **Infrastructure** : seul Caddy publie un port, et seulement sur 127.0.0.1. Réseaux `data`, `auth` et `convert` internes. API d'administration de Caddy coupée, `X-Forwarded-For` réécrit par Caddy, `CF-Connecting-IP` cru seulement depuis une adresse privée. En-têtes de sécurité stricts, CORS fermé, documentation de l'API désactivée par défaut.
- **Journaux et erreurs** : erreurs 500 génériques avec un identifiant, 422 sans recopier la saisie, masquage des jetons dans les messages, pas d'IP dans le journal d'accès (hors M1). Les mails ne se composent qu'avec des modèles typés et sans texte libre.
- **Exports** : textes forcés en chaîne (pas de formule) dans le registre et la paie, export du registre chiffré et réservé aux fondateurs.

## Hors périmètre ou non vérifié

- La branche `test/render-demo` (connexion par mot de passe seul, passkey non exigée) n'a pas été auditée. Elle ne doit jamais rejoindre `main` ni servir de base à un serveur réel.
- Le frontend (XSS, stockage local) a été vu seulement à travers la CSP de Caddy. Zitadel lui-même et ses images n'ont pas été audités. Aucun test d'intrusion n'a été fait sur une pile lancée (consigne : pas de pile Docker).

---

## Suites données (PR `security/audit-2026-12-22`)

| Faille | Suite | Test permanent |
|---|---|---|
| E1 | Corrigée : `session_roles()` (rôles vides tant qu'un rôle sensible n'a pas sa passkey) calcule le périmètre du coffre-fort, des objectifs et du patrimoine. | `tests/db/test_passkey_scope.py` (coffre lu et ajout refusé sans passkey ; garde-fou : `_viewer` et `_actor` n'appellent jamais `roles_of`) |
| E2 | Risque accepté par le porteur (22/12/2026, PR #179) : le total et chaque pôle, même d'une personne, sont montrés ; en contrepartie, la masse salariale est réservée à la direction (Président, directeur général), à la finance et aux fondateurs, plus à l'associé extérieur. | `test_policies_role_rights.py`, `test_policies_payroll.py`, `tests/db/test_payroll.py` |
| E3 | Corrigée (porteur : rendre l'ancien mot de passe inutilisable) : `lock_password` pose un secret aléatoire jeté avant le code de récupération. **Vérifié sur Zitadel 4 de la pile locale** (22/12/2026, compte d'essai jetable) : l'ancien mot de passe, accepté avant, est refusé après (`COMMAND-3M0fs`) ; le compte de service a le droit de le changer ; le code de récupération est émis ensuite. | `test_factor_reset_zitadel.py`, `tests/db/test_factor_resets.py` (ordre des appels) |
| E4 | Corrigée selon le porteur (« seulement prévenir ») : effet inchangé, mail à tous les fondateurs quand l'auteur se nomme lui-même ou qu'un rôle sensible change. SPEC §5.4 complétée. | `test_policies_decisions.py`, `tests/db/test_decision_alerts.py` |
| M1 | Corrigée : `loggable_path()` masque les jetons de `/api/sign/`, `/api/signup/`, `/api/verify/` et `/download/` dans `jini.access`. Caddy n'écrit pas de journal d'accès. | `test_http_security.py` |
| M2 | Corrigée : `deploy.sh` impose `JINI_ENVIRONMENT` = la cible et refuse un `.env` contradictoire ou avec `JINI_LOCAL_TEST_ACCOUNTS`. | Essai du script (refus vérifiés à la main) ; à couvrir au staging (#26) |
| M3 | Corrigée selon le porteur : plus de verrouillage sur les mots de passe (`maxPasswordAttempts: 0`), codes de second facteur toujours limités à 5 ; règle de débit Cloudflare documentée (`deploy/README.md`), à poser et vérifier au staging. | `test_zitadel_login_policy.py` |
| F1 | Corrigée : le téléchargement de la signature revérifie que la personne est partie à la demande du fichier. | `test_signatures.py` |
| F2 | Corrigée : verrou tenu jusqu'au bout, second déblocage dans les 5 minutes refusé. | `tests/db/test_factor_resets.py` |
| F3 | Corrigée : authentification récente, et mail au Président à chaque inscription. | `tests/db/test_signup.py` |
| F4 | Corrigée : l'administrateur technique ne voit au coffre-fort que ce qu'il a ajouté ou ce qui le concerne, et seulement ses propres objectifs. | `test_policies_vault.py`, `test_policies_objectives.py` |
| F5 | Non reproduite avec LibreOffice 26.8.3 (Gotenberg 8.40.0), même réglé pour accepter les liens : images liées, INCLUDETEXT et INCLUDEPICTURE, vers un fichier ou une adresse. Durcie quand même (#180) : toute adresse sortante refusée par Gotenberg, conteneur en lecture seule. L'API reste sur le même réseau. | `deploy/conversion-test.py`, joué en CI sur la pile |
| F6 | Corrigée : le RIB ne s'ouvre que pour une note de frais que la finance peut payer maintenant. | `tests/db/test_expenses.py` |
| F7 | Corrigée : authentification récente pour un contrat, l'export du classeur et l'import des fiches. | `tests/db/test_payroll.py` |
