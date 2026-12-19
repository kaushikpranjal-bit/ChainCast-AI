"""Inventory assistant endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import Principal, get_member, require
from ..permissions import Perm
from ..schemas import AssistantQuestion
from ..services import assistant

# Every endpoint needs a signed-in member; the session is then bound to their business.
router = APIRouter(
    prefix="/api/assistant", tags=["assistant"], dependencies=[Depends(require(Perm.VIEW))]
)


@router.get("/status")
def status():
    s = assistant.ollama_status()
    return {"llm": s, "examples": assistant.EXAMPLES}


@router.post("/ask")
def ask(payload: AssistantQuestion, db: Session = Depends(get_db),
        principal: Principal = Depends(get_member)):
    allowed = {p.value for p in Perm if principal.can(p)}
    return assistant.ask(db, payload.question, permissions=allowed)
