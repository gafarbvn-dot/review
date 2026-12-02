"""Duplicate detection for leads and organisations.

D2 default: a record is a *possible* duplicate when any normalised phone, email,
GSTIN or organisation name matches exactly. Nothing is ever merged automatically:
matches are stored in crm.lead_duplicate_matches for a person to confirm or dismiss.

Matching deliberately ignores the caller's record scope - a sales executive must
not be able to create a second account for another territory's customer. The
match only reveals the other record's name and number.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field

from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from gbo_api.modules.crm.models import Contact, Lead, Organisation

CLOSED_LEAD_STATUSES = ("converted", "lost", "junk")


@dataclass(frozen=True)
class MatchKeys:
    phones: frozenset[str] = frozenset()
    emails: frozenset[str] = frozenset()
    gstins: frozenset[str] = frozenset()
    names: frozenset[str] = frozenset()

    @classmethod
    def of(
        cls,
        *,
        phones: Iterable[str | None] = (),
        emails: Iterable[str | None] = (),
        gstins: Iterable[str | None] = (),
        names: Iterable[str | None] = (),
    ) -> MatchKeys:
        return cls(
            phones=frozenset(p for p in phones if p),
            emails=frozenset(e for e in emails if e),
            gstins=frozenset(g for g in gstins if g),
            names=frozenset(n for n in names if n),
        )

    @property
    def empty(self) -> bool:
        return not (self.phones or self.emails or self.gstins or self.names)

    def lock_tokens(self) -> list[str]:
        return sorted(
            [f"phone:{p}" for p in self.phones]
            + [f"email:{e}" for e in self.emails]
            + [f"gstin:{g}" for g in self.gstins]
            + [f"name:{n}" for n in self.names]
        )


@dataclass
class Candidate:
    organisation_id: uuid.UUID | None = None
    lead_id: uuid.UUID | None = None
    label: str = ""
    reasons: set[str] = field(default_factory=set)


def lock_keys(session: Session, keys: MatchKeys) -> None:
    """Serialise concurrent creations that share a match key (held until commit).

    Without this, two simultaneous captures of the same phone number could both
    see "no match" and both create records.
    """
    for token in keys.lock_tokens():
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:token, 0))"),
            {"token": f"crm-match:{token}"},
        )


def find_organisation_matches(session: Session, keys: MatchKeys) -> list[Candidate]:
    if keys.empty:
        return []
    found: dict[uuid.UUID, Candidate] = {}

    def add(org_id: uuid.UUID, label: str, reason: str) -> None:
        found.setdefault(org_id, Candidate(organisation_id=org_id, label=label)).reasons.add(reason)

    org_conditions = []
    if keys.phones:
        org_conditions.append(Organisation.phone_normalised.in_(keys.phones))
    if keys.emails:
        org_conditions.append(Organisation.email_normalised.in_(keys.emails))
    if keys.gstins:
        org_conditions.append(Organisation.gstin.in_(keys.gstins))
    if keys.names:
        org_conditions.append(Organisation.name_normalised.in_(keys.names))
    for org in session.scalars(select(Organisation).where(or_(*org_conditions))):
        if org.phone_normalised in keys.phones:
            add(org.id, org.legal_name, "phone")
        if org.email_normalised in keys.emails:
            add(org.id, org.legal_name, "email")
        if org.gstin in keys.gstins:
            add(org.id, org.legal_name, "gstin")
        if org.name_normalised in keys.names:
            add(org.id, org.legal_name, "organisation_name")

    contact_conditions = []
    if keys.phones:
        contact_conditions += [
            Contact.phone_normalised.in_(keys.phones),
            Contact.whatsapp_normalised.in_(keys.phones),
        ]
    if keys.emails:
        contact_conditions.append(Contact.email_normalised.in_(keys.emails))
    if contact_conditions:
        rows = session.execute(
            select(Contact, Organisation.legal_name)
            .join(Organisation, Organisation.id == Contact.organisation_id)
            .where(Contact.is_active, or_(*contact_conditions))
        )
        for contact, org_name in rows:
            if (
                contact.phone_normalised in keys.phones
                or contact.whatsapp_normalised in keys.phones
            ):
                add(contact.organisation_id, org_name, "contact_phone")
            if contact.email_normalised in keys.emails:
                add(contact.organisation_id, org_name, "contact_email")
    return list(found.values())


def find_lead_matches(
    session: Session, keys: MatchKeys, *, exclude_lead_id: uuid.UUID | None = None
) -> list[Candidate]:
    """Open leads (not converted, lost or junk) sharing a key."""
    conditions = []
    if keys.phones:
        conditions.append(Lead.phone_normalised.in_(keys.phones))
    if keys.emails:
        conditions.append(Lead.email_normalised.in_(keys.emails))
    if keys.gstins:
        conditions.append(Lead.gstin.in_(keys.gstins))
    if keys.names:
        conditions.append(Lead.organisation_name_normalised.in_(keys.names))
    if not conditions:
        return []
    query = select(Lead).where(Lead.status.not_in(CLOSED_LEAD_STATUSES), or_(*conditions))
    if exclude_lead_id is not None:
        query = query.where(Lead.id != exclude_lead_id)
    result: list[Candidate] = []
    for lead in session.scalars(query):
        reasons = set()
        if lead.phone_normalised in keys.phones:
            reasons.add("phone")
        if lead.email_normalised in keys.emails:
            reasons.add("email")
        if lead.gstin in keys.gstins:
            reasons.add("gstin")
        if lead.organisation_name_normalised in keys.names:
            reasons.add("organisation_name")
        label = f"{lead.lead_number} · {lead.contact_name or lead.organisation_name or ''}"
        result.append(Candidate(lead_id=lead.id, label=label.strip(" ·"), reasons=reasons))
    return result


def lead_keys(lead: Lead) -> MatchKeys:
    return MatchKeys.of(
        phones=[lead.phone_normalised],
        emails=[lead.email_normalised],
        gstins=[lead.gstin],
        names=[lead.organisation_name_normalised],
    )
