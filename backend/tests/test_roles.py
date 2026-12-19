"""Roles, permissions, invitations, role changes and deactivation."""

from __future__ import annotations

import re
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.models import Invitation, Membership, PurchaseOrder, User
from app.permissions import Perm
from app.services import accounts

from .conftest import BUSINESS_ID, PASSWORD, USERS, Role
from .test_auth import PUBLIC, api_routes

ACCOUNT = "account"  # any signed-in person, with or without a business
V, RS, AS, MC, MP, ID, VA, MT, MB = (Perm.VIEW, Perm.RECORD_SALES, Perm.ADJUST_STOCK, Perm.MANAGE_CATALOG,
                                     Perm.MANAGE_PURCHASING, Perm.IMPORT_DATA, Perm.VIEW_ANALYTICS,
                                     Perm.MANAGE_TEAM, Perm.MANAGE_BUSINESS)

# Every API route and the permission it needs. A new route must be added here.
MATRIX = {
    ("GET", "/api/auth/me"): ACCOUNT, ("PATCH", "/api/auth/me"): ACCOUNT,
    ("POST", "/api/auth/switch"): ACCOUNT, ("POST", "/api/auth/change-password"): ACCOUNT,
    ("POST", "/api/businesses"): ACCOUNT,
    ("GET", "/api/business"): V, ("PUT", "/api/business"): MB,
    ("GET", "/api/team"): MT, ("POST", "/api/team/invitations"): MT,
    ("DELETE", "/api/team/invitations/{invitation_id}"): MT,
    ("PATCH", "/api/team/members/{membership_id}"): MT,
    ("GET", "/api/products"): V, ("GET", "/api/products/export.csv"): V, ("GET", "/api/products/categories"): V,
    ("GET", "/api/products/{product_id}"): V, ("GET", "/api/products/{product_id}/sales-history"): V,
    ("GET", "/api/products/{product_id}/adjustments"): V, ("GET", "/api/products/{product_id}/summary"): V,
    ("POST", "/api/products"): MC, ("PUT", "/api/products/{product_id}"): MC,
    ("DELETE", "/api/products/{product_id}"): MC, ("POST", "/api/products/{product_id}/adjustments"): AS,
    ("GET", "/api/suppliers"): V, ("GET", "/api/suppliers/{supplier_id}"): V, ("POST", "/api/suppliers"): MC,
    ("PUT", "/api/suppliers/{supplier_id}"): MC, ("DELETE", "/api/suppliers/{supplier_id}"): MC,
    ("GET", "/api/sales"): V, ("POST", "/api/sales"): RS, ("POST", "/api/sales/import"): ID,
    ("GET", "/api/purchase-orders"): V, ("POST", "/api/purchase-orders"): MP,
    ("POST", "/api/purchase-orders/bulk"): MP, ("DELETE", "/api/purchase-orders/{po_id}"): MP,
    ("PATCH", "/api/purchase-orders/{po_id}"): "by-status",  # tested separately below
    ("GET", "/api/dashboard"): V, ("GET", "/api/forecast"): V, ("GET", "/api/recommendations"): MP,
    ("POST", "/api/simulate"): VA, ("GET", "/api/reports/abc"): VA, ("GET", "/api/reports/valuation"): VA,
    ("GET", "/api/reports/slow-movers"): VA, ("GET", "/api/reports/suppliers"): VA,
    ("GET", "/api/reports/monthly"): VA, ("GET", "/api/reports/insights"): VA,
    ("GET", "/api/reports/{name}/export.csv"): VA,
    ("GET", "/api/assistant/status"): V, ("POST", "/api/assistant/ask"): V,
}
ROLE_PERMS = {
    Role.STAFF: {V, RS, AS, Perm.RECEIVE_ORDERS},
    Role.MANAGER: {V, RS, AS, Perm.RECEIVE_ORDERS, MC, MP, ID, VA},
    Role.OWNER: set(Perm),
}


def test_matrix_covers_every_route(clients):
    routes = set(api_routes(clients.app)) - PUBLIC
    assert routes == set(MATRIX), f"unclassified: {routes - set(MATRIX)}; stale: {set(MATRIX) - routes}"


@pytest.mark.parametrize("role", [Role.STAFF, Role.MANAGER, Role.OWNER])
def test_permission_matrix(clients, role):
    c = clients.as_role(role)
    for (method, path), perm in MATRIX.items():
        if perm in (ACCOUNT, "by-status"):
            continue
        r = c.request(method, re.sub(r"\{[^}]+\}", "1", path), json={})
        if perm in ROLE_PERMS[role]:
            assert r.status_code not in (401, 403), f"{role.value} denied {method} {path}"
        else:
            assert r.status_code == 403, f"{role.value} allowed {method} {path} -> {r.status_code}"


def _po(clients, status_value: str) -> int:
    with clients.factory() as s:
        s.info["system"] = True
        return s.scalar(select(PurchaseOrder.id).where(PurchaseOrder.business_id == BUSINESS_ID,
                                                       PurchaseOrder.status == status_value))


def test_staff_can_receive_deliveries_but_not_place_or_cancel(clients):
    staff = clients.as_role(Role.STAFF)
    draft, ordered = _po(clients, "draft"), _po(clients, "ordered")
    assert staff.patch(f"/api/purchase-orders/{draft}", json={"status": "ordered"}).status_code == 403
    assert staff.patch(f"/api/purchase-orders/{ordered}", json={"status": "cancelled"}).status_code == 403
    assert staff.patch(f"/api/purchase-orders/{ordered}", json={"status": "received"}).status_code == 200
    manager = clients.as_role(Role.MANAGER)
    assert manager.patch(f"/api/purchase-orders/{draft}", json={"status": "ordered"}).status_code == 200


def test_assistant_respects_role(clients):
    staff = clients.as_role(Role.STAFF)
    for q in ("what should I reorder", "inventory value", "which products are overstocked"):
        assert staff.post("/api/assistant/ask", json={"question": q}).json()["intent"] == "forbidden", q
    assert staff.post("/api/assistant/ask", json={"question": "low stock"}).json()["intent"] == "low_stock"
    manager = clients.as_role(Role.MANAGER)
    assert manager.post("/api/assistant/ask", json={"question": "what should I reorder"}).json()["intent"] == "reorder"


# --- invitations -------------------------------------------------------------------


def _token(invite_url: str) -> str:
    return invite_url.split("#token=")[1]


def _invite(owner, email_address, role="staff"):
    r = owner.post("/api/team/invitations", json={"email": email_address, "role": role})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["invite_url"].startswith("http://app.test/invite#token=")
    return _token(body["invite_url"])


def test_invite_new_person_who_creates_an_account(clients, client):
    token = _invite(client, "Ravi@Shop.Example", "manager")
    anon = clients.anonymous()
    info = anon.post("/api/invitations/lookup", json={"token": token}).json()
    assert info == {"business_name": "Test Traders", "email": "ravi@shop.example", "role": "manager",
                    "invited_by": "Owner User", "account_exists": False}
    missing = anon.post("/api/invitations/accept", json={"token": token})
    assert missing.status_code == 422
    r = anon.post("/api/invitations/accept", json={"token": token, "full_name": "Ravi Kumar",
                                                   "password": "ravi's long password"})
    assert r.status_code == 200
    assert r.json()["role"] == "manager" and r.json()["business"]["id"] == BUSINESS_ID
    assert anon.get("/api/products").status_code == 200
    # Links are single use.
    assert clients.anonymous().post("/api/invitations/lookup", json={"token": token}).status_code == 400
    team = client.get("/api/team").json()
    assert any(m["email"] == "ravi@shop.example" and m["role"] == "manager" for m in team["members"])
    assert team["invitations"] == []


def test_existing_account_must_sign_in_as_the_invited_email(clients, client):
    # Someone with their own business is invited to join Test Traders.
    other = clients.anonymous()
    other.post("/api/auth/signup", json={"full_name": "Meera", "email": "meera@else.example",
                                         "password": "meera long password"})
    other.post("/api/businesses", json={"name": "Meera Mart", "industry": "Retail shop", "country": "IN",
                                        "currency": "INR"})
    token = _invite(client, "meera@else.example")
    anon = clients.anonymous()
    assert anon.post("/api/invitations/lookup", json={"token": token}).json()["account_exists"] is True
    assert anon.post("/api/invitations/accept", json={"token": token, "full_name": "X",
                                                      "password": "attacker password!"}).status_code == 409
    wrong = clients.as_role(Role.STAFF)
    assert wrong.post("/api/invitations/accept", json={"token": token}).status_code == 403
    r = other.post("/api/invitations/accept", json={"token": token})
    assert r.status_code == 200 and r.json()["business"]["name"] == "Test Traders"
    assert {m["business_name"] for m in r.json()["memberships"]} == {"Meera Mart", "Test Traders"}


def test_revoked_replaced_and_expired_invitations_stop_working(clients, client):
    anon = clients.anonymous()
    first = _invite(client, "temp@shop.example")
    second = _invite(client, "temp@shop.example")  # re-invite replaces the first link
    assert anon.post("/api/invitations/lookup", json={"token": first}).status_code == 400
    inv_id = client.get("/api/team").json()["invitations"][0]["id"]
    assert client.delete(f"/api/team/invitations/{inv_id}").status_code == 204
    assert anon.post("/api/invitations/lookup", json={"token": second}).status_code == 400
    third = _invite(client, "late@shop.example")
    with clients.factory() as s:
        s.execute(update(Invitation).values(expires_at=accounts.utcnow() - timedelta(seconds=1)))
        s.commit()
    assert anon.post("/api/invitations/accept", json={"token": third, "full_name": "L",
                                                      "password": "late long password"}).status_code == 400
    assert anon.post("/api/invitations/lookup", json={"token": "x" * 43}).status_code == 400


def test_cannot_invite_an_existing_member(client):
    r = client.post("/api/team/invitations", json={"email": USERS[Role.STAFF], "role": "manager"})
    assert r.status_code == 409


# --- role changes and deactivation -------------------------------------------------


def _membership_id(client, email_address):
    return next(m["id"] for m in client.get("/api/team").json()["members"] if m["email"] == email_address)


def test_role_change_takes_effect_immediately(clients, client):
    manager = clients.as_role(Role.MANAGER)
    assert manager.get("/api/recommendations").status_code == 200
    mid = _membership_id(client, USERS[Role.MANAGER])
    r = client.patch(f"/api/team/members/{mid}", json={"role": "staff"})
    assert r.status_code == 200 and r.json()["role"] == "staff"
    assert manager.get("/api/recommendations").status_code == 403
    assert manager.get("/api/auth/me").json()["role"] == "staff"


def test_deactivation_removes_access_and_reactivation_restores_it(clients, client):
    staff = clients.as_role(Role.STAFF)
    mid = _membership_id(client, USERS[Role.STAFF])
    assert client.patch(f"/api/team/members/{mid}", json={"is_active": False}).status_code == 200
    assert staff.get("/api/products").status_code == 403
    me = staff.get("/api/auth/me").json()
    assert me["business"] is None and me["memberships"] == []
    # Signing in again does not bring the access back.
    fresh = clients.anonymous()
    assert fresh.post("/api/auth/login", json={"email": USERS[Role.STAFF], "password": PASSWORD}).json()[
        "business"] is None
    assert client.patch(f"/api/team/members/{mid}", json={"is_active": True}).status_code == 200
    assert staff.post("/api/auth/switch", json={"business_id": BUSINESS_ID}).status_code == 200
    assert staff.get("/api/products").status_code == 200


def test_owners_cannot_change_themselves(client):
    mid = _membership_id(client, USERS[Role.OWNER])
    assert client.patch(f"/api/team/members/{mid}", json={"role": "staff"}).status_code == 400
    assert client.patch(f"/api/team/members/{mid}", json={"is_active": False}).status_code == 400


def test_promoted_owner_can_manage_the_team(clients, client):
    mid = _membership_id(client, USERS[Role.MANAGER])
    client.patch(f"/api/team/members/{mid}", json={"role": "owner"})
    second_owner = clients.as_role(Role.MANAGER)
    assert second_owner.get("/api/team").status_code == 200
    first_owner_id = _membership_id(client, USERS[Role.OWNER])
    assert second_owner.patch(f"/api/team/members/{first_owner_id}", json={"role": "manager"}).status_code == 200


def test_team_management_is_confined_to_your_business(clients, client):
    other = clients.anonymous()
    other.post("/api/auth/signup", json={"full_name": "Zed", "email": "zed@else.example",
                                         "password": "zed long password!"})
    other.post("/api/businesses", json={"name": "Zed Store", "industry": "Retail shop", "country": "GB",
                                        "currency": "GBP"})
    staff_mid = _membership_id(client, USERS[Role.STAFF])
    _invite(client, "someone@shop.example")
    inv_id = client.get("/api/team").json()["invitations"][0]["id"]
    assert other.patch(f"/api/team/members/{staff_mid}", json={"is_active": False}).status_code == 404
    assert other.delete(f"/api/team/invitations/{inv_id}").status_code == 404
    assert [m["email"] for m in other.get("/api/team").json()["members"]] == ["zed@else.example"]
    with clients.factory() as s:
        assert s.scalar(select(Membership.is_active).where(Membership.id == staff_mid)) is True


def test_member_update_validation(client):
    mid = _membership_id(client, USERS[Role.STAFF])
    assert client.patch(f"/api/team/members/{mid}", json={}).status_code == 422
    assert client.patch(f"/api/team/members/{mid}", json={"role": "admin"}).status_code == 422
    assert client.patch("/api/team/members/9999", json={"role": "staff"}).status_code == 404


def test_deactivated_account_cannot_accept_invitations(clients, client):
    token = _invite(client, "blocked@shop.example")
    anon = clients.anonymous()
    anon.post("/api/invitations/accept", json={"token": token, "full_name": "B", "password": "blocked long pw!"})
    with clients.factory() as s:
        s.execute(update(User).where(User.email == "blocked@shop.example").values(is_active=False))
        s.commit()
    assert anon.get("/api/auth/me").status_code == 401
