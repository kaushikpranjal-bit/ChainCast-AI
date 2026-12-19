"""The per-business result cache: reuse, invalidation on every kind of write, isolation."""

from __future__ import annotations

from datetime import date

from sqlalchemy import update

from app.database import bind_tenant
from app.models import Product
from app.services import cache, inventory

from .conftest import BUSINESS_ID


def item(c, pid: int) -> dict:
    return next(p for p in c.get("/api/products", params={"page_size": 100}).json()["items"] if p["id"] == pid)


def test_repeated_reads_are_served_from_cache(client):
    client.get("/api/products")
    misses = cache.stats["misses"]
    client.get("/api/products")
    client.get("/api/recommendations")
    assert cache.stats["misses"] == misses  # same data, nothing recomputed


def test_recording_a_sale_refreshes_cached_stock_and_metrics(client):
    before = item(client, 2)
    r = client.post("/api/sales", json={"product_id": 2, "sale_date": date.today().isoformat(), "quantity": 3})
    assert r.status_code == 201
    after = item(client, 2)
    assert after["stock_on_hand"] == before["stock_on_hand"] - 3
    assert after["stock_value"] < before["stock_value"]


def test_stock_adjustment_and_product_edit_refresh_cache(client):
    before = item(client, 1)
    client.post("/api/products/1/adjustments", json={"change": 5, "reason": "count_correction"})
    assert item(client, 1)["stock_on_hand"] == before["stock_on_hand"] + 5
    client.patch("/api/products/1", json={"unit_cost": before["unit_cost"] * 2})
    assert item(client, 1)["stock_value"] > before["stock_value"]


def test_bulk_update_statement_invalidates(db):
    first = inventory.compute_metrics(db)
    pid = next(iter(first))
    db.execute(update(Product).where(Product.id == pid).values(stock_on_hand=123456))
    db.commit()
    assert inventory.compute_metrics(db)[pid].stock_value == round(123456 * float(db.get(Product, pid).unit_cost), 2)


def test_cached_values_cannot_be_mutated_by_callers(db):
    metrics = inventory.compute_metrics(db)
    pid = next(iter(metrics))
    metrics[pid].stock_value = -1
    metrics.clear()
    assert inventory.compute_metrics(db)[pid].stock_value >= 0


def test_a_reused_business_id_never_sees_the_old_business_entries(db):
    """SQLite can reuse a deleted business's id; the instance key keeps caches apart."""
    bind_tenant(db, BUSINESS_ID, instance="original")
    original = inventory.compute_metrics(db)
    assert original
    hits = cache.stats["hits"]
    bind_tenant(db, BUSINESS_ID, instance="a later business with the same id")
    inventory.compute_metrics(db)
    assert cache.stats["hits"] == hits


def test_warm_cache_never_crosses_businesses(clients):
    owner = clients.as_role("owner")
    assert owner.get("/api/products").json()["total"] > 0  # warm the seeded business's cache
    other = clients.anonymous()
    other.post("/api/auth/signup", json={"full_name": "B", "email": "b@shop.example", "password": "a long enough password"})
    other.post("/api/businesses", json={"name": "Bharat Traders", "industry": "Retail shop", "country": "IN", "currency": "INR"})
    assert other.get("/api/products").json()["total"] == 0
    assert other.get("/api/recommendations").json()["items"] == []
    assert other.get("/api/dashboard").json()["kpis"]["revenue"] == 0
