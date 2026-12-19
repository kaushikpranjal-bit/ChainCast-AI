"""Helpers shared by routers."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable

from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session


def get_or_404(db: Session, model, obj_id: int, label: str):
    obj = db.get(model, obj_id)
    if obj is None:
        raise HTTPException(status_code=404, detail=f"{label} {obj_id} not found")
    return obj


def paginate(items: list, page: int, page_size: int) -> dict:
    start = (page - 1) * page_size
    return {"total": len(items), "page": page, "page_size": page_size,
            "items": items[start:start + page_size]}


def sort_items(items: list[dict], sort: str | None, order: str, allowed: set[str]) -> list[dict]:
    if not sort:
        return items
    if sort not in allowed:
        raise HTTPException(status_code=422, detail=f"Cannot sort by '{sort}'")
    present = [i for i in items if i.get(sort) is not None]
    missing = [i for i in items if i.get(sort) is None]
    present.sort(
        key=lambda i: i[sort].lower() if isinstance(i[sort], str) else i[sort],
        reverse=order == "desc",
    )
    return present + missing


def _safe_cell(value) -> object:
    """Neutralise spreadsheet formula injection in exported text."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return "" if value is None else value


def csv_response(filename: str, columns: list[str], rows: Iterable[Iterable]) -> StreamingResponse:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(columns)
    for row in rows:
        writer.writerow([_safe_cell(v) for v in row])
    buffer.seek(0)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
