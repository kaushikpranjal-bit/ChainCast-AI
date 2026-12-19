"""What each role may do. The server enforces this on every request; the web app
only uses it to hide actions a person can't take."""

from __future__ import annotations

from enum import StrEnum

from .models import Role


class Perm(StrEnum):
    VIEW = "view"                            # dashboard, stock, sales, orders, forecast, assistant
    RECORD_SALES = "record_sales"
    ADJUST_STOCK = "adjust_stock"
    RECEIVE_ORDERS = "receive_orders"        # mark a placed order as received
    MANAGE_CATALOG = "manage_catalog"        # products and suppliers
    MANAGE_PURCHASING = "manage_purchasing"  # reorder planner, create, place and cancel orders
    IMPORT_DATA = "import_data"
    VIEW_ANALYTICS = "view_analytics"        # reports, insights, simulator, report exports
    MANAGE_TEAM = "manage_team"
    MANAGE_BUSINESS = "manage_business"


STAFF = {Perm.VIEW, Perm.RECORD_SALES, Perm.ADJUST_STOCK, Perm.RECEIVE_ORDERS}
MANAGER = STAFF | {Perm.MANAGE_CATALOG, Perm.MANAGE_PURCHASING, Perm.IMPORT_DATA, Perm.VIEW_ANALYTICS}
OWNER = MANAGER | {Perm.MANAGE_TEAM, Perm.MANAGE_BUSINESS}

ROLE_PERMISSIONS: dict[Role, frozenset[Perm]] = {
    Role.STAFF: frozenset(STAFF),
    Role.MANAGER: frozenset(MANAGER),
    Role.OWNER: frozenset(OWNER),
}


def allows(role: Role, perm: Perm) -> bool:
    return perm in ROLE_PERMISSIONS[role]
