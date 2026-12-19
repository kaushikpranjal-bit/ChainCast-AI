"""Sales records and CSV import."""

from __future__ import annotations

import io
from datetime import date

import pandas as pd
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import require
from ..models import Product, Sale
from ..permissions import Perm
from ..schemas import SaleCreate, SaleOut, SalesImportResult
from .common import get_or_404

# Every endpoint needs a signed-in member; the session is then bound to their business.
router = APIRouter(
    prefix="/api/sales", tags=["sales"], dependencies=[Depends(require(Perm.VIEW))]
)

CHANNELS = {"online": "Online", "retail": "Retail", "wholesale": "Wholesale"}
MAX_IMPORT_ROWS = 20_000


def _out(s: Sale, p: Product) -> dict:
    return SaleOut(
        id=s.id, product_id=s.product_id, product_name=p.name, sku=p.sku, sale_date=s.sale_date,
        quantity=s.quantity, unit_price=s.unit_price, revenue=round(s.quantity * s.unit_price, 2),
        channel=s.channel,
    ).model_dump()


@router.get("")
def list_sales(
    db: Session = Depends(get_db),
    product_id: int | None = None,
    start: date | None = None,
    end: date | None = None,
    channel: str | None = Query(None, max_length=20),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
):
    if start and end and start > end:
        raise HTTPException(status_code=422, detail="Start date must be on or before end date")
    filters = []
    if product_id is not None:
        filters.append(Sale.product_id == product_id)
    if start:
        filters.append(Sale.sale_date >= start)
    if end:
        filters.append(Sale.sale_date <= end)
    if channel:
        filters.append(Sale.channel == channel)
    total = db.scalar(select(func.count(Sale.id)).where(*filters)) or 0
    totals = db.execute(
        select(func.coalesce(func.sum(Sale.quantity), 0),
               func.coalesce(func.sum(Sale.quantity * Sale.unit_price), 0.0)).where(*filters)
    ).one()
    rows = db.execute(
        select(Sale, Product).join(Product, Product.id == Sale.product_id).where(*filters)
        .order_by(Sale.sale_date.desc(), Sale.id.desc())
        .offset((page - 1) * page_size).limit(page_size)
    ).all()
    return {
        "total": total, "page": page, "page_size": page_size,
        "units": int(totals[0]), "revenue": round(float(totals[1]), 2),
        "items": [_out(s, p) for s, p in rows],
    }


@router.post("", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require(Perm.RECORD_SALES))])
def record_sale(payload: SaleCreate, db: Session = Depends(get_db)):
    """Record a sale and deduct it from stock on hand."""
    product = get_or_404(db, Product, payload.product_id, "Product")
    if not product.is_active:
        raise HTTPException(status_code=409, detail=f"{product.name} is archived")
    if payload.quantity > product.stock_on_hand:
        raise HTTPException(
            status_code=409,
            detail=f"Only {product.stock_on_hand} units of {product.name} are in stock",
        )
    sale = Sale(
        product_id=product.id, sale_date=payload.sale_date, quantity=payload.quantity,
        unit_price=payload.unit_price if payload.unit_price is not None else product.unit_price,
        channel=payload.channel,
    )
    product.stock_on_hand -= payload.quantity
    db.add(sale)
    db.commit()
    db.refresh(sale)
    return _out(sale, product)


@router.post("/import", response_model=SalesImportResult, dependencies=[Depends(require(Perm.IMPORT_DATA))])
async def import_sales(file: UploadFile = File(...), db: Session = Depends(get_db)):
    """Import historical sales from CSV. Columns: date, sku, quantity, [unit_price], [channel].

    Imported rows are treated as history and do not change stock on hand.
    """
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(status_code=415, detail="Upload a .csv file")
    raw = await file.read(settings.max_upload_bytes + 1)
    if len(raw) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="File is larger than 2 MB")
    try:
        df = pd.read_csv(io.BytesIO(raw), dtype=str, keep_default_na=False)
    except (pd.errors.ParserError, UnicodeDecodeError, pd.errors.EmptyDataError) as exc:
        raise HTTPException(status_code=422, detail="Could not read the file as CSV") from exc
    df.columns = [c.strip().lower() for c in df.columns]
    missing = {"date", "sku", "quantity"} - set(df.columns)
    if missing:
        raise HTTPException(status_code=422, detail=f"Missing required column(s): {', '.join(sorted(missing))}")
    if len(df) > MAX_IMPORT_ROWS:
        raise HTTPException(status_code=422, detail=f"Import at most {MAX_IMPORT_ROWS:,} rows at a time")

    products = {p.sku.upper(): p for p in db.scalars(select(Product)).all()}
    today = date.today()
    errors: list[str] = []
    to_insert: list[Sale] = []
    for i, row in enumerate(df.to_dict(orient="records"), start=2):  # row 1 is the header
        sku = str(row.get("sku", "")).strip().upper()
        product = products.get(sku)
        if product is None:
            errors.append(f"Row {i}: unknown SKU '{sku[:40]}'")
            continue
        try:
            sale_date = date.fromisoformat(str(row["date"]).strip())
        except ValueError:
            errors.append(f"Row {i}: date must be YYYY-MM-DD")
            continue
        if sale_date > today:
            errors.append(f"Row {i}: date is in the future")
            continue
        try:
            qty = int(str(row["quantity"]).strip())
        except ValueError:
            errors.append(f"Row {i}: quantity must be a whole number")
            continue
        if qty <= 0 or qty > 1_000_000:
            errors.append(f"Row {i}: quantity must be between 1 and 1,000,000")
            continue
        price_raw = str(row.get("unit_price", "")).strip()
        try:
            price = float(price_raw) if price_raw else product.unit_price
        except ValueError:
            errors.append(f"Row {i}: unit_price must be a number")
            continue
        if price < 0 or price != price:
            errors.append(f"Row {i}: unit_price must be zero or more")
            continue
        channel_raw = str(row.get("channel", "")).strip().lower() or "online"
        channel = CHANNELS.get(channel_raw)
        if channel is None:
            errors.append(f"Row {i}: channel must be Online, Retail or Wholesale")
            continue
        to_insert.append(Sale(product_id=product.id, sale_date=sale_date, quantity=qty,
                              unit_price=round(price, 2), channel=channel))
    if to_insert:
        db.add_all(to_insert)
        db.commit()
    return SalesImportResult(imported=len(to_insert), skipped=len(errors), errors=errors[:50])
