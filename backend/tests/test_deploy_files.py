"""Surcharge de déploiement : chaque service construit a son image publiée, et ceux qui parlent à
internet (mails, R2, notifications) ont un réseau qui y mène. En local, Mailpit et le bucket sont
sur le réseau « data » : l'oubli ne s'y voit pas."""

import re
from pathlib import Path

ROOT = Path(__file__).parents[2]


def _services(name: str) -> dict[str, str]:
    body = (ROOT / name).read_text(encoding="utf-8").split("\nservices:\n", 1)[1]
    body = re.split(r"\n(?=\w)", body, maxsplit=1)[0]
    parts = re.split(r"^  ([\w-]+):\n", "\n" + body, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def test_every_built_service_has_a_published_image() -> None:
    deployed = _services("compose.deploy.yaml")
    images = (ROOT / ".github/workflows/images.yml").read_text(encoding="utf-8")
    for name, body in _services("compose.yaml").items():
        if "    build:" not in body or "jamais-sur-serveur" in deployed.get(name, ""):
            continue
        found = re.search(r"image: ghcr\.io/jiro-science/(jini-[\w-]+):", deployed.get(name, ""))
        assert found, f"{name} : pas d'image pour un serveur"
        assert f'"$REGISTRY/{found[1]}:$GITHUB_SHA"' in images, f"{found[1]} n'est pas publiée"


def test_services_that_talk_to_the_internet_have_a_way_out() -> None:
    deployed = _services("compose.deploy.yaml")
    local = _services("compose.yaml")
    for name in ("worker", "backup"):
        assert "networks: [data, egress]" in deployed[name]
    assert "networks: [edge, data, auth, convert]" in local["api"]
    # La base ne sort jamais.
    assert "egress" not in local["db"] + deployed["db"]
