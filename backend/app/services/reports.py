"""Reports and rule-based business insights."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import POStatus, PurchaseOrder, Supplier
from . import data, inventory


def abc_analysis(db: Session, days: int = 365, as_of: date | None = None) -> dict:
    """Pareto classification of products by revenue: A = top 80%, B = next 15%, C = rest."""
    as_of = as_of or data.today()
    start, end = data.period_bounds(days, as_of)
    sales = data.sales_frame(db, start, end)
    products = data.products_frame(db)
    revenue = sales.groupby("product_id")["revenue"].sum()
    units = sales.groupby("product_id")["quantity"].sum()
    df = products[["id", "sku", "name", "category"]].copy()
    df["revenue"] = df["id"].map(revenue).fillna(0.0)
    df["units"] = df["id"].map(units).fillna(0).astype(int)
    df = df.sort_values("revenue", ascending=False).reset_index(drop=True)
    total = float(df["revenue"].sum())
    df["share_pct"] = (df["revenue"] / total * 100) if total else 0.0
    df["cumulative_pct"] = df["share_pct"].cumsum()
    prior = df["cumulative_pct"] - df["share_pct"]
    df["abc"] = ["A" if p < 80 else "B" if p < 95 else "C" for p in prior]
    if total == 0:
        df["abc"] = "C"

    items = [
        {
            "product_id": int(r.id),
            "sku": r.sku,
            "name": r.name,
            "category": r.category,
            "revenue": round(float(r.revenue), 2),
            "units": int(r.units),
            "share_pct": round(float(r.share_pct), 2),
            "cumulative_pct": round(float(r.cumulative_pct), 2),
            "class": r.abc,
        }
        for r in df.itertuples()
    ]
    summary = []
    for cls in ("A", "B", "C"):
        group = df[df["abc"] == cls]
        summary.append(
            {
                "class": cls,
                "products": int(len(group)),
                "revenue": round(float(group["revenue"].sum()), 2),
                "share_pct": round(float(group["revenue"].sum() / total * 100), 1) if total else 0.0,
            }
        )
    return {"period_days": days, "total_revenue": round(total, 2), "summary": summary, "items": items}


def valuation(db: Session, as_of: date | None = None) -> dict:
    """Inventory value at cost and retail, by category, with excess stock value."""
    rows = inventory.inventory_table(db, as_of)
    metrics = inventory.compute_metrics(db, as_of)
    by_cat: dict[str, dict] = {}
    for r in rows:
        m = metrics[r["id"]]
        excess_units = 0
        if r["status"] == "overstock":
            excess_units = max(r["stock_on_hand"] - m.order_up_to, 0)
        elif r["status"] == "no_demand":
            excess_units = r["stock_on_hand"]
        c = by_cat.setdefault(
            r["category"],
            {"category": r["category"], "products": 0, "units": 0, "cost_value": 0.0,
             "retail_value": 0.0, "excess_value": 0.0},
        )
        c["products"] += 1
        c["units"] += r["stock_on_hand"]
        c["cost_value"] += r["stock_on_hand"] * r["unit_cost"]
        c["retail_value"] += r["stock_on_hand"] * r["unit_price"]
        c["excess_value"] += excess_units * r["unit_cost"]
    cats = sorted(by_cat.values(), key=lambda c: c["cost_value"], reverse=True)
    for c in cats:
        for k in ("cost_value", "retail_value", "excess_value"):
            c[k] = round(c[k], 2)
    totals = {
        k: round(sum(c[k] for c in cats), 2)
        for k in ("units", "cost_value", "retail_value", "excess_value")
    }
    totals["units"] = int(totals["units"])
    return {"categories": cats, "totals": totals}


def slow_movers(db: Session, as_of: date | None = None) -> list[dict]:
    """Products with no recent demand or excessive cover, ranked by capital tied up."""
    as_of = as_of or data.today()
    rows = inventory.inventory_table(db, as_of)
    start = as_of - timedelta(days=364)
    sales = data.sales_frame(db, start, as_of)
    last_sale = sales.groupby("product_id")["sale_date"].max()
    out = []
    for r in rows:
        if r["status"] not in ("overstock", "no_demand") or r["stock_on_hand"] == 0:
            continue
        last = last_sale.get(r["id"])
        out.append(
            {
                "product_id": r["id"],
                "sku": r["sku"],
                "name": r["name"],
                "category": r["category"],
                "status": r["status"],
                "stock_on_hand": r["stock_on_hand"],
                "days_of_cover": r["days_of_cover"],
                "stock_value": r["stock_value"],
                "last_sale_date": last.date().isoformat() if last is not None and not pd.isna(last) else None,
                "days_since_last_sale": (as_of - last.date()).days
                if last is not None and not pd.isna(last)
                else None,
            }
        )
    out.sort(key=lambda r: r["stock_value"], reverse=True)
    return out


def supplier_performance(db: Session) -> list[dict]:
    """On-time delivery and actual vs quoted lead time from received purchase orders."""
    suppliers = db.scalars(select(Supplier).order_by(Supplier.name)).all()
    pos = db.scalars(select(PurchaseOrder).where(PurchaseOrder.supplier_id.is_not(None))).all()
    out = []
    for s in suppliers:
        mine = [p for p in pos if p.supplier_id == s.id]
        received = [p for p in mine if p.status == POStatus.RECEIVED and p.ordered_date and p.received_date]
        on_time = [p for p in received if p.expected_date and p.received_date <= p.expected_date]
        actual_leads = [(p.received_date - p.ordered_date).days for p in received]
        open_orders = [p for p in mine if p.status == POStatus.ORDERED]
        out.append(
            {
                "supplier_id": s.id,
                "name": s.name,
                "country": s.country,
                "quoted_lead_time_days": s.lead_time_days,
                "avg_actual_lead_time_days": round(sum(actual_leads) / len(actual_leads), 1)
                if actual_leads
                else None,
                "orders_received": len(received),
                "on_time_rate_pct": round(len(on_time) / len(received) * 100, 1) if received else None,
                "open_orders": len(open_orders),
                "open_order_value": round(sum(p.quantity * p.unit_cost for p in open_orders), 2),
                "spend_total": round(sum(p.quantity * p.unit_cost for p in received), 2),
            }
        )
    return out


def monthly_sales(db: Session, months: int = 12, as_of: date | None = None) -> list[dict]:
    as_of = as_of or data.today()
    start = (pd.Timestamp(as_of).to_period("M") - (months - 1)).to_timestamp().date()
    sales = data.sales_frame(db, start, as_of)
    if sales.empty:
        return []
    sales["month"] = sales["sale_date"].dt.to_period("M").astype(str)
    grouped = sales.groupby("month").agg(
        revenue=("revenue", "sum"), units=("quantity", "sum"), cogs=("cogs", "sum")
    )
    return [
        {
            "month": m,
            "revenue": round(float(r.revenue), 2),
            "units": int(r.units),
            "gross_profit": round(float(r.revenue - r.cogs), 2),
        }
        for m, r in grouped.iterrows()
    ]


def insights(db: Session, as_of: date | None = None) -> list[dict]:
    """Actionable findings derived from the data. Each links to where it can be acted on."""
    as_of = as_of or data.today()
    found: list[dict] = []
    recs = inventory.recommendations(db, as_of)
    critical = [r for r in recs if r["urgency"] == "critical"]
    if critical:
        cost = sum(r["estimated_cost"] for r in critical)
        names = ", ".join(r["name"] for r in critical[:3])
        more = f" and {len(critical) - 3} more" if len(critical) > 3 else ""
        found.append(
            {
                "severity": "critical",
                "title": f"{len(critical)} product{'s' if len(critical) != 1 else ''} will stock out before replenishment can arrive",
                "detail": f"{names}{more}. Ordering the recommended quantities costs {data.money(db, cost)}.",
                "action": {"label": "Review reorders", "href": "/reorder"},
            }
        )

    slow = slow_movers(db, as_of)
    if slow:
        tied = sum(r["stock_value"] for r in slow)
        dead = [r for r in slow if r["status"] == "no_demand"]
        detail = f"{data.money(db, tied)} is tied up in {len(slow)} slow-moving products"
        if dead:
            detail += f", including {len(dead)} with no sales in the last 8 weeks"
        found.append(
            {
                "severity": "warning",
                "title": "Capital tied up in excess stock",
                "detail": detail + ". Consider promotions, returns to vendor or pausing reorders.",
                "action": {"label": "View slow movers", "href": "/reports?tab=slow"},
            }
        )

    for s in supplier_performance(db):
        if s["on_time_rate_pct"] is not None and s["orders_received"] >= 3 and s["on_time_rate_pct"] < 80:
            found.append(
                {
                    "severity": "warning",
                    "title": f"{s['name']} delivers late {100 - s['on_time_rate_pct']:.0f}% of the time",
                    "detail": f"Average actual lead time is {s['avg_actual_lead_time_days']} days against "
                    f"{s['quoted_lead_time_days']} quoted. Raise safety stock or update the quoted lead time.",
                    "action": {"label": "Supplier performance", "href": "/reports?tab=suppliers"},
                }
            )

    start = as_of - timedelta(days=27)
    prev_start = start - timedelta(days=28)
    sales = data.sales_frame(db, prev_start, as_of)
    if not sales.empty:
        recent = sales[sales["sale_date"] >= pd.Timestamp(start)].groupby("category")["revenue"].sum()
        prior = sales[sales["sale_date"] < pd.Timestamp(start)].groupby("category")["revenue"].sum()
        for cat in recent.index.union(prior.index):
            cur, prev = float(recent.get(cat, 0)), float(prior.get(cat, 0))
            if prev >= 1000 and cur > prev * 1.2:
                found.append(
                    {
                        "severity": "info",
                        "title": f"{cat} demand is up {(cur / prev - 1) * 100:.0f}% over the last 4 weeks",
                        "detail": f"Revenue rose from {data.money(db, prev)} to {data.money(db, cur)}. Check that reorder points "
                        "reflect the higher run rate.",
                        "action": {"label": "Open forecast", "href": "/forecast"},
                    }
                )
            elif prev >= 1000 and cur < prev * 0.8:
                found.append(
                    {
                        "severity": "info",
                        "title": f"{cat} demand is down {(1 - cur / prev) * 100:.0f}% over the last 4 weeks",
                        "detail": f"Revenue fell from {data.money(db, prev)} to {data.money(db, cur)}. Avoid over-ordering until demand recovers.",
                        "action": {"label": "Open forecast", "href": "/forecast"},
                    }
                )

    abc = abc_analysis(db, 90, as_of)
    a_items = {i["product_id"] for i in abc["items"] if i["class"] == "A"}
    a_at_risk = [r for r in recs if r["product_id"] in a_items]
    if a_at_risk:
        found.append(
            {
                "severity": "warning",
                "title": f"{len(a_at_risk)} top-revenue (class A) product{'s are' if len(a_at_risk) != 1 else ' is'} below reorder point",
                "detail": "These products generate most of your revenue; stockouts here cost the most.",
                "action": {"label": "Review reorders", "href": "/reorder"},
            }
        )
    order = {"critical": 0, "warning": 1, "info": 2}
    found.sort(key=lambda f: order[f["severity"]])
    return found
