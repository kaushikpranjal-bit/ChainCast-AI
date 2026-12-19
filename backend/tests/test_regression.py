"""Regression tests: one per bug found during development and QA."""

from datetime import date, timedelta

from app.schemas import Scenario
from app.services import assistant, simulator


def test_category_singular_of_ies_plural_resolves(db):
    # "accessory" did not match "Mobile Accessories" (only a trailing "s" was stripped).
    assert assistant.find_category(db, "top mobile accessory items") == "Mobile Accessories"
    assert assistant.find_category(db, "smart home revenue") == "Smart Home"
    assert assistant.find_category(db, "glass") is None


def test_status_sort_uses_severity_not_alphabet(client):
    # Sorting by status was alphabetical ("healthy" first), which buried stockouts.
    items = client.get("/api/products", params={"sort": "status", "order": "asc", "page_size": 100}).json()["items"]
    order = ["out_of_stock", "low_stock", "overstock", "no_demand", "healthy"]
    ranks = [order.index(i["status"]) for i in items]
    assert ranks == sorted(ranks)


def test_simulator_baseline_assumes_reorder_policy_keeps_running(db):
    # Originally the baseline assumed no new orders, so most products "stocked out"
    # even with no shock and the comparison was meaningless.
    s = simulator.run(db, Scenario(horizon_days=90))["summary"]
    assert s["baseline_stockouts"] <= s["products_evaluated"] * 0.3


def test_supplier_ranking_handles_reliability_question(db):
    ans = assistant.answer_rules(db, "which supplier is least reliable")
    assert ans.intent == "supplier" and "least reliable" in ans.text
    ans = assistant.answer_rules(db, "which supplier has the shortest lead time")
    assert "shortest" in ans.text


def test_question_naming_only_a_supplier_routes_to_supplier(db):
    # "tell me about Monsoon Trading" fell through to "unknown".
    ans = assistant.answer_rules(db, "tell me about Monsoon Trading")
    assert ans.intent == "supplier" and "Monsoon Trading Co." in ans.text


def test_dashboard_periods_exclude_the_partial_current_day(client):
    """Bug: the trend ended on today (no sales yet), so the 7-day average dropped
    sharply on the last point and the current period was understated."""
    d = client.get("/api/dashboard", params={"days": 7}).json()
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    assert d["sales_through"] == yesterday
    assert d["revenue_trend"][-1]["date"] == yesterday
    assert d["revenue_trend"][-1]["revenue"] > 0
