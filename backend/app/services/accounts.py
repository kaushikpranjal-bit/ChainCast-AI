"""Sessions, memberships and account lookups."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, joinedload

from ..config import settings
from ..models import AuthSession, Business, Membership, User
from ..permissions import ROLE_PERMISSIONS
from ..reference import COUNTRIES, currency_info
from ..security import new_token, token_digest

TOUCH_INTERVAL = timedelta(minutes=5)


def utcnow() -> datetime:
    """Naive UTC, matching the DateTime columns."""
    return datetime.now(UTC).replace(tzinfo=None)


def normalize_email(email: str) -> str:
    return email.strip().lower()


def find_user(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == normalize_email(email)))


def business_is_live(business: Business, now: datetime | None = None) -> bool:
    return not (business.is_demo and business.expires_at and business.expires_at <= (now or utcnow()))


# --- sessions ---------------------------------------------------------------------


def create_session(db: Session, user: User, business_id: int | None, expires_at: datetime | None = None) -> str:
    token = new_token()
    now = utcnow()
    db.add(AuthSession(
        token_hash=token_digest(token), user_id=user.id, business_id=business_id, created_at=now,
        last_seen_at=now, expires_at=expires_at or now + timedelta(days=settings.session_days),
    ))
    user.last_login_at = now
    db.commit()
    return token


def resolve_session(db: Session, token: str | None) -> tuple[AuthSession, User] | None:
    if not token or len(token) > 200:
        return None
    row = db.get(AuthSession, token_digest(token))
    if row is None:
        return None
    now = utcnow()
    if row.expires_at <= now:
        db.delete(row)
        db.commit()
        return None
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        return None
    if now - row.last_seen_at > TOUCH_INTERVAL:
        row.last_seen_at = now
        db.commit()
    return row, user


def end_session(db: Session, token: str | None) -> None:
    if token:
        db.execute(delete(AuthSession).where(AuthSession.token_hash == token_digest(token)))
        db.commit()


def end_user_sessions(db: Session, user_id: int, keep: str | None = None) -> None:
    stmt = delete(AuthSession).where(AuthSession.user_id == user_id)
    if keep:
        stmt = stmt.where(AuthSession.token_hash != token_digest(keep))
    db.execute(stmt)
    db.commit()


# --- memberships --------------------------------------------------------------------


def active_membership(db: Session, user_id: int, business_id: int | None) -> Membership | None:
    if business_id is None:
        return None
    m = db.scalar(
        select(Membership).options(joinedload(Membership.business))
        .where(Membership.user_id == user_id, Membership.business_id == business_id,
               Membership.is_active.is_(True))
    )
    if m is None or not business_is_live(m.business):
        return None
    return m


def memberships(db: Session, user_id: int) -> list[Membership]:
    rows = db.scalars(
        select(Membership).options(joinedload(Membership.business))
        .where(Membership.user_id == user_id, Membership.is_active.is_(True))
        .order_by(Membership.created_at)
    ).all()
    return [m for m in rows if business_is_live(m.business)]


def business_payload(b: Business) -> dict:
    return {
        "id": b.id,
        "name": b.name,
        "industry": b.industry,
        "country": b.country,
        "country_name": COUNTRIES.get(b.country, (b.country,))[0],
        "currency": currency_info(b.currency),
        "is_demo": b.is_demo,
        "expires_at": b.expires_at.isoformat() + "Z" if b.expires_at else None,
    }


def me_payload(db: Session, user: User, session: AuthSession) -> dict:
    current = active_membership(db, user.id, session.business_id)
    return {
        "user": {"id": user.id, "email": user.email, "full_name": user.full_name, "is_demo": user.is_demo},
        "business": business_payload(current.business) if current else None,
        "role": current.role.value if current else None,
        "permissions": sorted(p.value for p in ROLE_PERMISSIONS[current.role]) if current else [],
        "memberships": [
            {"business_id": m.business_id, "business_name": m.business.name, "role": m.role.value,
             "is_demo": m.business.is_demo}
            for m in memberships(db, user.id)
        ],
    }
