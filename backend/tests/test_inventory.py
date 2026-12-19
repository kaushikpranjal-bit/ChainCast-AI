"""Unit tests for inventory health and reorder logic."""

import math
from datetime import date

import pytest
from sqlalchemy import select

from app.models import POStatus, Product, PurchaseOrder
from app.services import inventory


@pytest.mark.parametrize(
    "stock, rate, rop, sold, over_days, expected",
    [
        (0, 5.0, 40, True, 90, "out_of_stock"),
        (0, 0.0, 0, False, 90, "out_of_stock"),
        (50, 0.0, 0, False, 90, "no_demand"),
        (40, 5.0, 40, True, 90, "low_stock"),
        (41, 5.0, 40, True, 90, "healthy"),
        (451, 5.0, 40, True, 90, "overstock"),
        (450, 5.0, 40, True, 90, "healthy"),
    ],
)
def test_classify(stock, rate, rop, sold, over_days, expected):
    status, _ = inventory.classify(stock, rate, rop, sold, over_days)
    assert status == expected


@pytest.mark.parametrize("qty, moq, expected", [(0, 10, 0), (-5, 10, 0), (1, 10, 10), (10, 10, 10), (11, 10, 20), (7.2, 1, 8)])
def test_round_to_moq(qty, moq, expected):
    assert inventory.round_to_moq(qty, moq) == expected


def test_metrics_follow_documented_formulas(db):
    metrics = inventory.compute_metrics(db)
    for m in metrics.values():
        if m.avg_daily_demand <= 0:
            assert m.reorder_point == 0 and m.safety_stock == 0
            continue
        expected_ss = math.ceil(inventory.Z_95 * m.demand_std * math.sqrt(max(m.lead_time_days, 1)))
        # Values are rounded for display, so allow 1 unit of slack.
        assert abs(m.safety_stock - expected_ss) <= 1
        assert abs(m.reorder_point - (math.ceil(m.avg_daily_demand * m.lead_time_days) + m.safety_stock)) <= 1


def test_seed_covers_every_status(db):
    statuses = {r["status"] for r in inventory.inventory_table(db)}
    assert statuses == {"out_of_stock", "low_stock", "healthy", "overstock", "no_demand"}


def test_recommendations_are_valid(db):
    recs = inventory.recommendations(db)
    assert recs, "demo data should produce recommendations"
    rows = {r["id"]: r for r in inventory.inventory_table(db)}
    for r in recs:
        row = rows[r["product_id"]]
        assert r["recommended_qty"] >= row["min_order_qty"]
        assert r["recommended_qty"] % row["min_order_qty"] == 0
        assert row["stock_on_hand"] + row["on_order"] <= row["reorder_point"]
        assert r["estimated_cost"] == pytest.approx(r["recommended_qty"] * row["unit_cost"], abs=0.01)
        assert r["urgency"] in {"critical", "high", "medium"}
        assert r["order_by_date"] <= r["stockout_date"] or r["urgency"] == "critical"
    # Sorted by urgency.
    rank = {"critical": 0, "high": 1, "medium": 2}
    assert [rank[r["urgency"]] for r in recs] == sorted(rank[r["urgency"]] for r in recs)


def test_out_of_stock_products_are_critical(db):
    recs = {r["product_id"]: r for r in inventory.recommendations(db)}
    for row in inventory.inventory_table(db):
        if row["status"] == "out_of_stock" and row["id"] in recs:
            assert recs[row["id"]]["urgency"] == "critical"


def test_open_orders_remove_a_recommendation(db):
    rec = inventory.recommendations(db)[0]
    product = db.get(Product, rec["product_id"])
    db.add(PurchaseOrder(product_id=product.id, supplier_id=product.supplier_id, quantity=rec["recommended_qty"] * 5,
                         unit_cost=product.unit_cost, status=POStatus.ORDERED, created_date=date.today()))
    db.commit()
    after = {r["product_id"] for r in inventory.recommendations(db)}
    assert product.id not in after


def test_archived_products_get_no_recommendation(db):
    rec = inventory.recommendations(db)[0]
    db.get(Product, rec["product_id"]).is_active = False
    db.commit()
    assert rec["product_id"] not in {r["product_id"] for r in inventory.recommendations(db)}


def test_draft_orders_do_not_count_as_on_order(db):
    product = db.scalars(select(Product)).first()
    before = inventory.open_order_quantities(db).get(product.id, 0)
    db.add(PurchaseOrder(product_id=product.id, quantity=999, unit_cost=1, status=POStatus.DRAFT,
                         created_date=__import__("datetime").date.today()))
    db.commit()
    assert inventory.open_order_quantities(db).get(product.id, 0) == before
