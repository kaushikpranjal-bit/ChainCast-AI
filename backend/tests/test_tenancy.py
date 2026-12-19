"""Tenant isolation and database migrations."""

from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import migrate
from app.database import Base, TenantError, bind_system, bind_tenant
from app.models import Business, Product, PurchaseOrder, Sale, Supplier
from app.schemas import Scenario
from app.services import analytics, assistant, inventory, reports, simulator

from .conftest import BUSINESS_ID

LEAK = "LEAKCANARY"


@pytest.fixture
def other_business(db: Session) -> int:
    """A second business with its own supplier, product, sales and orders."""
    bind_system(db)
    biz = Business(name="Rival Retail", industry="Retail shop", country="GB", currency="GBP", is_demo=False)
    db.add(biz)
    db.flush()
    sup = Supplier(business_id=biz.id, name=f"{LEAK} Supplier", lead_time_days=60, reliability=0.1)
    db.add(sup)
    db.flush()
    # Same SKU and category as business 1 data, to catch joins that ignore the business.
    prod = Product(business_id=biz.id, sku="AUD-1001", name=f"{LEAK} Speaker", category="Audio",
                   unit_cost=1, unit_price=99999, stock_on_hand=0, min_order_qty=1,
                   target_days_of_cover=30, supplier_id=sup.id)
    db.add(prod)
    db.flush()
    for i in range(1, 60):
        db.add(Sale(business_id=biz.id, product_id=prod.id, sale_date=date.today() - timedelta(days=i),
                    quantity=50, unit_price=99999, channel="Online"))
    db.add(PurchaseOrder(business_id=biz.id, product_id=prod.id, supplier_id=sup.id, quantity=5,
                         unit_cost=1, status="ordered", created_date=date.today(),
                         ordered_date=date.today(), expected_date=date.today()))
    db.commit()
    bind_tenant(db, BUSINESS_ID)
    return biz.id


def _all_outputs(db: Session) -> dict:
    return {
        "inventory": inventory.inventory_table(db),
        "recommendations": inventory.recommendations(db),
        "dashboard": analytics.dashboard(db, 30),
        "abc": reports.abc_analysis(db),
        "valuation": reports.valuation(db),
        "slow": reports.slow_movers(db),
        "suppliers": reports.supplier_performance(db),
        "monthly": reports.monthly_sales(db),
        "insights": reports.insights(db),
        "simulation": simulator.run(db, Scenario(demand_change_pct=40, supplier_delay_days=14, horizon_days=30)),
        "ask_top": assistant.ask(db, "top products last 30 days", use_llm=False),
        "ask_supplier": assistant.ask(db, f"{LEAK} Supplier", use_llm=False),
        "ask_reorder": assistant.ask(db, "what should I reorder", use_llm=False),
    }


def test_every_service_ignores_other_businesses(db, other_business):
    baseline = json.dumps(_all_outputs(db), default=str)
    assert LEAK not in baseline
    assert "99999" not in baseline
    assert "Rival" not in baseline


def test_outputs_are_identical_with_and_without_other_business(db_path):
    """Adding a second business must not change a single number for the first."""
    def snapshot():
        engine = create_engine(f"sqlite:///{db_path.as_posix()}")
        with Session(engine) as s:
            bind_tenant(s, BUSINESS_ID)
            out = _all_outputs(s)
        engine.dispose()
        out.pop("ask_supplier")
        return json.dumps(out, default=str, sort_keys=True)

    before = snapshot()
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    with Session(engine) as s:
        bind_system(s)
        biz = Business(name="Second", industry="Other", country="US", currency="USD", is_demo=False)
        s.add(biz)
        s.commit()
        from app.seed import seed
        seed(s, biz.id, rng_seed=7)
    engine.dispose()
    assert snapshot() == before


def test_unbound_session_refuses_tenant_data(db):
    db.info.clear()
    with pytest.raises(TenantError):
        db.scalars(select(Product)).all()
    db.add(Supplier(name="Orphan", lead_time_days=1, reliability=1))
    with pytest.raises(TenantError):
        db.flush()


def test_unscopable_query_shape_is_refused(db):
    with pytest.raises(TenantError):
        db.scalar(select(func.count()).select_from(Sale))
    assert db.scalar(select(func.count(Sale.id))) > 0


def test_get_by_id_cannot_reach_another_business(db, other_business):
    bind_system(db)
    foreign = db.scalars(select(Product).where(Product.business_id == other_business)).first()
    foreign_id = foreign.id
    db.expunge_all()
    bind_tenant(db, BUSINESS_ID)
    assert db.get(Product, foreign_id) is None


def test_writing_another_business_row_is_refused(db, other_business):
    bind_system(db)
    foreign = db.scalars(select(Product).where(Product.business_id == other_business)).first()
    bind_tenant(db, BUSINESS_ID)
    foreign.name = "changed"
    with pytest.raises(TenantError):
        db.flush()
    db.rollback()


def test_new_rows_are_stamped_with_the_bound_business(db):
    s = Supplier(name="Stamped Supplier", lead_time_days=3, reliability=0.9)
    db.add(s)
    db.commit()
    assert s.business_id == BUSINESS_ID


def test_sku_is_unique_per_business_not_globally(db, other_business):
    # Business 2 already uses AUD-1001; business 1 has it too (from the seed).
    assert db.scalar(select(Product.id).where(Product.sku == "AUD-1001")) is not None
    db.add(Product(sku="AUD-1001", name="Dup", category="Audio", unit_cost=1, unit_price=2))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


# --- migrations --------------------------------------------------------------


def test_migrations_match_the_models(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'm.db').as_posix()}")
    migrate.upgrade(engine)
    with engine.connect() as conn:
        assert compare_metadata(MigrationContext.configure(conn), Base.metadata) == []
    engine.dispose()


def test_v1_database_is_upgraded_without_losing_data(tmp_path):
    path = tmp_path / "v1.db"
    engine = create_engine(f"sqlite:///{path.as_posix()}")
    migrate.upgrade(engine, "0001")
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP TABLE alembic_version")  # v1.0 had no migration table
        conn.exec_driver_sql("INSERT INTO suppliers (name, lead_time_days, reliability) VALUES ('S', 5, 0.9)")
        conn.exec_driver_sql(
            "INSERT INTO products (sku, name, category, unit_cost, unit_price, stock_on_hand, min_order_qty,"
            " target_days_of_cover, supplier_id, is_active) VALUES ('A-1', 'Widget', 'Tools', 1, 2, 5, 1, 30, 1, 1)")
        conn.exec_driver_sql(
            "INSERT INTO sales (product_id, sale_date, quantity, unit_price, channel)"
            " VALUES (1, '2026-01-01', 3, 2, 'Online')")
    migrate.upgrade(engine)
    engine.dispose()

    con = sqlite3.connect(path)
    assert con.execute("SELECT name FROM businesses").fetchall() == [("Imported workspace",)]
    for table in ("suppliers", "products", "sales"):
        assert con.execute(f"SELECT count(*), min(business_id) FROM {table}").fetchone() == (1, 1)
    assert con.execute("SELECT version_num FROM alembic_version").fetchone() == ("0002",)
    assert con.execute("PRAGMA foreign_key_check").fetchall() == []
    con.close()


def test_downgrade_refuses_to_merge_businesses(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'd.db').as_posix()}")
    migrate.upgrade(engine)
    with Session(engine) as s:
        for n in ("A", "B"):
            s.add(Business(name=n, industry="Other", country="US", currency="USD", is_demo=False))
        s.commit()
    with pytest.raises(RuntimeError, match="more than one business"):
        migrate.downgrade(engine, "0001")
    engine.dispose()
