"""Dashboard analytics."""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta

import pandas as pd
from sqlalchemy.orm import Session

from . import data, inventory


def _pct_change(current: float, previous: float) -> float | None:
    if previous == 0:
        return None
    return round((current - previous) / previous * 100, 1)


def _summary(df: pd.DataFrame) -> dict:
    revenue = float(df["revenue"].sum())
    cogs = float(df["cogs"].sum())
    return {
        "revenue": round(revenue, 2),
        "units": int(df["quantity"].sum()),
        "orders": int(len(df)),
        "gross_margin_pct": round((revenue - cogs) / revenue * 100, 1) if revenue else None,
    }


def dashboard(db: Session, days: int = 30, as_of: date | None = None) -> dict:
    as_of = as_of or data.today()
    # Sales periods cover complete days only: today is still in progress, and
    # counting it would understate the current period and bend the trend down.
    last_day = as_of - timedelta(days=1)
    cur_start, cur_end = data.period_bounds(days, last_day)
    prev_end = cur_start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=days - 1)
    trend_start = last_day - timedelta(days=max(days, 90) - 1)

    sales = data.sales_frame(db, min(prev_start, trend_start), last_day)
    current = sales[sales["sale_date"] >= pd.Timestamp(cur_start)]
    previous = sales[
        (sales["sale_date"] >= pd.Timestamp(prev_start)) & (sales["sale_date"] <= pd.Timestamp(prev_end))
    ]
    cur, prev = _summary(current), _summary(previous)

    inv = inventory.inventory_table(db, as_of)
    status_counts = Counter(r["status"] for r in inv if r["is_active"])
    inventory_value = round(sum(r["stock_value"] for r in inv), 2)

    # Revenue trend with 7-day moving average.
    trend_sales = sales[sales["sale_date"] >= pd.Timestamp(trend_start)]
    daily = (
        trend_sales.groupby("sale_date")["revenue"].sum()
        .reindex(pd.date_range(trend_start, last_day, freq="D"), fill_value=0.0)
    )
    ma7 = daily.rolling(7, min_periods=1).mean()
    trend = [
        {"date": d.date().isoformat(), "revenue": round(float(v), 2), "avg_7d": round(float(m), 2)}
        for (d, v), m in zip(daily.items(), ma7, strict=True)
    ]

    by_category = (
        current.groupby("category")
        .agg(revenue=("revenue", "sum"), units=("quantity", "sum"))
        .sort_values("revenue", ascending=False)
        .reset_index()
    )
    by_channel = current.groupby("channel")["revenue"].sum().sort_values(ascending=False)

    names = {r["id"]: r for r in inv}
    top = (
        current.groupby("product_id")
        .agg(revenue=("revenue", "sum"), units=("quantity", "sum"))
        .sort_values("revenue", ascending=False)
        .head(5)
    )
    top_products = [
        {
            "product_id": int(pid),
            "name": names[int(pid)]["name"],
            "sku": names[int(pid)]["sku"],
            "revenue": round(float(r.revenue), 2),
            "units": int(r.units),
            "status": names[int(pid)]["status"],
        }
        for pid, r in top.iterrows()
    ]

    attention = sorted(
        (r for r in inv if r["is_active"] and r["status"] in ("out_of_stock", "low_stock")),
        key=lambda r: (r["status"] != "out_of_stock", r["days_of_cover"] or 0),
    )[:6]

    return {
        "period_days": days,
        "as_of": as_of.isoformat(),
        "sales_through": last_day.isoformat(),
        "kpis": {
            "revenue": cur["revenue"],
            "revenue_change_pct": _pct_change(cur["revenue"], prev["revenue"]),
            "units": cur["units"],
            "units_change_pct": _pct_change(cur["units"], prev["units"]),
            "gross_margin_pct": cur["gross_margin_pct"],
            "gross_margin_change_pts": round(cur["gross_margin_pct"] - prev["gross_margin_pct"], 1)
            if cur["gross_margin_pct"] is not None and prev["gross_margin_pct"] is not None
            else None,
            "inventory_value": inventory_value,
            "active_products": sum(1 for r in inv if r["is_active"]),
            "stock_alerts": status_counts["out_of_stock"] + status_counts["low_stock"],
        },
        "inventory_health": {
            status: status_counts.get(status, 0)
            for status in ("healthy", "low_stock", "out_of_stock", "overstock", "no_demand")
        },
        "revenue_trend": trend,
        "sales_by_category": [
            {"category": r.category, "revenue": round(float(r.revenue), 2), "units": int(r.units)}
            for r in by_category.itertuples()
        ],
        "sales_by_channel": [
            {"channel": ch, "revenue": round(float(v), 2)} for ch, v in by_channel.items()
        ],
        "top_products": top_products,
        "attention": [
            {
                "product_id": r["id"],
                "name": r["name"],
                "sku": r["sku"],
                "status": r["status"],
                "stock_on_hand": r["stock_on_hand"],
                "days_of_cover": r["days_of_cover"],
                "on_order": r["on_order"],
            }
            for r in attention
        ],
    }
