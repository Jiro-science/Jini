"""Clôture et rapport mensuel (§4.5, §6.C), décisions qui nomment et lèvent (§5.4, #18),
invitation d'un actionnaire, départ d'un collaborateur (#24), cessions libres (§6.B).
Noms inventés."""

from datetime import UTC, date, datetime
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.capital.circuit import make_effective as circuit_effective
from jini.capital.service import make_effective, objection_period
from jini.dates import local_day
from jini.identity.roles import Capacity, Function
from jini.policies import closing
from jini.statutes.service import CIRCUIT as STATUTES

from .capital_support import Team, _act, _code, _propose, _register, _subscription

TODAY = local_day(datetime.now(UTC))


def _post(team: Team, sub: str, path: str, body: Any = None) -> Any:
    client, csrf = team.as_(sub)
    return client.post(path, json=body, headers=csrf)


def _get(team: Team, sub: str, path: str) -> Any:
    client, _ = team.as_(sub)
    return client.get(path)


def _month(day: date) -> str:
    return day.strftime("%Y-%m")


def test_new_routes_need_a_session(client: TestClient) -> None:
    assert client.get("/api/monthly-report").status_code == 401
    assert client.get("/api/monthly-report/closed").status_code == 401
    assert (
        client.get(f"/api/people/{'0' * 8}-0000-0000-0000-{'0' * 12}/departure").status_code == 401
    )
    assert client.post("/api/capital/shareholders/invite", json={}).status_code in (401, 403)


def test_a_closed_month_takes_only_corrections(team: Team, migrator_engine: Engine) -> None:
    closed = closing.add_months(closing.month_start(TODAY), -2)  # figé (délai d'un mois)
    body = {
        "period": _month(closed),
        "category": "sales",
        "amount": "1000000",
        "currency": "XAF",
        "description": "Ventes oubliées",
    }
    assert _code(_post(team, team.finance, "/api/revenues", body)) == "month_closed"
    # Une recette déjà comptée dans ce mois (saisie avant la clôture) se corrige au mois ouvert.
    with migrator_engine.begin() as c:
        original = c.execute(
            text(
                "INSERT INTO jini.revenues (period, category, amount_original, currency, "
                "amount_xaf, description, recorded_by, recorded_at) SELECT :p, 'sales', 100, "
                "'XAF', 100, 'Ancienne', id, now() FROM jini.users WHERE idp_subject = :s "
                "RETURNING id"
            ),
            {"p": closed, "s": team.finance},
        ).scalar_one()
    fix = _post(
        team,
        team.finance,
        "/api/revenues",
        {**body, "amount": "-50", "description": "Doublon", "corrects_id": str(original)},
    )
    assert fix.status_code == 201, fix.text
    assert fix.json()["period"] == closing.first_open(TODAY, 1).isoformat()
    with migrator_engine.begin() as c:
        c.execute(text("DELETE FROM jini.revenues WHERE corrects_id IS NOT NULL"))
        c.execute(text("DELETE FROM jini.revenues"))


def test_monthly_report_scopes_and_status(team: Team, app_engine: Engine, settings: Any) -> None:
    # RG-02 : l'associé extérieur a ses droits avec des actions effectives.
    associate = _register(team, app_engine, team.associate, "external_shareholder")
    movement = _propose(team, _subscription(associate)).json()["id"]
    assert _act(team, team.president, movement, "validate").status_code == 200
    period = objection_period(settings.capital_objection_days)
    make_effective(app_engine, team.clock.now + period.initial, period)
    month = _month(closing.add_months(closing.month_start(TODAY), -2))
    founder = _get(team, team.founder, f"/api/monthly-report?month={month}")
    assert founder.status_code == 200, founder.text
    assert founder.json()["status"] == "final" and founder.json()["detail"] is True
    assert len(founder.json()["series"]) == 12
    associate = _get(team, team.associate, "/api/monthly-report").json()
    assert associate["detail"] is False and associate["expenses_by_department"] == []
    assert associate["decisions"] == []
    # Tous les mois clôturés : mêmes droits, et jamais de mois encore ouvert.
    closed = _get(team, team.associate, "/api/monthly-report/closed").json()
    assert closed["detail"] is False and closed["expenses_by_department"] == []
    first_open = closing.first_open(TODAY, 1).isoformat()
    assert all(p["month"] < first_open for p in closed["series"])
    assert _get(team, team.founder, "/api/monthly-report/closed").json()["detail"] is True
    assert _get(team, team.employee, "/api/monthly-report/closed").status_code == 403
    current = _get(team, team.finance, f"/api/monthly-report?month={_month(TODAY)}").json()
    assert current["status"] == "provisional"
    assert _get(team, team.employee, "/api/monthly-report").status_code == 403
    assert _get(team, team.founder, "/api/monthly-report?month=2999-01").status_code == 422


def _decision(team: Team, sub: str, **extra: Any) -> Any:
    body = {"decided_on": TODAY.isoformat(), "title": "Assemblée", "summary": "Nomination", **extra}
    return _post(team, sub, "/api/decisions", body)


def _permissions(team: Team, sub: str) -> list[str]:
    return list(_get(team, sub, "/api/me").json()["permissions"])


def test_a_decision_appoints_and_the_rights_follow(
    team: Team, app_engine: Engine, create_user: Any, assign: Any
) -> None:
    newcomer = create_user()
    assign(newcomer, function=Function.EMPLOYEE)
    person = team.user_id(app_engine, newcomer)
    appoint = {"kind": "appoint", "person_id": person, "function": "finance"}
    # L'employé n'inscrit rien ; la finance inscrit, le Président confirme.
    assert _decision(team, team.employee, appointments=[appoint]).status_code == 403
    recorded = _decision(team, team.finance, appointments=[appoint])
    assert recorded.status_code == 201, recorded.text
    assert recorded.json()["effective"] is False
    assert "expenses.pay" not in _permissions(team, newcomer)
    decision = recorded.json()["id"]
    assert _post(team, team.finance, f"/api/decisions/{decision}/confirm").status_code == 403
    confirmed = _post(team, team.president, f"/api/decisions/{decision}/confirm")
    assert confirmed.status_code == 200 and confirmed.json()["effective"] is True
    assert confirmed.json()["appointments"][0]["function"] == "finance"
    team.clock.advance(seconds=1)
    assert "expenses.pay" in _permissions(team, newcomer)


def test_presidency_is_recorded_and_confirmed_by_founders(
    team: Team, app_engine: Engine, create_user: Any, assign: Any
) -> None:
    other_founder = create_user()
    assign(other_founder, capacity=Capacity.FOUNDER)
    president = team.user_id(app_engine, team.president)
    end = {"kind": "end_function", "person_id": president, "function": "president"}
    # Le Président lui-même n'inscrit pas la fin de sa présidence : un fondateur le fait.
    assert _decision(team, team.president, appointments=[end]).status_code == 403
    recorded = _decision(team, team.founder, appointments=[end])
    assert recorded.status_code == 201, recorded.text
    decision = recorded.json()["id"]
    assert _post(team, team.founder, f"/api/decisions/{decision}/confirm").status_code == 403
    assert _post(team, team.president, f"/api/decisions/{decision}/confirm").status_code == 403
    assert _post(team, other_founder, f"/api/decisions/{decision}/confirm").status_code == 200
    team.clock.advance(seconds=1)
    assert "capital.validate" not in _permissions(team, team.president)


def test_tech_admin_never_records_a_decision(
    team: Team, create_user: Any, assign: Any, app_engine: Engine
) -> None:
    admin = create_user()
    assign(admin, function=Function.TECH_ADMIN)
    assign(admin, function=Function.FINANCE)
    person = team.user_id(app_engine, team.employee)
    appoint = {"kind": "appoint", "person_id": person, "function": "finance"}
    assert _decision(team, admin, appointments=[appoint]).status_code == 403


def test_a_decision_lifts_a_suspended_statutory_value(
    team: Team, app_engine: Engine, settings: Any
) -> None:
    adopted = _decision(team, team.president).json()["id"]
    body = {"key": "preemption_days", "value": "30", "decision_id": adopted, "rationale": "Pacte"}
    change = _post(team, team.finance, "/api/statutes/changes", body).json()["id"]
    assert (
        _post(team, team.president, f"/api/statutes/changes/{change}/validate").status_code == 200
    )
    opposed = {"reason": "À revoir"}
    assert (
        _post(team, team.founder, f"/api/statutes/changes/{change}/oppose", opposed).json()[
            "status"
        ]
        == "suspended"
    )
    lift = _decision(
        team,
        team.president,
        target_type="statutory_change",
        target_id=change,
        target_outcome="lift",
    )
    assert lift.status_code == 201, lift.text
    period = objection_period(settings.capital_objection_days)
    circuit_effective(app_engine, STATUTES, team.clock.now + 2 * period.initial, period)
    values = {
        p["key"]: p["value"] for p in _get(team, team.founder, "/api/statutes").json()["parameters"]
    }
    assert values["preemption_days"] == "30"


def test_finance_invites_a_new_shareholder(team: Team, app_engine: Engine, passkeys: Any) -> None:
    body = {
        "given_name": "Noa",
        "family_name": "Inventée",
        "email": "noa.inventee@example.org",
        "kind": "external_shareholder",
    }
    for sub in (team.employee, team.associate):
        assert _post(team, sub, "/api/capital/shareholders/invite", body).status_code == 403
    assert (
        _post(
            team, team.finance, "/api/capital/shareholders/invite", {**body, "email": "x"}
        ).status_code
        == 422
    )
    invited = _post(team, team.finance, "/api/capital/shareholders/invite", body)
    assert invited.status_code == 201, invited.text
    assert invited.json()["invited"] is True
    again = _post(team, team.finance, "/api/capital/shareholders/invite", body)
    assert _code(again) == "person_exists"
    # Aucun droit n'est donné : la ligne d'actionnaire existe, sans qualité.
    with app_engine.connect() as c:
        capacities = c.execute(
            text("SELECT count(*) FROM jini.capacity_assignments WHERE user_id = :u"),
            {"u": invited.json()["user_id"]},
        ).scalar_one()
    assert capacities == 0


def test_departure_lists_then_closes_the_account(
    team: Team, app_engine: Engine, passkeys: Any
) -> None:
    finance = team.user_id(app_engine, team.finance)
    checklist = _get(team, team.president, f"/api/people/{finance}/departure").json()
    assert checklist["direction_functions"] == [{"label": "finance", "detail": None}]
    assert checklist["can_close"] is False
    refused = _post(
        team, team.president, f"/api/people/{finance}/departure", {"rationale": "Départ"}
    )
    assert _code(refused) == "functions_to_end"
    employee = team.user_id(app_engine, team.employee)
    assert _get(team, team.employee, "/api/me").status_code == 200  # connecté avant le départ
    assert _get(team, team.finance, f"/api/people/{employee}/departure").status_code == 403
    closed = _post(
        team, team.president, f"/api/people/{employee}/departure", {"rationale": "Fin de contrat"}
    )
    assert closed.status_code == 200, closed.text
    assert closed.json()["active"] is False
    assert team.employee in passkeys.deactivated
    # Le compte désactivé ne peut plus appeler l'API.
    assert _get(team, team.employee, "/api/me").status_code == 401


def test_transfers_are_free_unless_the_statutes_say_otherwise(
    team: Team, app_engine: Engine, settings: Any
) -> None:
    seller = _register(team, app_engine, team.founder, "founder")
    buyer = _register(team, app_engine, team.associate, "external_shareholder")
    subscription = _propose(team, _subscription(seller, 100, "1000000")).json()["id"]
    assert _act(team, team.president, subscription, "validate").status_code == 200
    period = objection_period(settings.capital_objection_days)
    make_effective(app_engine, team.clock.now + period.initial, period)
    transfer = {
        "type": "share_transfer",
        "shareholder_id": buyer,
        "from_shareholder_id": seller,
        "shares": 10,
        "currency": "XAF",
        "amount_original": "100000",
        "occurred_on": TODAY.isoformat(),
        "rationale": "Cession entre associés",
    }
    # Cession libre (porteur, 18/11/2026) : aucune décision exigée.
    assert _propose(team, transfer).status_code == 201
    # Les statuts soumettent la cession à agrément : décision exigée.
    adopted = _decision(team, team.president).json()["id"]
    body = {
        "key": "transfer_between_shareholders",
        "value": "approval",
        "decision_id": adopted,
        "rationale": "Nouveaux statuts",
    }
    change = _post(team, team.finance, "/api/statutes/changes", body).json()["id"]
    assert (
        _post(team, team.president, f"/api/statutes/changes/{change}/validate").status_code == 200
    )
    circuit_effective(app_engine, STATUTES, team.clock.now + period.initial, period)
    assert _code(_propose(team, transfer)) == "transfer_refused"
    approved = _propose(team, {**transfer, "approval_decision_id": adopted})
    assert approved.status_code == 201, approved.text


def test_a_decision_ends_a_capacity(team: Team, app_engine: Engine) -> None:
    founder = team.user_id(app_engine, team.founder)
    end = {"kind": "end_capacity", "person_id": founder, "capacity": "founder"}
    recorded = _decision(team, team.president, appointments=[end])
    assert recorded.status_code == 201, recorded.text
    assert recorded.json()["effective"] is True
    team.clock.advance(seconds=1)
    assert "capital.oppose" not in _permissions(team, team.founder)


def test_a_recorded_decision_is_anchored_and_announced(
    team: Team, application: Any, app_engine: Engine, migrator_engine: Engine
) -> None:
    """#18 : l'inscription est ancrée tout de suite ; les personnes qui peuvent confirmer sont
    prévenues ; sans personne d'éligible, les fondateurs sont alertés (jamais d'effet seul)."""
    from jini.mail import MemorySender, NotificationTitle

    sender = MemorySender(application.state.settings)
    application.state.mail_sender = sender
    with migrator_engine.begin() as c:
        for sub, name, email in (
            (team.president, "Pia", "presidente@example.org"),
            (team.founder, "Fio", "fondateur@example.org"),
        ):
            c.execute(
                text(
                    "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                    "SELECT id, :n, 'Fictif', :e FROM jini.users WHERE idp_subject = :s"
                ),
                {"s": sub, "n": name, "e": email},
            )
    employee = team.user_id(app_engine, team.employee)
    appoint = {"kind": "appoint", "person_id": employee, "function": "finance"}
    assert _decision(team, team.finance, appointments=[appoint]).status_code == 201
    to_confirm = [
        m for m in sender.sent if m.subject.endswith(NotificationTitle.DECISION_TO_CONFIRM.value)
    ]
    assert [m.recipients for m in to_confirm] == [("presidente@example.org",)]
    with app_engine.connect() as c:
        reasons = c.execute(text("SELECT reason FROM jini.anchor_requests")).scalars().all()
    assert "decision.recorded" in reasons

    # Une décision qui nomme le seul Président : lui ne confirme pas, personne d'autre ne le peut.
    sender.sent.clear()
    president = team.user_id(app_engine, team.president)
    named = {"kind": "appoint", "person_id": president, "function": "general_manager"}
    blocked = _decision(team, team.finance, appointments=[named])
    assert blocked.status_code == 201 and blocked.json()["effective"] is False
    alerts = [
        m for m in sender.sent if m.subject.endswith(NotificationTitle.DECISION_BLOCKED.value)
    ]
    assert len(alerts) == 1 and "fondateur@example.org" in alerts[0].recipients
    assert all("Fictif" not in m.text for m in sender.sent)  # aucune donnée dans le mail
