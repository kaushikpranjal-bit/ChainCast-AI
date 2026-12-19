"""Database engine and session management."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import MetaData, create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.sql import util as sql_util
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker, with_loader_criteria

from .config import settings


class Base(DeclarativeBase):
    # Named constraints let migrations alter them later, including on SQLite.
    metadata = MetaData(naming_convention={
        "ix": "ix_%(column_0_label)s",
        "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    })


def make_engine(url: str) -> Engine:
    connect_args: dict = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
        path = url.removeprefix("sqlite:///")
        if path and path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, connect_args=connect_args, future=True)

    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _record):  # pragma: no cover - driver hook
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

    return engine


engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Tenant isolation
#
# Every request session is bound to one business with ``bind_tenant``. From
# then on, every ORM SELECT, UPDATE and DELETE that touches a tenant-scoped
# model is filtered to that business, and every new row is stamped with it.
# A session that is not bound refuses to touch tenant data at all, so a
# forgotten filter fails loudly instead of leaking another business's rows.
# Maintenance jobs (seeding, demo cleanup) opt out with ``bind_system``.
# ---------------------------------------------------------------------------

TENANT_KEY = "business_id"
SYSTEM_KEY = "system"


class TenantError(RuntimeError):
    """Raised when tenant data is touched without a bound business."""


def bind_tenant(session: Session, business_id: int, currency: str = "USD", instance: object = None) -> None:
    """Scope the session to one business. ``instance`` identifies this particular
    business beyond its id (its creation time), for caches."""
    session.info[TENANT_KEY] = int(business_id)
    session.info["currency"] = currency
    session.info["business_instance"] = instance
    session.info.pop(SYSTEM_KEY, None)


def bind_system(session: Session) -> None:
    session.info.pop(TENANT_KEY, None)
    session.info[SYSTEM_KEY] = True


def _tenant_classes():
    from .models import TenantScoped

    return TenantScoped


def _touches_tenant(state) -> bool:
    """True when the statement reads or writes a tenant table.

    Criteria can only be attached to tenant tables that the ORM sees as mapped
    entities. A statement that reaches a tenant table some other way, such as
    ``select(func.count()).select_from(Sale)``, is refused rather than run
    unfiltered.
    """
    scoped = _tenant_classes()
    mapped = {m.local_table for m in state.all_mappers if issubclass(m.class_, scoped)}
    tenant_tables = {m.local_table for m in _scoped_mappers()}
    referenced = {
        t for t in sql_util.find_tables(state.statement, check_columns=True, include_aliases=True,
                                        include_joins=True, include_selects=True, include_crud=True)
        if t in tenant_tables
    }
    if referenced - mapped:
        names = ", ".join(sorted(t.name for t in referenced - mapped))
        raise TenantError(f"Query reaches tenant table(s) {names} without an ORM entity; it cannot be scoped")
    return bool(mapped)


def _scoped_mappers():
    scoped = _tenant_classes()
    return [m for m in Base.registry.mappers if issubclass(m.class_, scoped)]


@event.listens_for(Session, "do_orm_execute")
def _scope_to_tenant(state) -> None:
    if state.is_column_load or state.is_relationship_load:
        return  # the parent row was already loaded through a scoped query
    if not (state.is_select or state.is_update or state.is_delete or state.is_insert):
        return
    info = state.session.info
    if info.get(SYSTEM_KEY):
        return
    if not _touches_tenant(state):
        return
    business_id = info.get(TENANT_KEY)
    if business_id is None:
        raise TenantError("Tenant data accessed without a business bound to the session")
    if state.is_insert:
        raise TenantError("Bulk inserts of tenant data are only allowed in system sessions")
    scoped = _tenant_classes()
    state.statement = state.statement.options(
        with_loader_criteria(scoped, lambda cls: cls.business_id == business_id, include_aliases=True)
    )


@event.listens_for(Session, "before_flush")
def _stamp_tenant(session: Session, _ctx, _instances) -> None:
    scoped = _tenant_classes()
    if session.info.get(SYSTEM_KEY):
        return
    business_id = session.info.get(TENANT_KEY)
    for obj in list(session.new) + list(session.dirty) + list(session.deleted):
        if not isinstance(obj, scoped):
            continue
        if business_id is None:
            raise TenantError("Tenant data written without a business bound to the session")
        if obj in session.new and obj.business_id is None:
            obj.business_id = business_id
        elif obj.business_id != business_id:
            raise TenantError("Attempt to write another business's data")


# --- cache invalidation ----------------------------------------------------------
# services/cache.py keeps per-business results; every write to a business's rows
# moves that business's data version on, at flush and again at commit.

TOUCHED_KEY = "_touched_businesses"


def _statement_tables(statement) -> set[str]:
    return {
        t.name
        for t in sql_util.find_tables(statement, include_aliases=True, include_joins=True,
                                      include_selects=True, include_crud=True)
        if hasattr(t, "name")
    }


@event.listens_for(Session, "do_orm_execute")
def _invalidate_on_bulk_write(state) -> None:
    if not (state.is_update or state.is_delete):
        return
    from .services import cache

    business_id = state.session.info.get(TENANT_KEY)
    tables = _statement_tables(state.statement)
    tenant_tables = {m.local_table.name for m in _scoped_mappers()}
    if "businesses" in tables:
        cache.clear()
    elif business_id is not None:
        cache.bump(business_id)
        state.session.info.setdefault(TOUCHED_KEY, set()).add(business_id)
    elif tables & tenant_tables:
        cache.clear()  # a cross-business change from a system session


@event.listens_for(Session, "after_flush")
def _invalidate_on_flush(session: Session, _ctx) -> None:
    from .models import Business
    from .services import cache

    scoped = _tenant_classes()
    touched = session.info.setdefault(TOUCHED_KEY, set())
    for obj in list(session.new) + list(session.dirty) + list(session.deleted):
        if isinstance(obj, scoped) and obj.business_id is not None:
            touched.add(obj.business_id)
        elif isinstance(obj, Business) and obj in session.deleted:
            cache.clear()
    for business_id in touched:
        cache.bump(business_id)


@event.listens_for(Session, "after_commit")
def _invalidate_on_commit(session: Session) -> None:
    from .services import cache

    for business_id in session.info.pop(TOUCHED_KEY, set()):
        cache.bump(business_id)


@event.listens_for(Session, "after_rollback")
def _forget_touched(session: Session) -> None:
    session.info.pop(TOUCHED_KEY, None)
