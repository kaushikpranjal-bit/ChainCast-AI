"""API integration tests: products, suppliers, sales, purchase orders, analytics."""

from datetime import date, timedelta

import pytest

# ---------------------------------------------------------------- products


def new_product(**over):
    body = {"sku": "TST-0001", "name": "Test Widget", "category": "Audio", "unit_cost": 10, "unit_price": 25,
            "stock_on_hand": 50, "min_order_qty": 10, "target_days_of_cover": 30, "supplier_id": 1}
    body.update(over)
    return body


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_list_products_paginates_and_filters(client):
    page = client.get("/api/products", params={"page_size": 10}).json()
    assert page["total"] == 40 and len(page["items"]) == 10
    audio = client.get("/api/products", params={"category": "Audio", "page_size": 100}).json()
    assert audio["items"] and all(p["category"] == "Audio" for p in audio["items"])
    low = client.get("/api/products", params={"status": "low_stock"}).json()
    assert all(p["status"] == "low_stock" for p in low["items"])
    search = client.get("/api/products", params={"search": "aud-1001"}).json()
    assert [p["sku"] for p in search["items"]] == ["AUD-1001"]


def test_list_products_sorting(client):
    items = client.get("/api/products", params={"sort": "stock_value", "order": "desc", "page_size": 100}).json()["items"]
    values = [i["stock_value"] for i in items]
    assert values == sorted(values, reverse=True)
    by_status = client.get("/api/products", params={"sort": "status", "page_size": 100}).json()["items"]
    assert by_status[0]["status"] == "out_of_stock" and by_status[-1]["status"] == "healthy"


def test_list_products_rejects_bad_params(client):
    assert client.get("/api/products", params={"sort": "unit_cost; DROP TABLE"}).status_code == 422
    assert client.get("/api/products", params={"status": "nope"}).status_code == 422
    assert client.get("/api/products", params={"page_size": 1000}).status_code == 422


def test_create_update_and_delete_product(client):
    r = client.post("/api/products", json=new_product(sku="  tst-0001 "))
    assert r.status_code == 201, r.text
    created = r.json()
    assert created["sku"] == "TST-0001" and created["supplier_name"]
    pid = created["id"]
    detail = client.get(f"/api/products/{pid}").json()
    assert detail["status"] == "no_demand" and detail["stock_on_hand"] == 50

    upd = client.put(f"/api/products/{pid}", json={**new_product(), "name": "Renamed", "stock_on_hand": 999})
    assert upd.status_code == 200 and upd.json()["name"] == "Renamed"
    assert upd.json()["stock_on_hand"] == 50, "stock must only change via adjustments"

    assert client.delete(f"/api/products/{pid}").status_code == 204
    assert client.get(f"/api/products/{pid}").status_code == 404


@pytest.mark.parametrize(
    "override, field",
    [
        ({"sku": "a"}, "sku"),
        ({"sku": "bad sku!"}, "sku"),
        ({"name": ""}, "name"),
        ({"unit_cost": -1}, "unit_cost"),
        ({"unit_price": "abc"}, "unit_price"),
        ({"min_order_qty": 0}, "min_order_qty"),
        ({"stock_on_hand": -5}, "stock_on_hand"),
        ({"target_days_of_cover": 1000}, "target_days_of_cover"),
    ],
)
def test_create_product_validation(client, override, field):
    r = client.post("/api/products", json=new_product(**override))
    assert r.status_code == 422
    assert any(e["field"] == field for e in r.json()["errors"])


def test_duplicate_sku_conflicts(client):
    r = client.post("/api/products", json=new_product(sku="aud-1001"))
    assert r.status_code == 409 and "already in use" in r.json()["detail"]


def test_unknown_supplier_rejected(client):
    assert client.post("/api/products", json=new_product(supplier_id=9999)).status_code == 422


def test_product_with_history_cannot_be_deleted(client):
    r = client.delete("/api/products/1")
    assert r.status_code == 409 and "Archive" in r.json()["detail"]


def test_archived_products_hidden_by_default(client):
    p = client.get("/api/products/1").json()
    client.put("/api/products/1", json={**{k: p[k] for k in ("sku", "name", "category", "unit_cost", "unit_price",
                                                             "min_order_qty", "target_days_of_cover", "supplier_id")},
                                         "is_active": False})
    ids = [i["id"] for i in client.get("/api/products", params={"page_size": 100}).json()["items"]]
    assert 1 not in ids
    ids = [i["id"] for i in client.get("/api/products", params={"page_size": 100, "include_inactive": True}).json()["items"]]
    assert 1 in ids


def test_stock_adjustments(client):
    before = client.get("/api/products/1").json()["stock_on_hand"]
    r = client.post("/api/products/1/adjustments", json={"change": -3, "reason": "damaged", "note": "dropped"})
    assert r.status_code == 201 and r.json()["stock_on_hand"] == before - 3
    hist = client.get("/api/products/1/adjustments").json()
    assert hist[0]["change"] == -3 and hist[0]["reason"] == "damaged"
    too_much = client.post("/api/products/1/adjustments", json={"change": -(before + 100), "reason": "damaged"})
    assert too_much.status_code == 422
    assert client.post("/api/products/1/adjustments", json={"change": 0, "reason": "other"}).status_code == 422
    assert client.post("/api/products/1/adjustments", json={"change": 1, "reason": "theft"}).status_code == 422


def test_product_history_and_summary(client):
    hist = client.get("/api/products/1/sales-history", params={"days": 30}).json()
    assert len(hist) == 30
    summary = client.get("/api/products/1/summary").json()
    assert summary["units_365d"] > 0


def test_missing_product_404(client):
    for path in ("/api/products/99999", "/api/products/99999/sales-history", "/api/products/99999/adjustments"):
        assert client.get(path).status_code == 404


def test_inventory_csv_export(client):
    r = client.get("/api/products/export.csv", params={"status": "low_stock"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    lines = r.text.strip().splitlines()
    assert lines[0].startswith("sku,name") and len(lines) > 1


# ---------------------------------------------------------------- suppliers


def test_supplier_crud(client):
    body = {"name": "Acme Test Supply", "email": "buyer@acme.example", "lead_time_days": 9, "country": "Canada"}
    r = client.post("/api/suppliers", json=body)
    assert r.status_code == 201
    sid = r.json()["id"]
    assert client.post("/api/suppliers", json={**body, "name": "acme test supply"}).status_code == 409
    upd = client.put(f"/api/suppliers/{sid}", json={**body, "lead_time_days": 12})
    assert upd.json()["lead_time_days"] == 12
    assert client.delete(f"/api/suppliers/{sid}").status_code == 204


def test_supplier_validation(client):
    assert client.post("/api/suppliers", json={"name": "X Co", "email": "not-an-email", "lead_time_days": 5}).status_code == 422
    assert client.post("/api/suppliers", json={"name": "X Co", "lead_time_days": -1}).status_code == 422
    assert client.post("/api/suppliers", json={"name": "X Co", "lead_time_days": 5, "phone": "<script>"}).status_code == 422


def test_supplier_with_products_cannot_be_deleted(client):
    r = client.delete("/api/suppliers/1")
    assert r.status_code == 409 and "Reassign" in r.json()["detail"]


def test_supplier_lead_time_change_moves_reorder_point(client):
    before = client.get("/api/products/1").json()
    s = client.get(f"/api/suppliers/{before['supplier_id']}").json()
    client.put(f"/api/suppliers/{s['id']}", json={**{k: s[k] for k in ("name", "contact_name", "email", "phone",
                                                                       "country", "reliability")},
                                                   "lead_time_days": s["lead_time_days"] + 20})
    after = client.get("/api/products/1").json()
    assert after["reorder_point"] > before["reorder_point"]


# ---------------------------------------------------------------- sales


def test_record_sale_deducts_stock(client):
    before = client.get("/api/products/2").json()["stock_on_hand"]
    r = client.post("/api/sales", json={"product_id": 2, "sale_date": date.today().isoformat(), "quantity": 2})
    assert r.status_code == 201
    assert r.json()["unit_price"] == client.get("/api/products/2").json()["unit_price"]
    assert client.get("/api/products/2").json()["stock_on_hand"] == before - 2


def test_cannot_oversell(client):
    stock = client.get("/api/products/2").json()["stock_on_hand"]
    r = client.post("/api/sales", json={"product_id": 2, "sale_date": date.today().isoformat(), "quantity": stock + 1})
    assert r.status_code == 409


def test_sale_validation(client):
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    assert client.post("/api/sales", json={"product_id": 2, "sale_date": tomorrow, "quantity": 1}).status_code == 422
    assert client.post("/api/sales", json={"product_id": 2, "sale_date": "2026-01-01", "quantity": 0}).status_code == 422
    assert client.post("/api/sales", json={"product_id": 2, "sale_date": "2026-01-01", "quantity": 1,
                                           "channel": "Moon"}).status_code == 422
    assert client.post("/api/sales", json={"product_id": 99999, "sale_date": "2026-01-01", "quantity": 1}).status_code == 404


def test_list_sales_filters_and_totals(client):
    r = client.get("/api/sales", params={"product_id": 1, "page_size": 5}).json()
    assert r["total"] > 5 and len(r["items"]) == 5
    assert all(i["product_id"] == 1 for i in r["items"])
    assert r["revenue"] > 0
    assert client.get("/api/sales", params={"start": "2026-05-01", "end": "2026-04-01"}).status_code == 422


def test_sales_import(client):
    csv = (
        "Date,SKU,Quantity,unit_price,channel\n"
        f"{(date.today() - timedelta(days=3)).isoformat()},AUD-1001,4,70,retail\n"
        f"{(date.today() - timedelta(days=3)).isoformat()},aud-1002,1,,\n"
        "not-a-date,AUD-1001,1,,\n"
        f"{date.today().isoformat()},NOPE-1,1,,\n"
        f"{date.today().isoformat()},AUD-1001,-2,,\n"
        f"{date.today().isoformat()},AUD-1001,1,abc,\n"
        f"{date.today().isoformat()},AUD-1001,1,,Moon\n"
    )
    before = client.get("/api/products/1").json()["stock_on_hand"]
    r = client.post("/api/sales/import", files={"file": ("sales.csv", csv, "text/csv")})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["imported"] == 2 and out["skipped"] == 5
    assert any("Row 4" in e for e in out["errors"])
    assert client.get("/api/products/1").json()["stock_on_hand"] == before, "imports must not change stock"


def test_sales_import_rejects_bad_files(client):
    assert client.post("/api/sales/import", files={"file": ("x.txt", "a,b", "text/plain")}).status_code == 415
    assert client.post("/api/sales/import", files={"file": ("x.csv", "foo,bar\n1,2", "text/csv")}).status_code == 422
    assert client.post("/api/sales/import", files={"file": ("x.csv", "", "text/csv")}).status_code == 422
    big = "date,sku,quantity\n" + ("2026-01-01,AUD-1001,1\n" * 120_000)
    assert client.post("/api/sales/import", files={"file": ("x.csv", big, "text/csv")}).status_code == 413


# ---------------------------------------------------------------- purchase orders


def test_purchase_order_lifecycle(client):
    product = client.get("/api/products/1").json()
    qty = product["min_order_qty"] * 3
    po = client.post("/api/purchase-orders", json={"product_id": 1, "quantity": qty}).json()
    assert po["status"] == "draft" and po["unit_cost"] == product["unit_cost"]

    ordered = client.patch(f"/api/purchase-orders/{po['id']}", json={"status": "ordered"}).json()
    assert ordered["status"] == "ordered"
    assert ordered["expected_date"] == (date.today() + timedelta(days=product["lead_time_days"])).isoformat()
    assert client.get("/api/products/1").json()["on_order"] == product["on_order"] + qty

    received = client.patch(f"/api/purchase-orders/{po['id']}", json={"status": "received"}).json()
    assert received["received_date"] == date.today().isoformat()
    after = client.get("/api/products/1").json()
    assert after["stock_on_hand"] == product["stock_on_hand"] + qty
    assert after["on_order"] == product["on_order"]
    assert client.get("/api/products/1/adjustments").json()[0]["reason"] == "received"

    assert client.patch(f"/api/purchase-orders/{po['id']}", json={"status": "cancelled"}).status_code == 409
    assert client.delete(f"/api/purchase-orders/{po['id']}").status_code == 409


def test_draft_can_be_deleted_and_cancelled_order_cannot_be_received(client):
    moq = client.get("/api/products/1").json()["min_order_qty"]
    a = client.post("/api/purchase-orders", json={"product_id": 1, "quantity": moq}).json()
    assert client.delete(f"/api/purchase-orders/{a['id']}").status_code == 204
    b = client.post("/api/purchase-orders", json={"product_id": 1, "quantity": moq}).json()
    client.patch(f"/api/purchase-orders/{b['id']}", json={"status": "cancelled"})
    assert client.patch(f"/api/purchase-orders/{b['id']}", json={"status": "received"}).status_code == 409
    assert client.patch(f"/api/purchase-orders/{b['id']}", json={"status": "draft"}).status_code == 422


def test_moq_enforced(client):
    moq = client.get("/api/products/1").json()["min_order_qty"]
    assert moq > 1
    assert client.post("/api/purchase-orders", json={"product_id": 1, "quantity": moq - 1}).status_code == 422


def test_bulk_create_is_atomic(client):
    before = client.get("/api/purchase-orders", params={"status": "draft"}).json()["total"]
    moq = client.get("/api/products/1").json()["min_order_qty"]
    bad = client.post("/api/purchase-orders/bulk", json={"items": [
        {"product_id": 1, "quantity": moq}, {"product_id": 2, "quantity": 1}]})
    assert bad.status_code == 422
    assert client.get("/api/purchase-orders", params={"status": "draft"}).json()["total"] == before
    dup = client.post("/api/purchase-orders/bulk", json={"items": [
        {"product_id": 1, "quantity": moq}, {"product_id": 1, "quantity": moq}]})
    assert dup.status_code == 422


def test_bulk_from_recommendations_clears_them_once_ordered(client):
    recs = client.get("/api/recommendations").json()["items"]
    created = client.post("/api/purchase-orders/bulk", json={"items": [
        {"product_id": r["product_id"], "quantity": r["recommended_qty"]} for r in recs]})
    assert created.status_code == 201 and len(created.json()) == len(recs)
    for po in created.json():
        client.patch(f"/api/purchase-orders/{po['id']}", json={"status": "ordered"})
    remaining = {r["product_id"] for r in client.get("/api/recommendations").json()["items"]}
    assert not remaining & {r["product_id"] for r in recs}


def test_po_list_counts(client):
    r = client.get("/api/purchase-orders", params={"status": "received", "page_size": 5}).json()
    assert all(i["status"] == "received" for i in r["items"])
    assert sum(r["status_counts"].values()) >= r["total"]


# ---------------------------------------------------------------- analytics


def test_dashboard_is_consistent(client):
    d = client.get("/api/dashboard", params={"days": 30}).json()
    yesterday = date.today() - timedelta(days=1)
    sales = client.get("/api/sales", params={"start": (yesterday - timedelta(days=29)).isoformat(),
                                             "end": yesterday.isoformat(), "page_size": 1}).json()
    assert d["kpis"]["revenue"] == pytest.approx(sales["revenue"], abs=0.05)
    assert d["kpis"]["units"] == sales["units"]
    assert sum(d["inventory_health"].values()) == d["kpis"]["active_products"]
    assert d["kpis"]["stock_alerts"] == d["inventory_health"]["low_stock"] + d["inventory_health"]["out_of_stock"]
    assert len(d["revenue_trend"]) == 90
    assert sum(c["revenue"] for c in d["sales_by_category"]) == pytest.approx(d["kpis"]["revenue"], abs=1)


def test_dashboard_period_validation(client):
    assert client.get("/api/dashboard", params={"days": 3}).status_code == 422


def test_forecast_endpoint(client):
    r = client.get("/api/forecast", params={"product_id": 1, "horizon": 14}).json()
    assert r["scope"]["type"] == "product" and len(r["forecast"]) == 14 and len(r["history"]) == 120
    assert client.get("/api/forecast", params={"category": "Audio"}).json()["scope"]["label"] == "Audio"
    assert client.get("/api/forecast").json()["scope"]["type"] == "all"
    assert client.get("/api/forecast", params={"category": "Nope"}).status_code == 404
    assert client.get("/api/forecast", params={"product_id": 999}).status_code == 404
    assert client.get("/api/forecast", params={"product_id": 1, "category": "Audio"}).status_code == 422
    assert client.get("/api/forecast", params={"horizon": 365}).status_code == 422


def test_recommendations_endpoint(client):
    r = client.get("/api/recommendations").json()
    assert r["total_cost"] == pytest.approx(sum(i["estimated_cost"] for i in r["items"]), abs=0.05)
    assert sum(r["counts"].values()) == len(r["items"])


def test_simulate_endpoint(client):
    r = client.post("/api/simulate", json={"demand_change_pct": 30, "supplier_delay_days": 7, "delayed_supplier_id": 1})
    assert r.status_code == 200
    assert r.json()["summary"]["products_evaluated"] == 40
    assert client.post("/api/simulate", json={"demand_change_pct": 1000}).status_code == 422
    assert client.post("/api/simulate", json={"delayed_supplier_id": 999, "supplier_delay_days": 3}).status_code == 404
    assert client.post("/api/simulate", json={"demand_category": "Nope"}).status_code == 422


def test_reports(client):
    abc = client.get("/api/reports/abc").json()
    assert {s["class"] for s in abc["summary"]} == {"A", "B", "C"}
    assert sum(s["products"] for s in abc["summary"]) == 40
    assert abc["items"][-1]["cumulative_pct"] == pytest.approx(100, abs=0.01)
    val = client.get("/api/reports/valuation").json()
    inv_value = client.get("/api/dashboard").json()["kpis"]["inventory_value"]
    assert val["totals"]["cost_value"] == pytest.approx(inv_value, abs=1)
    slow = client.get("/api/reports/slow-movers").json()
    assert slow and all(s["status"] in ("overstock", "no_demand") for s in slow)
    sup = client.get("/api/reports/suppliers").json()
    assert len(sup) == 6 and any(s["on_time_rate_pct"] is not None and s["on_time_rate_pct"] < 80 for s in sup)
    monthly = client.get("/api/reports/monthly").json()
    assert len(monthly) == 12
    insights = client.get("/api/reports/insights").json()
    assert insights and all(i["action"]["href"].startswith("/") for i in insights)


@pytest.mark.parametrize("name", ["abc", "valuation", "slow-movers", "suppliers", "monthly", "reorder"])
def test_report_exports(client, name):
    r = client.get(f"/api/reports/{name}/export.csv")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert len(r.text.splitlines()) >= 2


def test_unknown_export_rejected(client):
    assert client.get("/api/reports/secrets/export.csv").status_code == 422


def test_assistant_endpoints(client):
    assert client.get("/api/assistant/status").json()["llm"]["available"] is False
    r = client.post("/api/assistant/ask", json={"question": "what should I reorder?"}).json()
    assert r["intent"] == "reorder" and r["source"] == "rules" and r["table"]
    assert client.post("/api/assistant/ask", json={"question": ""}).status_code == 422
    assert client.post("/api/assistant/ask", json={"question": "x" * 501}).status_code == 422


# ---------------------------------------------------------------- empty database


def test_empty_database_is_handled(empty_client):
    c = empty_client
    assert c.get("/api/products").json()["total"] == 0
    d = c.get("/api/dashboard").json()
    assert d["kpis"]["revenue"] == 0 and d["top_products"] == []
    assert c.get("/api/recommendations").json()["items"] == []
    assert c.get("/api/reports/insights").json() == []
    assert c.get("/api/reports/abc").json()["items"] == []
    assert c.get("/api/reports/monthly").json() == []
    assert c.post("/api/simulate", json={}).json()["summary"]["products_evaluated"] == 0
    assert c.get("/api/forecast").json()["total_forecast"] == 0
    assert c.post("/api/assistant/ask", json={"question": "what should I reorder"}).status_code == 200
    assert c.post("/api/assistant/ask", json={"question": "which supplier has the longest lead time"}).status_code == 200
