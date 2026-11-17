"""npm audit avec exceptions nominatives et datées (comme l'exception Trivy, ADR-0013).

Échoue sur toute vulnérabilité élevée ou critique, sauf si TOUS ses avis sont dans
.github/npm-audit-exceptions.json et non expirés. Une exception expirée fait échouer de nouveau.
Usage : npm audit --json > audit.json ; python3 .github/npm-audit.py audit.json
"""

import json
import sys
from datetime import date
from pathlib import Path

exceptions = json.loads(Path(__file__).with_name("npm-audit-exceptions.json").read_text("utf-8"))
today = date.today()
valid = {k for k, v in exceptions.items() if date.fromisoformat(v["expires"]) >= today}
vulns = json.loads(Path(sys.argv[1]).read_text("utf-8")).get("vulnerabilities", {})


def advisories(name: str, seen: set[str]) -> set[str]:
    """Avis à l'origine d'une vulnérabilité, en suivant les dépendances vulnérables."""
    if name in seen or name not in vulns:
        return set()
    seen.add(name)
    found = set()
    for via in vulns[name]["via"]:
        if isinstance(via, dict):
            found.add(via["url"].rsplit("/", 1)[-1])
        else:
            found |= advisories(via, seen)
    return found


failures = []
for name, vuln in vulns.items():
    if vuln["severity"] not in ("high", "critical"):
        continue
    ids = advisories(name, set())
    if not ids or not ids <= valid:
        failures.append(f"{name} ({vuln['severity']}) : {', '.join(sorted(ids - valid)) or 'avis inconnu'}")
for name in sorted(exceptions):
    status = "valide" if name in valid else "EXPIRÉE"
    print(f"Exception {name} ({exceptions[name]['package']}) : {status} jusqu'au {exceptions[name]['expires']}")
for failure in failures:
    print(f"VULNÉRABILITÉ : {failure}")
sys.exit(1 if failures else 0)
