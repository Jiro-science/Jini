# Zitadel (ADR-0012) : image officielle, figée par empreinte, à laquelle on ajoute seulement le
# dossier d'amorçage /zitadel/bootstrap appartenant à l'utilisateur « zitadel » (uid 1000).
# L'image officielle n'a ni shell ni dossier inscriptible : sans ce dossier, il faudrait lancer
# Zitadel en root (comme l'exemple officiel) pour qu'il y écrive ses jetons d'amorçage.
FROM alpine:3.24.4@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf AS dossiers
RUN mkdir -p /zitadel/bootstrap && chmod 0750 /zitadel/bootstrap

FROM ghcr.io/zitadel/zitadel:v4.20.3@sha256:1b30fea7ed88826dc0a98dacee4e2f2c8b05201fd26f5e4cb5386615b29f7638
COPY --from=dossiers --chown=1000:1000 /zitadel /zitadel
USER 1000:1000
