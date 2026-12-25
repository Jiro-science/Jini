"""Capital : équipe de test (Président, finance, fondateur, associé, employé) et helpers.

Fixtures enregistrées dans conftest.py, partagées par les tests du registre, de la vérification
et des signalements.
"""

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.identity.roles import Capacity, Function

from .fake_oidc_provider import FakeOidcProvider
from .login_support import Clock, _sign_in

PASSKEY = ["user", "mfa"]


# Dans l'ordre des clés étrangères ; les équipes pointent vers les pôles.
MESSAGING_TABLES = (
    "scheduled_messages",
    "message_reminders",
    "message_poll_votes",
    "message_poll_options",
    "message_polls",
    "message_thread_states",
    "saved_messages",
    "message_report_items",
    "message_reports",
    "message_reactions",
    "message_mentions",
    "message_attachments",
    "message_versions",
    "messages",
    "message_reads",
    "conversation_states",
    "conversation_participants",
    "conversations",
    "message_team_members",
    "message_team_exclusions",
    "message_teams",
    "messaging_preferences",
    "push_subscriptions",
)


@pytest.fixture
def clean_capital(migrator_engine: Engine, migrated_db: None) -> Iterator[None]:
    def wipe() -> None:
        with migrator_engine.begin() as c:
            # Cycle mouvements → levées → décisions → mouvements : détacher d'abord.
            c.execute(text("UPDATE jini.capital_movements SET funding_round_id = NULL"))
            for table in (
                *MESSAGING_TABLES,
                "factor_reset_executions",
                "factor_reset_confirmations",
                "factor_resets",
                "partner_signatures",
                "partner_comments",
                "partner_status_changes",
                "partner_departments",
                "partners",
                "person_photos",
                "payslips",
                "payroll_item_cancellations",
                "payroll_items",
                "employment_contracts",
                "generated_documents",
                "template_versions",
                "signup_uses",
                "signup_links",
                "signature_results",
                "signature_reminders",
                "signature_code_attempts",
                "signature_codes",
                "signature_events",
                "signature_field_values",
                "signature_fields",
                "signature_signers",
                "signature_requests",
                "circuit_rule_changes",
                "vault_reading_notices",
                "vault_reading_confirmations",
                "vault_reading_targets",
                "vault_reading_requests",
                "vault_audiences",
                "vault_expiry_notices",
                "vault_documents",
                "notice_acknowledgements",
                "asset_confirmations",
                "asset_files",
                "asset_assignments",
                "asset_states",
                "assets",
                "monthly_report_notices",
                "transfer_approvals",
                "role_right_changes",
                "decision_role_rights",
                "objective_events",
                "objective_items",
                "objective_departments",
                "objectives",
                "decision_participants",
                "decision_links",
                "decision_appointments",
                "decision_effects",
                "setting_changes",
                "in_kind_valuations",
                "loan_interest_reviews",
                "loan_interest_terms",
                "dividend_events",
                "dividend_lines",
                "dividend_distributions",
                "statutory_change_events",
                "statutory_changes",
                "funding_rounds",
                "program_phases",
                "investment_programs",
                "decision_confirmations",
                "decisions",
                "report_reminders",
                "report_messages",
                "report_changes",
                "reports",
                "loan_repayments",
                "company_loans",
                "capital_import_lines",
                "capital_imports",
                "capital_line_verifications",
                "capital_movement_events",
                "capital_movement_files",
                "capital_movements",
                "shareholders",
            ):
                c.execute(text(f"DELETE FROM jini.{table}"))  # noqa: S608 (nom fixe)
            c.execute(text("DELETE FROM jini.anchor_requests"))
            # Fonctions et qualités nées d'une décision (#18), puis comptes invités.
            c.execute(text("DELETE FROM jini.function_assignments WHERE decision_id IS NOT NULL"))
            c.execute(text("DELETE FROM jini.capacity_assignments WHERE decision_id IS NOT NULL"))
            # Comptes créés par l'API (inscription, invitation) : leurs fonctions et qualités.
            for table in ("function_assignments", "capacity_assignments"):
                c.execute(
                    text(
                        f"DELETE FROM jini.{table} WHERE user_id IN "  # noqa: S608 (nom fixe)
                        "(SELECT id FROM jini.users WHERE idp_subject ~ '^[0-9]+$')"
                    )
                )
            c.execute(
                text(
                    "DELETE FROM jini.person_profiles WHERE email LIKE '%@example.org' "
                    "AND user_id IN (SELECT id FROM jini.users WHERE idp_subject ~ '^[0-9]+$')"
                )
            )
            c.execute(text("DELETE FROM jini.users WHERE idp_subject ~ '^[0-9]+$'"))
            # Fichiers téléversés pendant les tests (justificatifs, imports).
            c.execute(text("DELETE FROM jini.file_links"))
            c.execute(text("DELETE FROM jini.files"))

    wipe()
    yield
    wipe()


class Team:
    """Comptes de test et un client par personne."""

    def __init__(
        self, application: Any, idp: FakeOidcProvider, clock: Clock, create_user: Any, assign: Any
    ) -> None:
        self.application, self.idp, self.clock = application, idp, clock
        self.president = create_user()
        self.finance = create_user()
        self.founder = create_user()
        self.associate = create_user()
        self.employee = create_user()
        assign(self.president, function=Function.PRESIDENT)
        assign(self.finance, function=Function.FINANCE)
        assign(self.founder, capacity=Capacity.FOUNDER)
        assign(self.associate, capacity=Capacity.EXTERNAL_SHAREHOLDER)
        assign(self.employee, function=Function.EMPLOYEE)
        self.clients: dict[str, tuple[TestClient, dict[str, str]]] = {}

    def as_(self, sub: str) -> tuple[TestClient, dict[str, str]]:
        if sub not in self.clients:
            client = TestClient(
                self.application, base_url="https://jini.test", follow_redirects=False
            )
            claims = {"amr": PASSKEY, "auth_time": int(self.clock.now.timestamp())}
            assert _sign_in(client, self.idp, sub, claims=claims).status_code == 302
            csrf = client.get("/api/auth/session").json()["csrf_token"]
            self.clients[sub] = (client, {"X-CSRF-Token": csrf})
        return self.clients[sub]

    def user_id(self, engine: Engine, sub: str) -> str:
        with engine.connect() as c:
            return str(
                c.execute(
                    text("SELECT id FROM jini.users WHERE idp_subject = :s"), {"s": sub}
                ).scalar_one()
            )


@pytest.fixture
def team(
    application: Any,
    idp: FakeOidcProvider,
    clock: Clock,
    create_user: Any,
    assign: Any,
    clean_capital: None,
) -> Team:
    return Team(application, idp, clock, create_user, assign)


def _register(team: Team, engine: Engine, sub: str, kind: str) -> str:
    client, csrf = team.as_(team.finance)
    response = client.post(
        "/api/capital/shareholders",
        json={"user_id": team.user_id(engine, sub), "kind": kind},
        headers=csrf,
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _subscription(shareholder: str, shares: int = 100, amount: str = "1000000") -> dict[str, Any]:
    return {
        "type": "subscription",
        "shareholder_id": shareholder,
        "shares": shares,
        "unit_price": "10000",
        "currency": "XAF",
        "amount_original": amount,
        "due_date": "2027-03-31",
        "occurred_on": "2026-11-01",
        "rationale": "Souscription initiale de l'associé",
    }


def _propose(team: Team, body: dict[str, Any], sub: str | None = None) -> Any:
    client, csrf = team.as_(sub or team.finance)
    return client.post("/api/capital/movements", json=body, headers=csrf)


def _act(team: Team, sub: str, movement: str, action: str, reason: str | None = None) -> Any:
    client, csrf = team.as_(sub)
    body = {"reason": reason} if reason is not None else None
    return client.post(f"/api/capital/movements/{movement}/{action}", json=body, headers=csrf)


def together(call: Callable[[], Any], times: int = 4) -> list[Any]:
    """Le même geste, au même instant."""
    with ThreadPoolExecutor(times) as pool:
        return [f.result() for f in [pool.submit(call) for _ in range(times)]]


def _view(team: Team, sub: str) -> Any:
    client, _ = team.as_(sub)
    return client.get("/api/capital")


def _code(response: Any) -> str | None:
    detail = response.json().get("detail")
    return detail.get("code") if isinstance(detail, dict) else None
