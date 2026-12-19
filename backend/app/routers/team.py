"""Team management (owners) and invitation acceptance (anyone holding a link).

Memberships and invitations carry a business id but are not tenant-scoped
models, so every query here filters by the caller's business explicitly.
"""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from ..config import settings
from ..database import get_db
from ..deps import Principal, get_member, require, session_token
from ..models import Invitation, Membership, Role, User
from ..permissions import Perm
from ..schemas import AcceptInvitationIn, InvitationIn, InvitationTokenIn, MemberUpdate
from ..security import hash_password, new_token, token_digest
from ..services import accounts, email
from .auth import WINDOW_1H, client_ip, enforce_limit, set_session_cookie

router = APIRouter(prefix="/api/team", tags=["team"], dependencies=[Depends(require(Perm.MANAGE_TEAM))])
public = APIRouter(prefix="/api/invitations", tags=["team"])

ROLE_LABEL = {Role.OWNER: "Owner", Role.MANAGER: "Manager", Role.STAFF: "Staff"}


def _member_out(m: Membership, me: int) -> dict:
    return {
        "id": m.id, "user_id": m.user_id, "full_name": m.user.full_name, "email": m.user.email,
        "role": m.role.value, "is_active": m.is_active, "joined": m.created_at.isoformat() if m.created_at else None,
        "is_you": m.user_id == me,
    }


def _invite_out(i: Invitation) -> dict:
    return {
        "id": i.id, "email": i.email, "role": i.role.value, "created_at": i.created_at.isoformat(),
        "expires_at": i.expires_at.isoformat(), "invited_by": i.invited_by.full_name if i.invited_by else None,
    }


def _pending(db: Session, business_id: int):
    now = accounts.utcnow()
    return select(Invitation).where(
        Invitation.business_id == business_id, Invitation.accepted_at.is_(None),
        Invitation.revoked_at.is_(None), Invitation.expires_at > now,
    )


@router.get("")
def team(principal: Principal = Depends(get_member), db: Session = Depends(get_db)):
    bid = principal.business.id
    members = db.scalars(
        select(Membership).options(joinedload(Membership.user))
        .where(Membership.business_id == bid).order_by(Membership.is_active.desc(), Membership.created_at)
    ).all()
    invites = db.scalars(_pending(db, bid).options(joinedload(Invitation.invited_by))
                         .order_by(Invitation.created_at.desc())).all()
    return {
        "members": [_member_out(m, principal.user.id) for m in members],
        "invitations": [_invite_out(i) for i in invites],
        "email_enabled": settings.email_enabled,
    }


@router.post("/invitations", status_code=status.HTTP_201_CREATED)
def invite(payload: InvitationIn, background: BackgroundTasks, principal: Principal = Depends(get_member),
           db: Session = Depends(get_db)):
    business = principal.business
    if business.is_demo:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Invitations are turned off in the demo workspace")
    enforce_limit(f"invite:{business.id}", 30, WINDOW_1H)
    existing = db.scalar(
        select(Membership).join(User, User.id == Membership.user_id)
        .where(Membership.business_id == business.id, User.email == payload.email)
    )
    if existing is not None and existing.is_active:
        raise HTTPException(status.HTTP_409_CONFLICT, "This person is already a member of your team")
    now = accounts.utcnow()
    # Re-inviting replaces any earlier link for the same email.
    for old in db.scalars(_pending(db, business.id).where(Invitation.email == payload.email)).all():
        old.revoked_at = now
    token = new_token()
    inv = Invitation(business_id=business.id, email=payload.email, role=Role(payload.role),
                     token_hash=token_digest(token), invited_by_id=principal.user.id, created_at=now,
                     expires_at=now + timedelta(days=settings.invitation_days))
    db.add(inv)
    db.commit()
    link = f"{settings.public_url}/invite#token={token}"
    body = (
        f"Hi,\n\n{principal.user.full_name} has invited you to join {business.name} on ChainCast "
        f"as {ROLE_LABEL[inv.role]}.\n\nAccept the invitation within {settings.invitation_days} days:\n\n"
        f"{link}\n\nIf you weren't expecting this, you can ignore this email.\n"
    )
    if settings.email_enabled:
        background.add_task(email.send, inv.email, f"Join {business.name} on ChainCast", body)
    db.refresh(inv)
    return {"invitation": _invite_out(inv), "invite_url": link, "email_sent": settings.email_enabled}


@router.delete("/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke(invitation_id: int, principal: Principal = Depends(get_member), db: Session = Depends(get_db)):
    inv = db.scalar(_pending(db, principal.business.id).where(Invitation.id == invitation_id))
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation not found")
    inv.revoked_at = accounts.utcnow()
    db.commit()


@router.patch("/members/{membership_id}")
def update_member(membership_id: int, payload: MemberUpdate, principal: Principal = Depends(get_member),
                  db: Session = Depends(get_db)):
    bid = principal.business.id
    m = db.scalar(select(Membership).options(joinedload(Membership.user))
                  .where(Membership.id == membership_id, Membership.business_id == bid))
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Team member not found")
    if m.user_id == principal.user.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "You can't change your own role or access. Ask another owner.")
    new_role = Role(payload.role) if payload.role else m.role
    new_active = m.is_active if payload.is_active is None else payload.is_active
    losing_owner = m.role == Role.OWNER and m.is_active and (new_role != Role.OWNER or not new_active)
    if losing_owner:
        owners = db.scalar(select(func.count(Membership.id)).where(
            Membership.business_id == bid, Membership.role == Role.OWNER, Membership.is_active.is_(True)))
        if owners <= 1:
            raise HTTPException(status.HTTP_409_CONFLICT, "A business needs at least one active owner")
    m.role = new_role
    m.is_active = new_active
    db.commit()
    return _member_out(m, principal.user.id)


# --- accepting an invitation (no team permission needed) ------------------------


def _valid_invitation(db: Session, token: str) -> Invitation:
    inv = db.scalar(select(Invitation).options(joinedload(Invitation.business), joinedload(Invitation.invited_by))
                    .where(Invitation.token_hash == token_digest(token)))
    now = accounts.utcnow()
    if (inv is None or inv.revoked_at or inv.accepted_at or inv.expires_at <= now
            or not accounts.business_is_live(inv.business)):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This invitation is invalid or has expired")
    return inv


@public.post("/lookup")
def lookup(payload: InvitationTokenIn, request: Request, db: Session = Depends(get_db)):
    """What an invitation is for. Tokens travel in the body, never in URLs or logs."""
    enforce_limit(f"invite-lookup:{client_ip(request)}", 60, WINDOW_1H)
    inv = _valid_invitation(db, payload.token)
    return {
        "business_name": inv.business.name, "email": inv.email, "role": inv.role.value,
        "invited_by": inv.invited_by.full_name if inv.invited_by else None,
        "account_exists": accounts.find_user(db, inv.email) is not None,
    }


@public.post("/accept")
def accept(payload: AcceptInvitationIn, request: Request, response: Response, db: Session = Depends(get_db)):
    enforce_limit(f"invite-accept:{client_ip(request)}", 30, WINDOW_1H)
    inv = _valid_invitation(db, payload.token)
    token = session_token(request)
    resolved = accounts.resolve_session(db, token)
    user = accounts.find_user(db, inv.email)

    if resolved is not None:
        _, current = resolved
        if current.email != inv.email:
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                f"This invitation is for {inv.email}. Sign out, then open the link again.")
        user = current
    elif user is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Sign in as {inv.email} to accept this invitation")
    else:
        if not payload.full_name or not payload.password:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                                "Enter your name and choose a password to create your account")
        if payload.password.lower() == inv.email:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                                "Don't use your email address as your password")
        user = User(email=inv.email, full_name=" ".join(payload.full_name.split()),
                    password_hash=hash_password(payload.password), is_active=True, is_demo=False)
        db.add(user)
        db.flush()

    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account has been deactivated")
    m = db.scalar(select(Membership).where(Membership.user_id == user.id,
                                           Membership.business_id == inv.business_id))
    if m is None:
        db.add(Membership(user_id=user.id, business_id=inv.business_id, role=inv.role, is_active=True))
    else:  # re-invited after removal: the owner's new invitation restores access
        m.role = inv.role
        m.is_active = True
    inv.accepted_at = accounts.utcnow()
    db.commit()

    if resolved is not None:
        row, _ = resolved
        row.business_id = inv.business_id
        db.commit()
        return accounts.me_payload(db, user, row)
    new = accounts.create_session(db, user, inv.business_id)
    set_session_cookie(response, new)
    row, _ = accounts.resolve_session(db, new)  # type: ignore[misc]
    return accounts.me_payload(db, user, row)
