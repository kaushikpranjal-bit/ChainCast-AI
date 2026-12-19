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
stats = {"hits": 0, "misses": 0}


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
        hit = _entries.get(key)
        if hit is not None and time.monotonic() - hit[0] < TTL_SECONDS:
            _entries.move_to_end(key)
            stats["hits"] += 1
            return copy.deepcopy(hit[1])  # type: ignore[return-value]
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
