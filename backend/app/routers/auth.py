"""Sign-up, sign-in, sessions and password recovery."""

from __future__ import annotations

import logging
from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from sqlalchemy import update
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import Principal, get_principal, session_token
from ..models import PasswordReset, User
from ..reference import COUNTRIES, INDUSTRIES, currency_codes, currency_info
from ..schemas import (
    ChangePasswordIn,
    ForgotPasswordIn,
    LoginIn,
    ProfileIn,
    ResetPasswordIn,
    SignupIn,
    SwitchBusinessIn,
)
from ..security import burn_password_check, hash_password, limiter, new_token, token_digest, verify_password
from ..services import accounts, email

log = logging.getLogger("chaincast.auth")

router = APIRouter(prefix="/api/auth", tags=["auth"])

WINDOW_15M = 15 * 60
WINDOW_1H = 60 * 60


def client_ip(request: Request) -> str:
    """The address rate limits are keyed on. X-Forwarded-For is never trusted directly:
    clients can write anything into it."""
    global _missing_ip_header_logged
    if settings.client_ip_header:
        value = request.headers.get(settings.client_ip_header, "").split(",")[0].strip()
        if value:
            return value
        if not _missing_ip_header_logged:
            _missing_ip_header_logged = True
            log.warning("%s header missing; rate limits fall back to the connection address", settings.client_ip_header)
    return request.client.host if request.client else "unknown"


_missing_ip_header_logged = False


def enforce_limit(key: str, limit: int, seconds: int, record: bool = True) -> None:
    wait = limiter.retry_after(key, limit, seconds)
    if wait:
        minutes = max(1, round(wait / 60))
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Too many attempts. Try again in {minutes} minute{'s' if minutes != 1 else ''}.",
            headers={"Retry-After": str(wait)},
        )
    if record:
        limiter.hit(key, seconds)


def set_session_cookie(response: Response, token: str, max_age: int | None = None) -> None:
    response.set_cookie(
        settings.session_cookie, token,
        max_age=max_age or settings.session_days * 86400,
        httponly=True, secure=settings.is_production, samesite="lax", path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(settings.session_cookie, path="/", secure=settings.is_production,
                           httponly=True, samesite="lax")


def start_session(db: Session, response: Response, user: User, business_id: int | None,
                  expires_at=None) -> dict:
    token = accounts.create_session(db, user, business_id, expires_at)
    max_age = None
    if expires_at is not None:
        max_age = max(60, int((expires_at - accounts.utcnow()).total_seconds()))
    set_session_cookie(response, token, max_age)
    row, _ = accounts.resolve_session(db, token)  # type: ignore[misc]
    return accounts.me_payload(db, user, row)


@router.get("/config")
def public_config():
    return {
        "signup_enabled": settings.signup_enabled,
        "demo_enabled": settings.demo_enabled,
        "email_enabled": settings.email_enabled,
        "currencies": [currency_info(c) for c in currency_codes()],
        "countries": [{"code": k, "name": v[0], "currency": v[1]}
                      for k, v in sorted(COUNTRIES.items(), key=lambda kv: kv[1][0])],
        "industries": list(INDUSTRIES),
    }


@router.post("/signup", status_code=status.HTTP_201_CREATED)
def signup(payload: SignupIn, request: Request, response: Response, db: Session = Depends(get_db)):
    if not settings.signup_enabled:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "New sign-ups are closed")
    enforce_limit(f"signup:{client_ip(request)}", 10, WINDOW_1H)
    if accounts.find_user(db, payload.email):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "An account with this email already exists. Sign in or reset your password.")
    accounts.end_session(db, session_token(request))
    user = User(email=payload.email, full_name=payload.full_name,
                password_hash=hash_password(payload.password), is_active=True, is_demo=False)
    db.add(user)
    db.commit()
    return start_session(db, response, user, None)


@router.post("/login")
def login(payload: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    enforce_limit(f"login-ip:{client_ip(request)}", 30, WINDOW_15M)
    failures_key = f"login-fail:{payload.email}"
    enforce_limit(failures_key, 8, WINDOW_15M, record=False)
    user = accounts.find_user(db, payload.email)
    if user is None:
        burn_password_check(payload.password)
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        limiter.hit(failures_key, WINDOW_15M)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    limiter.clear(failures_key)
    accounts.end_session(db, session_token(request))
    first = accounts.memberships(db, user.id)
    return start_session(db, response, user, first[0].business_id if first else None)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    accounts.end_session(db, session_token(request))
    clear_session_cookie(response)


@router.get("/me")
def me(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return accounts.me_payload(db, principal.user, principal.session)


@router.patch("/me")
def update_profile(payload: ProfileIn, principal: Principal = Depends(get_principal),
                   db: Session = Depends(get_db)):
    principal.user.full_name = payload.full_name
    db.commit()
    return accounts.me_payload(db, principal.user, principal.session)


@router.post("/switch")
def switch_business(payload: SwitchBusinessIn, principal: Principal = Depends(get_principal),
                    db: Session = Depends(get_db)):
    if accounts.active_membership(db, principal.user.id, payload.business_id) is None:
        # Same answer whether the business exists or not.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Business not found")
    principal.session.business_id = payload.business_id
    db.commit()
    return accounts.me_payload(db, principal.user, principal.session)


@router.post("/change-password")
def change_password(payload: ChangePasswordIn, request: Request,
                    principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    enforce_limit(f"change-pw:{principal.user.id}", 10, WINDOW_15M)
    user = principal.user
    if user.is_demo:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Demo accounts don't have a password")
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Current password is incorrect")
    user.password_hash = hash_password(payload.new_password)
    db.commit()
    # Sign out every other browser; keep this one.
    accounts.end_user_sessions(db, user.id, keep=principal.token)
    return {"detail": "Password changed. Other devices have been signed out."}


@router.post("/forgot-password", status_code=status.HTTP_202_ACCEPTED)
def forgot_password(payload: ForgotPasswordIn, request: Request, background: BackgroundTasks,
                    db: Session = Depends(get_db)):
    enforce_limit(f"forgot-ip:{client_ip(request)}", 10, WINDOW_1H)
    generic = {"detail": "If an account exists for that email, a reset link is on its way."}
    email_key = f"forgot-email:{payload.email}"
    if limiter.retry_after(email_key, 3, WINDOW_1H):
        return generic
    limiter.hit(email_key, WINDOW_1H)
    user = accounts.find_user(db, payload.email)
    if user is None or not user.is_active or user.is_demo:
        return generic
    now = accounts.utcnow()
    # Only the newest link works.
    db.execute(update(PasswordReset).where(PasswordReset.user_id == user.id, PasswordReset.used_at.is_(None))
               .values(used_at=now))
    token = new_token()
    db.add(PasswordReset(token_hash=token_digest(token), user_id=user.id, created_at=now,
                         expires_at=now + timedelta(minutes=settings.reset_token_minutes)))
    db.commit()
    # The token travels in the URL fragment, which browsers never send to servers or in Referer.
    link = f"{settings.public_url}/reset-password#token={token}"
    body = (
        f"Hi {user.full_name},\n\nSomeone asked to reset the password for your ChainCast account.\n"
        f"Open this link within {settings.reset_token_minutes} minutes to choose a new password:\n\n{link}\n\n"
        "If this wasn't you, ignore this email; your password stays the same.\n"
    )
    background.add_task(email.send, user.email, "Reset your ChainCast password", body)
    return generic


@router.post("/reset-password")
def reset_password(payload: ResetPasswordIn, request: Request, db: Session = Depends(get_db)):
    enforce_limit(f"reset-ip:{client_ip(request)}", 20, WINDOW_1H)
    row = db.get(PasswordReset, token_digest(payload.token))
    now = accounts.utcnow()
    if row is None or row.used_at is not None or row.expires_at <= now:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "This reset link is invalid or has expired. Request a new one.")
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "This reset link is invalid or has expired. Request a new one.")
    user.password_hash = hash_password(payload.password)
    row.used_at = now
    db.commit()
    accounts.end_user_sessions(db, user.id)
    limiter.clear(f"login-fail:{user.email}")
    return {"detail": "Your password has been reset. Sign in with your new password."}


demo_router = APIRouter(prefix="/api/demo", tags=["auth"])


@demo_router.post("", status_code=status.HTTP_201_CREATED)
def start_demo(request: Request, response: Response, db: Session = Depends(get_db)):
    """Create a private, temporary workspace with sample data and sign in to it."""
    from ..services import demo

    if not settings.demo_enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The demo is not available")
    enforce_limit(f"demo:{client_ip(request)}", 5, WINDOW_1H)
    try:
        user, business = demo.create(db)
    except demo.DemoCapacityError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from None
    accounts.end_session(db, session_token(request))
    return start_session(db, response, user, business.id, expires_at=business.expires_at)
