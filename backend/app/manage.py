"""Server administration commands.

    python -m app.manage list-businesses
    python -m app.manage add-owner --business-id 1 --email you@example.com --name "Your Name"
    python -m app.manage reset-password --email you@example.com
    python -m app.manage cleanup-demos

Passwords are read from the terminal without echo. These commands need shell
access to the server, so they are the recovery path when email is not set up.
"""

from __future__ import annotations

import argparse
import getpass
import sys

from sqlalchemy import func, select

from . import migrate
from .database import SessionLocal, bind_system, engine
from .models import Business, Membership, Role, User
from .security import hash_password, password_problem
from .services import accounts, demo


def _ask_password(email: str) -> str:
    while True:
        first = getpass.getpass("New password: ")
        problem = password_problem(first, email)
        if problem:
            print(problem, file=sys.stderr)
            continue
        if getpass.getpass("Repeat password: ") != first:
            print("Passwords don't match", file=sys.stderr)
            continue
        return first


def list_businesses() -> None:
    with SessionLocal() as db:
        rows = db.execute(
            select(Business.id, Business.name, Business.is_demo, func.count(Membership.id))
            .outerjoin(Membership, Membership.business_id == Business.id)
            .group_by(Business.id).order_by(Business.id)
        ).all()
    for bid, name, is_demo, members in rows:
        print(f"{bid:>4}  {name}{'  (demo)' if is_demo else ''}  members: {members}")


def add_owner(business_id: int, email: str, name: str) -> None:
    email = accounts.normalize_email(email)
    with SessionLocal() as db:
        business = db.get(Business, business_id)
        if business is None or business.is_demo:
            sys.exit(f"No business with id {business_id}")
        user = accounts.find_user(db, email)
        if user is None:
            user = User(email=email, full_name=name, password_hash=hash_password(_ask_password(email)),
                        is_active=True, is_demo=False)
            db.add(user)
            db.flush()
        m = db.scalar(select(Membership).where(Membership.user_id == user.id,
                                               Membership.business_id == business_id))
        if m is None:
            db.add(Membership(user_id=user.id, business_id=business_id, role=Role.OWNER, is_active=True))
        else:
            m.role, m.is_active = Role.OWNER, True
        db.commit()
    print(f"{email} is now an owner of {business.name}")


def reset_password(email: str) -> None:
    with SessionLocal() as db:
        user = accounts.find_user(db, email)
        if user is None or user.is_demo:
            sys.exit("No account with that email")
        user.password_hash = hash_password(_ask_password(user.email))
        user.is_active = True
        db.commit()
        accounts.end_user_sessions(db, user.id)
    print("Password changed; existing sessions were signed out.")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.manage", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list-businesses")
    p = sub.add_parser("add-owner")
    p.add_argument("--business-id", type=int, required=True)
    p.add_argument("--email", required=True)
    p.add_argument("--name", default="Owner")
    p = sub.add_parser("reset-password")
    p.add_argument("--email", required=True)
    sub.add_parser("cleanup-demos")
    args = parser.parse_args(argv)

    migrate.upgrade(engine)
    if args.cmd == "list-businesses":
        list_businesses()
    elif args.cmd == "add-owner":
        add_owner(args.business_id, args.email, args.name)
    elif args.cmd == "reset-password":
        reset_password(args.email)
    elif args.cmd == "cleanup-demos":
        with SessionLocal() as db:
            bind_system(db)
            print(f"Removed {demo.cleanup_expired(db)} expired demo workspace(s)")


if __name__ == "__main__":  # pragma: no cover
    main()
