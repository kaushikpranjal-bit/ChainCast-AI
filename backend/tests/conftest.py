"""Test fixtures.

A database is built once per session from the migrations, with one business
("Test Traders") holding the sample data and three members: an owner, a
manager and a staff member. Each test gets its own copy of that file, so tests
are isolated and can change data freely. API clients are signed in with a real
session cookie and send the same anti-CSRF header as the web app.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

# Configure before the app is imported.
_TMP = Path(tempfile.mkdtemp(prefix="chaincast-tests-"))
os.environ["CHAINCAST_DATABASE_URL"] = f"sqlite:///{(_TMP / 'unused.db').as_posix()}"
os.environ["OLLAMA_ENABLED"] = "false"
os.environ["CHAINCAST_FRONTEND_DIST"] = str(_TMP / "no-frontend")
os.environ["CHAINCAST_SCRYPT_N"] = "1024"  # fast hashing for tests; production uses 2**15
os.environ["CHAINCAST_PUBLIC_URL"] = "http://app.test"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, event, select  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

from app import migrate  # noqa: E402
from app.config import settings  # noqa: E402
from app.database import bind_tenant, get_db  # noqa: E402
from app.main import CSRF_HEADER, CSRF_VALUE, create_app  # noqa: E402
from app.models import Business, Membership, Role, User  # noqa: E402
from app.security import hash_password, limiter  # noqa: E402
from app.services import cache  # noqa: E402
from app.seed import seed  # noqa: E402
from app.services import accounts, email  # noqa: E402

BUSINESS_ID = 1
PASSWORD = "correct horse battery"
USERS = {
    Role.OWNER: "owner@test.example",
    Role.MANAGER: "manager@test.example",
    Role.STAFF: "staff@test.example",
}


def _engine(path: Path):
    engine = create_engine(f"sqlite:///{path.as_posix()}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _fk(dbapi_conn, _):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    return engine


def _add_business(db: Session, business_id: int = BUSINESS_ID, name: str = "Test Traders",
                  prefix: str = "") -> None:
    db.add(Business(id=business_id, name=name, industry="Electronics", country="US",
                    currency="USD", is_demo=False))
    db.flush()
    pw = hash_password(PASSWORD)
    for role, mail in USERS.items():
        user = User(email=prefix + mail, full_name=f"{role.value.title()} User", password_hash=pw,
                    is_active=True, is_demo=False)
        db.add(user)
        db.flush()
        db.add(Membership(user_id=user.id, business_id=business_id, role=role, is_active=True))
    db.commit()


@pytest.fixture(scope="session")
def template_db() -> Path:
    path = _TMP / "template.db"
    engine = _engine(path)
    migrate.upgrade(engine)
    with Session(engine) as db:
        _add_business(db)
        seed(db, BUSINESS_ID)
    engine.dispose()
    return path


def _session_factory(path: Path):
    engine = _engine(path)
    if not path.exists():
        migrate.upgrade(engine)
        with Session(engine) as db:
            _add_business(db)
    return engine, sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.fixture(autouse=True)
def _fresh_limits():
    limiter.clear()
    email.OUTBOX.clear()
    cache.clear()  # each test gets a fresh database copy
    yield


@pytest.fixture
def db_path(template_db: Path, tmp_path: Path) -> Path:
    target = tmp_path / "test.db"
    shutil.copy(template_db, target)
    yield target
    _remove_db(target)


def _remove_db(path: Path) -> None:
    """Delete a test database once its engines are disposed; pytest keeps old runs' folders."""
    for name in (path.name, path.name + "-wal", path.name + "-shm"):
        try:
            (path.parent / name).unlink(missing_ok=True)
        except PermissionError:  # still open on Windows; pytest's own cleanup gets it later
            pass


@pytest.fixture
def db(db_path: Path):
    engine, factory = _session_factory(db_path)
    session = factory()
    bind_tenant(session, BUSINESS_ID)
    yield session
    session.close()
    engine.dispose()


class Clients:
    """Builds API clients against one database file."""

    def __init__(self, path: Path):
        self.engine, self.factory = _session_factory(path)
        self.app = create_app()

        def override():
            s = self.factory()
            try:
                yield s
            finally:
                s.close()

        self.app.dependency_overrides[get_db] = override

    def anonymous(self) -> TestClient:
        c = TestClient(self.app)
        c.headers[CSRF_HEADER] = CSRF_VALUE
        return c

    def signed_in(self, email_address: str, business_id: int | None = BUSINESS_ID) -> TestClient:
        with self.factory() as s:
            user = s.scalar(select(User).where(User.email == email_address))
            token = accounts.create_session(s, user, business_id)
        c = self.anonymous()
        c.cookies.set(settings.session_cookie, token)
        return c

    def as_role(self, role: Role) -> TestClient:
        return self.signed_in(USERS[role])


@pytest.fixture
def clients(db_path: Path):
    c = Clients(db_path)
    yield c
    c.engine.dispose()


@pytest.fixture
def client(clients: Clients) -> TestClient:
    """Signed in as the owner of the seeded business."""
    return clients.as_role(Role.OWNER)


@pytest.fixture
def empty_client(tmp_path: Path):
    c = Clients(tmp_path / "empty.db")
    yield c.as_role(Role.OWNER)
    c.engine.dispose()
    _remove_db(tmp_path / "empty.db")
