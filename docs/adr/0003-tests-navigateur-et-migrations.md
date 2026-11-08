# Tests navigateur Playwright et tests de migration dans la définition de « terminé »

Les tests d'API ne prouvent pas qu'un parcours fonctionne réellement dans un navigateur (cookies de session, passkeys, saisie sur téléphone), ni qu'une migration peut être annulée en cas de retour arrière en production. On ajoute donc à la CI et à la définition de « terminé » : des tests Playwright des parcours critiques (connexion avec passkey, saisie d'une dépense sur téléphone, validation d'un mouvement de capital, signature) et un test qui applique puis annule chaque migration (complète D6 et D42).
