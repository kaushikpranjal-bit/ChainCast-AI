"""Creating and configuring business workspaces."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import Principal, get_principal, require
from ..models import Business, Membership, Role
from ..permissions import Perm
from ..schemas import BusinessIn
from ..services import accounts
from .auth import WINDOW_1H, enforce_limit

router = APIRouter(prefix="/api", tags=["businesses"])

MAX_OWNED_BUSINESSES = 10


@router.post("/businesses", status_code=status.HTTP_201_CREATED)
def create_business(payload: BusinessIn, principal: Principal = Depends(get_principal),
                    db: Session = Depends(get_db)):
    """Onboarding: create a business, become its owner and switch to it."""
    user = principal.user
    if user.is_demo:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Create a free account to set up your own business")
    enforce_limit(f"create-business:{user.id}", 10, WINDOW_1H)
    owned = db.scalar(select(func.count(Membership.id)).where(
        Membership.user_id == user.id, Membership.role == Role.OWNER, Membership.is_active.is_(True)))
    if owned >= MAX_OWNED_BUSINESSES:
        raise HTTPException(status.HTTP_409_CONFLICT, f"You can own up to {MAX_OWNED_BUSINESSES} businesses")
    business = Business(name=payload.name, industry=payload.industry, country=payload.country,
                        currency=payload.currency, is_demo=False)
    db.add(business)
    db.flush()
    db.add(Membership(user_id=user.id, business_id=business.id, role=Role.OWNER, is_active=True))
    principal.session.business_id = business.id
    db.commit()
    return accounts.me_payload(db, user, principal.session)


@router.get("/business")
def current_business(principal: Principal = Depends(require(Perm.VIEW))):
    return accounts.business_payload(principal.business)


@router.put("/business")
def update_business(payload: BusinessIn, principal: Principal = Depends(require(Perm.MANAGE_BUSINESS)),
                    db: Session = Depends(get_db)):
    business = db.get(Business, principal.business.id)
    business.name = payload.name
    business.industry = payload.industry
    business.country = payload.country
    business.currency = payload.currency
    db.commit()
    return accounts.business_payload(business)
