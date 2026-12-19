"""Suppliers."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import require
from ..models import Product, Supplier
from ..permissions import Perm
from ..schemas import SupplierCreate, SupplierOut, SupplierUpdate
from .common import get_or_404

# Every endpoint needs a signed-in member; the session is then bound to their business.
router = APIRouter(
    prefix="/api/suppliers", tags=["suppliers"], dependencies=[Depends(require(Perm.VIEW))]
)


def _counts(db: Session) -> dict[int, int]:
    rows = db.execute(
        select(Product.supplier_id, func.count()).where(Product.supplier_id.is_not(None))
        .group_by(Product.supplier_id)
    ).all()
    return {sid: n for sid, n in rows}


def _out(s: Supplier, count: int) -> dict:
    out = SupplierOut.model_validate(s).model_dump()
    out["product_count"] = count
    return out


def _check_name(db: Session, name: str, exclude_id: int | None = None) -> None:
    stmt = select(Supplier.id).where(func.lower(Supplier.name) == name.lower())
    if exclude_id is not None:
        stmt = stmt.where(Supplier.id != exclude_id)
    if db.scalar(stmt) is not None:
        raise HTTPException(status_code=409, detail=f"A supplier named '{name}' already exists")


@router.get("")
def list_suppliers(db: Session = Depends(get_db)):
    counts = _counts(db)
    return [_out(s, counts.get(s.id, 0)) for s in db.scalars(select(Supplier).order_by(Supplier.name)).all()]


@router.get("/{supplier_id}")
def get_supplier(supplier_id: int, db: Session = Depends(get_db)):
    s = get_or_404(db, Supplier, supplier_id, "Supplier")
    return _out(s, _counts(db).get(s.id, 0))


@router.post("", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require(Perm.MANAGE_CATALOG))])
def create_supplier(payload: SupplierCreate, db: Session = Depends(get_db)):
    _check_name(db, payload.name)
    s = Supplier(**payload.model_dump())
    db.add(s)
    db.commit()
    db.refresh(s)
    return _out(s, 0)


@router.put("/{supplier_id}", dependencies=[Depends(require(Perm.MANAGE_CATALOG))])
def update_supplier(supplier_id: int, payload: SupplierUpdate, db: Session = Depends(get_db)):
    s = get_or_404(db, Supplier, supplier_id, "Supplier")
    _check_name(db, payload.name, exclude_id=supplier_id)
    for key, value in payload.model_dump().items():
        setattr(s, key, value)
    db.commit()
    db.refresh(s)
    return _out(s, _counts(db).get(s.id, 0))


@router.delete(
    "/{supplier_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require(Perm.MANAGE_CATALOG))]
)
def delete_supplier(supplier_id: int, db: Session = Depends(get_db)):
    s = get_or_404(db, Supplier, supplier_id, "Supplier")
    count = _counts(db).get(s.id, 0)
    if count:
        raise HTTPException(
            status_code=409,
            detail=f"{s.name} supplies {count} product{'s' if count != 1 else ''}. "
            "Reassign them before deleting this supplier.",
        )
    db.delete(s)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
