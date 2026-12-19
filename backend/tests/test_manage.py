"""Server administration commands (recovery path when email is not configured)."""

from __future__ import annotations

import pytest

from app import manage

from .conftest import PASSWORD, USERS, Role

NEW = "admin chosen password"


@pytest.fixture
def cli(clients, monkeypatch):
    monkeypatch.setattr(manage, "SessionLocal", clients.factory)
    monkeypatch.setattr(manage, "engine", clients.engine)
    answers = iter(["short", "short", NEW, "typo password!!", NEW, NEW])
    monkeypatch.setattr(manage.getpass, "getpass", lambda _prompt="": next(answers))
    return clients


def _login(clients, email, password):
    return clients.anonymous().post("/api/auth/login", json={"email": email, "password": password})


def test_reset_password_from_the_server(cli, capsys):
    other_device = cli.as_role(Role.STAFF)
    manage.main(["reset-password", "--email", USERS[Role.STAFF]])
    assert "Password changed" in capsys.readouterr().out
    assert _login(cli, USERS[Role.STAFF], PASSWORD).status_code == 401
    assert _login(cli, USERS[Role.STAFF], NEW).status_code == 200
    assert other_device.get("/api/auth/me").status_code == 401


def test_add_owner_to_an_imported_workspace(cli, capsys):
    manage.main(["add-owner", "--business-id", "1", "--email", "New.Admin@Shop.Example", "--name", "Admin"])
    assert "now an owner of Test Traders" in capsys.readouterr().out
    r = _login(cli, "new.admin@shop.example", NEW)
    assert r.status_code == 200 and r.json()["role"] == "owner"
    manage.main(["list-businesses"])
    assert "Test Traders  members: 4" in capsys.readouterr().out


def test_unknown_targets_are_refused(cli):
    with pytest.raises(SystemExit):
        manage.main(["reset-password", "--email", "nobody@shop.example"])
    with pytest.raises(SystemExit):
        manage.main(["add-owner", "--business-id", "999", "--email", "a@b.example"])
