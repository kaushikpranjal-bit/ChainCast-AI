"""Unit tests for the what-if simulator."""

import pytest

from app.schemas import Scenario
from app.services import simulator


def project(stock, demand, arrivals=None, horizon=30, rop=0, up_to=0, moq=1, lead=5):
    return simulator._project(stock, demand, arrivals or {}, horizon, rop, up_to, moq, lead)


def test_project_without_policy_runs_out_on_expected_day():
    r = project(stock=50, demand=10, rop=-1)
    assert r["stockout_day"] == 5
    assert r["lost_units"] == pytest.approx(10 * 25)


def test_project_arrivals_prevent_stockout():
    r = project(stock=50, demand=10, arrivals={4: 400}, rop=-1)
    assert r["stockout_day"] is None and r["lost_units"] == 0


def test_project_policy_reorders_and_avoids_stockout():
    # ROP covers lead-time demand plus buffer, so the policy should keep up.
    r = project(stock=100, demand=10, rop=70, up_to=200, lead=5, horizon=60)
    assert r["orders_placed"] >= 1
    assert r["stockout_day"] is None


def test_project_partial_shortfall_counted_on_stockout_day():
    r = project(stock=15, demand=10, horizon=2, rop=-1)
    assert r["lost_by_day"] == [0, 5]


def test_zero_scenario_matches_baseline(db):
    result = simulator.run(db, Scenario(demand_change_pct=0, supplier_delay_days=0))
    s = result["summary"]
    assert s["baseline_lost_revenue"] == s["scenario_lost_revenue"]
    assert s["baseline_stockouts"] == s["scenario_stockouts"]
    assert s["mitigation_cost"] == 0


def test_demand_spike_is_never_better_than_baseline(db):
    s = simulator.run(db, Scenario(demand_change_pct=50))["summary"]
    assert s["scenario_lost_revenue"] >= s["baseline_lost_revenue"]
    assert s["scenario_stockouts"] >= s["baseline_stockouts"]
    assert s["additional_lost_revenue"] > 0


def test_demand_slump_reduces_losses(db):
    s = simulator.run(db, Scenario(demand_change_pct=-50))["summary"]
    assert s["scenario_lost_revenue"] <= s["baseline_lost_revenue"]


def test_supplier_delay_increases_losses(db):
    s = simulator.run(db, Scenario(supplier_delay_days=21))["summary"]
    assert s["scenario_lost_revenue"] > s["baseline_lost_revenue"]


def test_category_scope_only_changes_that_category(db):
    result = simulator.run(db, Scenario(demand_change_pct=80, demand_category="Audio"))
    for p in result["products"]:
        if p["category"] != "Audio":
            assert p["scenario_daily_demand"] == p["baseline_daily_demand"]


def test_unknown_category_rejected(db):
    with pytest.raises(ValueError):
        simulator.run(db, Scenario(demand_category="Nonexistent"))


def test_timeline_has_one_point_per_day(db):
    result = simulator.run(db, Scenario(horizon_days=45))
    assert len(result["timeline"]) == 45
    assert all(0 <= t["scenario_in_stock_pct"] <= 100 for t in result["timeline"])
    lost = [t["scenario_lost_revenue"] for t in result["timeline"]]
    assert lost == sorted(lost), "cumulative lost revenue must not decrease"
