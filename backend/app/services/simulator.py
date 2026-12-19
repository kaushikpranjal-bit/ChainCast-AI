"""What-if simulation for demand changes and supplier delays.

For each active product the simulator projects stock day by day over the horizon,
using the forecast demand rate, current stock, open purchase orders arriving on
their expected dates, and the product's current reorder policy (reorder point and
order-up-to level) placing new orders as stock falls. It runs twice: once as the
baseline and once under the scenario. Unmet demand is counted as lost sales, so the
difference shows where today's policy breaks under the shock and what it costs.
"""

from __future__ import annotations

import math
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import POStatus, PurchaseOrder
from ..schemas import Scenario
from . import data, inventory


def _project(
    stock: int,
    daily_demand: float,
    arrivals: dict[int, int],
    horizon: int,
    reorder_point: int,
    order_up_to: int,
    moq: int,
    lead_time: int,
) -> dict:
    """Simulate one product under the current reorder policy.

    Each day: receive arrivals, serve demand (shortfall is lost), then if the
    inventory position (on hand + in transit) is at or below the reorder point,
    place an order up to the order-up-to level that arrives after `lead_time` days.
    Policy parameters come from normal demand, so a scenario tests whether the
    existing policy copes with the shock.
    """
    pending = dict(arrivals)
    level = float(stock)
    lost = 0.0
    stockout_day: int | None = None
    orders_placed = 0
    path: list[float] = []
    lost_by_day: list[float] = []
    for day in range(horizon):
        level += pending.pop(day, 0)
        shortfall = 0.0
        if level >= daily_demand:
            level -= daily_demand
        else:
            shortfall = daily_demand - level
            level = 0.0
            if stockout_day is None and daily_demand > 0:
                stockout_day = day
        lost += shortfall
        if daily_demand > 0:
            in_transit = sum(q for d, q in pending.items() if d > day)
            position = level + in_transit
            if position <= reorder_point:
                qty = inventory.round_to_moq(order_up_to - position, moq)
                if qty > 0:
                    arrive = day + max(lead_time, 1)
                    pending[arrive] = pending.get(arrive, 0) + qty
                    orders_placed += 1
        path.append(level)
        lost_by_day.append(shortfall)
    return {"stockout_day": stockout_day, "lost_units": lost, "path": path,
            "lost_by_day": lost_by_day, "orders_placed": orders_placed}


def run(db: Session, scenario: Scenario, as_of: date | None = None) -> dict:
    as_of = as_of or data.today()
    horizon = scenario.horizon_days
    rows = [r for r in inventory.inventory_table(db, as_of) if r["is_active"]]
    categories = {r["category"] for r in rows}
    if scenario.demand_category and scenario.demand_category not in categories:
        raise ValueError(f"Unknown category: {scenario.demand_category}")

    open_pos = db.scalars(
        select(PurchaseOrder).where(PurchaseOrder.status == POStatus.ORDERED)
    ).all()
    multiplier = 1 + scenario.demand_change_pct / 100

    def arrivals_for(product_id: int, delayed: bool) -> dict[int, int]:
        out: dict[int, int] = {}
        for po in open_pos:
            if po.product_id != product_id:
                continue
            expected = po.expected_date or as_of
            if delayed and (
                scenario.delayed_supplier_id is None or po.supplier_id == scenario.delayed_supplier_id
            ):
                expected += timedelta(days=scenario.supplier_delay_days)
            offset = max((expected - as_of).days, 0)
            if offset < horizon:
                out[offset] = out.get(offset, 0) + po.quantity
        return out

    products = []
    base_stock_days = [0] * horizon
    scen_stock_days = [0] * horizon
    base_lost_rev = [0.0] * horizon
    scen_lost_rev = [0.0] * horizon

    for r in rows:
        rate = r["avg_daily_demand"]
        demand_hit = scenario.demand_category in (None, "", r["category"])
        supplier_hit = scenario.supplier_delay_days > 0 and (
            scenario.delayed_supplier_id is None or r["supplier_id"] == scenario.delayed_supplier_id
        )
        scen_rate = rate * multiplier if demand_hit else rate

        lead = r["lead_time_days"] + (scenario.supplier_delay_days if supplier_hit else 0)
        policy = {
            "reorder_point": r["reorder_point"],
            "order_up_to": r["safety_stock"] + math.ceil(rate * (r["lead_time_days"] + r["target_days_of_cover"])),
            "moq": r["min_order_qty"],
        }
        base = _project(r["stock_on_hand"], rate, arrivals_for(r["id"], False), horizon,
                        lead_time=r["lead_time_days"], **policy)
        scen = _project(r["stock_on_hand"], scen_rate, arrivals_for(r["id"], supplier_hit), horizon,
                        lead_time=lead, **policy)
        for day in range(horizon):
            base_stock_days[day] += 1 if base["path"][day] > 0 or rate == 0 else 0
            scen_stock_days[day] += 1 if scen["path"][day] > 0 or scen_rate == 0 else 0
        # Daily lost revenue, accumulated for the chart.
        for result, bucket in ((base, base_lost_rev), (scen, scen_lost_rev)):
            for day, shortfall in enumerate(result["lost_by_day"]):
                bucket[day] += shortfall * r["unit_price"]

        incoming = sum(arrivals_for(r["id"], supplier_hit).values())
        # Buffer to order now that would cover the scenario's extra lost sales.
        extra_lost = max(scen["lost_units"] - base["lost_units"], 0)
        extra_qty = inventory.round_to_moq(extra_lost, r["min_order_qty"]) if extra_lost >= 1 else 0
        order_by_offset = (
            scen["stockout_day"] - lead if scen["stockout_day"] is not None and extra_qty else None
        )
        changed = (
            base["stockout_day"] != scen["stockout_day"]
            or math.floor(scen["lost_units"]) != math.floor(base["lost_units"])
        )
        if scen["stockout_day"] is None and base["stockout_day"] is None and not changed:
            continue
        products.append(
            {
                "product_id": r["id"],
                "sku": r["sku"],
                "name": r["name"],
                "category": r["category"],
                "supplier_name": r["supplier_name"],
                "stock_on_hand": r["stock_on_hand"],
                "incoming": incoming,
                "baseline_daily_demand": round(rate, 2),
                "scenario_daily_demand": round(scen_rate, 2),
                "baseline_stockout_date": (as_of + timedelta(days=base["stockout_day"])).isoformat()
                if base["stockout_day"] is not None
                else None,
                "scenario_stockout_date": (as_of + timedelta(days=scen["stockout_day"])).isoformat()
                if scen["stockout_day"] is not None
                else None,
                "baseline_lost_units": round(base["lost_units"]),
                "scenario_lost_units": round(scen["lost_units"]),
                "scenario_lost_revenue": round(scen["lost_units"] * r["unit_price"], 2),
                "additional_lost_revenue": round(
                    (scen["lost_units"] - base["lost_units"]) * r["unit_price"], 2
                ),
                "effective_lead_time_days": lead,
                "order_by_date": (as_of + timedelta(days=max(order_by_offset, 0))).isoformat()
                if order_by_offset is not None
                else None,
                "order_now_too_late": order_by_offset is not None and order_by_offset < 0,
                "extra_order_qty": extra_qty,
                "extra_order_cost": round(extra_qty * r["unit_cost"], 2),
            }
        )

    products.sort(key=lambda p: p["scenario_lost_revenue"], reverse=True)
    total = len(rows) or 1
    timeline = []
    base_cum = scen_cum = 0.0
    for day in range(horizon):
        base_cum += base_lost_rev[day]
        scen_cum += scen_lost_rev[day]
        timeline.append(
            {
                "date": (as_of + timedelta(days=day)).isoformat(),
                "baseline_in_stock_pct": round(base_stock_days[day] / total * 100, 1),
                "scenario_in_stock_pct": round(scen_stock_days[day] / total * 100, 1),
                "baseline_lost_revenue": round(base_cum, 2),
                "scenario_lost_revenue": round(scen_cum, 2),
            }
        )
    base_lost = sum(base_lost_rev)
    scen_lost = sum(scen_lost_rev)
    return {
        "scenario": scenario.model_dump(),
        "as_of": as_of.isoformat(),
        "summary": {
            "products_evaluated": len(rows),
            "baseline_stockouts": sum(1 for p in products if p["baseline_stockout_date"]),
            "scenario_stockouts": sum(1 for p in products if p["scenario_stockout_date"]),
            "baseline_lost_revenue": round(base_lost, 2),
            "scenario_lost_revenue": round(scen_lost, 2),
            "additional_lost_revenue": round(scen_lost - base_lost, 2),
            "mitigation_cost": round(sum(p["extra_order_cost"] for p in products), 2),
            "too_late_to_order": sum(1 for p in products if p["order_now_too_late"]),
            "end_in_stock_pct": timeline[-1]["scenario_in_stock_pct"] if timeline else 100.0,
        },
        "timeline": timeline,
        "products": products,
    }
