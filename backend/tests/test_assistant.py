"""Assistant: intent routing, entity extraction, grounding and LLM fallback."""

from datetime import date

import httpx
import pytest
from sqlalchemy import func, select

from app.models import Product, Sale
from app.services import assistant

AS_OF = date(2026, 6, 15)


@pytest.mark.parametrize(
    "question, intent",
    [
        ("Which products are low on stock?", "low_stock"),
        ("what's running out", "low_stock"),
        ("What should I reorder this week?", "reorder"),
        ("show me dead stock", "overstock"),
        ("Top 5 products by revenue last 30 days", "top_products"),
        ("best sellers this month", "top_products"),
        ("How much revenue did we make last month?", "revenue"),
        ("forecast demand next 4 weeks", "forecast"),
        ("which supplier has the longest lead time", "supplier"),
        ("what is my inventory worth", "valuation"),
        ("give me a summary", "overview"),
        ("hello", "help"),
    ],
)
def test_classify(question, intent):
    assert assistant.classify(question.lower()) == intent


@pytest.mark.parametrize(
    "text, start, end",
    [
        ("last 7 days", date(2026, 6, 9), AS_OF),
        ("past two weeks", date(2026, 6, 2), AS_OF),
        ("last month", date(2026, 5, 1), date(2026, 5, 31)),
        ("this month", date(2026, 6, 1), AS_OF),
        ("yesterday", date(2026, 6, 14), date(2026, 6, 14)),
        ("this year", date(2026, 1, 1), AS_OF),
        ("anything else", date(2026, 5, 17), AS_OF),
    ],
)
def test_parse_period(text, start, end):
    s, e, _ = assistant.parse_period(text, AS_OF)
    assert (s, e) == (start, end)


def test_parse_period_caps_extreme_values():
    s, _, _ = assistant.parse_period("last 999 months", AS_OF)
    assert (AS_OF - s).days <= 730


def test_parse_limit():
    assert assistant.parse_limit("top 3 products") == 3
    assert assistant.parse_limit("top ten products") == 10
    assert assistant.parse_limit("top 99 products") == 25
    assert assistant.parse_limit("best products") == 5


def test_find_product_by_sku_name_and_partial(db):
    assert assistant.find_product(db, "stock for aud-1001").sku == "AUD-1001"
    assert assistant.find_product(db, "how is the usb-c hub 7-in-1 doing").sku == "CMP-2001"
    assert assistant.find_product(db, "how many smart plugs do we have").sku == "SMH-3001"
    assert assistant.find_product(db, "quantum flux capacitor") is None


def test_find_category_handles_plural(db):
    assert assistant.find_category(db, "revenue for audio") == "Audio"
    assert assistant.find_category(db, "top mobile accessory items") == "Mobile Accessories"


def test_revenue_answer_matches_database(db):
    ans = assistant.answer_rules(db, "revenue last 30 days")
    start, end, _ = assistant.parse_period("last 30 days", date.today())
    expected = db.scalar(
        select(func.sum(Sale.quantity * Sale.unit_price)).where(Sale.sale_date >= start, Sale.sale_date <= end)
    )
    assert ans.intent == "revenue"
    assert f"${expected:,.0f}" in ans.text


def test_low_stock_answer_lists_products(db):
    ans = assistant.answer_rules(db, "which products are low on stock")
    assert ans.table and len(ans.table["rows"]) == ans.facts["count"] > 0


def test_product_stock_answer(db):
    product = db.scalar(select(Product).where(Product.sku == "SMH-3001"))
    ans = assistant.answer_rules(db, "how many smart plugs do we have")
    assert ans.intent == "product_stock"
    assert f"{product.stock_on_hand:,} units on hand" in ans.text


def test_unknown_question_gives_suggestions(db):
    ans = assistant.answer_rules(db, "what's the weather in Paris")
    assert ans.intent == "unknown" and ans.suggestions


def test_ask_without_llm_uses_rules(db):
    out = assistant.ask(db, "what is my inventory worth")
    assert out["source"] == "rules" and out["intent"] == "valuation"


class _Resp:
    def __init__(self, payload):
        self._p = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._p


def test_rephrase_accepts_reply_with_known_numbers(monkeypatch):
    ans = assistant.Answer("revenue", "Revenue was $1,234 on 56 units.", facts={"revenue": 1234})
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _Resp({"message": {"content": "You made $1,234 from 56 units."}}))
    assert assistant._rephrase("q", ans, "m") == "You made $1,234 from 56 units."


def test_rephrase_rejects_hallucinated_numbers(monkeypatch):
    ans = assistant.Answer("revenue", "Revenue was $1,234 on 56 units.", facts={})
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _Resp({"message": {"content": "Revenue was $9,999, up 12%."}}))
    assert assistant._rephrase("q", ans, "m") is None


def test_rephrase_survives_network_error(monkeypatch):
    def boom(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(httpx, "post", boom)
    assert assistant._rephrase("q", assistant.Answer("x", "y"), "m") is None


def test_ask_uses_llm_when_available(db, monkeypatch):
    monkeypatch.setattr(assistant, "ollama_status", lambda: {"available": True, "model": "m", "reason": None})
    monkeypatch.setattr(assistant, "_rephrase", lambda q, a, m: "Rephrased.")
    out = assistant.ask(db, "what is my inventory worth")
    assert out == {**out, "source": "ollama", "answer": "Rephrased."}


def test_ollama_status_when_unreachable(monkeypatch):
    monkeypatch.setattr(assistant.settings.__class__, "ollama_enabled", True, raising=False)
    assistant._status_cache.clear()

    def boom(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(httpx, "get", boom)
    object.__setattr__(assistant.settings, "ollama_enabled", True)
    try:
        status = assistant.ollama_status()
        assert status["available"] is False
    finally:
        object.__setattr__(assistant.settings, "ollama_enabled", False)
        assistant._status_cache.clear()


SWEEP = [
    ("show slow-moving products", "overstock"),
    ("what should I reorder in Audio", "reorder"),
    ("forecast for USB-C Hub next 3 weeks", "forecast"),
    ("forecast demand for Smart Home", "forecast"),
    ("forecast", "forecast"),
    ("tell me about Monsoon Trading", "supplier"),
    ("which supplier is most reliable", "supplier"),
    ("which supplier has the shortest lead time", "supplier"),
    ("give me an overview", "overview"),
    ("worst 3 products last 90 days", "top_products"),
    ("top 5 audio products by units sold this year", "top_products"),
    ("sales of AUD-1001 last week", "revenue"),
    ("revenue yesterday", "revenue"),
    ("revenue month to date", "revenue"),
    ("low stock in Home Office", "low_stock"),
    ("AUD-1002", "product_stock"),
    ("help", "help"),
]


@pytest.mark.parametrize("question, intent", SWEEP)
def test_every_answer_path_produces_text(db, question, intent):
    ans = assistant.answer_rules(db, question)
    assert ans.intent == intent
    assert ans.text and "None" not in ans.text and "nan" not in ans.text.lower()
