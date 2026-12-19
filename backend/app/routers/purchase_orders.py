"""Purchase orders: draft -> ordered -> received, or cancelled."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..database import get_db
from ..deps import Principal, get_member, require
from ..models import POStatus, Product, PurchaseOrder, StockAdjustment
from ..permissions import Perm
from ..schemas import PurchaseOrderBulkCreate, PurchaseOrderCreate, PurchaseOrderOut, PurchaseOrderStatusUpdate
from .common import get_or_404

# Every endpoint needs a signed-in member; the session is then bound to their business.
router = APIRouter(
    prefix="/api/purchase-orders", tags=["purchase orders"], dependencies=[Depends(require(Perm.VIEW))]
)

TRANSITIONS: dict[POStatus, set[POStatus]] = {
    POStatus.DRAFT: {POStatus.ORDERED, POStatus.CANCELLED},
    POStatus.ORDERED: {POStatus.RECEIVED, POStatus.CANCELLED},
    POStatus.RECEIVED: set(),
    POStatus.CANCELLED: set(),
}


def _out(po: PurchaseOrder) -> dict:
    return PurchaseOrderOut(
        id=po.id, product_id=po.product_id, product_name=po.product.name, sku=po.product.sku,
        supplier_id=po.supplier_id, supplier_name=po.supplier.name if po.supplier else None,
        quantity=po.quantity, unit_cost=po.unit_cost, total_cost=round(po.quantity * po.unit_cost, 2),
        status=po.status, created_date=po.created_date, ordered_date=po.ordered_date,
        expected_date=po.expected_date, received_date=po.received_date, notes=po.notes,
    ).model_dump()


def _load(db: Session, po_id: int) -> PurchaseOrder:
    po = db.scalar(
        select(PurchaseOrder).options(joinedload(PurchaseOrder.product), joinedload(PurchaseOrder.supplier))
        .where(PurchaseOrder.id == po_id)
    )
    if po is None:
        raise HTTPException(status_code=404, detail=f"Purchase order {po_id} not found")
    return po


@router.get("")
def list_purchase_orders(
    db: Session = Depends(get_db),
    status_: POStatus | None = Query(None, alias="status"),
    product_id: int | None = None,
    supplier_id: int | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
):
    stmt = select(PurchaseOrder).options(joinedload(PurchaseOrder.product), joinedload(PurchaseOrder.supplier))
    if status_ is not None:
        stmt = stmt.where(PurchaseOrder.status == status_)
    if product_id is not None:
        stmt = stmt.where(PurchaseOrder.product_id == product_id)
    if supplier_id is not None:
        stmt = stmt.where(PurchaseOrder.supplier_id == supplier_id)
    rows = db.scalars(stmt.order_by(PurchaseOrder.created_date.desc(), PurchaseOrder.id.desc())).all()
    counts = {s.value: 0 for s in POStatus}
    for po in db.scalars(select(PurchaseOrder.status)).all():
        counts[po.value] += 1
    start = (page - 1) * page_size
    return {"total": len(rows), "page": page, "page_size": page_size, "status_counts": counts,
            "items": [_out(po) for po in rows[start:start + page_size]]}


def _create(db: Session, item: PurchaseOrderCreate) -> PurchaseOrder:
    product = get_or_404(db, Product, item.product_id, "Product")
    if not product.is_active:
        raise HTTPException(status_code=409, detail=f"{product.name} is archived")
    if item.quantity < product.min_order_qty:
        raise HTTPException(
            status_code=422,
            detail=f"{product.name} has a minimum order quantity of {product.min_order_qty}",
        )
    po = PurchaseOrder(
        product_id=product.id, supplier_id=product.supplier_id, quantity=item.quantity,
        unit_cost=item.unit_cost if item.unit_cost is not None else product.unit_cost,
        status=POStatus.DRAFT, created_date=date.today(), notes=item.notes,
    )
    db.add(po)
    return po


@router.post("", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require(Perm.MANAGE_PURCHASING))])
def create_purchase_order(payload: PurchaseOrderCreate, db: Session = Depends(get_db)):
    po = _create(db, payload)
    db.commit()
    return _out(_load(db, po.id))


@router.post(
    "/bulk", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require(Perm.MANAGE_PURCHASING))]
)
def create_bulk(payload: PurchaseOrderBulkCreate, db: Session = Depends(get_db)):
    """Create several draft orders atomically (used by reorder recommendations)."""
    ids = [i.product_id for i in payload.items]
    if len(ids) != len(set(ids)):
        raise HTTPException(status_code=422, detail="Each product can appear only once")
    created = [_create(db, item) for item in payload.items]
    db.commit()
    return [_out(_load(db, po.id)) for po in created]


@router.patch("/{po_id}")
def update_status(po_id: int, payload: PurchaseOrderStatusUpdate, db: Session = Depends(get_db),
                  principal: Principal = Depends(get_member)):
    target = POStatus(payload.status)
    # Staff may book in deliveries; placing and cancelling orders is for managers.
    needed = Perm.RECEIVE_ORDERS if target == POStatus.RECEIVED else Perm.MANAGE_PURCHASING
    if not principal.can(needed):
        raise HTTPException(status_code=403, detail="Your role doesn't allow this action")
    po = _load(db, po_id)
    if target not in TRANSITIONS[po.status]:
        raise HTTPException(status_code=409, detail=f"Cannot change a {po.status.value} order to {target.value}")
    today = date.today()
    if target == POStatus.ORDERED:
        lead = po.supplier.lead_time_days if po.supplier else 14
        po.ordered_date = today
        po.expected_date = today + timedelta(days=lead)
    elif target == POStatus.RECEIVED:
        po.received_date = today
        po.product.stock_on_hand += po.quantity
        db.add(StockAdjustment(product_id=po.product_id, change=po.quantity, reason="received",
                               note=f"Purchase order #{po.id}"))
    po.status = target
    db.commit()
    return _out(_load(db, po_id))


@router.delete(
    "/{po_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require(Perm.MANAGE_PURCHASING))]
)
def delete_draft(po_id: int, db: Session = Depends(get_db)):
    po = _load(db, po_id)
    if po.status != POStatus.DRAFT:
        raise HTTPException(status_code=409, detail="Only draft orders can be deleted; cancel it instead")
    db.delete(po)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
