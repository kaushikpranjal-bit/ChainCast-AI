"""Inventory assistant.

Questions are answered in two stages:

1. A deterministic intent engine matches the question to a query, runs it
   against the database and produces a factual answer plus a supporting table.
   This always works, with or without an LLM.
2. If a local Ollama server is reachable, the model rewrites that factual answer
   into a more conversational reply. It is given only the computed facts and is
   instructed not to add numbers, so it cannot invent data. If Ollama is down,
   slow or returns nothing, the stage-1 answer is returned unchanged.
"""

from __future__ import annotations

import difflib
import json
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import date, timedelta

import httpx
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Product, Supplier
from . import analytics, data, forecasting, inventory, reports

log = logging.getLogger(__name__)

EXAMPLES = [
    "Which products are low on stock?",
    "What should I reorder this week?",
    "Top 5 products by revenue last 30 days",
    "How much revenue did Electronics make last month?",
    "Forecast demand for the next 30 days for USB-C Hub",
    "Which supplier has the longest lead time?",
    "What is my inventory worth?",
    "Show slow-moving products",
]


@dataclass
class Answer:
    intent: str
    text: str
    table: dict | None = None
    facts: dict = field(default_factory=dict)
    source: str = "rules"
    suggestions: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "intent": self.intent,
            "answer": self.text,
            "table": self.table,
            "source": self.source,
            "suggestions": self.suggestions,
        }


# ---------------------------------------------------------------------------
# Entity extraction
# ---------------------------------------------------------------------------

_NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
                 "eight": 8, "nine": 9, "ten": 10, "twenty": 20}


def parse_period(q: str, as_of: date) -> tuple[date, date, str]:
    """Return (start, end, label). Defaults to the last 30 days."""
    m = re.search(r"(?:last|past)\s+(\d{1,3}|\w+)\s+(day|week|month)s?", q)
    if m:
        raw = m.group(1)
        n = int(raw) if raw.isdigit() else _NUMBER_WORDS.get(raw, 0)
        if n > 0:
            days = n * {"day": 1, "week": 7, "month": 30}[m.group(2)]
            days = min(days, 730)
            return as_of - timedelta(days=days - 1), as_of, f"the last {n} {m.group(2)}{'s' if n > 1 else ''}"
    if "last month" in q or "previous month" in q:
        first_this = as_of.replace(day=1)
        end = first_this - timedelta(days=1)
        return end.replace(day=1), end, end.strftime("%B %Y")
    if "this month" in q or "month to date" in q:
        return as_of.replace(day=1), as_of, "this month to date"
    if "this week" in q:
        start = as_of - timedelta(days=as_of.weekday())
        return start, as_of, "this week"
    if "last week" in q:
        end = as_of - timedelta(days=as_of.weekday() + 1)
        return end - timedelta(days=6), end, "last week"
    if "today" in q:
        return as_of, as_of, "today"
    if "yesterday" in q:
        y = as_of - timedelta(days=1)
        return y, y, "yesterday"
    if "this year" in q or "year to date" in q or "ytd" in q:
        return as_of.replace(month=1, day=1), as_of, "this year to date"
    if "last year" in q or "past year" in q:
        return as_of - timedelta(days=364), as_of, "the last 12 months"
    return as_of - timedelta(days=29), as_of, "the last 30 days"


def parse_limit(q: str, default: int = 5) -> int:
    m = re.search(r"\b(?:top|best|worst|bottom)\s+(\d{1,2}|\w+)\b", q)
    if m:
        raw = m.group(1)
        n = int(raw) if raw.isdigit() else _NUMBER_WORDS.get(raw)
        if n:
            return max(1, min(n, 25))
    return default


def _normalise(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", s.lower()).strip()


def find_product(db: Session, q: str) -> Product | None:
    products = db.scalars(select(Product)).all()
    ql = q.lower()
    for p in products:
        if re.search(rf"\b{re.escape(p.sku.lower())}\b", ql):
            return p
    nq = _normalise(q)
    best, best_score = None, 0.0
    for p in sorted(products, key=lambda p: -len(p.name)):
        name = _normalise(p.name)
        if name and name in nq:
            return p
        # Score by token overlap so partial names ("usb hub") still resolve.
        tokens = [t for t in name.split() if len(t) > 2]
        if not tokens:
            continue
        hits = sum(1 for t in tokens if re.search(rf"\b{re.escape(t)}", nq))
        score = hits / len(tokens)
        if score > best_score:
            best, best_score = p, score
    if best is not None and best_score >= 0.6:
        return best
    names = {_normalise(p.name): p for p in products}
    close = difflib.get_close_matches(nq, names.keys(), n=1, cutoff=0.75)
    return names[close[0]] if close else None


def _stem(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _stem_phrase(text: str) -> str:
    return " ".join(_stem(w) for w in _normalise(text).split())


def find_category(db: Session, q: str) -> str | None:
    cats = db.scalars(select(Product.category).distinct()).all()
    sq = f" {_stem_phrase(q)} "
    for c in sorted(cats, key=len, reverse=True):
        if f" {_stem_phrase(c)} " in sq:
            return c
    return None


def find_supplier(db: Session, q: str) -> Supplier | None:
    nq = _normalise(q)
    for s in db.scalars(select(Supplier)).all():
        name = _normalise(s.name)
        first = name.split()[0] if name else ""
        if name in nq or (len(first) > 3 and re.search(rf"\b{re.escape(first)}\b", nq)):
            return s
    return None


def _table(columns: list[str], rows: list[list]) -> dict:
    return {"columns": columns, "rows": rows}


# ---------------------------------------------------------------------------
# Intent handlers
# ---------------------------------------------------------------------------


def _low_stock(db: Session, q: str, as_of: date) -> Answer:
    rows = inventory.inventory_table(db, as_of)
    cat = find_category(db, q)
    hits = [r for r in rows if r["is_active"] and r["status"] in ("low_stock", "out_of_stock")]
    if cat:
        hits = [r for r in hits if r["category"] == cat]
    hits.sort(key=lambda r: (r["status"] != "out_of_stock", r["days_of_cover"] or 0))
    scope = f" in {cat}" if cat else ""
    if not hits:
        return Answer("low_stock", f"No products{scope} are below their reorder point right now.")
    out = sum(1 for r in hits if r["status"] == "out_of_stock")
    text = f"{len(hits)} product{'s are' if len(hits) != 1 else ' is'} at or below the reorder point{scope}"
    text += f", {out} of them out of stock." if out else "."
    worst = hits[0]
    if worst["status"] != "out_of_stock" and worst["days_of_cover"] is not None:
        text += f" The most urgent is {worst['name']} with {worst['days_of_cover']:.0f} days of cover."
    return Answer(
        "low_stock",
        text,
        _table(
            ["Product", "SKU", "On hand", "Reorder point", "Days of cover", "On order"],
            [[r["name"], r["sku"], r["stock_on_hand"], r["reorder_point"],
              r["days_of_cover"], r["on_order"]] for r in hits],
        ),
        {"count": len(hits), "out_of_stock": out, "category": cat},
    )


def _overstock(db: Session, q: str, as_of: date) -> Answer:
    slow = reports.slow_movers(db, as_of)
    if not slow:
        return Answer("overstock", "No products are overstocked or without demand.")
    value = sum(r["stock_value"] for r in slow)
    text = (
        f"{len(slow)} products are overstocked or have no recent demand, tying up "
        f"{data.money(db, value)} at cost. The largest is {slow[0]['name']} at {data.money(db, slow[0]['stock_value'])}."
    )
    return Answer(
        "overstock",
        text,
        _table(
            ["Product", "Status", "On hand", "Days of cover", "Stock value", "Last sale"],
            [[r["name"], r["status"].replace("_", " "), r["stock_on_hand"], r["days_of_cover"],
              r["stock_value"], r["last_sale_date"]] for r in slow],
        ),
        {"count": len(slow), "value": value},
    )


def _reorder(db: Session, q: str, as_of: date) -> Answer:
    recs = inventory.recommendations(db, as_of)
    cat = find_category(db, q)
    if cat:
        recs = [r for r in recs if r["category"] == cat]
    if not recs:
        return Answer("reorder", "Nothing needs reordering right now; every product is above its reorder point.")
    cost = sum(r["estimated_cost"] for r in recs)
    crit = sum(1 for r in recs if r["urgency"] == "critical")
    text = f"I recommend reordering {len(recs)} product{'s' if len(recs) != 1 else ''}"
    text += f" in {cat}" if cat else ""
    text += f" for an estimated {data.money(db, cost)}."
    if crit:
        text += f" {crit} {'are' if crit != 1 else 'is'} critical and should be ordered today."
    return Answer(
        "reorder",
        text,
        _table(
            ["Product", "Urgency", "On hand", "Order qty", "Order by", "Est. cost"],
            [[r["name"], r["urgency"], r["stock_on_hand"], r["recommended_qty"],
              r["order_by_date"], r["estimated_cost"]] for r in recs],
        ),
        {"count": len(recs), "cost": cost, "critical": crit},
    )


def _top_products(db: Session, q: str, as_of: date) -> Answer:
    start, end, label = parse_period(q, as_of)
    limit = parse_limit(q)
    by_units = bool(re.search(r"\b(units?|quantity|volume|most sold|selling)\b", q)) and "revenue" not in q
    worst = bool(re.search(r"\b(worst|bottom|least|lowest)\b", q))
    cat = find_category(db, q)
    sales = data.sales_frame(db, start, end)
    if cat:
        sales = sales[sales["category"] == cat]
    if sales.empty:
        return Answer("top_products", f"There were no sales{' in ' + cat if cat else ''} in {label}.")
    metric = "quantity" if by_units else "revenue"
    grouped = sales.groupby("product_id").agg(revenue=("revenue", "sum"), quantity=("quantity", "sum"))
    grouped = grouped.sort_values(metric, ascending=worst).head(limit)
    names = {p.id: p for p in db.scalars(select(Product)).all()}
    rows = [[names[int(pid)].name, names[int(pid)].sku, int(r.quantity), round(float(r.revenue), 2)]
            for pid, r in grouped.iterrows()]
    lead = rows[0]
    kind = "units sold" if by_units else "revenue"
    adjective = "lowest" if worst else "top"
    text = (
        f"The {adjective} {len(rows)} products by {kind}{' in ' + cat if cat else ''} for {label}: "
        f"{lead[0]} leads with {lead[2]:,} units and {data.money(db, lead[3])}."
        if not worst
        else f"The {len(rows)} lowest-selling products by {kind}{' in ' + cat if cat else ''} for {label}, "
        f"starting with {lead[0]} ({lead[2]:,} units, {data.money(db, lead[3])})."
    )
    return Answer("top_products", text, _table(["Product", "SKU", "Units", "Revenue"], rows),
                  {"period": label, "metric": kind, "category": cat})


def _revenue(db: Session, q: str, as_of: date) -> Answer:
    start, end, label = parse_period(q, as_of)
    cat = find_category(db, q)
    product = None if cat else find_product(db, q)
    sales = data.sales_frame(db, start, end)
    scope = ""
    if cat:
        sales = sales[sales["category"] == cat]
        scope = f" from {cat}"
    elif product:
        sales = sales[sales["product_id"] == product.id]
        scope = f" from {product.name}"
    revenue = float(sales["revenue"].sum())
    units = int(sales["quantity"].sum())
    cogs = float(sales["cogs"].sum())
    margin = (revenue - cogs) / revenue * 100 if revenue else 0
    text = (
        f"Revenue{scope} for {label} ({start.isoformat()} to {end.isoformat()}) was {data.money(db, revenue)} "
        f"on {units:,} units, with a gross margin of {margin:.1f}%."
    )
    table = None
    if not cat and not product and not sales.empty:
        by_cat = sales.groupby("category").agg(revenue=("revenue", "sum"), units=("quantity", "sum"))
        by_cat = by_cat.sort_values("revenue", ascending=False)
        table = _table(["Category", "Units", "Revenue"],
                       [[c, int(r.units), round(float(r.revenue), 2)] for c, r in by_cat.iterrows()])
    return Answer("revenue", text, table, {"revenue": revenue, "units": units, "margin_pct": margin})


def _product_stock(db: Session, q: str, as_of: date, product: Product) -> Answer:
    row = next(r for r in inventory.inventory_table(db, as_of) if r["id"] == product.id)
    status = row["status"].replace("_", " ")
    text = f"{row['name']} ({row['sku']}) has {row['stock_on_hand']:,} units on hand"
    if row["on_order"]:
        text += f" and {row['on_order']:,} on order"
    text += f". Status: {status}."
    if row["avg_daily_demand"] > 0:
        text += (
            f" It sells about {row['avg_daily_demand']:.1f} units a day, so current stock covers "
            f"{row['days_of_cover']:.0f} days against a {row['lead_time_days']}-day supplier lead time. "
            f"Reorder point is {row['reorder_point']:,}."
        )
    return Answer(
        "product_stock",
        text,
        _table(["Metric", "Value"], [
            ["On hand", row["stock_on_hand"]], ["On order", row["on_order"]],
            ["Avg daily demand", row["avg_daily_demand"]], ["Days of cover", row["days_of_cover"]],
            ["Reorder point", row["reorder_point"]], ["Safety stock", row["safety_stock"]],
            ["Supplier", row["supplier_name"]], ["Lead time (days)", row["lead_time_days"]],
        ]),
        {"product": row["name"], "status": status},
    )


def _forecast(db: Session, q: str, as_of: date, product: Product | None) -> Answer:
    m = re.search(r"(?:next|coming)\s+(\d{1,3})\s+(day|week)s?", q)
    horizon = 30
    if m:
        horizon = int(m.group(1)) * (7 if m.group(2) == "week" else 1)
        horizon = max(7, min(horizon, 90))
    start, end = inventory.history_window(as_of)
    sales = data.sales_frame(db, start, end)
    cat = None if product else find_category(db, q)
    if product:
        sales = sales[sales["product_id"] == product.id]
        scope = product.name
    elif cat:
        sales = sales[sales["category"] == cat]
        scope = f"the {cat} category"
    else:
        scope = "all products"
    series = sales.groupby("sale_date")["quantity"].sum().reindex(
        pd.date_range(start, end, freq="D"), fill_value=0
    )
    result = forecasting.forecast(series, horizon)
    acc = result["accuracy"]
    text = (
        f"Forecast for {scope}: about {result['total_forecast']:,.0f} units over the next {horizon} days "
        f"({result['avg_daily_forecast']:.1f} a day, versus {result['recent_avg_daily']:.1f} a day over the last 4 weeks)."
    )
    if acc["wape"] is not None:
        text += f" On the last {acc['holdout_days']} days of history the model's error (WAPE) was {acc['wape'] * 100:.0f}%."
    weekly = []
    for i in range(0, horizon, 7):
        chunk = result["forecast"][i:i + 7]
        weekly.append([chunk[0]["date"], round(sum(p["forecast"] for p in chunk)),
                       round(sum(p["lower"] for p in chunk)), round(sum(p["upper"] for p in chunk))])
    return Answer("forecast", text, _table(["Week starting", "Forecast units", "Low (80%)", "High (80%)"], weekly),
                  {"scope": scope, "horizon": horizon, "total": result["total_forecast"]})


def _suppliers(db: Session, q: str, as_of: date) -> Answer:
    perf = reports.supplier_performance(db)
    sup = find_supplier(db, q)
    if sup:
        p = next(x for x in perf if x["supplier_id"] == sup.id)
        count = len(sup.products)
        text = (
            f"{sup.name} ({sup.country or 'country not set'}) supplies {count} product{'s' if count != 1 else ''} "
            f"with a quoted lead time of {sup.lead_time_days} days."
        )
        if p["avg_actual_lead_time_days"] is not None:
            text += (f" Across {p['orders_received']} received orders the actual average was "
                     f"{p['avg_actual_lead_time_days']} days and {p['on_time_rate_pct']:.0f}% arrived on time.")
        if p["open_orders"]:
            text += f" {p['open_orders']} order{'s are' if p['open_orders'] != 1 else ' is'} open, worth {data.money(db, p['open_order_value'])}."
        return Answer("supplier", text, _table(["Product", "SKU", "On hand"],
                      [[pr.name, pr.sku, pr.stock_on_hand] for pr in sup.products]), {"supplier": sup.name})
    if re.search(r"\b(late|on.time|reliab|punctual)", q):
        most = bool(re.search(r"\b(most|best|highest)\b", q)) and not re.search(r"\b(least|worst|late)\b", q)
        known = sorted((p for p in perf if p["on_time_rate_pct"] is not None),
                       key=lambda p: p["on_time_rate_pct"], reverse=most)
        ranked = known + [p for p in perf if p["on_time_rate_pct"] is None]
        if not known:
            text = "No purchase orders have been received yet, so on-time performance is not available."
        else:
            top = ranked[0]
            label = "most reliable" if most else "least reliable"
            text = f"{top['name']} is the {label} supplier, with {top['on_time_rate_pct']}% of orders on time."
    else:
        shortest = bool(re.search(r"\b(shortest|fastest|quickest|quick)\b", q))
        ranked = sorted(perf, key=lambda p: p["quoted_lead_time_days"], reverse=not shortest)
        if not ranked:
            return Answer("supplier", "No suppliers have been added yet.")
        top = ranked[0]
        label = "shortest" if shortest else "longest"
        text = f"{top['name']} has the {label} quoted lead time at {top['quoted_lead_time_days']} days."
    return Answer(
        "supplier",
        text,
        _table(["Supplier", "Quoted lead time", "Actual lead time", "On-time %", "Open orders"],
               [[p["name"], p["quoted_lead_time_days"], p["avg_actual_lead_time_days"],
                 p["on_time_rate_pct"], p["open_orders"]] for p in ranked]),
        {"suppliers": len(ranked)},
    )


def _valuation(db: Session, q: str, as_of: date) -> Answer:
    v = reports.valuation(db, as_of)
    t = v["totals"]
    top = v["categories"][0] if v["categories"] else None
    text = (
        f"Inventory on hand is worth {data.money(db, t['cost_value'])} at cost and {data.money(db, t['retail_value'])} at retail "
        f"across {t['units']:,} units."
    )
    if top:
        text += f" {top['category']} holds the most at {data.money(db, top['cost_value'])}."
    if t["excess_value"] > 0:
        text += f" {data.money(db, t['excess_value'])} of it is excess stock."
    return Answer(
        "valuation",
        text,
        _table(["Category", "Units", "Cost value", "Retail value", "Excess value"],
               [[c["category"], c["units"], c["cost_value"], c["retail_value"], c["excess_value"]]
                for c in v["categories"]]),
        t,
    )


def _overview(db: Session, q: str, as_of: date) -> Answer:
    d = analytics.dashboard(db, 30, as_of)
    k = d["kpis"]
    h = d["inventory_health"]
    change = (f", {'up' if k['revenue_change_pct'] >= 0 else 'down'} {abs(k['revenue_change_pct'])}% on the prior 30 days"
              if k["revenue_change_pct"] is not None else "")
    text = (
        f"In the last 30 days you sold {k['units']:,} units for {data.money(db, k['revenue'])}{change}. "
        f"Of {k['active_products']} active products, {h['healthy']} are healthy, {h['low_stock']} low, "
        f"{h['out_of_stock']} out of stock and {h['overstock']} overstocked. Inventory is worth "
        f"{data.money(db, k['inventory_value'])} at cost."
    )
    return Answer("overview", text, None, k)


def _help() -> Answer:
    return Answer(
        "help",
        "I answer questions from your live inventory and sales data: stock levels, reorder needs, "
        "top sellers, revenue by period or category, demand forecasts, supplier lead times and "
        "inventory value. Try one of the suggestions below.",
        suggestions=EXAMPLES,
    )


INTENTS: list[tuple[str, re.Pattern]] = [
    ("help", re.compile(r"^(help|hi|hello|hey)\b|what can you (do|answer)|how do i use")),
    ("reorder", re.compile(r"\b(reorder|re-order|restock|replenish|should i (order|buy)|purchase order|what to order|need to order)")),
    ("forecast", re.compile(r"\b(forecast|predict|projection|expected demand|demand (for|next)|next \d+ (days|weeks))")),
    ("low_stock", re.compile(r"\b(low.stock|low on stock|running (low|out)|out of stock|stock.?outs?|below reorder|shortage|run out)")),
    ("overstock", re.compile(r"\b(overstock|over.stock|excess|slow.moving|slow movers?|dead stock|not selling|too much stock)")),
    ("supplier", re.compile(r"\b(suppliers?|vendors?|lead.?times?)\b")),
    ("valuation", re.compile(r"\b(inventory (value|worth)|worth|valuation|stock value|value of (my )?(inventory|stock))")),
    ("top_products", re.compile(r"\b(top|best|worst|bottom|least|most) .*(products?|items?|sellers?|selling|sold)|best.?sellers?")),
    ("revenue", re.compile(r"\b(revenue|sales|sold|income|turnover|margin|earn|made)\b")),
    ("overview", re.compile(r"\b(overview|summary|summarise|summarize|how (is|are) (we|my business|things)|status of)")),
]


def classify(q: str) -> str | None:
    for name, pattern in INTENTS:
        if pattern.search(q):
            return name
    return None


def answer_rules(db: Session, question: str, as_of: date | None = None) -> Answer:
    as_of = as_of or data.today()
    q = question.lower().strip()
    intent = classify(q)
    product = find_product(db, q) if intent in (None, "forecast", "revenue") else None

    if intent == "help":
        return _help()
    if intent == "forecast":
        return _forecast(db, q, as_of, product)
    if intent is None and product is not None:
        return _product_stock(db, q, as_of, product)
    if intent == "low_stock":
        return _low_stock(db, q, as_of)
    if intent == "overstock":
        return _overstock(db, q, as_of)
    if intent == "reorder":
        return _reorder(db, q, as_of)
    if intent == "supplier":
        return _suppliers(db, q, as_of)
    if intent == "valuation":
        return _valuation(db, q, as_of)
    if intent == "top_products":
        return _top_products(db, q, as_of)
    if intent == "revenue":
        return _revenue(db, q, as_of)
    if intent == "overview":
        return _overview(db, q, as_of)
    # Stock lookups phrased without keywords ("how many iPhone cases do we have").
    product = find_product(db, q)
    if product is not None:
        return _product_stock(db, q, as_of, product)
    if find_supplier(db, q) is not None:
        return _suppliers(db, q, as_of)
    return Answer(
        "unknown",
        "I couldn't match that to your inventory data. I can answer questions about stock levels, "
        "reorders, sales and revenue, forecasts, suppliers and inventory value.",
        suggestions=EXAMPLES[:4],
    )


# ---------------------------------------------------------------------------
# Optional Ollama phrasing
# ---------------------------------------------------------------------------

_status_cache: dict[str, tuple[float, dict]] = {}
STATUS_TTL = 30.0


def ollama_status() -> dict:
    """Whether Ollama is reachable and the configured model is installed. Cached briefly."""
    if not settings.ollama_enabled:
        return {"available": False, "model": None, "reason": "disabled"}
    cached = _status_cache.get("status")
    if cached and time.monotonic() - cached[0] < STATUS_TTL:
        return cached[1]
    status = {"available": False, "model": settings.ollama_model, "reason": "unreachable"}
    try:
        resp = httpx.get(f"{settings.ollama_url}/api/tags", timeout=1.5)
        resp.raise_for_status()
        models = [m.get("name", "") for m in resp.json().get("models", [])]
        wanted = settings.ollama_model
        match = next((m for m in models if m == wanted or m.split(":")[0] == wanted), None)
        if match:
            status = {"available": True, "model": match, "reason": None}
        else:
            status["reason"] = f"model '{wanted}' not installed"
    except (httpx.HTTPError, ValueError):
        pass
    _status_cache["status"] = (time.monotonic(), status)
    return status


SYSTEM_PROMPT = (
    "You are the assistant inside ChainCast, an inventory planning tool. Rewrite the DRAFT ANSWER "
    "so it reads naturally for a business owner, in at most 3 sentences. Use only the numbers, names "
    "and dates in the draft and facts. Do not add new figures, estimates, advice beyond the draft, or "
    "mention that you were given a draft. If the draft says data is missing, say so plainly."
)


def _rephrase(question: str, ans: Answer, model: str) -> str | None:
    payload = {
        "model": model,
        "stream": False,
        "options": {"temperature": 0.2, "num_predict": 220},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"QUESTION: {question}\nDRAFT ANSWER: {ans.text}\n"
                f"FACTS: {json.dumps(ans.facts, default=str)}",
            },
        ],
    }
    try:
        resp = httpx.post(f"{settings.ollama_url}/api/chat", json=payload,
                          timeout=settings.ollama_timeout_seconds)
        resp.raise_for_status()
        content = resp.json().get("message", {}).get("content", "").strip()
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("Ollama rephrase failed: %s", exc)
        return None
    if not content:
        return None
    # Guard against hallucinated figures: every number in the reply must appear in the draft.
    draft_numbers = set(re.findall(r"\d[\d,.]*", ans.text + json.dumps(ans.facts, default=str)))
    reply_numbers = set(re.findall(r"\d[\d,.]*", content))
    normalise = lambda s: s.replace(",", "").rstrip(".")  # noqa: E731
    if {normalise(n) for n in reply_numbers} - {normalise(n) for n in draft_numbers}:
        log.info("Discarded LLM reply containing figures not present in the draft")
        return None
    return content


# Answers that draw on data a role may not see elsewhere in the app.
INTENT_PERMISSIONS = {
    "reorder": "manage_purchasing",
    "overstock": "view_analytics",
    "valuation": "view_analytics",
    "supplier": "view_analytics",
}


def ask(db: Session, question: str, as_of: date | None = None, use_llm: bool = True,
        permissions: frozenset[str] | set[str] | None = None) -> dict:
    """Answer a question. ``permissions`` limits topics to what the asker's role may see."""
    ans = answer_rules(db, question, as_of)
    needed = INTENT_PERMISSIONS.get(ans.intent)
    if permissions is not None and needed and needed not in permissions:
        return Answer(
            intent="forbidden",
            text="Your role doesn't include access to that information. Ask a manager or the business owner.",
            suggestions=["Which products are low on stock?", "What were total sales last 30 days?"],
        ).as_dict()
    if use_llm and ans.intent not in ("help", "unknown"):
        status = ollama_status()
        if status["available"]:
            rewritten = _rephrase(question, ans, status["model"])
            if rewritten:
                ans.text = rewritten
                ans.source = "ollama"
    return ans.as_dict()
