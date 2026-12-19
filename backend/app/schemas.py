"""Pydantic request/response schemas."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from .models import POStatus

# ---------------------------------------------------------------------------
# Suppliers
# ---------------------------------------------------------------------------


def _strip(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


class SupplierBase(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    contact_name: str | None = Field(default=None, max_length=120)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40, pattern=r"^[0-9+()\-.\s]*$")
    country: str | None = Field(default=None, max_length=80)
    lead_time_days: int = Field(ge=0, le=365)
    reliability: float = Field(default=0.95, ge=0, le=1)

    @field_validator("name", "contact_name", "phone", "country", mode="before")
    @classmethod
    def _clean(cls, v):
        return _strip(v) if isinstance(v, str) else v

    @field_validator("email", mode="before")
    @classmethod
    def _clean_email(cls, v):
        if isinstance(v, str) and not v.strip():
            return None
        return v


class SupplierCreate(SupplierBase):
    pass


class SupplierUpdate(SupplierBase):
    pass


class SupplierOut(SupplierBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str | None = None
    product_count: int = 0


# ---------------------------------------------------------------------------
# Products
# ---------------------------------------------------------------------------


class ProductBase(BaseModel):
    sku: str = Field(min_length=2, max_length=40, pattern=r"^[A-Za-z0-9][A-Za-z0-9\-_.]*$")
    name: str = Field(min_length=2, max_length=160)
    category: str = Field(min_length=2, max_length=80)
    unit_cost: float = Field(ge=0, le=1_000_000)
    unit_price: float = Field(ge=0, le=1_000_000)
    min_order_qty: int = Field(default=1, ge=1, le=1_000_000)
    target_days_of_cover: int = Field(default=30, ge=1, le=365)
    supplier_id: int | None = None
    is_active: bool = True

    @field_validator("sku", "name", "category", mode="before")
    @classmethod
    def _clean(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("sku")
    @classmethod
    def _upper_sku(cls, v: str) -> str:
        return v.upper()


class ProductCreate(ProductBase):
    stock_on_hand: int = Field(default=0, ge=0, le=10_000_000)


class ProductUpdate(ProductBase):
    pass


class ProductOut(ProductBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    stock_on_hand: int
    supplier_name: str | None = None


class InventoryRow(ProductOut):
    """Product enriched with demand and stock-health metrics."""

    avg_daily_demand: float
    days_of_cover: float | None
    reorder_point: int
    safety_stock: int
    on_order: int
    status: Literal["out_of_stock", "low_stock", "healthy", "overstock", "no_demand"]
    stock_value: float
    lead_time_days: int


class StockAdjustmentIn(BaseModel):
    change: int = Field(ge=-10_000_000, le=10_000_000)
    reason: Literal["count_correction", "damaged", "returned", "received", "other"]
    note: str | None = Field(default=None, max_length=240)

    @model_validator(mode="after")
    def _non_zero(self):
        if self.change == 0:
            raise ValueError("Adjustment must change the stock level")
        return self


class StockAdjustmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    change: int
    reason: str
    note: str | None
    created_at: str

    @field_validator("created_at", mode="before")
    @classmethod
    def _iso(cls, v):
        return v.isoformat() if hasattr(v, "isoformat") else str(v)


# ---------------------------------------------------------------------------
# Sales
# ---------------------------------------------------------------------------


class SaleCreate(BaseModel):
    product_id: int
    sale_date: date
    quantity: int = Field(gt=0, le=1_000_000)
    unit_price: float | None = Field(default=None, ge=0, le=1_000_000)
    channel: Literal["Online", "Retail", "Wholesale"] = "Online"

    @field_validator("sale_date")
    @classmethod
    def _not_future(cls, v: date) -> date:
        if v > date.today():
            raise ValueError("Sale date cannot be in the future")
        return v


class SaleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    product_name: str
    sku: str
    sale_date: date
    quantity: int
    unit_price: float
    revenue: float
    channel: str


class SalesImportResult(BaseModel):
    imported: int
    skipped: int
    errors: list[str]


# ---------------------------------------------------------------------------
# Purchase orders
# ---------------------------------------------------------------------------


class PurchaseOrderCreate(BaseModel):
    product_id: int
    quantity: int = Field(gt=0, le=10_000_000)
    unit_cost: float | None = Field(default=None, ge=0, le=1_000_000)
    notes: str | None = Field(default=None, max_length=500)


class PurchaseOrderBulkCreate(BaseModel):
    items: list[PurchaseOrderCreate] = Field(min_length=1, max_length=200)


class PurchaseOrderStatusUpdate(BaseModel):
    status: Literal["ordered", "received", "cancelled"]


class PurchaseOrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    product_name: str
    sku: str
    supplier_id: int | None
    supplier_name: str | None
    quantity: int
    unit_cost: float
    total_cost: float
    status: POStatus
    created_date: date
    ordered_date: date | None
    expected_date: date | None
    received_date: date | None
    notes: str | None


# ---------------------------------------------------------------------------
# Simulator
# ---------------------------------------------------------------------------


class Scenario(BaseModel):
    demand_change_pct: float = Field(default=0, ge=-90, le=500)
    demand_category: str | None = Field(default=None, max_length=80)
    supplier_delay_days: int = Field(default=0, ge=0, le=180)
    delayed_supplier_id: int | None = None
    horizon_days: int = Field(default=60, ge=7, le=180)


# ---------------------------------------------------------------------------
# Assistant
# ---------------------------------------------------------------------------


class AssistantQuestion(BaseModel):
    question: str = Field(min_length=2, max_length=500)

    @field_validator("question", mode="before")
    @classmethod
    def _clean(cls, v):
        return v.strip() if isinstance(v, str) else v


class Page(BaseModel):
    total: int
    items: list


# ---------------------------------------------------------------------------
# Accounts, businesses and teams
# ---------------------------------------------------------------------------


def _check_password(password: str, email: str = "") -> str:
    from .security import password_problem

    problem = password_problem(password, email)
    if problem:
        raise ValueError(problem)
    return password


class _Email(BaseModel):
    email: EmailStr = Field(max_length=254)

    @field_validator("email", mode="before")
    @classmethod
    def _lower(cls, v):
        return v.strip().lower() if isinstance(v, str) else v


class SignupIn(_Email):
    full_name: str = Field(min_length=1, max_length=120)
    password: str = Field(max_length=256)

    @field_validator("full_name", mode="before")
    @classmethod
    def _name(cls, v):
        return " ".join(v.split()) if isinstance(v, str) else v

    @model_validator(mode="after")
    def _pw(self):
        _check_password(self.password, self.email)
        return self


class LoginIn(_Email):
    password: str = Field(min_length=1, max_length=256)


class ForgotPasswordIn(_Email):
    pass


class ResetPasswordIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: str = Field(max_length=256)

    @field_validator("password")
    @classmethod
    def _pw(cls, v):
        return _check_password(v)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(max_length=256)

    @field_validator("new_password")
    @classmethod
    def _pw(cls, v):
        return _check_password(v)


class ProfileIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)

    @field_validator("full_name", mode="before")
    @classmethod
    def _name(cls, v):
        return " ".join(v.split()) if isinstance(v, str) else v


class SwitchBusinessIn(BaseModel):
    business_id: int = Field(ge=1)


class BusinessIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    industry: str
    country: str = Field(min_length=2, max_length=2)
    currency: str = Field(min_length=3, max_length=3)

    @field_validator("name", mode="before")
    @classmethod
    def _name(cls, v):
        return " ".join(v.split()) if isinstance(v, str) else v

    @field_validator("country", "currency", mode="before")
    @classmethod
    def _upper(cls, v):
        return v.strip().upper() if isinstance(v, str) else v

    @field_validator("industry")
    @classmethod
    def _industry(cls, v):
        from .reference import INDUSTRIES

        if v not in INDUSTRIES:
            raise ValueError("Choose an industry from the list")
        return v

    @field_validator("country")
    @classmethod
    def _country(cls, v):
        from .reference import COUNTRIES

        if v not in COUNTRIES:
            raise ValueError("Choose a country from the list")
        return v

    @field_validator("currency")
    @classmethod
    def _currency(cls, v):
        from .reference import currency_codes

        if v not in currency_codes():
            raise ValueError("Choose a supported currency")
        return v


class InvitationIn(_Email):
    role: Literal["owner", "manager", "staff"]


class MemberUpdate(BaseModel):
    role: Literal["owner", "manager", "staff"] | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def _something(self):
        if self.role is None and self.is_active is None:
            raise ValueError("Nothing to change")
        return self


class InvitationTokenIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)


class AcceptInvitationIn(InvitationTokenIn):
    # Only needed when the invited email has no account yet.
    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    password: str | None = Field(default=None, max_length=256)

    @field_validator("password")
    @classmethod
    def _pw(cls, v):
        return _check_password(v) if v is not None else v
