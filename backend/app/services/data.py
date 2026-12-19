"""Shared data-access helpers that return pandas frames."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import cache

from ..models import Product, Sale, Supplier


def today() -> date:
    return date.today()


def money(db: Session, value: float) -> str:
    """Format an amount in the currency of the business bound to the session."""
    from ..reference import format_money

    return format_money(value, db.info.get("currency", "USD"))


def sales_frame(db: Session, start: date | None = None, end: date | None = None) -> pd.DataFrame:
    """Sales rows with revenue, joined to product category and cost."""
    return cache.cached(db, "sales_frame", (start, end), lambda: _load_sales(db, start, end))


def _load_sales(db: Session, start: date | None, end: date | None) -> pd.DataFrame:
    stmt = select(
        Sale.product_id,
        Sale.sale_date,
        Sale.quantity,
        Sale.unit_price,
        Sale.channel,
        Product.category,
        Product.unit_cost,
    ).join(Product, Product.id == Sale.product_id)
    if start is not None:
        stmt = stmt.where(Sale.sale_date >= start)
    if end is not None:
        stmt = stmt.where(Sale.sale_date <= end)
    rows = db.execute(stmt).all()
    df = pd.DataFrame(
        rows,
        columns=["product_id", "sale_date", "quantity", "unit_price", "channel", "category", "unit_cost"],
    )
    if df.empty:
        df = df.astype(
            {"product_id": "int64", "quantity": "int64", "unit_price": "float64", "unit_cost": "float64"}
        )
    df["sale_date"] = pd.to_datetime(df["sale_date"])
    df["revenue"] = df["quantity"] * df["unit_price"]
    df["cogs"] = df["quantity"] * df["unit_cost"]
    return df


def products_frame(db: Session, active_only: bool = False) -> pd.DataFrame:
    stmt = select(
        Product.id,
        Product.sku,
        Product.name,
        Product.category,
        Product.unit_cost,
        Product.unit_price,
        Product.stock_on_hand,
        Product.min_order_qty,
        Product.target_days_of_cover,
        Product.supplier_id,
        Product.is_active,
        Supplier.name.label("supplier_name"),
        Supplier.lead_time_days,
    ).outerjoin(Supplier, Supplier.id == Product.supplier_id)
    if active_only:
        stmt = stmt.where(Product.is_active.is_(True))
    rows = db.execute(stmt.order_by(Product.id)).all()
    df = pd.DataFrame([r._asdict() for r in rows])
    if df.empty:
        return pd.DataFrame(
            columns=[
                "id", "sku", "name", "category", "unit_cost", "unit_price", "stock_on_hand",
                "min_order_qty", "target_days_of_cover", "supplier_id", "is_active",
                "supplier_name", "lead_time_days",
            ]
        )
    df["lead_time_days"] = df["lead_time_days"].fillna(14).astype(int)
    return df


def daily_matrix(sales: pd.DataFrame, start: date, end: date) -> pd.DataFrame:
    """Units sold per product per day, zero-filled. Rows: dates, columns: product ids."""
    index = pd.date_range(start, end, freq="D")
    if sales.empty:
        return pd.DataFrame(index=index)
    pivot = sales.pivot_table(
        index="sale_date", columns="product_id", values="quantity", aggfunc="sum", fill_value=0
    )
    return pivot.reindex(index, fill_value=0)


def period_bounds(days: int, as_of: date | None = None) -> tuple[date, date]:
    end = as_of or today()
    return end - timedelta(days=days - 1), end
