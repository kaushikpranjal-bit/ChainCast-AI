"""Per-business cache for expensive read models (sales frames, inventory metrics).

Rebuilding a year of sales and refitting every product's forecast takes a few
hundred milliseconds locally and several seconds on a small shared CPU, and most
pages ask for it more than once. Results only change when that business's data
changes, so they are cached against a per-business data version:

* Every flush and every commit that touches a business's rows bumps its version
  (both, so a reader racing a writer cannot leave a stale entry behind), and so
  does any ORM UPDATE/DELETE statement. Deleting a business, or a bulk change from
  a session with no business bound, clears everything.
* Keys include the business's creation time as well as its id, so an id reused
  after a business is deleted can never see the old business's entries.
* Entries expire after a short TTL, bounding staleness if several processes ever
  share one database, and the cache holds a fixed number of entries.
* Callers receive copies, so nothing can mutate a cached value.
* Concurrent misses on one key compute once: a page fires several requests after
  each change, and on one shared CPU computing the same result four times at once
  made every one of them take four times as long.
"""

from __future__ import annotations

import copy
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Hashable
from typing import TypeVar

from sqlalchemy.orm import Session

from ..database import TENANT_KEY

T = TypeVar("T")

TTL_SECONDS = 120.0
MAX_ENTRIES = 128
INSTANCE_KEY = "business_instance"

_lock = threading.Lock()
_entries: OrderedDict[tuple, tuple[float, object]] = OrderedDict()
_versions: dict[int, int] = {}
_epoch = 0
_flights: dict[tuple, list] = {}  # key -> [lock, waiters]: one computation per key at a time
stats = {"hits": 0, "misses": 0, "waits": 0}


def bump(business_id: int) -> None:
    with _lock:
        _versions[business_id] = _versions.get(business_id, 0) + 1


def clear() -> None:
    global _epoch
    with _lock:
        _epoch += 1
        _entries.clear()


def cached(db: Session, name: str, args: Hashable, compute: Callable[[], T]) -> T:
    """Return compute() for this business, reusing a result while its data is unchanged."""
    business_id = db.info.get(TENANT_KEY)
    if business_id is None:
        return compute()
    with _lock:
        key = (business_id, db.info.get(INSTANCE_KEY), _epoch, _versions.get(business_id, 0), name, args)
        found = _lookup(key)
        if found is not None:
            return found[0]
        flight = _flights.setdefault(key, [threading.Lock(), 0])
        flight[1] += 1
    try:
        with flight[0]:
            with _lock:
                found = _lookup(key)  # another request may have computed it while this one waited
                if found is not None:
                    stats["waits"] += 1
                    return found[0]
            value = compute()
            with _lock:
                stats["misses"] += 1
                # Store only if nothing changed while computing; otherwise the next reader recomputes.
                if key[2] == _epoch and key[3] == _versions.get(business_id, 0):
                    _entries[key] = (time.monotonic(), copy.deepcopy(value))
                    _entries.move_to_end(key)
                    while len(_entries) > MAX_ENTRIES:
                        _entries.popitem(last=False)
            return value
    finally:
        with _lock:
            flight[1] -= 1
            if flight[1] == 0 and _flights.get(key) is flight:
                del _flights[key]


def _lookup(key: tuple) -> tuple[object] | None:
    """A fresh entry as a 1-tuple holding a copy, or None. Call with _lock held."""
    hit = _entries.get(key)
    if hit is None or time.monotonic() - hit[0] >= TTL_SECONDS:
        return None
    _entries.move_to_end(key)
    stats["hits"] += 1
    return (copy.deepcopy(hit[1]),)
