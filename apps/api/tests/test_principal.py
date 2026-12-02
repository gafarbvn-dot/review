"""Record-scope evaluation (unit tests, no database)."""

import uuid

from gbo_api.modules.identity.principal import Grant, Principal

ME = uuid.uuid4()
GUJARAT = uuid.uuid4()
MAHARASHTRA = uuid.uuid4()
PLANT = uuid.uuid4()


def principal(*grants: Grant) -> Principal:
    return Principal(
        employee_id=ME,
        employee_code="E",
        full_name="E",
        auth_method="dev",
        roles=frozenset(g.role for g in grants),
        grants=grants,
    )


def test_company_scope_allows_everything() -> None:
    p = principal(Grant("executive", "crm.view", "company", None))
    assert p.scope_for("crm.view").allows(territory_id=MAHARASHTRA)
    assert p.has_company_scope("crm.view")


def test_territory_scope_limits_to_its_territory() -> None:
    p = principal(Grant("sales_executive", "crm.view", "territory", GUJARAT))
    scope = p.scope_for("crm.view")
    assert scope.allows(territory_id=GUJARAT)
    assert not scope.allows(territory_id=MAHARASHTRA)
    assert not scope.allows()  # record with no territory is not visible
    assert not p.has_company_scope("crm.view")


def test_facility_scope() -> None:
    p = principal(Grant("warehouse_operator", "inventory.view", "facility", PLANT))
    assert p.scope_for("inventory.view").allows(facility_id=PLANT)
    assert not p.scope_for("inventory.view").allows(facility_id=uuid.uuid4())


def test_assigned_records_scope_only_own_records() -> None:
    p = principal(Grant("sales_executive", "crm.view", "assigned_records", None))
    scope = p.scope_for("crm.view")
    assert scope.allows(owner_employee_id=ME)
    assert not scope.allows(owner_employee_id=uuid.uuid4())


def test_scopes_union_across_grants() -> None:
    p = principal(
        Grant("sales_executive", "crm.view", "territory", GUJARAT),
        Grant("sales_executive", "crm.view", "assigned_records", None),
    )
    scope = p.scope_for("crm.view")
    assert scope.allows(territory_id=GUJARAT)
    assert scope.allows(territory_id=MAHARASHTRA, owner_employee_id=ME)


def test_scope_is_per_permission() -> None:
    p = principal(Grant("sales_executive", "crm.view", "company", None))
    assert p.scope_for("finance.view").is_empty
    assert not p.has_permission("finance.view")
