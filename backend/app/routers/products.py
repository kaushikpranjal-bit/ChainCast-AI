"""Products and inventory."""

from __future__ import annotations

from datetime import timedelta
from typing import Literal

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import require
from ..models import Product, PurchaseOrder, Sale, StockAdjustment, Supplier
from ..permissions import Perm
from ..schemas import (
    InventoryRow,
    ProductCreate,
    ProductOut,
    ProductUpdate,
    StockAdjustmentIn,
    StockAdjustmentOut,
)
from ..services import data, inventory
from .common import csv_response, get_or_404, paginate, sort_items

# Every endpoint needs a signed-in member; the session is then bound to their business.
router = APIRouter(
    prefix="/api/products", tags=["products"], dependencies=[Depends(require(Perm.VIEW))]
)

SORTABLE = {"sku", "name", "category", "stock_on_hand", "avg_daily_demand", "days_of_cover",
            "stock_value", "unit_price", "status", "supplier_name"}
STATUS_RANK = {"out_of_stock": 0, "low_stock": 1, "overstock": 2, "no_demand": 3, "healthy": 4}
StatusFilter = Literal["out_of_stock", "low_stock", "healthy", "overstock", "no_demand"]


def _filtered(db: Session, search: str | None, category: str | None, status_: str | None,
              supplier_id: int | None, include_inactive: bool) -> list[dict]:
    rows = inventory.inventory_table(db)
    if not include_inactive:
        rows = [r for r in rows if r["is_active"]]
    if search:
        s = search.lower().strip()
        rows = [r for r in rows if s in r["name"].lower() or s in r["sku"].lower()]
    if category:
        rows = [r for r in rows if r["category"] == category]
    if status_:
        rows = [r for r in rows if r["status"] == status_]
    if supplier_id is not None:
        rows = [r for r in rows if r["supplier_id"] == supplier_id]
    return rows


@router.get("")
def list_products(
    db: Session = Depends(get_db),
    search: str | None = Query(None, max_length=100),
    category: str | None = Query(None, max_length=80),
    status_: StatusFilter | None = Query(None, alias="status"),
    supplier_id: int | None = None,
    include_inactive: bool = False,
    sort: str | None = "name",
    order: Literal["asc", "desc"] = "asc",
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
):
    rows = _filtered(db, search, category, status_, supplier_id, include_inactive)
    if sort == "status":
        rows.sort(key=lambda r: (STATUS_RANK[r["status"]], r["name"].lower()), reverse=order == "desc")
    else:
        rows = sort_items(rows, sort, order, SORTABLE)
    return paginate([InventoryRow(**r).model_dump() for r in rows], page, page_size)


@router.get("/export.csv")
def export_products(
    db: Session = Depends(get_db),
    search: str | None = Query(None, max_length=100),
    category: str | None = Query(None, max_length=80),
    status_: StatusFilter | None = Query(None, alias="status"),
    include_inactive: bool = False,
):
    rows = _filtered(db, search, category, status_, None, include_inactive)
    cols = ["sku", "name", "category", "supplier_name", "stock_on_hand", "on_order", "avg_daily_demand",
            "days_of_cover", "reorder_point", "safety_stock", "status", "unit_cost", "unit_price", "stock_value"]
    return csv_response("inventory.csv", cols, ([r[c] for c in cols] for r in rows))


@router.get("/categories")
def categories(db: Session = Depends(get_db)) -> list[str]:
    return list(db.scalars(select(Product.category).distinct().order_by(Product.category)).all())


@router.get("/{product_id}")
def get_product(product_id: int, db: Session = Depends(get_db)):
    get_or_404(db, Product, product_id, "Product")
    row = next(r for r in inventory.inventory_table(db) if r["id"] == product_id)
    return InventoryRow(**row).model_dump()


@router.get("/{product_id}/sales-history")
def sales_history(product_id: int, days: int = Query(90, ge=7, le=365), db: Session = Depends(get_db)):
    get_or_404(db, Product, product_id, "Product")
    start, end = data.period_bounds(days)
    sales = data.sales_frame(db, start, end)
    sales = sales[sales["product_id"] == product_id]
    daily = sales.groupby("sale_date").agg(units=("quantity", "sum"), revenue=("revenue", "sum"))
    daily = daily.reindex(pd.date_range(start, end, freq="D"), fill_value=0)
    return [{"date": d.date().isoformat(), "units": int(r.units), "revenue": round(float(r.revenue), 2)}
            for d, r in daily.iterrows()]


def _check_supplier(db: Session, supplier_id: int | None) -> None:
    if supplier_id is not None and db.get(Supplier, supplier_id) is None:
        raise HTTPException(status_code=422, detail=f"Supplier {supplier_id} does not exist")


def _check_sku_unique(db: Session, sku: str, exclude_id: int | None = None) -> None:
    stmt = select(Product.id).where(func.upper(Product.sku) == sku.upper())
    if exclude_id is not None:
        stmt = stmt.where(Product.id != exclude_id)
    if db.scalar(stmt) is not None:
        raise HTTPException(status_code=409, detail=f"SKU {sku} is already in use")


def _out(p: Product) -> dict:
    out = ProductOut.model_validate(p).model_dump()
    out["supplier_name"] = p.supplier.name if p.supplier else None
    return out


@router.post("", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require(Perm.MANAGE_CATALOG))])
def create_product(payload: ProductCreate, db: Session = Depends(get_db)):
    _check_supplier(db, payload.supplier_id)
    _check_sku_unique(db, payload.sku)
    product = Product(**payload.model_dump())
    db.add(product)
    db.commit()
    db.refresh(product)
    return _out(product)


@router.put("/{product_id}", dependencies=[Depends(require(Perm.MANAGE_CATALOG))])
def update_product(product_id: int, payload: ProductUpdate, db: Session = Depends(get_db)):
    product = get_or_404(db, Product, product_id, "Product")
    _check_supplier(db, payload.supplier_id)
    _check_sku_unique(db, payload.sku, exclude_id=product_id)
    for key, value in payload.model_dump().items():
        setattr(product, key, value)
    db.commit()
    db.refresh(product)
    return _out(product)


@router.delete(
    "/{product_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require(Perm.MANAGE_CATALOG))]
)
def delete_product(product_id: int, db: Session = Depends(get_db)):
    product = get_or_404(db, Product, product_id, "Product")
    has_history = db.scalar(select(func.count(Sale.id)).where(Sale.product_id == product_id)) or \
        db.scalar(select(func.count(PurchaseOrder.id)).where(PurchaseOrder.product_id == product_id))
    if has_history:
        raise HTTPException(
            status_code=409,
            detail="This product has sales or purchase history. Archive it instead so reports stay accurate.",
        )
    db.delete(product)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{product_id}/adjustments", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require(Perm.ADJUST_STOCK))]
)
def adjust_stock(product_id: int, payload: StockAdjustmentIn, db: Session = Depends(get_db)):
    product = get_or_404(db, Product, product_id, "Product")
    new_level = product.stock_on_hand + payload.change
    if new_level < 0:
        raise HTTPException(
            status_code=422,
            detail=f"Adjustment would leave {new_level} units; only {product.stock_on_hand} are on hand",
        )
    product.stock_on_hand = new_level
    adj = StockAdjustment(product_id=product_id, change=payload.change, reason=payload.reason, note=payload.note)
    db.add(adj)
    db.commit()
    db.refresh(adj)
    return {"stock_on_hand": new_level, "adjustment": StockAdjustmentOut.model_validate(adj).model_dump()}


@router.get("/{product_id}/adjustments")
def list_adjustments(product_id: int, db: Session = Depends(get_db)):
    get_or_404(db, Product, product_id, "Product")
    rows = db.scalars(
        select(StockAdjustment).where(StockAdjustment.product_id == product_id)
        .order_by(StockAdjustment.created_at.desc(), StockAdjustment.id.desc()).limit(50)
    ).all()
    return [StockAdjustmentOut.model_validate(a).model_dump() for a in rows]


# Exposed for the product detail panel: last 12 months summary.
@router.get("/{product_id}/summary")
def product_summary(product_id: int, db: Session = Depends(get_db)):
    get_or_404(db, Product, product_id, "Product")
    end = data.today()
    sales = data.sales_frame(db, end - timedelta(days=364), end)
    sales = sales[sales["product_id"] == product_id]
    last_30 = sales[sales["sale_date"] >= pd.Timestamp(end - timedelta(days=29))]
    return {
        "revenue_365d": round(float(sales["revenue"].sum()), 2),
        "units_365d": int(sales["quantity"].sum()),
        "revenue_30d": round(float(last_30["revenue"].sum()), 2),
        "units_30d": int(last_30["quantity"].sum()),
        "last_sale_date": sales["sale_date"].max().date().isoformat() if not sales.empty else None,
    }
