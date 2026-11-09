# Zitadel arrive au lot 1, Gotenberg au lot 5

La SPEC (§13) mettait Zitadel et Gotenberg dans Docker Compose dès le lot 0. Les tickets de lot, dérivés de l'issue #3, les ont placés là où ils servent : **Zitadel au lot 1** avec la connexion OIDC (#11), **Gotenberg au lot 5** avec le moteur de documents. Un conteneur sans usage n'apporte que de la surface d'attaque, des images à scanner et de la configuration à maintenir avant d'être testable de bout en bout. Le porteur valide l'alignement de la SPEC sur ce découpage (complète D14).

- **Lot 0** : la pile comprend PostgreSQL, l'API, le proxy Caddy et Mailpit ; son critère de fin devient « `docker compose up` lance la pile du lot 0 ».
- **Lot 1** : Zitadel dans Docker Compose, avec sa base et son utilisateur dédiés, version figée, configuration versionnée (#11).
- **Lot 5** : Gotenberg dans Docker Compose, conteneur isolé sans accès à internet, appelé uniquement par le worker (D45).

**Conséquences** : la cible d'infrastructure (SPEC §12.2) est inchangée. Chaque conteneur ajouté plus tard passe par Trivy et par la pile de la CI dans la PR qui l'introduit.
