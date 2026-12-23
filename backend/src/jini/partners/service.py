"""Partenaires : statut courant, personne vue par la règle, et passage à `signed` à la fin du
scellement d'une demande de signature (§6.H, §6.I)."""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.audit.journal import Category, record_event
from jini.files.models import StoredFile
from jini.partners.models import Partner, PartnerDepartment, PartnerSignature, PartnerStatusChange
from jini.policies import partners as policy
from jini.signatures.models import SignatureRequest
from jini.vault.models import VaultAudience, VaultDocument

# Public du contrat signé au coffre-fort : la direction ; les fondateurs voient toujours les
# documents de l'entreprise (document sensible, jamais ouvert à tous).
VAULT_ROLES = ("president", "general_manager", "finance")


def member(db: Session, user_id: uuid.UUID, at: datetime) -> policy.Member:
    from jini.vault.routes import _viewer_for  # rôles et pôles en cours, calculés une fois

    viewer = _viewer_for(db, user_id, at)
    return policy.Member(id=user_id, roles=viewer.roles, departments=viewer.departments)


def statuses(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    """Dernier statut de chaque fiche."""
    found: dict[uuid.UUID, str] = {}
    if ids:
        for partner_id, status in db.execute(
            select(PartnerStatusChange.partner_id, PartnerStatusChange.status)
            .where(PartnerStatusChange.partner_id.in_(ids))
            .order_by(PartnerStatusChange.seq)
        ):
            found[partner_id] = status
    return found


def departments_of(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, frozenset[uuid.UUID]]:
    found: dict[uuid.UUID, set[uuid.UUID]] = {}
    if ids:
        for row in db.scalars(
            select(PartnerDepartment).where(PartnerDepartment.partner_id.in_(ids))
        ):
            found.setdefault(row.partner_id, set()).add(row.department_id)
    return {k: frozenset(v) for k, v in found.items()}


def as_policy(db: Session, row: Partner) -> policy.Partner:
    return policy.Partner(
        referent=row.referent_id,
        departments=departments_of(db, [row.id]).get(row.id, frozenset()),
        status=statuses(db, [row.id]).get(row.id, "targeted"),
    )


def on_sealed(db: Session, request: SignatureRequest, signed: StoredFile, at: datetime) -> None:
    """Fin du scellement : le partenaire lié passe à `signed`, et le PDF signé va au
    coffre-fort (contrat, document sensible). Sans lien, rien."""
    link = db.get(PartnerSignature, request.id)
    if link is None:
        return
    partner = db.get(Partner, link.partner_id)
    if partner is None:
        return
    db.add(
        PartnerStatusChange(
            partner_id=partner.id,
            status="signed",
            reason="Signé électroniquement dans Jini",
            actor_id=None,
            request_id=request.id,
            changed_at=at,
        )
    )
    document = VaultDocument(
        title=f"Partenariat {partner.name} (signé)"[:160],
        category="contract",
        confidentiality="founders",
        audience_set=True,
        sensitive=True,
        file_id=signed.id,
        added_by=request.created_by,
        added_at=at,
    )
    db.add(document)
    db.flush()
    for role in VAULT_ROLES:
        db.add(VaultAudience(document_id=document.id, role=role))
    record_event(
        db,
        category=Category.BUSINESS,
        action="partner.signed",
        actor_id=None,
        resource_type="partner",
        resource_id=partner.id,
        occurred_at=at,
        after={"signature_request_id": request.id, "vault_document_id": document.id},
    )
