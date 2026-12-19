"""Settings that only matter behind a production proxy (Render)."""

from __future__ import annotations

import contextlib

import pytest

from app.config import Settings, settings


@contextlib.contextmanager
def setting(name: str, value):
    old = getattr(settings, name)
    object.__setattr__(settings, name, value)
    try:
        yield
    finally:
        object.__setattr__(settings, name, old)


def forgot(c, **headers):
    return c.post("/api/auth/forgot-password", json={"email": "someone@shop.example"}, headers=headers)


def test_forged_forwarded_for_does_not_escape_rate_limits(clients):
    """X-Forwarded-For is client-controlled, so changing it must not reset the limit."""
    c = clients.anonymous()
    codes = [forgot(c, **{"X-Forwarded-For": f"203.0.113.{i}"}).status_code for i in range(11)]
    assert codes[:10] == [202] * 10 and codes[10] == 429


def test_trusted_client_ip_header_separates_real_clients(clients):
    c = clients.anonymous()
    with setting("client_ip_header", "CF-Connecting-IP"):
        for _ in range(10):
            assert forgot(c, **{"CF-Connecting-IP": "198.51.100.1"}).status_code == 202
        assert forgot(c, **{"CF-Connecting-IP": "198.51.100.1"}).status_code == 429
        # A different real client is unaffected; forged X-Forwarded-For is still ignored.
        assert forgot(c, **{"CF-Connecting-IP": "198.51.100.2", "X-Forwarded-For": "198.51.100.1"}).status_code == 202


def test_hsts_only_in_production(client):
    assert "Strict-Transport-Security" not in client.get("/api/health").headers
    with setting("environment", "production"):
        assert client.get("/api/health").headers["Strict-Transport-Security"].startswith("max-age=31536000")


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({"RENDER_EXTERNAL_URL": "https://chaincast.onrender.com/"}, "https://chaincast.onrender.com"),
        ({"RENDER_EXTERNAL_URL": "https://x.onrender.com", "CHAINCAST_PUBLIC_URL": "https://app.example"}, "https://app.example"),
        ({}, "http://localhost:5173"),
    ],
)
def test_public_url_falls_back_to_render_address(monkeypatch, env, expected):
    for key in ("RENDER_EXTERNAL_URL", "CHAINCAST_PUBLIC_URL"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    assert Settings().public_url == expected


def test_missing_trusted_header_falls_back_and_warns_once(clients, caplog, monkeypatch):
    from app.routers import auth

    monkeypatch.setattr(auth, "_missing_ip_header_logged", False)
    c = clients.anonymous()
    with setting("client_ip_header", "CF-Connecting-IP"), caplog.at_level("WARNING", logger="chaincast.auth"):
        assert forgot(c).status_code == 202
        assert forgot(c).status_code == 202
    warnings = [r for r in caplog.records if "CF-Connecting-IP header missing" in r.getMessage()]
    assert len(warnings) == 1
