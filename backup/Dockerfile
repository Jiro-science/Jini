# Sauvegarde et restauration (#25, ADR-0027) : même image PostgreSQL 18 que la base (pg_dump et
# pg_restore de la même version majeure), plus deux paquets Alpine maintenus : « age »
# (chiffrement par clé publique, aucune cryptographie maison) et « py3-boto3 » (envoi S3). Le
# script est un seul fichier, lisible en entier. gosu, inutile, est retiré (comme pour la base).
FROM postgres:18.6-alpine3.24@sha256:9ba53c7d41ea093baf5c1ba635ba5434c4f979880527d49bb7d9237d3193085b
# Date des correctifs Alpine : la changer refait la couche, que le cache de la CI garderait sinon.
ARG PATCHED_ON=2026-12-19
RUN echo "Correctifs du $PATCHED_ON" && apk upgrade --no-cache \
 && apk add --no-cache age py3-boto3 \
 && rm -f /usr/local/bin/gosu
# Dossier créé explicitement : avec BuildKit, « COPY --chmod » appliquerait 0444 au dossier
# créé à la volée, qui deviendrait infranchissable.
RUN mkdir -m 0755 /app
COPY --chown=root:root --chmod=0444 jini_backup.py /app/jini_backup.py
USER postgres
WORKDIR /tmp
ENTRYPOINT ["python3", "/app/jini_backup.py"]
CMD ["serve"]
