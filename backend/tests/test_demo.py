"""Demo workspaces: private, temporary and never mixed with customer data."""

from __future__ import annotations

import dataclasses
from datetime import timedelta

from sqlalchemy import func, select, update

from app.config import settings
from app.models import Business, Product, Sale, User
from app.routers import auth as auth_router
from app.services import accounts, demo


def _start(clients):
    c = clients.anonymous()
    r = c.post("/api/demo")
    assert r.status_code == 201, r.text
    return c, r.json()


def test_demo_gives_a_private_sample_workspace(clients):
    c, me = _start(clients)
    assert me["business"]["is_demo"] is True and me["role"] == "owner" and me["user"]["is_demo"] is True
    assert me["user"]["email"].endswith("@demo.invalid")
    assert c.get("/api/products").json()["total"] == 40
    assert c.get("/api/dashboard").json()["kpis"]["revenue"] > 0
    cookie = c.post("/api/auth/logout").headers.get("set-cookie", "")
    assert "chaincast_session" in cookie


def test_session_cookie_lasts_as_long_as_the_demo(clients):
    r = clients.anonymous().post("/api/demo")
    max_age = int(r.headers["set-cookie"].split("Max-Age=")[1].split(";")[0])
    assert abs(max_age - settings.demo_hours * 3600) < 120


def test_each_visitor_gets_their_own_copy(clients):
    a, me_a = _start(clients)
    b, me_b = _start(clients)
    assert me_a["business"]["id"] != me_b["business"]["id"]
    a.post("/api/suppliers", json={"name": "Only In Visitor A", "lead_time_days": 3})
    pid = a.get("/api/products").json()["items"][0]["id"]
    a.delete(f"/api/products/{pid}")  # refused (has history) but must not matter to B either
    assert all(s["name"] != "Only In Visitor A" for s in b.get("/api/suppliers").json())
    assert b.get(f"/api/products/{pid}").status_code == 404  # A's ids mean nothing to B


def test_demo_data_never_reaches_customer_accounts(clients):
    _start(clients)
    customer = clients.anonymous()
    customer.post("/api/auth/signup", json={"full_name": "Real Customer", "email": "real@shop.example",
                                            "password": "real long password"})
    me = customer.post("/api/businesses", json={"name": "Real Shop", "industry": "Retail shop",
                                                "country": "IN", "currency": "INR"}).json()
    assert [m["business_name"] for m in me["memberships"]] == ["Real Shop"]
    assert customer.get("/api/products").json()["total"] == 0
    assert customer.get("/api/sales").json()["total"] == 0


def test_demo_accounts_are_restricted(clients):
    c, _ = _start(clients)
    assert c.post("/api/businesses", json={"name": "Mine", "industry": "Retail shop", "country": "IN",
                                           "currency": "INR"}).status_code == 403
    assert c.post("/api/team/invitations", json={"email": "x@y.example", "role": "staff"}).status_code == 403
    assert c.post("/api/auth/change-password", json={"current_password": "x",
                                                     "new_password": "long new password"}).status_code == 400
    # A demo identity can never sign in with a password or receive reset emails.
    me = c.get("/api/auth/me").json()
    anon = clients.anonymous()
    # The reserved .invalid domain fails email validation before any lookup happens.
    login = anon.post("/api/auth/login", json={"email": me["user"]["email"], "password": "anything at all"})
    assert login.status_code in (401, 422)
    anon.post("/api/auth/forgot-password", json={"email": me["user"]["email"]})
    from app.services import email
    assert not email.OUTBOX


def test_signing_up_from_the_demo_starts_a_clean_account(clients):
    c, _ = _start(clients)
    r = c.post("/api/auth/signup", json={"full_name": "Convert", "email": "convert@shop.example",
                                         "password": "convert long password"})
    assert r.status_code == 201
    assert r.json()["business"] is None and r.json()["memberships"] == []


def test_expired_demos_lose_access_and_are_deleted(clients):
    c, me = _start(clients)
    bid = me["business"]["id"]
    with clients.factory() as s:
        s.execute(update(Business).where(Business.id == bid)
                  .values(expires_at=accounts.utcnow() - timedelta(seconds=1)))
        s.commit()
    assert c.get("/api/products").status_code == 403
    with clients.factory() as s:
        assert demo.cleanup_expired(s) == 1
        assert s.get(Business, bid) is None
        assert s.scalar(select(func.count(Sale.id)).where(Sale.business_id == bid)) == 0
        assert s.scalar(select(func.count(Product.id)).where(Product.business_id == bid)) == 0
        assert s.scalar(select(func.count(User.id)).where(User.is_demo.is_(True))) == 0
        # The customer business is untouched.
        assert s.scalar(select(func.count(Sale.id)).where(Sale.business_id == 1)) > 0
    assert c.get("/api/auth/me").status_code == 401


def test_demo_capacity_and_rate_limits(clients, monkeypatch):
    monkeypatch.setattr(demo, "settings", dataclasses.replace(settings, demo_max_active=1))
    _start(clients)
    assert clients.anonymous().post("/api/demo").status_code == 503
    monkeypatch.setattr(demo, "settings", settings)
    for _ in range(3):
        clients.anonymous().post("/api/demo")
    assert clients.anonymous().post("/api/demo").status_code == 429


def test_demo_can_be_turned_off(clients, monkeypatch):
    monkeypatch.setattr(auth_router, "settings", dataclasses.replace(settings, demo_enabled=False))
    assert clients.anonymous().post("/api/demo").status_code == 404
