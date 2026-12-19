"""Request dependencies: who is calling, for which business, and may they do this.

Every business-data router declares ``require(Perm.VIEW)`` at router level, so an
endpoint cannot be reached without a signed-in member of the business, and the
database session is bound to that business before the handler runs.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from .config import settings
from .database import bind_tenant, get_db
from .models import AuthSession, Business, Membership, Role, User
from .permissions import Perm, allows
from .services import accounts


@dataclass
class Principal:
    user: User
    session: AuthSession
    token: str
    membership: Membership | None = None

    @property
    def business(self) -> Business:
        assert self.membership is not None
        return self.membership.business

    @property
    def role(self) -> Role:
        assert self.membership is not None
        return self.membership.role

    def can(self, perm: Perm) -> bool:
        return self.membership is not None and allows(self.membership.role, perm)


def session_token(request: Request) -> str | None:
    return request.cookies.get(settings.session_cookie)


def get_principal(request: Request, db: Session = Depends(get_db)) -> Principal:
    token = session_token(request)
    resolved = accounts.resolve_session(db, token)
    if resolved is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in to continue")
    row, user = resolved
    assert token is not None
    return Principal(user=user, session=row, token=token,
                     membership=accounts.active_membership(db, user.id, row.business_id))


def get_member(principal: Principal = Depends(get_principal)) -> Principal:
    if principal.membership is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Choose or create a business to continue")
    return principal


def require(perm: Perm) -> Callable[..., Principal]:
    def dependency(principal: Principal = Depends(get_member), db: Session = Depends(get_db)) -> Principal:
        if not principal.can(perm):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role doesn't allow this action")
        bind_tenant(db, principal.business.id, principal.business.currency, principal.business.created_at)
        return principal

    dependency.__name__ = f"require_{perm.value}"
    return dependency
