# Simplifier Jini au quotidien, sans baisser la sécurité

Décision du porteur, 24 décembre 2026 : « rendons ça solide ». But : un outil **simple, clair et transparent**, qui fonctionne comme une vraie entreprise, sans dérive, et qui ne soit pas pénible pour le Président et la finance.

**À commencer seulement après la fusion des PR du ticket #242** (messagerie façon WhatsApp), à partir de `main` à jour.

## 0. Mode de travail : autonomie complète

- Le porteur est absent. **Aucune question en cours de route.** Pour tout point ambigu : choix le plus prudent, noté dans la PR (« Choix pris sans le porteur ») et dans #83.
- **Une seule PR**, branche `feat/simplification`, en brouillon, vérifiée en local, puis prête ; **fusionnée par toi** quand « Passage complet » est vert (ADR-0005). Captures (clair, sombre, ordinateur, téléphone) dans la description. Démo Render mise à jour après la fusion.
- **Garde-fous qui priment** : `CLAUDE.md`. Si un point d'ici entre en conflit avec une règle de sécurité ou une règle métier existante, appliquer la règle existante, ne pas faire ce point, et le noter pour le porteur.
- **SPEC et ADR** : le porteur a validé ces changements ; mets à jour la SPEC (§3, §5, §7.2, §10 selon les points) et écris **un ADR** « Simplification du quotidien » qui les regroupe, avec le pourquoi.
- Analyse des menaces, tests de permissions et de périmètre, guide utilisateur, registre des traitements si besoin. À inclure dans le **prochain contrôle de sécurité**.
- Rapport final dans #83, en français simple, avec les éventuelles questions, toutes ensemble.

## Ce qui ne change pas (ne pas y toucher)

- Personne ne valide sa propre opération ; personne d'éligible = blocage et alerte, jamais de validation automatique.
- Rien ne s'efface ; journal chaîné et ancrages inchangés.
- Passkey obligatoire pour les rôles sensibles ; l'authentification reste chez Zitadel (Jini ne fabrique ni jeton ni vérification WebAuthn lui-même).
- Le circuit du capital (§5.2), les paramètres statutaires (§5.5), le délai d'opposition.
- L'administrateur technique n'a **aucun** accès à l'argent, au capital, à la paie, aux salaires, aux RIB, aux décisions, ni aux conversations dont il n'est pas membre (D33, RG-24).
- Le déblocage d'un compte qui a perdu ses facteurs reste au Président ou à un fondateur, après vérification d'identité (ADR-0052).

## 1. Reconnexion en un geste, moins souvent

**Aujourd'hui** : `reauthentication_minutes` = 5 (`config.py`), `session_idle_minutes` = 30, `session_max_hours` = 12. Une action sensible au-delà de 5 minutes ouvre `components/Reconnect.tsx`, qui envoie vers Zitadel dans un autre onglet : il faut refaire l'action ensuite.

**À faire** :
- **Nouvelles valeurs par défaut** (le porteur remplace celles du 9 novembre 2026) :
  - `reauthentication_minutes` : **15** ;
  - `session_idle_minutes` : **120** pour les rôles sensibles (fondateur, Président, finance, administrateur technique), **480** pour les autres ;
  - `session_max_hours` : **12** (inchangé : une journée de travail).
  - Si la configuration actuelle ne permet pas une valeur par type de rôle, ajouter un second réglage d'inactivité pour les rôles sensibles (variable d'environnement documentée dans `.env.example`, sans valeur secrète).
- **Reconnexion sans perdre son action** : quand une action sensible demande une reconnexion,
  - ouvrir la reconnexion Zitadel **dans une petite fenêtre** (ou une redirection qui revient au même endroit, selon ce que permet Zitadel et l'appli installée), avec `prompt`/`max_age` comme aujourd'hui ;
  - la page de Zitadel **propose la passkey en premier** (ADR-0014) : un geste, doigt ou visage ;
  - au retour, **l'action est relancée automatiquement** (même formulaire, même saisie), sans que la personne refasse quoi que ce soit. Si la relance échoue, la saisie reste et un message clair s'affiche.
  - texte de la fenêtre : « Confirmez que c'est bien vous » plutôt que « Reconnectez-vous pour continuer », avec une phrase : « Un geste suffit avec votre passkey. »
- **Prévenir avant la fin de session** : 2 minutes avant la fin pour inactivité, une petite bannière « Votre session va se fermer. Rester connecté » ; un clic prolonge (dans la limite de `session_max_hours`).

**Tests** : action sensible après 16 minutes → reconnexion demandée, puis action relancée et enregistrée une seule fois (pas de double envoi) ; à 14 minutes, pas de reconnexion ; inactivité différente selon le rôle ; bannière avant la fin.

## 2. Valider plus vite

**À faire** :
- **Valider une dépense depuis « À faire pour moi » et depuis la cloche** : la tâche montre un résumé (qui, quoi, combien, pôle, justificatif visible d'un toucher) et deux boutons **« Valider »** et **« Refuser »** directement sur la ligne. « Refuser » ouvre le motif obligatoire (RG-11). Un clic sur la ligne ouvre le détail complet comme aujourd'hui.
- **Pour tout le reste** (capital, décisions, paramètres, paie, signatures, prêts, dividendes) : **pas de bouton sur la ligne**, seulement « Ouvrir », parce qu'il faut lire les justificatifs et le détail avant de décider. Ces validations gardent leur écran actuel et leur reconnexion récente (RG-22).
- **Validation groupée des dépenses** : dans la liste « À valider » des dépenses, cases à cocher et bouton **« Valider la sélection (n) »**.
  - réservée aux dépenses **sous le seuil de double validation** (`expense_double_validation_xaf`) ; les autres se valident une par une ;
  - **jamais** pour le capital, les décisions, les paramètres, la paie, les signatures ;
  - chaque dépense passe **individuellement** par `policies` (éligibilité, pas sa propre dépense, périmètre) et produit **son propre événement** d'audit ; celles refusées par la règle sont listées avec la raison, les autres sont validées ;
  - un récapitulatif avant de confirmer : nombre, total, liste.
- **Pas de validation par mail** : un mail peut contenir le lien vers la tâche (ADR-0008, chemin interne), mais jamais un bouton qui valide sans ouvrir Jini.

**Tests** : boutons sur la ligne pour les dépenses, seulement « Ouvrir » pour les autres familles ; validation groupée mêlant une dépense valide, une dépense de l'utilisateur lui-même et une au-dessus du seuil (seule la première passe, les deux autres sont listées) ; un événement d'audit par dépense ; refus sans motif impossible.

## 3. Administrateur technique élargi

**Principe** : il décharge le Président de tout ce qui est technique, **sans aucun pouvoir sur le métier**.

**Il peut désormais** :
- **inscrire directement un employé sans pouvoir** (sans demande préalable du Président), le rattacher à un pôle, renvoyer une invitation non encore utilisée. Le **départ** d'un collaborateur ne change pas (SPEC §3.5 : réattribution des biens, validations et actions avant la fermeture du compte) ;
- **gérer les équipes communes de la messagerie** (celles créées à la main) : créer, renommer, archiver, gérer les membres et les propriétaires, **sans lire leurs messages** et **sans pouvoir s'y ajouter lui-même** (s'il veut lire, un propriétaire l'ajoute). Il ne touche **pas** aux équipes automatiques (leurs règles restent à la direction et au responsable du pôle, ADR-0056), ni aux équipes de pôle, ni à « Toute l'entreprise » ;
- **modifier les réglages techniques** : par défaut seulement `file_max_mb` (taille maximale des fichiers) et `signup_link_days` (durée d'un lien d'inscription). Tous les autres réglages restent au Président. Si tu penses qu'un autre réglage est purement technique, **propose-le dans le rapport sans l'implémenter** ;
- **aider les utilisateurs** : voir l'état technique d'un compte (dernière connexion, nombre de passkeys enregistrées, invitation en attente), sans aucune donnée métier.

**Il ne peut toujours pas** : choisir ou changer la règle d'une équipe automatique ; exclure quelqu'un d'une équipe automatique ; inscrire un rôle sensible ou donner une fonction, une qualité ou un droit (cela vient des décisions, ADR-0017) ; débloquer un compte qui a perdu ses facteurs (ADR-0052) ; voir l'argent, le capital, la paie, les salaires, les RIB, les décisions, les documents métier ; lire une conversation dont il n'est pas membre ; modifier le journal d'audit.

**Garde-fous** : passkey obligatoire (inchangé) ; chaque action est **tracée au journal d'audit** ; les **fondateurs et le Président sont prévenus** (mail typé, sans donnée personnelle superflue) quand il inscrit ou désactive un compte, ou change un réglage technique.

**Où** : `identity/permissions.py` (`Function.TECH_ADMIN`, aujourd'hui `EMPLOYEES_REGISTER` et `MESSAGING_USE`), `messaging/ownership`, `policies/settings.py` (marquer quels réglages sont techniques), SPEC §3 (matrice) et §6.L.

**Tests** : un test de refus par interdit listé ci-dessus (dont : s'ajouter à une équipe, lire un canal, toucher une équipe automatique, de pôle ou « Toute l'entreprise », modifier un réglage non technique, accéder à une route métier) ; un test d'autorisation par nouveau droit ; notification envoyée.

## 4. Moins d'options à l'écran

**Principe** : chacun voit d'abord ce qu'il utilise souvent ; le reste est rangé, pas supprimé.

- **Page Réglages** : ce qui sert au quotidien en haut ; les réglages rares (circuits réglables, droits des rôles, délais rarement changés, signature, conservation) dans une section **« Avancé »**, repliée par défaut, avec une phrase qui dit ce qu'elle contient. L'administrateur technique ne voit que ses réglages techniques.
- **Paramètres statutaires** : accessibles depuis Capital et depuis « Avancé », pas mis en avant.
- **Menu** : une entrée dont la personne n'a pas l'usage (aucune permission) n'apparaît pas (vérifier que c'est déjà le cas partout) ; pas de nouvelle entrée de menu pour ce lot.
- **Formulaires** : les champs facultatifs rarement remplis passent sous « Plus d'options », repliés ; tout ce qui peut être pré-rempli l'est (règle de `CLAUDE.md`).
- **Ne rien retirer** : chaque option déplacée reste trouvable ; la recherche de la page Réglages, s'il y en a une, la trouve.

**Tests** : section « Avancé » repliée par défaut et dépliable ; une option déplacée reste accessible ; l'administrateur technique ne voit pas les réglages du Président.

## 5. Moins de questions pour le porteur

Ajouter à `docs/agents/REPRISE.md` (§1, le mandat) une règle : **les questions au porteur sont regroupées en un seul message par PR**, à la fin, avec pour chacune le choix prudent déjà appliqué ; pas de question au fil de l'eau, sauf décision irréversible.

## 6. Hors de ce lot (pour plus tard, ne pas coder)

Recettes saisies par semaine puis récupérées depuis l'application TaxiPay ; trésorerie à 3 mois (#168) ; application mobile ; qui peut exclure quelqu'un d'une équipe automatique de pôle sans en être membre.

## 7. Cohérence avec le ticket #242

Ce lot vient **après** #242 et s'appuie dessus : les bandeaux, les bulles et le composant commun pour joindre un fichier sont déjà là. Ne pas y revenir, sauf pour ajouter les droits de l'administrateur technique sur les équipes communes. La règle « Bandeau : propriétaires seulement dans un canal » reste ; l'administrateur technique n'en publie pas, sauf s'il est propriétaire.

## 8. Ordre

1. Reconnexion et sessions (1).
2. Administrateur technique élargi (3).
3. Valider plus vite (2).
4. Moins d'options (4).
5. Règle des questions (5), SPEC, ADR, guide.
