"""Onboarding, workspace switching, currencies and API-level isolation between businesses."""

from __future__ import annotations

import dataclasses
from datetime import date

import pytest

from app import reference
from app.reference import format_money

SHOP = {"name": "Asha General Store", "industry": "Retail shop", "country": "IN", "currency": "INR"}


def _new_owner(clients, email_address, business=SHOP):
    c = clients.anonymous()
    assert c.post("/api/auth/signup", json={"full_name": "Owner", "email": email_address,
                                            "password": "a long enough password"}).status_code == 201
    r = c.post("/api/businesses", json=business)
    assert r.status_code == 201, r.text
    return c, r.json()


def test_onboarding_creates_business_and_makes_you_owner(clients):
    c, me = _new_owner(clients, "asha@shop.example")
    assert me["business"]["name"] == "Asha General Store"
    assert me["business"]["currency"]["code"] == "INR" and me["business"]["currency"]["symbol"] == "₹"
    assert me["business"]["country_name"] == "India"
    assert me["role"] == "owner" and "manage_business" in me["permissions"]
    # A new business starts empty, and every screen copes with that.
    assert c.get("/api/products").json()["total"] == 0
    for path in ("/api/dashboard", "/api/recommendations", "/api/reports/insights", "/api/reports/abc",
                 "/api/suppliers", "/api/sales", "/api/purchase-orders"):
        assert c.get(path).status_code == 200, path
    assert c.post("/api/assistant/ask", json={"question": "what should I reorder"}).status_code == 200


@pytest.mark.parametrize("field,value", [
    ("industry", "Space mining"), ("country", "XX"), ("currency", "ABC"), ("name", "A"),
])
def test_onboarding_validation(clients, field, value):
    c = clients.anonymous()
    c.post("/api/auth/signup", json={"full_name": "O", "email": "o@x.example", "password": "a long enough password"})
    r = c.post("/api/businesses", json={**SHOP, field: value})
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == field


def test_extra_currencies_are_configurable(clients, monkeypatch):
    patched = dataclasses.replace(reference.settings, extra_currencies=["ves", "XAF", "bad1"])
    monkeypatch.setattr(reference, "settings", patched)
    codes = reference.currency_codes()
    assert "VES" in codes and "XAF" in codes and "BAD1" not in codes
    c = clients.anonymous()
    c.post("/api/auth/signup", json={"full_name": "O", "email": "o@x.example", "password": "a long enough password"})
    r = c.post("/api/businesses", json={**SHOP, "currency": "XAF"})
    assert r.status_code == 201 and r.json()["business"]["currency"]["symbol"] == "XAF "


def test_businesses_cannot_see_or_touch_each_others_data(clients):
    a, _ = _new_owner(clients, "a@shop.example")
    b, _ = _new_owner(clients, "b@shop.example", {**SHOP, "name": "Bharat Traders"})

    sup = a.post("/api/suppliers", json={"name": "Shared Name Supplier", "lead_time_days": 4}).json()
    prod = a.post("/api/products", json={
        "sku": "RICE-5KG", "name": "Basmati rice 5 kg", "category": "Grocery", "unit_cost": 400,
        "unit_price": 550, "stock_on_hand": 30, "min_order_qty": 1, "target_days_of_cover": 30,
        "supplier_id": sup["id"]}).json()
    pid = prod["id"]
    a.post("/api/sales", json={"product_id": pid, "sale_date": date.today().isoformat(), "quantity": 2,
                               "channel": "Retail"})

    # B sees nothing of A's.
    assert b.get("/api/products").json()["total"] == 0
    assert b.get("/api/suppliers").json() == []
    assert b.get("/api/sales").json()["total"] == 0
    assert b.get("/api/products/categories").json() == []
    # B cannot address A's rows by id: every route answers as if they don't exist.
    assert b.get(f"/api/products/{pid}").status_code == 404
    assert b.get(f"/api/products/{pid}/sales-history").status_code == 404
    assert b.get(f"/api/products/{pid}/adjustments").status_code == 404
    assert b.get(f"/api/forecast?product_id={pid}").status_code == 404
    assert b.put(f"/api/products/{pid}", json={**prod, "name": "hijacked"}).status_code == 404
    assert b.post(f"/api/products/{pid}/adjustments", json={"change": -5, "reason": "damaged"}).status_code == 404
    assert b.delete(f"/api/products/{pid}").status_code == 404
    assert b.put(f"/api/suppliers/{sup['id']}", json={"name": "x" * 5, "lead_time_days": 1}).status_code == 404
    assert b.delete(f"/api/suppliers/{sup['id']}").status_code == 404
    assert b.post("/api/sales", json={"product_id": pid, "sale_date": date.today().isoformat(),
                                      "quantity": 1, "channel": "Retail"}).status_code in (404, 422)
    assert b.post("/api/purchase-orders", json={"product_id": pid, "quantity": 5}).status_code in (404, 422)
    # Referencing A's supplier from B's product is refused too.
    r = b.post("/api/products", json={**{k: prod[k] for k in ("name", "category", "unit_cost", "unit_price")},
                                      "sku": "B-1", "stock_on_hand": 1, "min_order_qty": 1,
                                      "target_days_of_cover": 30, "supplier_id": sup["id"]})
    assert r.status_code == 422
    # CSV import cannot attach sales to A's SKU.
    csv = f"sku,date,quantity\nRICE-5KG,{date.today().isoformat()},3\n".encode()
    r = b.post("/api/sales/import", files={"file": ("s.csv", csv, "text/csv")}).json()
    assert r["imported"] == 0 and r["errors"]
    # The same SKU and supplier name are fine in B's own catalogue.
    assert b.post("/api/suppliers", json={"name": "Shared Name Supplier", "lead_time_days": 4}).status_code == 201
    # A's data is untouched.
    after = a.get(f"/api/products/{pid}").json()
    assert after["name"] == "Basmati rice 5 kg" and after["stock_on_hand"] == 28


def test_switching_between_businesses(clients):
    c, first = _new_owner(clients, "multi@shop.example")
    c.post("/api/products", json={"sku": "ONLY-IN-FIRST", "name": "Item", "category": "General",
                                  "unit_cost": 1, "unit_price": 2, "stock_on_hand": 1, "min_order_qty": 1,
                                  "target_days_of_cover": 30})
    second = c.post("/api/businesses", json={**SHOP, "name": "Second Branch", "currency": "AED",
                                             "country": "AE"}).json()
    assert second["business"]["name"] == "Second Branch"
    assert len(second["memberships"]) == 2
    assert c.get("/api/products").json()["total"] == 0
    back = c.post("/api/auth/switch", json={"business_id": first["business"]["id"]}).json()
    assert back["business"]["currency"]["code"] == "INR"
    assert c.get("/api/products").json()["items"][0]["sku"] == "ONLY-IN-FIRST"


def test_owner_can_update_business_settings(client):
    r = client.put("/api/business", json={"name": "Test Traders UK", "industry": "Electronics",
                                          "country": "GB", "currency": "GBP"})
    assert r.status_code == 200 and r.json()["currency"]["symbol"] == "£"
    # Money in server-written text follows the business currency.
    insights = " ".join(i["detail"] for i in client.get("/api/reports/insights").json())
    answer = client.post("/api/assistant/ask", json={"question": "inventory value"}).json()["answer"]
    assert "£" in insights and "£" in answer
    assert "$" not in insights and "$" not in answer


@pytest.mark.parametrize("value,code,expected", [
    (1234567, "INR", "₹12,34,567"),
    (99.5, "INR", "₹99.50"),
    (1234567, "USD", "$1,234,567"),
    (-2500, "GBP", "-£2,500"),
    (1500, "AED", "AED 1,500"),
    (42.5, "JPY", "¥42"),
    (12.345, "KWD", "KWD 12.345"),
    (5, "EUR", "€5.00"),
])
def test_format_money(value, code, expected):
    assert format_money(value, code) == expected
