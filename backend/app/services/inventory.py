"""Inventory health: demand rates, safety stock, reorder points and stock status.

Definitions (shown to users in the UI):
- Safety stock     = z(95%) x daily demand std-dev x sqrt(lead time)
- Reorder point    = expected demand over lead time + safety stock
- Order-up-to      = safety stock + expected demand over (lead time + target days of cover)
- Low stock        = stock on hand at or below the reorder point
- Overstock        = more days of cover than max(90, 2 x (lead time + target cover))
- No demand        = stock held but no sales in the last 56 days
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import date, timedelta

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import POStatus, PurchaseOrder
from . import cache, data, forecasting

Z_95 = 1.645
HISTORY_DAYS = 365
NO_DEMAND_WINDOW = 56


@dataclass
class InventoryMetrics:
    product_id: int
    avg_daily_demand: float
    demand_std: float
    lead_time_days: int
    safety_stock: int
    reorder_point: int
    order_up_to: int
    on_order: int
    days_of_cover: float | None
    status: str
    stock_value: float
    overstock_threshold_days: int

    def as_dict(self) -> dict:
        return asdict(self)


def history_window(as_of: date | None = None) -> tuple[date, date]:
    """Forecasting uses complete days only, so history ends yesterday."""
    end = (as_of or data.today()) - timedelta(days=1)
    return end - timedelta(days=HISTORY_DAYS - 1), end


def open_order_quantities(db: Session) -> dict[int, int]:
    rows = db.execute(
        select(PurchaseOrder.product_id, func.sum(PurchaseOrder.quantity))
        .where(PurchaseOrder.status == POStatus.ORDERED)
        .group_by(PurchaseOrder.product_id)
    ).all()
    return {pid: int(qty) for pid, qty in rows}


def classify(
    stock: int, rate: float, reorder_point: int, sold_recently: bool, overstock_days: int
) -> tuple[str, float | None]:
    days_of_cover = round(stock / rate, 1) if rate > 0 else None
    if stock <= 0:
        return "out_of_stock", 0.0 if rate > 0 else None
    if not sold_recently:
        return "no_demand", days_of_cover
    if stock <= reorder_point:
        return "low_stock", days_of_cover
    if days_of_cover is not None and days_of_cover > overstock_days:
        return "overstock", days_of_cover
    return "healthy", days_of_cover


def compute_metrics(db: Session, as_of: date | None = None) -> dict[int, InventoryMetrics]:
    """Metrics for every product, keyed by product id."""
    return cache.cached(db, "metrics", history_window(as_of), lambda: _compute_metrics(db, as_of))


def _compute_metrics(db: Session, as_of: date | None) -> dict[int, InventoryMetrics]:
    products = data.products_frame(db)
    if products.empty:
        return {}
    start, end = history_window(as_of)
    sales = data.sales_frame(db, start, end)
    matrix = data.daily_matrix(sales, start, end)
    on_order = open_order_quantities(db)

    result: dict[int, InventoryMetrics] = {}
    for row in products.itertuples(index=False):
        pid = int(row.id)
        series = matrix[pid] if pid in matrix.columns else pd.Series(0, index=matrix.index)
        rate, std = forecasting.demand_profile(series)
        sold_recently = bool(series.iloc[-NO_DEMAND_WINDOW:].sum() > 0)
        if not sold_recently:
            rate, std = 0.0, 0.0
        lead = int(row.lead_time_days)
        safety = math.ceil(Z_95 * std * math.sqrt(max(lead, 1))) if rate > 0 else 0
        reorder_point = math.ceil(rate * lead) + safety if rate > 0 else 0
        order_up_to = safety + math.ceil(rate * (lead + int(row.target_days_of_cover)))
        overstock_days = max(90, 2 * (lead + int(row.target_days_of_cover)))
        status, cover = classify(
            int(row.stock_on_hand), rate, reorder_point, sold_recently, overstock_days
        )
        result[pid] = InventoryMetrics(
            product_id=pid,
            avg_daily_demand=round(rate, 2),
            demand_std=round(std, 2),
            lead_time_days=lead,
            safety_stock=safety,
            reorder_point=reorder_point,
            order_up_to=order_up_to,
            on_order=on_order.get(pid, 0),
            days_of_cover=cover,
            status=status,
            stock_value=round(float(row.stock_on_hand) * float(row.unit_cost), 2),
            overstock_threshold_days=overstock_days,
        )
    return result


def inventory_table(db: Session, as_of: date | None = None) -> list[dict]:
    """Products joined with their metrics, ready for the API."""
    products = data.products_frame(db)
    metrics = compute_metrics(db, as_of)
    rows = []
    for p in products.to_dict(orient="records"):
        m = metrics[int(p["id"])]
        rows.append(
            {
                "id": int(p["id"]),
                "sku": p["sku"],
                "name": p["name"],
                "category": p["category"],
                "unit_cost": float(p["unit_cost"]),
                "unit_price": float(p["unit_price"]),
                "stock_on_hand": int(p["stock_on_hand"]),
                "min_order_qty": int(p["min_order_qty"]),
                "target_days_of_cover": int(p["target_days_of_cover"]),
                "supplier_id": None if pd.isna(p["supplier_id"]) else int(p["supplier_id"]),
                "supplier_name": None if pd.isna(p["supplier_name"]) else p["supplier_name"],
                "is_active": bool(p["is_active"]),
                "avg_daily_demand": m.avg_daily_demand,
                "days_of_cover": m.days_of_cover,
                "reorder_point": m.reorder_point,
                "safety_stock": m.safety_stock,
                "on_order": m.on_order,
                "status": m.status,
                "stock_value": m.stock_value,
                "lead_time_days": m.lead_time_days,
            }
        )
    return rows


def round_to_moq(quantity: float, moq: int) -> int:
    if quantity <= 0:
        return 0
    moq = max(moq, 1)
    return int(math.ceil(quantity / moq) * moq)


def recommendations(db: Session, as_of: date | None = None) -> list[dict]:
    """Reorder suggestions for active products whose inventory position is at or below ROP."""
    as_of = as_of or data.today()
    rows = inventory_table(db, as_of)
    suggestions = []
    for r in rows:
        if not r["is_active"] or r["avg_daily_demand"] <= 0:
            continue
        position = r["stock_on_hand"] + r["on_order"]
        if position > r["reorder_point"]:
            continue
        rate = r["avg_daily_demand"]
        lead = r["lead_time_days"]
        order_up_to = r["safety_stock"] + math.ceil(rate * (lead + r["target_days_of_cover"]))
        qty = round_to_moq(order_up_to - position, r["min_order_qty"])
        if qty <= 0:
            continue
        days_left = r["stock_on_hand"] / rate
        stockout = as_of + timedelta(days=int(days_left))
        order_by = stockout - timedelta(days=lead)
        if r["stock_on_hand"] == 0 or days_left < lead:
            urgency = "critical"
            reason = (
                "Out of stock" if r["stock_on_hand"] == 0
                else f"Stock runs out in {days_left:.0f} days; supplier lead time is {lead} days"
            )
        elif r["stock_on_hand"] <= r["safety_stock"] or (order_by - as_of).days <= 3:
            urgency = "high"
            reason = f"Into safety stock; order by {order_by.isoformat()} to avoid a stockout"
        else:
            urgency = "medium"
            reason = f"At reorder point; {days_left:.0f} days of cover left"
        suggestions.append(
            {
                "product_id": r["id"],
                "sku": r["sku"],
                "name": r["name"],
                "category": r["category"],
                "supplier_id": r["supplier_id"],
                "supplier_name": r["supplier_name"],
                "stock_on_hand": r["stock_on_hand"],
                "on_order": r["on_order"],
                "reorder_point": r["reorder_point"],
                "avg_daily_demand": rate,
                "lead_time_days": lead,
                "days_of_cover": round(days_left, 1),
                "stockout_date": stockout.isoformat(),
                "order_by_date": max(order_by, as_of).isoformat(),
                "recommended_qty": qty,
                "min_order_qty": r["min_order_qty"],
                "unit_cost": r["unit_cost"],
                "estimated_cost": round(qty * r["unit_cost"], 2),
                "urgency": urgency,
                "reason": reason,
            }
        )
    order = {"critical": 0, "high": 1, "medium": 2}
    suggestions.sort(key=lambda s: (order[s["urgency"]], s["days_of_cover"]))
    return suggestions
