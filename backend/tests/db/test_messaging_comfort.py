"""Messagerie, étape B (#192) : cartes (RG-40), transfert, messages enregistrés, priorité et
statut. Noms inventés."""

import json
import uuid
from datetime import timedelta
from typing import Any

import file_samples as samples
import pytest
from sqlalchemy import Engine, text

from jini.config import Settings
from jini.files.storage import MemoryFileStore
from jini.identity.roles import Function
from jini.messaging import push
from jini.retention import purge

from .capital_support import Team, _code
from .test_expenses import Office
from .test_expenses import office as office
from .test_messaging import Chat
from .test_messaging import chat as chat
from .test_messaging import shares as shares
from .test_objectives import _post as _create
from .test_vault import _add, _file, _titles
from .test_vault import store as store

TITLE = "Taxi pour le rendez-vous client"
HIDDEN = {"content": None}


def _general(chat: Chat, sub: str) -> str:
    """Le canal de toute l'entreprise."""
    view = chat.get(sub).json()
    company = next(t["id"] for t in view["teams"] if t["kind"] == "company")
    return str(next(c["id"] for c in view["conversations"] if c["team_id"] == company))


def _card(chat: Chat, sub: str, conversation: str) -> Any:
    return chat.read(sub, conversation)[-1]["card"]


def _nothing_leaks(chat: Chat, sub: str, conversation: str, *secrets: str) -> None:
    """Toute la réponse, pas seulement la carte : ni titre, ni montant, ni identifiant."""
    for path in ("", f"/conversations/{conversation}", f"/conversations/{conversation}/messages"):
        answer = chat.get(sub, path).text
        assert not any(secret in answer for secret in secrets), path


# --- Cartes ---


def test_an_expense_card_follows_the_rights_of_each_reader(chat: Chat, office: Office) -> None:
    team = office.team
    expense = office.submit(team.employee).json()["id"]
    general = _general(chat, team.employee)
    card = {"kind": "expense", "id": expense}
    sent = chat.say(team.employee, general, "", card=card)
    assert sent["card"]["content"] == {
        "kind": "expense",
        "id": expense,
        "title": TITLE,
        "detail": "submitted",
        "amount_xaf": "25000",
    }
    # L'auteur, le responsable du pôle, la finance et le Président la voient déjà.
    for sub in (office.head, team.finance, team.president):
        assert _card(chat, sub, general)["content"]["title"] == TITLE
    # Un employé d'un autre pôle : ni titre, ni montant, ni même l'identifiant.
    assert _card(chat, office.other, general) == HIDDEN
    _nothing_leaks(chat, office.other, general, TITLE, "25000", expense)
    # Il ne la partage pas non plus : même réponse que pour une dépense inconnue.
    path = f"/conversations/{general}/messages"
    for identifier in (expense, str(uuid.uuid4())):
        body = {"card": {"kind": "expense", "id": identifier}}
        response = chat.post(office.other, path, body)
        assert (response.status_code, _code(response)) == (404, "card_not_found")
    # La carte suit la fiche : relue à chaque affichage.
    office.act(office.head, expense, "reject", "Trajet déjà remboursé")
    assert _card(chat, team.employee, general)["content"]["detail"] == "rejected"


def test_a_card_shows_nothing_to_an_outside_shareholder(chat: Chat, office: Office) -> None:
    team = office.team
    expense = office.submit(team.employee).json()["id"]
    group = chat.group(team.president, team.associate)
    chat.say(team.president, group, "", card={"kind": "expense", "id": expense})
    assert _card(chat, team.associate, group) == HIDDEN
    _nothing_leaks(chat, team.associate, group, TITLE, "25000", expense)
    chat.say(team.president, group, "Regardez", card={"kind": "expense", "id": expense})
    line = chat.line(team.associate, group)["last"]
    assert (line["excerpt"], line["has_card"]) == ("Regardez", True)


def test_a_right_lost_after_sending_closes_the_card(
    chat: Chat, office: Office, migrator_engine: Engine
) -> None:
    team = office.team
    expense = office.submit(team.employee).json()["id"]
    general = _general(chat, team.employee)
    chat.say(team.employee, general, "", card={"kind": "expense", "id": expense})
    assert _card(chat, office.head, general)["content"] is not None
    with migrator_engine.begin() as c:
        c.execute(
            text("UPDATE jini.function_assignments SET department_id = :d WHERE user_id = :u"),
            {"d": office.tech, "u": chat.id(office.head)},
        )
    assert _card(chat, office.head, general) == HIDDEN
    _nothing_leaks(chat, office.head, general, TITLE, "25000", expense)


def test_a_document_card_follows_its_audience(chat: Chat, team: Team) -> None:
    def add(title: str, kind: str, **audience: Any) -> str:
        body = {"title": title, "category": kind, "file_id": _file(team, team.finance)}
        added = _add(team, team.finance, **body, **audience)
        assert added.status_code == 201, added.text
        return str(added.json()["id"])

    general = _general(chat, team.finance)
    lease = {
        "kind": "document",
        "id": add("Contrat de bail", "contract", roles=["president", "finance"]),
    }
    chat.say(team.finance, general, "", card=lease)
    seen = _card(chat, team.president, general)["content"]
    assert (seen["title"], seen["detail"], seen["amount_xaf"]) == (
        "Contrat de bail",
        "contract",
        None,
    )
    assert _card(chat, team.employee, general) == HIDDEN
    _nothing_leaks(chat, team.employee, general, "Contrat de bail", lease["id"])
    chat.say(
        team.finance,
        general,
        "",
        card={"kind": "document", "id": add("Horaires", "insurance", roles=["all"])},
    )
    assert _card(chat, team.employee, general)["content"]["title"] == "Horaires"

    # « Depuis Jini » (#242) : la liste ne propose que ce que la personne voit, et le reste ne part
    # pas, même demandé directement.
    assert _titles(team, team.employee) == {"Horaires"}
    for identifier in (lease["id"], str(uuid.uuid4())):
        body = {"card": {"kind": "document", "id": identifier}}
        refused = chat.post(team.employee, f"/conversations/{general}/messages", body)
        assert (refused.status_code, _code(refused)) == (404, "card_not_found")


def test_an_objective_card_follows_its_confidentiality(chat: Chat, office: Office) -> None:
    team = office.team
    general = _general(chat, team.employee)
    for level, shown in (("founders", False), ("all", True)):
        body = {"title": f"Objectif {level}", "rationale": "Pour avancer", "confidentiality": level}
        created = _create(office, team.president, "/api/objectives", body)
        assert created.status_code == 201, created.text
        # Le Président porte l'objectif : il le voit, donc le partage.
        card = {"kind": "objective", "id": created.json()["id"]}
        chat.say(team.president, general, "", card=card)
        found = _card(chat, team.employee, general)
        if shown:
            assert found["content"]["title"] == "Objectif all"
            assert found["content"]["detail"] == "to_do"
        else:
            assert found == HIDDEN
            _nothing_leaks(chat, team.employee, general, "Objectif founders", card["id"])


def test_a_forwarded_card_gives_no_right_either(chat: Chat, office: Office) -> None:
    team = office.team
    expense = office.submit(team.employee).json()["id"]
    general = _general(chat, team.employee)
    sent = chat.say(team.employee, general, "", card={"kind": "expense", "id": expense})
    # Qui ne voit pas la fiche transfère la carte sans rien apprendre.
    target = chat.direct(office.other, team.finance)
    copy = chat.post(office.other, f"/messages/{sent['id']}/forward", {"conversation_id": target})
    assert copy.status_code == 201 and copy.json()["card"] == HIDDEN
    assert _card(chat, team.finance, target)["content"]["title"] == TITLE
    _nothing_leaks(chat, office.other, target, TITLE, "25000", expense)


def test_a_reported_card_opens_nothing_to_the_handler(chat: Chat, office: Office) -> None:
    team = office.team
    body = {"title": "Projet réservé", "rationale": "Discret", "confidentiality": "founders"}
    objective = _create(office, office.head, "/api/objectives", body).json()["id"]
    direct = chat.direct(office.head, team.employee)
    sent = chat.say(office.head, direct, "", card={"kind": "objective", "id": objective})
    reported = chat.post(
        team.employee, f"/messages/{sent['id']}/report", {"reason": "Pas pour moi"}
    )
    assert reported.status_code == 201
    report = chat.get(team.president, "/reports").json()["reports"][0]["id"]
    answer = chat.get(team.president, f"/reports/{report}")
    assert answer.json()["messages"][0]["card"] == HIDDEN
    assert "Projet réservé" not in answer.text and objective not in answer.text


# --- Transfert ---


def test_a_channel_message_is_forwarded_as_an_independent_copy(
    chat: Chat, team: Team, store: MemoryFileStore
) -> None:
    general = _general(chat, team.president)
    file = chat.attach(team.president, "plan.png", samples.PNG).json()["id"]
    call = f"Réunion @{{{chat.id(team.finance)}}}"
    source = chat.say(team.president, general, call, attachments=[file])
    target = chat.direct(team.employee, team.finance)
    path = f"/messages/{source['id']}/forward"
    copy = chat.post(team.employee, path, {"conversation_id": target}).json()
    assert copy["body"] == call and copy["author_id"] == chat.id(team.employee)
    assert copy["forwarded_author"] == chat.id(team.president)
    # Pas de seconde mention ; le fichier est une copie, chiffrée à part.
    assert chat.line(team.finance, target)["mentions"] == 0
    [attached] = copy["attachments"]
    assert attached["id"] != file and attached["name"] == "plan.png"
    assert len(set(store.objects.values())) == len(store.objects)
    chat.post(team.president, f"/messages/{source['id']}/delete")
    assert chat.get(team.finance, f"/attachments/{attached['id']}").content == samples.PNG
    assert chat.read(team.finance, target)[-1]["body"] == call
    # Le texte transféré reste celui de son auteur.
    edited = chat.post(team.employee, f"/messages/{copy['id']}/edit", {"body": "Autre chose"})
    assert _code(edited) == "message_forwarded"
    assert _code(chat.post(team.employee, path, {"conversation_id": target})) == "message_deleted"


def test_a_message_never_leaves_a_private_conversation_or_a_group(chat: Chat, team: Team) -> None:
    general = _general(chat, team.employee)
    for conversation in (
        chat.direct(team.employee, team.finance),
        chat.group(team.employee, team.finance),
    ):
        said = chat.say(team.finance, conversation, "Entre nous")["id"]
        # Même son propre message, même vers une autre conversation privée.
        for sub in (team.employee, team.finance):
            for target in (general, chat.direct(sub, team.president)):
                answer = chat.post(sub, f"/messages/{said}/forward", {"conversation_id": target})
                assert _code(answer) == "messaging_refused"


def test_forwarding_needs_the_right_to_write_there(chat: Chat, team: Team) -> None:
    source = chat.say(team.employee, _general(chat, team.employee), "Pour tous")["id"]
    elsewhere = chat.direct(team.president, team.finance)
    answer = chat.post(team.employee, f"/messages/{source}/forward", {"conversation_id": elsewhere})
    assert _code(answer) == "conversation_not_found"


# --- Messages enregistrés ---


def test_saved_messages_are_personal_and_follow_access(chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance)
    kept, gone = (chat.say(team.employee, group, t)["id"] for t in ("À garder", "À retirer"))

    def saved(sub: str) -> list[str]:
        return [m["excerpt"] for m in chat.get(sub, "/saved").json()["messages"]]

    for message in (kept, gone):
        team.clock.advance(seconds=1)
        assert (
            chat.post(team.finance, f"/messages/{message}/save", {"saved": True}).status_code == 200
        )
    assert saved(team.finance) == ["À retirer", "À garder"]
    assert saved(team.employee) == []
    assert [m["saved"] for m in chat.read(team.finance, group)] == [True, True]
    assert [m["saved"] for m in chat.read(team.employee, group)] == [False, False]
    chat.post(team.employee, f"/messages/{gone}/delete")
    assert saved(team.finance) == ["À garder"]
    # Sorti du groupe : le message quitte la liste, sans attendre.
    path = f"/conversations/{group}/participants"
    person = {"person_id": chat.id(team.finance)}
    chat.post(team.employee, f"{path}/remove", person)
    assert saved(team.finance) == []
    # De retour sans l'historique : toujours caché.
    chat.post(team.employee, path, {**person, "share_history": False})
    assert saved(team.finance) == []
    answer = chat.post(team.finance, f"/messages/{kept}/save", {"saved": True})
    assert _code(answer) == "message_not_found"


def test_a_saved_message_can_be_let_go(chat: Chat, team: Team) -> None:
    direct = chat.direct(team.employee, team.finance)
    message = chat.say(team.employee, direct, "Bonjour")["id"]
    for keep, count in ((True, 1), (False, 0), (True, 1)):
        chat.post(team.finance, f"/messages/{message}/save", {"saved": keep})
        assert len(chat.get(team.finance, "/saved").json()["messages"]) == count


# --- Priorité ---


def test_priority_is_shown_and_does_not_bypass_silence(
    chat: Chat, team: Team, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[dict[str, Any]] = []
    monkeypatch.setattr(push, "send_message", lambda *_a, **kw: sent.append(kw))
    group = chat.group(team.employee, team.finance)
    message = chat.say(team.employee, group, "Panne au dépôt", priority="urgent")
    assert message["priority"] == "urgent"
    assert chat.read(team.finance, group)[0]["priority"] == "urgent"
    assert sent[-1]["title"].startswith("Urgent · ")
    chat.say(team.employee, group, "Pour info")
    assert "·" in sent[-1]["title"] and not sent[-1]["title"].startswith("Urgent")
    refused = chat.post(
        team.employee, f"/conversations/{group}/messages", {"body": "?", "priority": "vital"}
    )
    assert refused.status_code == 422


def test_an_urgent_message_respects_the_muted_conversation(
    chat: Chat, team: Team, app_engine: Engine
) -> None:
    from sqlalchemy.orm import Session

    from jini.messaging.models import Message

    group = chat.group(team.employee, team.finance, team.president)
    chat.post(team.finance, f"/conversations/{group}/state", {"notify": "none"})
    message = chat.say(team.employee, group, "Vite", priority="urgent")["id"]
    with Session(app_engine) as db:
        row = db.get_one(Message, uuid.UUID(message))
        called = push.recipients(db, row, team.clock.now)
    assert called == {uuid.UUID(chat.id(team.president))}


def test_the_notification_of_a_card_does_not_show_it(
    chat: Chat, office: Office, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[dict[str, Any]] = []
    monkeypatch.setattr(push, "send_message", lambda *_a, **kw: sent.append(kw))
    expense = office.submit(office.team.employee).json()["id"]
    general = _general(chat, office.team.employee)
    chat.say(office.team.employee, general, "", card={"kind": "expense", "id": expense})
    assert sent[-1]["preview"] == "Élément de Jini partagé"
    assert TITLE not in json.dumps(sent[-1], default=str)


# --- Statut ---


def _status(chat: Chat, sub: str, of: str) -> Any:
    people = chat.get(sub).json()["people"]
    return next(p["status"] for p in people if p["id"] == chat.id(of))


def _profiles(chat: Chat, engine: Engine, *subs: str) -> None:
    with engine.begin() as c:
        for i, sub in enumerate(subs):
            c.execute(
                text(
                    "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                    "VALUES (:u, 'Awa', :n, :e) ON CONFLICT (user_id) DO NOTHING"
                ),
                {"u": chat.id(sub), "n": f"Test{i}", "e": f"{uuid.uuid4().hex}@example.org"},
            )


def test_a_status_ends_by_itself_and_leaves_no_history(
    chat: Chat, team: Team, migrator_engine: Engine, purge_engine: Engine, settings: Settings
) -> None:
    _profiles(chat, migrator_engine, team.employee, team.finance, team.associate, team.president)
    until = team.clock.now + timedelta(minutes=10)
    for shown in ("En congé", "Absent  jusqu'à demain"):
        body = {"text": shown, "until": until.isoformat()}
        assert chat.post(team.employee, "/status", body).status_code == 200
    assert _status(chat, team.finance, team.employee)["text"] == "Absent jusqu'à demain"
    assert _status(chat, team.employee, team.employee)["text"] == "Absent jusqu'à demain"
    # L'associé extérieur ne voit que celui des personnes à qui il peut écrire.
    assert _status(chat, team.associate, team.employee) is None
    chat.post(team.president, "/status", {"text": "En réunion", "until": until.isoformat()})
    assert _status(chat, team.associate, team.president)["text"] == "En réunion"

    def stored() -> list[bytes | None]:
        with migrator_engine.connect() as c:
            return list(c.execute(text("SELECT status FROM jini.messaging_preferences")).scalars())

    # Chiffré, et un seul par personne : le premier est écrasé.
    assert len(stored()) == 2 and all(s and "é".encode() not in s for s in stored())
    team.clock.advance(minutes=10)
    assert _status(chat, team.finance, team.employee) is None
    purge(purge_engine, settings, team.clock.now)
    assert stored() == [None, None]


def test_a_status_is_cleared_or_refused(chat: Chat, team: Team, migrator_engine: Engine) -> None:
    _profiles(chat, migrator_engine, team.employee)
    now = team.clock.now
    for body in (
        {"text": "Hier", "until": (now - timedelta(minutes=1)).isoformat()},
        {"text": "Toujours", "until": (now + timedelta(days=400)).isoformat()},
        {"text": "\u200b", "until": (now + timedelta(days=1)).isoformat()},
        {"text": "x" * 81, "until": (now + timedelta(days=1)).isoformat()},
        {"text": "Sans fin"},
    ):
        assert chat.post(team.employee, "/status", body).status_code == 422, body
    good = {"text": "Au dépôt", "until": (now + timedelta(days=1)).isoformat()}
    chat.post(team.employee, "/status", good)
    # Le réglage du « Vu » et le statut ne s'écrasent pas l'un l'autre.
    chat.post(team.employee, "/preferences", {"read_receipts": False})
    assert _status(chat, team.employee, team.employee)["text"] == "Au dépôt"
    chat.post(team.employee, "/status/clear")
    assert _status(chat, team.employee, team.employee) is None
    assert chat.get(team.employee).json()["read_receipts"] is False


# --- Effacement ---


def test_the_card_of_an_erased_message_is_forgotten(
    chat: Chat,
    office: Office,
    migrator_engine: Engine,
    purge_engine: Engine,
    settings: Settings,
) -> None:
    team = office.team
    expense = office.submit(team.employee).json()["id"]
    direct = chat.direct(team.employee, team.finance)
    message = chat.say(team.employee, direct, "", card={"kind": "expense", "id": expense})["id"]
    chat.post(team.employee, f"/messages/{message}/delete")
    assert _card(chat, team.finance, direct) is None
    _nothing_leaks(chat, team.finance, direct, TITLE, expense)
    purge(purge_engine, settings, team.clock.now + timedelta(days=31))
    with migrator_engine.connect() as c:
        left = c.execute(
            text("SELECT body, card_kind, card_id FROM jini.messages WHERE id = :i"), {"i": message}
        ).one()
    assert tuple(left) == (None, None, None)


def test_the_technical_administrator_gains_nothing_from_a_card(
    chat: Chat, office: Office, create_user: Any, assign: Any
) -> None:
    admin = create_user()
    assign(admin, function=Function.TECH_ADMIN)
    expense = office.submit(office.team.employee).json()["id"]
    general = _general(chat, office.team.employee)
    chat.say(office.team.employee, general, "", card={"kind": "expense", "id": expense})
    assert _card(chat, admin, general) == HIDDEN


def test_reading_preferences_follow_the_person_only(chat: Chat, team: Team) -> None:
    usual = {
        "show_typing": True,
        "enter_sends": True,
        "density": "airy",
        "opening": "last_read",
        "show_excerpt": True,
        "show_time": True,
        "folded": [],
    }
    assert chat.get(team.employee).json()["preferences"] == usual
    chat.post(team.employee, "/preferences", {"read_receipts": False})
    mine = {"enter_sends": False, "density": "compact", "folded": ["quick", "talks"]}
    assert chat.post(team.employee, "/preferences", mine).status_code == 200
    # Un seul choix à la fois ne remet pas les autres à leur valeur habituelle.
    assert chat.post(team.employee, "/preferences", {"opening": "newest"}).status_code == 200
    seen = chat.get(team.employee).json()
    assert seen["preferences"] == {**usual, **mine, "opening": "newest"}
    assert seen["read_receipts"] is False
    assert chat.get(team.finance).json()["preferences"] == usual


@pytest.mark.parametrize(
    "body",
    [
        {"density": "huge"},
        {"opening": "last-read"},
        {"folded": ["elsewhere"]},
        {"folded": ["quick"] * 4},
        {"user_id": str(uuid.uuid4()), "enter_sends": False},
    ],
)
def test_unknown_preferences_are_refused(chat: Chat, team: Team, body: dict[str, object]) -> None:
    assert chat.post(team.employee, "/preferences", body).status_code == 422
