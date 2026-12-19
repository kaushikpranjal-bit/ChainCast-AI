"""Demo workspaces.

"Try the demo" gives each visitor a private workspace filled with generated
sample data. Demo workspaces are flagged, owned by a throwaway account that has
no password, never shared between visitors and deleted when they expire, so
sample data never mixes with customer accounts.
"""

from __future__ import annotations

import logging
import secrets
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import bind_system
from ..models import Business, Membership, Role, User
from ..seed import seed
from .accounts import utcnow

log = logging.getLogger("chaincast.demo")

DEMO_NAME = "Brightline Electronics (sample)"


class DemoCapacityError(RuntimeError):
    pass


def cleanup_expired(db: Session) -> int:
    """Delete expired demo workspaces (their data cascades) and orphaned demo users."""
    bind_system(db)
    now = utcnow()
    expired = db.scalars(select(Business.id).where(Business.is_demo.is_(True), Business.expires_at <= now)).all()
    if expired:
        db.execute(delete(Business).where(Business.id.in_(expired)))
    has_membership = select(Membership.id).where(Membership.user_id == User.id).exists()
    db.execute(delete(User).where(User.is_demo.is_(True), ~has_membership))
    db.commit()
    if expired:
        log.info("Removed %d expired demo workspace(s)", len(expired))
    return len(expired)


def create(db: Session) -> tuple[User, Business]:
    cleanup_expired(db)
    active = db.scalar(select(func.count(Business.id)).where(Business.is_demo.is_(True)))
    if active >= settings.demo_max_active:
        raise DemoCapacityError("The demo is busy right now. Please try again in a few minutes.")
    expires = utcnow() + timedelta(hours=settings.demo_hours)
    business = Business(name=DEMO_NAME, industry="Electronics", country="US", currency="USD",
                        is_demo=True, expires_at=expires)
    # Reserved .invalid domain: these addresses can never receive mail or collide with a real user.
    user = User(email=f"visitor-{secrets.token_hex(8)}@demo.invalid", full_name="Demo visitor",
                password_hash=None, is_active=True, is_demo=True)
    db.add_all([business, user])
    db.flush()
    db.add(Membership(user_id=user.id, business_id=business.id, role=Role.OWNER, is_active=True))
    db.commit()
    seed(db, business.id)
    return user, business
