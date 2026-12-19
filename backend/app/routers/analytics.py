"""Dashboard, forecasting, recommendations, simulator and reports."""

from __future__ import annotations

from typing import Literal

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import require
from ..models import Product, Supplier
from ..permissions import Perm
from ..schemas import Scenario
from ..services import analytics, data, forecasting, inventory, reports, simulator
from .common import csv_response, get_or_404

# Every endpoint needs a signed-in member; the session is then bound to their business.
router = APIRouter(
    prefix="/api", tags=["analytics"], dependencies=[Depends(require(Perm.VIEW))]
)


@router.get("/dashboard")
def dashboard(days: int = Query(30, ge=7, le=365), db: Session = Depends(get_db)):
    return analytics.dashboard(db, days)


@router.get("/forecast")
def forecast(
    db: Session = Depends(get_db),
    product_id: int | None = None,
    category: str | None = Query(None, max_length=80),
    horizon: int = Query(30, ge=7, le=90),
    history_days: int = Query(120, ge=28, le=365),
):
    if product_id is not None and category:
        raise HTTPException(status_code=422, detail="Choose a product or a category, not both")
    start, end = inventory.history_window()
    sales = data.sales_frame(db, start, end)
    scope = {"type": "all", "label": "All products"}
    if product_id is not None:
        product = get_or_404(db, Product, product_id, "Product")
        sales = sales[sales["product_id"] == product_id]
        scope = {"type": "product", "label": product.name, "product_id": product.id, "sku": product.sku}
    elif category:
        if category not in set(sales["category"]) and not db.query(Product).filter_by(category=category).first():
            raise HTTPException(status_code=404, detail=f"Category '{category}' not found")
        sales = sales[sales["category"] == category]
        scope = {"type": "category", "label": category}
    series = sales.groupby("sale_date")["quantity"].sum().reindex(
        pd.date_range(start, end, freq="D"), fill_value=0
    )
    result = forecasting.forecast(series, horizon)
    result["history"] = result["history"][-history_days:]
    result["scope"] = scope
    return result


@router.get("/recommendations", dependencies=[Depends(require(Perm.MANAGE_PURCHASING))])
def recommendations(db: Session = Depends(get_db)):
    recs = inventory.recommendations(db)
    return {
        "items": recs,
        "total_cost": round(sum(r["estimated_cost"] for r in recs), 2),
        "counts": {u: sum(1 for r in recs if r["urgency"] == u) for u in ("critical", "high", "medium")},
    }


@router.post("/simulate", dependencies=[Depends(require(Perm.VIEW_ANALYTICS))])
def simulate(scenario: Scenario, db: Session = Depends(get_db)):
    if scenario.delayed_supplier_id is not None:
        get_or_404(db, Supplier, scenario.delayed_supplier_id, "Supplier")
    try:
        return simulator.run(db, scenario)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/reports/abc", dependencies=[Depends(require(Perm.VIEW_ANALYTICS))])
def abc(days: int = Query(365, ge=30, le=730), db: Session = Depends(get_db)):
    return reports.abc_analysis(db, days)


@router.get("/reports/valuation", dependencies=[Depends(require(Perm.VIEW_ANALYTICS))])
def valuation(db: Session = Depends(get_db)):
    return reports.valuation(db)


@router.get("/reports/slow-movers", dependencies=[Depends(require(Perm.VIEW_ANALYTICS))])
def slow_movers(db: Session = Depends(get_db)):
    return reports.slow_movers(db)


@router.get("/reports/suppliers", dependencies=[Depends(require(Perm.VIEW_ANALYTICS))])
def supplier_performance(db: Session = Depends(get_db)):
    return reports.supplier_performance(db)


@router.get("/reports/monthly", dependencies=[Depends(require(Perm.VIEW_ANALYTICS))])
def monthly(months: int = Query(12, ge=1, le=24), db: Session = Depends(get_db)):
    return reports.monthly_sales(db, months)


@router.get("/reports/insights", dependencies=[Depends(require(Perm.VIEW_ANALYTICS))])
def insights(db: Session = Depends(get_db)):
    return reports.insights(db)


ExportName = Literal["abc", "valuation", "slow-movers", "suppliers", "monthly", "reorder"]


@router.get("/reports/{name}/export.csv", dependencies=[Depends(require(Perm.VIEW_ANALYTICS))])
def export_report(name: ExportName, db: Session = Depends(get_db)):
    if name == "abc":
        items = reports.abc_analysis(db)["items"]
        cols = ["sku", "name", "category", "units", "revenue", "share_pct", "cumulative_pct", "class"]
    elif name == "valuation":
        items = reports.valuation(db)["categories"]
        cols = ["category", "products", "units", "cost_value", "retail_value", "excess_value"]
    elif name == "slow-movers":
        items = reports.slow_movers(db)
        cols = ["sku", "name", "category", "status", "stock_on_hand", "days_of_cover", "stock_value",
                "last_sale_date", "days_since_last_sale"]
    elif name == "suppliers":
        items = reports.supplier_performance(db)
        cols = ["name", "country", "quoted_lead_time_days", "avg_actual_lead_time_days", "orders_received",
                "on_time_rate_pct", "open_orders", "open_order_value", "spend_total"]
    elif name == "monthly":
        items = reports.monthly_sales(db)
        cols = ["month", "units", "revenue", "gross_profit"]
    else:
        items = inventory.recommendations(db)
        cols = ["sku", "name", "supplier_name", "urgency", "stock_on_hand", "on_order", "reorder_point",
                "avg_daily_demand", "lead_time_days", "order_by_date", "recommended_qty", "estimated_cost", "reason"]
    return csv_response(f"chaincast-{name}.csv", cols, ([i.get(c) for c in cols] for i in items))
