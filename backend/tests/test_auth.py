"""Sign-up, sign-in, sessions, password recovery and request forgery protection."""

from __future__ import annotations

import re
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.config import settings
from app.models import AuthSession, PasswordReset, User
from app.security import token_digest
from app.services import accounts, email

from .conftest import PASSWORD, USERS, Role

PUBLIC = {
    ("GET", "/api/health"), ("GET", "/api/auth/config"), ("POST", "/api/auth/signup"),
    ("POST", "/api/auth/login"), ("POST", "/api/auth/logout"), ("POST", "/api/auth/forgot-password"),
    ("POST", "/api/auth/reset-password"), ("POST", "/api/invitations/lookup"), ("POST", "/api/invitations/accept"), ("POST", "/api/demo"),
}
NEW_PASSWORD = "a different long passphrase"


def _signup(c, email_address="new.owner@shop.example", password="plenty long password", name="Asha Rao"):
    return c.post("/api/auth/signup", json={"full_name": name, "email": email_address, "password": password})


def _login(c, email_address=USERS[Role.OWNER], password=PASSWORD):
    return c.post("/api/auth/login", json={"email": email_address, "password": password})


def api_routes(app):
    """Every API endpoint, from the OpenAPI schema (includes nested routers)."""
    for path, ops in app.openapi()["paths"].items():
        for method in ops:
            if method.upper() in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                yield method.upper(), path


def test_every_business_endpoint_requires_sign_in(clients):
    anon = clients.anonymous()
    checked = 0
    for method, path in api_routes(clients.app):
        if (method, path) in PUBLIC:
            continue
        url = re.sub(r"\{[^}]+\}", "1", path)
        r = anon.request(method, url, json={})
        assert r.status_code == 401, f"{method} {path} -> {r.status_code}"
        checked += 1
    assert checked > 40


def test_signup_creates_account_and_session(clients):
    c = clients.anonymous()
    r = _signup(c, email_address="  New.Owner@Shop.Example ")
    assert r.status_code == 201
    body = r.json()
    assert body["user"]["email"] == "new.owner@shop.example"
    assert body["business"] is None and body["permissions"] == []
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "samesite=lax" in cookie.lower()
    assert c.get("/api/auth/me").status_code == 200
    # Signed in but no business yet: business data is off limits.
    r = c.get("/api/products")
    assert r.status_code == 403 and "business" in r.json()["detail"]


def test_signup_validation(clients):
    c = clients.anonymous()
    weak = _signup(c, password="short")
    assert weak.status_code == 422 and weak.json()["errors"][0]["message"].startswith("Use at least")
    assert _signup(c, password="password123").status_code == 422
    same = _signup(c, email_address="longemail@x.example", password="longemail@x.example")
    assert same.status_code == 422
    assert _signup(c, email_address="not-an-email").status_code == 422
    dup = _signup(c, email_address=USERS[Role.OWNER].upper())
    assert dup.status_code == 409


def test_passwords_and_session_tokens_are_not_stored_in_clear(clients):
    c = clients.anonymous()
    _signup(c)
    token = c.cookies.get(settings.session_cookie)
    with clients.factory() as s:
        user = s.scalar(select(User).where(User.email == "new.owner@shop.example"))
        assert user.password_hash.startswith("scrypt$") and "plenty" not in user.password_hash
        stored = s.scalars(select(AuthSession.token_hash).where(AuthSession.user_id == user.id)).all()
        assert stored == [token_digest(token)]


def test_login_and_logout(clients):
    c = clients.anonymous()
    r = _login(c)
    assert r.status_code == 200
    assert r.json()["business"]["name"] == "Test Traders" and r.json()["role"] == "owner"
    assert c.get("/api/products").status_code == 200
    old = c.cookies.get(settings.session_cookie)
    assert c.post("/api/auth/logout").status_code == 204
    c.cookies.set(settings.session_cookie, old)  # replaying the old cookie must not work
    assert c.get("/api/auth/me").status_code == 401


def test_login_failures_are_generic(clients):
    c = clients.anonymous()
    wrong = _login(c, password="not the password")
    unknown = _login(c, email_address="nobody@nowhere.example")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": "Incorrect email or password"}


def test_login_is_rate_limited_per_account(clients):
    c = clients.anonymous()
    for _ in range(8):
        assert _login(c, password="wrong password!").status_code == 401
    blocked = _login(c)  # even the right password is refused while locked
    assert blocked.status_code == 429 and int(blocked.headers["Retry-After"]) > 0
    # Other accounts are unaffected.
    assert _login(c, email_address=USERS[Role.STAFF]).status_code == 200


def test_deactivated_user_cannot_sign_in_or_use_sessions(clients):
    c = clients.as_role(Role.STAFF)
    with clients.factory() as s:
        s.execute(update(User).where(User.email == USERS[Role.STAFF]).values(is_active=False))
        s.commit()
    assert c.get("/api/auth/me").status_code == 401
    assert _login(clients.anonymous(), email_address=USERS[Role.STAFF]).status_code == 401


def test_expired_session_is_rejected(clients):
    c = clients.as_role(Role.OWNER)
    with clients.factory() as s:
        s.execute(update(AuthSession).values(expires_at=accounts.utcnow() - timedelta(seconds=1)))
        s.commit()
    assert c.get("/api/auth/me").status_code == 401


def test_forged_or_tampered_cookie_is_rejected(clients):
    c = clients.anonymous()
    c.cookies.set(settings.session_cookie, "forged-token-value-that-is-long-enough")
    assert c.get("/api/auth/me").status_code == 401
    c.cookies.set(settings.session_cookie, "x" * 5000)
    assert c.get("/api/auth/me").status_code == 401


def test_cross_site_writes_are_blocked(clients):
    c = clients.as_role(Role.OWNER)
    del c.headers["X-Requested-With"]
    r = c.post("/api/suppliers", json={"name": "CSRF Co", "lead_time_days": 3})
    assert r.status_code == 403
    c.headers["X-Requested-With"] = "chaincast"
    r = c.post("/api/suppliers", json={"name": "CSRF Co", "lead_time_days": 3},
               headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    r = c.post("/api/suppliers", json={"name": "CSRF Co", "lead_time_days": 3},
               headers={"Origin": "http://testserver"})
    assert r.status_code == 201
    # Reads are unaffected.
    assert clients.as_role(Role.OWNER).get("/api/suppliers").status_code == 200


def _reset_token() -> str:
    body = email.OUTBOX[-1]["body"]
    return re.search(r"reset-password#token=([\w-]+)", body).group(1)


def test_password_reset_flow(clients):
    c = clients.anonymous()
    other_device = clients.as_role(Role.OWNER)
    r = c.post("/api/auth/forgot-password", json={"email": USERS[Role.OWNER]})
    assert r.status_code == 202
    assert email.OUTBOX[-1]["to"] == USERS[Role.OWNER]
    assert "http://app.test/reset-password#token=" in email.OUTBOX[-1]["body"]
    token = _reset_token()

    assert c.post("/api/auth/reset-password", json={"token": token, "password": "short"}).status_code == 422
    assert c.post("/api/auth/reset-password", json={"token": token, "password": NEW_PASSWORD}).status_code == 200
    # Single use, old password dead, new password works, other sessions signed out.
    assert c.post("/api/auth/reset-password", json={"token": token, "password": NEW_PASSWORD}).status_code == 400
    assert _login(c).status_code == 401
    assert _login(c, password=NEW_PASSWORD).status_code == 200
    assert other_device.get("/api/auth/me").status_code == 401


def test_password_reset_does_not_reveal_accounts(clients):
    c = clients.anonymous()
    known = c.post("/api/auth/forgot-password", json={"email": USERS[Role.OWNER]})
    unknown = c.post("/api/auth/forgot-password", json={"email": "ghost@nowhere.example"})
    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json()
    assert [m["to"] for m in email.OUTBOX] == [USERS[Role.OWNER]]


def test_only_the_newest_reset_link_works_and_links_expire(clients):
    c = clients.anonymous()
    c.post("/api/auth/forgot-password", json={"email": USERS[Role.OWNER]})
    first = _reset_token()
    c.post("/api/auth/forgot-password", json={"email": USERS[Role.OWNER]})
    second = _reset_token()
    assert c.post("/api/auth/reset-password", json={"token": first, "password": NEW_PASSWORD}).status_code == 400
    with clients.factory() as s:
        s.execute(update(PasswordReset).values(expires_at=accounts.utcnow() - timedelta(seconds=1)))
        s.commit()
    assert c.post("/api/auth/reset-password", json={"token": second, "password": NEW_PASSWORD}).status_code == 400


def test_reset_tokens_are_stored_hashed(clients):
    clients.anonymous().post("/api/auth/forgot-password", json={"email": USERS[Role.OWNER]})
    token = _reset_token()
    with clients.factory() as s:
        assert s.scalars(select(PasswordReset.token_hash)).all() == [token_digest(token)]


def test_change_password_signs_out_other_devices(clients):
    me = clients.as_role(Role.MANAGER)
    other = clients.as_role(Role.MANAGER)
    bad = me.post("/api/auth/change-password", json={"current_password": "wrong", "new_password": NEW_PASSWORD})
    assert bad.status_code == 422
    ok = me.post("/api/auth/change-password", json={"current_password": PASSWORD, "new_password": NEW_PASSWORD})
    assert ok.status_code == 200
    assert me.get("/api/auth/me").status_code == 200
    assert other.get("/api/auth/me").status_code == 401
    assert _login(clients.anonymous(), USERS[Role.MANAGER], NEW_PASSWORD).status_code == 200


def test_profile_update_and_me_payload(client):
    r = client.patch("/api/auth/me", json={"full_name": "  Priya   Shah "})
    assert r.status_code == 200 and r.json()["user"]["full_name"] == "Priya Shah"
    me = client.get("/api/auth/me").json()
    assert me["role"] == "owner" and "manage_team" in me["permissions"]
    assert me["business"]["currency"]["code"] == "USD"
    assert me["memberships"] == [{"business_id": 1, "business_name": "Test Traders", "role": "owner",
                                  "is_demo": False}]


def test_cannot_switch_to_a_business_you_do_not_belong_to(client):
    assert client.post("/api/auth/switch", json={"business_id": 999}).status_code == 404


def test_public_config(clients):
    cfg = clients.anonymous().get("/api/auth/config").json()
    codes = [c["code"] for c in cfg["currencies"]]
    assert codes[:5] == ["INR", "USD", "GBP", "EUR", "AED"]
    assert {"code": "IN", "name": "India", "currency": "INR"} in cfg["countries"]
    assert cfg["email_enabled"] is False


@pytest.mark.parametrize("password,ok", [
    ("tenletters", True), ("ninechars", False), ("aaaaaaaaaaaa", False), ("Password123", False),
])
def test_password_policy(password, ok):
    from app.security import password_problem

    assert (password_problem(password) is None) is ok
