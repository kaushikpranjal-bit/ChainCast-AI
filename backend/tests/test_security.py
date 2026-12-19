"""Security tests: injection, headers, CORS, limits, path traversal, output safety."""

import pytest

INJECTIONS = [
    "' OR '1'='1",
    "'; DROP TABLE products; --",
    "1; DELETE FROM sales",
    '" UNION SELECT * FROM suppliers --',
]


@pytest.mark.parametrize("payload", INJECTIONS)
def test_sql_injection_in_search_is_inert(client, payload):
    r = client.get("/api/products", params={"search": payload})
    assert r.status_code == 200 and r.json()["total"] == 0
    assert client.get("/api/products", params={"page_size": 1}).json()["total"] == 40


@pytest.mark.parametrize("payload", INJECTIONS)
def test_sql_injection_in_assistant_is_inert(client, payload):
    r = client.post("/api/assistant/ask", json={"question": payload})
    assert r.status_code == 200
    assert client.get("/api/sales", params={"page_size": 1}).json()["total"] > 0


def test_sql_injection_in_filters(client):
    assert client.get("/api/products", params={"category": "Audio' OR 1=1 --"}).json()["total"] == 0
    assert client.get("/api/sales", params={"channel": "x' OR '1'='1"}).json()["total"] == 0
    assert client.get("/api/products/1 OR 1=1").status_code in (404, 422)


def test_xss_payload_stored_as_plain_text(client):
    payload = "<script>alert(1)</script>"
    r = client.post("/api/products", json={"sku": "XSS-1", "name": payload, "category": "Audio", "unit_cost": 1,
                                           "unit_price": 2})
    assert r.status_code == 201
    assert r.headers["content-type"].startswith("application/json")
    assert r.json()["name"] == payload  # stored verbatim; React escapes on render


def test_csv_export_neutralises_formula_injection(client):
    client.post("/api/products", json={"sku": "CSV-1", "name": "=HYPERLINK(\"http://evil\")", "category": "Audio",
                                       "unit_cost": 1, "unit_price": 2})
    text = client.get("/api/products/export.csv").text
    assert "'=HYPERLINK" in text
    assert "\n=HYPERLINK" not in text and ",=HYPERLINK" not in text


def test_security_headers(client):
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["referrer-policy"]


def test_cors_allows_only_configured_origins(client):
    ok = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    bad = client.get("/api/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in bad.headers


def test_oversized_body_rejected(client):
    r = client.post("/api/assistant/ask", content=b"x" * (3 * 1024 * 1024), headers={"Content-Type": "application/json"})
    assert r.status_code == 413


def test_validation_errors_do_not_echo_input(client):
    secret = "<img src=x onerror=alert(1)>"
    r = client.post("/api/products", json={"sku": secret, "name": "x", "category": "y", "unit_cost": 1, "unit_price": 1})
    assert r.status_code == 422 and secret not in r.text


def test_server_errors_are_generic(client):
    r = client.post("/api/products", content=b"{not json", headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and "Traceback" not in r.text


def test_method_not_allowed(client):
    assert client.delete("/api/dashboard").status_code == 405
    assert client.put("/api/health", json={}).status_code == 405


def test_spa_fallback_blocks_path_traversal(tmp_path, db_path):
    """With a frontend build present, traversal attempts must not read files outside dist."""
    from fastapi.testclient import TestClient

    from app import main

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>app</html>")
    (tmp_path / "secret.txt").write_text("TOP SECRET")
    app = main.create_app()
    main._mount_frontend(app, dist)
    c = TestClient(app)
    for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt", "/assets/../../secret.txt"):
        r = c.get(path)
        assert "TOP SECRET" not in r.text
    assert c.get("/inventory").text == "<html>app</html>"
    assert c.get("/api/nope").status_code == 404
