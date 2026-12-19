"""Black-box end-to-end walkthrough of every user workflow in a real browser.

Run against a live server (any database; every run creates its own accounts):
    python tests/e2e/blackbox.py http://127.0.0.1:8000 [screenshot_dir]

The inventory workflows run inside a private demo workspace started from the
sign-in page. Account workflows then sign up real owners, onboard businesses,
invite a team member through the emailed-style link and check that roles,
deactivation and business isolation hold in the UI.

Prints PASS/FAIL per step and exits non-zero if any step fails, a page throws,
or the API returns an unexpected 5xx.
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
import time
import traceback
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
SHOTS = Path(sys.argv[2]) if len(sys.argv) > 2 else None
# Per-step timeout. 8 s suits a local server; a free-tier host needs more (E2E_TIMEOUT_MS=20000).
TIMEOUT = int(os.environ.get("E2E_TIMEOUT_MS", "8000"))
expect.set_options(timeout=max(5000, TIMEOUT // 2))
RUN = str(int(time.time()))
OWNER_EMAIL = f"owner.{RUN}@shop.example"
STAFF_EMAIL = f"staff.{RUN}@shop.example"
PASSWORD = "first owner passphrase"
NEW_PASSWORD = "second owner passphrase"
results: list[tuple[str, bool, str]] = []
console_errors: list[str] = []
server_errors: list[str] = []


def step(name):
    def wrap(fn):
        def run(page: Page):
            try:
                fn(page)
                results.append((name, True, ""))
            except Exception as exc:  # noqa: BLE001
                results.append((name, False, f"{type(exc).__name__}: {(str(exc).splitlines() or [''])[0][:300]}"))
                if SHOTS:
                    slug = re.sub(r"[^a-z0-9]+", "-", name.lower())
                    pages = [p for c in page.context.browser.contexts for p in c.pages]
                    for i, other in enumerate(pages):
                        suffix = "" if other is page else f"-page{i}"
                        other.screenshot(path=str(SHOTS / f"FAIL-{slug}{suffix}.png"))
                frames = [f for f in traceback.extract_tb(exc.__traceback__) if f.filename.endswith("blackbox.py")]
                if frames:
                    print(f"      at line {frames[-1].lineno}: {frames[-1].line}", file=sys.stderr)
        run.__name__ = fn.__name__
        return run
    return wrap


def go(page: Page, path: str):
    page.goto(BASE + path)
    page.wait_for_load_state("networkidle")


def toast(page: Page, text: str):
    expect(page.locator(".toast").filter(has_text=text).first).to_be_visible(timeout=max(5000, TIMEOUT // 2))


def nav_badge(page: Page) -> int:
    loc = page.locator(".nav-link .count")
    return int(loc.inner_text()) if loc.count() else 0


@step("Dashboard loads KPIs, charts and insights; period switch refetches")
def dashboard(page: Page):
    go(page, "/")
    expect(page.get_by_role("heading", name="Dashboard")).to_be_visible()
    revenue_30 = page.locator(".kpi").first.locator(".kpi-value").inner_text()
    assert revenue_30.startswith("$")
    expect(page.locator(".recharts-surface").first).to_be_visible()
    expect(page.locator(".insight").first).to_be_visible()
    page.get_by_role("button", name="7 days").click()
    page.wait_for_load_state("networkidle")
    expect(page.locator(".kpi").first.locator(".kpi-value")).not_to_have_text(revenue_30)
    page.get_by_role("group", name="Revenue trend view").get_by_role("button", name="Table").click()
    expect(page.locator("table").filter(has_text="7-day average")).to_be_visible()
    page.get_by_role("link", name=re.compile("Low stock")).first.click()
    expect(page).to_have_url(re.compile(r"/inventory\?status=low_stock"))


@step("Inventory search, filters, sort and pagination")
def inventory_filters(page: Page):
    go(page, "/inventory")
    rows = page.locator("tbody tr")
    expect(rows).to_have_count(25)
    expect(page.get_by_text("1–25 of 40 products")).to_be_visible()
    page.get_by_role("button", name="Next page").click()
    expect(page.get_by_text("26–40 of 40 products")).to_be_visible()
    page.get_by_label("Search products").fill("earbuds")
    expect(rows).to_have_count(1)
    expect(rows.first).to_contain_text("Wireless Earbuds Pro")
    page.get_by_label("Search products").fill("")
    page.get_by_label("Filter by status").select_option("out_of_stock")
    expect(rows.first).to_contain_text("Out of stock")
    page.get_by_role("button", name="Clear filters").click()
    expect(page.get_by_text("1–25 of 40 products")).to_be_visible()
    page.get_by_role("button", name="Stock value").click()
    page.wait_for_load_state("networkidle")
    first = float(rows.nth(0).locator("td").last.inner_text().replace("$", "").replace(",", ""))
    second = float(rows.nth(1).locator("td").last.inner_text().replace("$", "").replace(",", ""))
    assert first >= second, (first, second)
    page.get_by_label("Search products").fill("zzzz-no-match")
    expect(page.get_by_text("No products match these filters")).to_be_visible()


@step("Add product: client validation, duplicate SKU, success")
def add_product(page: Page):
    go(page, "/inventory")
    page.get_by_role("button", name="Add product").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("button", name="Add product").click()
    expect(dialog.get_by_text("Enter a product name")).to_be_visible()
    dialog.get_by_label("SKU").fill("AUD-1001")
    dialog.get_by_label("Category").fill("Audio")
    dialog.get_by_label("Product name").fill("QA Test Speaker")
    dialog.get_by_label("Unit cost (USD)").fill("12")  # the demo shop trades in US dollars
    dialog.get_by_label("Selling price (USD)").fill("30")
    dialog.get_by_label("Supplier").select_option(index=1)
    dialog.get_by_label("Opening stock").fill("40")
    dialog.get_by_role("button", name="Add product").click()
    expect(dialog.get_by_text("SKU AUD-1001 is already in use")).to_be_visible()
    dialog.get_by_label("SKU").fill("QA-0001")
    dialog.get_by_role("button", name="Add product").click()
    toast(page, "QA Test Speaker added")
    page.get_by_label("Search products").fill("QA Test")
    expect(page.locator("tbody tr")).to_have_count(1)
    expect(page.locator("tbody tr").first).to_contain_text("No demand")


@step("Product drawer: adjust stock, create PO, edit, archive and restore")
def product_drawer(page: Page):
    go(page, "/inventory")
    page.get_by_label("Search products").fill("Smart Plug")
    page.get_by_role("button", name="Smart Plug (2-Pack)").click()
    drawer = page.get_by_role("dialog")
    on_hand = int(drawer.locator("dt:text('On hand') + dd").inner_text().replace(",", ""))
    drawer.get_by_role("button", name="Adjust stock").click()
    adj = page.get_by_role("dialog", name="Adjust stock")
    adj.get_by_role("button", name="Remove units").click()
    adj.get_by_label("Quantity").fill(str(on_hand + 5))
    adj.get_by_role("button", name="Save adjustment").click()
    expect(adj.get_by_text(f"Only {on_hand:,} units are on hand")).to_be_visible()
    adj.get_by_role("button", name="Add units").click()
    adj.get_by_label("Quantity").fill("10")
    adj.get_by_label("Reason").select_option("count_correction")
    adj.get_by_role("button", name="Save adjustment").click()
    toast(page, "increased by 10")
    drawer = page.get_by_role("dialog")
    expect(drawer.locator("dt:text('On hand') + dd")).to_have_text(f"{on_hand + 10:,}")
    expect(drawer.get_by_text("Stock count correction")).to_be_visible()

    drawer.get_by_role("button", name="Create PO").click()
    drawer.get_by_label(re.compile("Order quantity")).fill("1")
    drawer.get_by_role("button", name="Create draft").click()
    toast(page, "minimum order quantity")
    drawer.get_by_label(re.compile("Order quantity")).fill("240")
    drawer.get_by_role("button", name="Create draft").click()
    toast(page, "Draft purchase order created for 240")

    drawer.get_by_role("button", name="Edit").click()
    form = page.get_by_role("dialog")
    form.get_by_label("Target days of cover").fill("45")
    form.get_by_role("button", name="Save changes").click()
    toast(page, "updated")

    page.get_by_role("dialog").get_by_role("button", name="Archive").click()
    page.get_by_role("dialog").get_by_role("button", name="Archive product").click()
    toast(page, "archived")
    expect(page.get_by_text("No products match these filters")).to_be_visible()
    page.get_by_text("Show archived").click()
    expect(page.locator("tbody tr").first).to_contain_text("Archived")
    page.get_by_role("button", name="Smart Plug (2-Pack)").click()
    page.get_by_role("dialog").get_by_role("button", name="Restore").click()
    toast(page, "restored")


@step("Delete: product with history is refused; new product can be deleted")
def delete_product(page: Page):
    go(page, "/inventory")
    page.get_by_label("Search products").fill("Wireless Earbuds")
    page.get_by_role("button", name="Wireless Earbuds Pro").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete product").click()
    toast(page, "Archive it instead")
    page.keyboard.press("Escape")
    page.get_by_label("Search products").fill("QA Test")
    page.get_by_role("button", name="QA Test Speaker").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete product").click()
    toast(page, "QA Test Speaker deleted")


@step("Reorder planner → draft POs → place → receive updates stock and badge")
def reorder_flow(page: Page):
    go(page, "/reorder")
    badge_before = nav_badge(page)
    rows = page.locator("tbody tr")
    n = rows.count()
    assert n >= 1
    first_name = rows.first.locator(".cell-title").inner_text()
    qty_input = rows.first.get_by_role("spinbutton")
    qty_input.fill("1")
    expect(page.get_by_role("button", name=re.compile("Create .* draft order"))).to_be_disabled()
    qty_input.fill("2000")
    page.get_by_label("Select all").uncheck()
    rows.first.get_by_role("checkbox").check()
    page.get_by_role("button", name="Create 1 draft order").click()
    toast(page, "1 draft purchase order created")
    expect(page).to_have_url(re.compile(r"/purchase-orders\?status=draft"))
    row = page.locator("tbody tr").filter(has_text=first_name).first
    expect(row).to_contain_text("2,000")
    row.get_by_role("button", name="Place order").click()
    page.get_by_role("dialog").get_by_role("button", name="Place order").click()
    toast(page, "placed with")
    page.get_by_role("tab", name=re.compile("In transit")).click()
    row = page.locator("tbody tr").filter(has_text=first_name).filter(has_text="2,000").first
    expect(row).to_contain_text("Ordered")
    go(page, "/reorder")
    expect(page.locator("tbody tr").filter(has_text=first_name)).to_have_count(0)
    assert nav_badge(page) <= badge_before
    go(page, "/purchase-orders?status=ordered")
    row = page.locator("tbody tr").filter(has_text=first_name).filter(has_text="2,000").first
    row.get_by_role("button", name="Receive").click()
    page.get_by_role("dialog").get_by_role("button", name="Receive stock").click()
    toast(page, "2,000 units")
    go(page, "/inventory")
    page.get_by_label("Search products").fill(first_name)
    expect(page.locator("tbody tr")).to_have_count(1)
    expect(page.locator("tbody tr").first).to_contain_text(first_name)
    on_hand = int(page.locator("tbody tr").first.locator("td").nth(3).inner_text().replace(",", ""))
    assert on_hand >= 2000, on_hand


@step("Purchase orders: cancel and delete draft with confirmation")
def po_cancel(page: Page):
    go(page, "/purchase-orders?status=draft")
    before = page.locator("tbody tr").count()
    page.locator("tbody tr").first.get_by_role("button", name="Delete").click()
    page.get_by_role("dialog").get_by_role("button", name="Cancel").click()
    expect(page.locator("tbody tr")).to_have_count(before)
    page.locator("tbody tr").first.get_by_role("button", name="Delete").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete draft").click()
    toast(page, "deleted")
    go(page, "/purchase-orders?status=ordered")
    page.locator("tbody tr").first.get_by_role("button", name="Cancel").click()
    page.get_by_role("dialog").get_by_role("button", name="Cancel order").click()
    toast(page, "cancelled")


@step("Suppliers: validation, add, edit, delete; delete with products refused")
def suppliers(page: Page):
    go(page, "/suppliers")
    page.get_by_role("button", name="Add supplier").click()
    d = page.get_by_role("dialog")
    d.get_by_label("Company name").fill("QA Logistics")
    d.get_by_label("Email").fill("not-an-email")
    d.get_by_role("button", name="Add supplier").click()
    expect(d.get_by_text("Enter a valid email address")).to_be_visible()
    d.get_by_label("Email").fill("qa@logistics.example")
    d.get_by_label("Quoted lead time (days)").fill("12")
    d.get_by_role("button", name="Add supplier").click()
    toast(page, "QA Logistics added")
    row = page.locator("tbody tr").filter(has_text="QA Logistics")
    row.get_by_role("button", name="Edit QA Logistics").click()
    page.get_by_role("dialog").get_by_label("Quoted lead time (days)").fill("15")
    page.get_by_role("dialog").get_by_role("button", name="Save changes").click()
    toast(page, "QA Logistics updated")
    expect(row).to_contain_text("15 d")
    row.get_by_role("button", name="Delete QA Logistics").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete supplier").click()
    toast(page, "QA Logistics deleted")
    page.locator("tbody tr").first.get_by_role("button", name=re.compile("^Delete ")).click()
    page.get_by_role("dialog").get_by_role("button", name="Delete supplier").click()
    toast(page, "Reassign them")


@step("Sales: record sale, prevent oversell, filter, CSV import with row errors")
def sales(page: Page):
    go(page, "/sales")
    page.get_by_role("button", name="Record sale").click()
    d = page.get_by_role("dialog")
    expect(d.get_by_label("Product").locator("option", has_text="Portable Bluetooth Speaker")).to_have_count(1)
    options = d.get_by_label("Product").locator("option").all_inner_texts()
    target = next(o for o in options if o.startswith("Portable Bluetooth Speaker"))
    d.get_by_label("Product").select_option(label=target)
    d.get_by_label("Quantity").fill("999999")
    d.get_by_role("button", name="Record sale").click()
    expect(d.get_by_text(re.compile(r"Only .* in stock"))).to_be_visible()
    d.get_by_label("Quantity").fill("3")
    d.get_by_label("Channel").select_option("Retail")
    d.get_by_role("button", name="Record sale").click()
    toast(page, "Sale recorded: 3 × Portable Bluetooth Speaker")
    first = page.locator("tbody tr").first
    expect(first).to_contain_text("Portable Bluetooth Speaker")
    expect(first).to_contain_text("Retail")
    page.get_by_label("Filter by channel").select_option("Wholesale")
    expect(page.locator("tbody tr").first).to_contain_text("Wholesale")
    page.get_by_label("Start date").fill("2026-12-10")
    page.get_by_label("End date").fill("2026-12-01")
    expect(page.get_by_text("Start date must be on or before end date")).to_be_visible()
    page.get_by_label("End date").fill("")

    csv = Path(tempfile.mkdtemp()) / "import.csv"
    csv.write_text("date,sku,quantity,unit_price,channel\n2026-11-02,AUD-1001,3,79,Online\n2026-11-02,BAD-SKU,1,,\nbad-date,AUD-1001,1,,\n")
    page.get_by_role("button", name="Import CSV").click()
    d = page.get_by_role("dialog")
    d.get_by_label("CSV file").set_input_files(str(csv))
    d.get_by_role("button", name="Import").click()
    expect(d.get_by_text("Imported 1 row, skipped 2")).to_be_visible()
    expect(d.get_by_text("Row 3: unknown SKU 'BAD-SKU'")).to_be_visible()
    d.get_by_role("button", name="Done").click()


@step("Forecast: product from URL, category scope, horizon, table view")
def forecast(page: Page):
    # Ids are global, so look the product up in this workspace rather than assuming one.
    found = page.request.get(BASE + "/api/products", params={"search": "USB-C Hub 7-in-1"}).json()
    go(page, f"/forecast?product={found['items'][0]['id']}")
    expect(page.get_by_role("heading", name=re.compile("USB-C Hub 7-in-1: units per day"))).to_be_visible()
    page.get_by_label("Forecast for").select_option("c:Audio")
    expect(page.get_by_role("heading", name="Audio: units per day")).to_be_visible()
    page.get_by_role("button", name="60 days").click()
    expect(page.get_by_text("Forecast, next 60 days")).to_be_visible()
    expect(page).to_have_url(re.compile("horizon=60"))
    page.get_by_role("group", name=re.compile("units per day view")).get_by_role("button", name="Table").click()
    expect(page.locator("tbody tr")).to_have_count(9)


@step("Simulator: invalid input blocks run; presets and custom scenarios run")
def simulator(page: Page):
    go(page, "/simulator")
    expect(page.get_by_text("Run a scenario to see its impact")).to_be_visible()
    page.get_by_label("Supplier delay (days)").fill("500")
    expect(page.get_by_role("button", name="Run simulation")).to_be_disabled()
    expect(page.get_by_text("Enter 0–180 days")).to_be_visible()
    page.get_by_label("Supplier delay (days)").fill("0")
    page.get_by_role("button", name="Holiday spike (+40%)").click()
    expect(page.get_by_text("Products stocking out")).to_be_visible()
    expect(page.locator(".recharts-surface").first).to_be_visible()
    page.get_by_label("Apply demand change to").select_option("Audio")
    page.get_by_label("Supplier delay (days)").fill("14")
    page.get_by_label("Delayed supplier").select_option(index=1)
    page.get_by_role("button", name="Run simulation").click()
    page.wait_for_load_state("networkidle")
    cats = page.locator("tbody tr .cell-sub").all_inner_texts()
    assert cats, "expected affected products"


@step("Reports: every tab renders and every CSV export downloads")
def reports(page: Page):
    go(page, "/reports")
    expect(page.locator(".insight").first).to_be_visible()
    for tab, check in [("ABC analysis", "Class A"), ("Valuation", "Value at cost"), ("Slow movers", "Slow-moving and dead stock"),
                       ("Supplier performance", "Supplier delivery performance"), ("Monthly sales", "Monthly revenue and gross profit")]:
        page.get_by_role("tab", name=tab).click()
        expect(page.get_by_text(check).first).to_be_visible()
        href = page.get_by_role("link", name="Export CSV").get_attribute("href")
        resp = page.request.get(BASE + href)
        assert resp.ok and resp.headers["content-type"].startswith("text/csv"), (tab, resp.status)
        assert len(resp.text().splitlines()) > 1
    page.get_by_role("tab", name="Insights").click()
    page.get_by_role("link", name="View slow movers").click()
    expect(page.get_by_role("tab", name="Slow movers")).to_have_attribute("aria-selected", "true")


@step("Assistant: example chip, typed question, unknown question fallback")
def assistant(page: Page):
    go(page, "/assistant")
    page.get_by_role("button", name="Which products are low on stock?").click()
    expect(page.locator(".msg-bot").last).to_contain_text("reorder point")
    page.get_by_label("Ask a question").fill("How much revenue did Audio make last month?")
    page.get_by_role("button", name="Ask").click()
    expect(page.locator(".msg-bot").last).to_contain_text("Revenue from Audio")
    page.get_by_label("Ask a question").fill("tell me a joke about penguins")
    page.keyboard.press("Enter")
    expect(page.locator(".msg-bot").last).to_contain_text("couldn't match")
    expect(page.locator(".msg-bot").last.locator(".chip").first).to_be_visible()
    expect(page.get_by_role("button", name="Ask")).to_be_disabled()


@step("Keyboard: skip link, dialog Escape and focus trap, focus restore")
def keyboard(page: Page):
    go(page, "/suppliers")
    page.keyboard.press("Tab")
    expect(page.get_by_role("link", name="Skip to content")).to_be_focused()
    opener = page.get_by_role("button", name="Add supplier")
    opener.focus()
    page.keyboard.press("Enter")
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    for _ in range(15):
        page.keyboard.press("Tab")
        assert page.evaluate("document.querySelector('[role=dialog]').contains(document.activeElement)")
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    expect(opener).to_be_focused()


@step("Unknown route shows not-found page")
def not_found(page: Page):
    go(page, "/no-such-page")
    expect(page.get_by_text("We couldn't find that page.")).to_be_visible()
    page.get_by_role("link", name="Go to dashboard").click()
    expect(page.get_by_role("heading", name="Dashboard")).to_be_visible()


@step("Demo: signed-out visitors are sent to sign in, then start a private sample shop")
def start_demo(page: Page):
    go(page, "/inventory")
    expect(page).to_have_url(re.compile(r"/login\?next=%2Finventory"))
    expect(page.get_by_role("heading", name="Sign in")).to_be_visible()
    page.get_by_role("button", name="Explore with sample data").click()
    expect(page.get_by_text("private sample shop")).to_be_visible(timeout=20000)
    # Visitors land on the page they originally asked for.
    expect(page.get_by_role("heading", name="Inventory", exact=True)).to_be_visible()


def _sign_up(page: Page, name: str, email: str, password: str):
    go(page, "/signup")
    page.get_by_label("Your name").fill(name)
    page.get_by_label("Email").fill(email)
    page.get_by_label("Password", exact=True).fill(password)
    page.get_by_role("button", name="Create account").click()


def _sign_in(page: Page, email: str, password: str):
    page.get_by_label("Email").fill(email)
    page.get_by_label("Password", exact=True).fill(password)
    page.get_by_role("button", name="Sign in").click()


def accounts(browser):
    owner_ctx = browser.new_context(viewport={"width": 1366, "height": 900})
    staff_ctx = browser.new_context(viewport={"width": 1366, "height": 900})
    owner, staff = owner_ctx.new_page(), staff_ctx.new_page()
    for pg in (owner, staff):
        pg.set_default_timeout(TIMEOUT)
        attach(pg)
    state: dict[str, str] = {}

    @step("Sign-up and onboarding: India / INR business starts empty, money shows in rupees")
    def onboarding(page: Page):
        _sign_up(page, "Meera Iyer", OWNER_EMAIL, PASSWORD)
        expect(page.get_by_role("heading", name="Welcome, Meera")).to_be_visible()
        page.get_by_role("button", name="Create business").click()
        expect(page.get_by_text("Enter your business name")).to_be_visible()
        page.get_by_label("Business name").fill(f"Meera Stores {RUN}")
        page.get_by_label("What does your business do?").select_option("Grocery and convenience")
        page.get_by_label("Country").select_option("IN")
        expect(page.get_by_label("Currency")).to_have_value("INR")
        page.get_by_role("button", name="Create business").click()
        expect(page.get_by_role("heading", name="Dashboard")).to_be_visible()
        # A new business gets a first-steps checklist rather than empty charts.
        expect(page.get_by_text(f"Let's set up Meera Stores {RUN}")).to_be_visible()
        page.get_by_role("link", name=re.compile("Add your products")).click()
        expect(page.get_by_text("No products yet")).to_be_visible()
        page.get_by_role("button", name="Add product").click()
        d = page.get_by_role("dialog")
        d.get_by_label("SKU").fill("RICE-5KG")
        d.get_by_label("Category").fill("Grocery")
        d.get_by_label("Product name").fill("Basmati rice 5 kg")
        d.get_by_label("Unit cost (INR)").fill("400")
        d.get_by_label("Selling price (INR)").fill("125000")
        d.get_by_label("Opening stock").fill("30")
        d.get_by_role("button", name="Add product").click()
        toast(page, "Basmati rice 5 kg added")
        page.get_by_role("button", name="Basmati rice 5 kg").click()
        expect(page.get_by_role("dialog")).to_contain_text("₹1,25,000")  # lakh grouping
        page.keyboard.press("Escape")
        go(page, "/")  # with a product the full dashboard replaces the checklist, in rupees
        kpis = page.locator(".kpi")
        expect(kpis.filter(has_text="Inventory value")).to_contain_text("₹12,000")
        expect(kpis.filter(has_text="Revenue")).to_contain_text("₹0")

    @step("Team: owner invites staff; the link creates their account with a staff-only view")
    def invite(page: Page):
        go(owner, "/team")
        owner.get_by_label("Email").fill(STAFF_EMAIL)
        owner.get_by_role("radio", name=re.compile("^Staff")).check()
        owner.get_by_role("button", name="Create invitation").click()
        link = owner.get_by_label("Invitation link").input_value()
        assert "/invite#token=" in link
        owner.get_by_role("button", name="Done").click()
        expect(owner.get_by_text(STAFF_EMAIL)).to_be_visible()

        staff.goto(link)
        expect(staff.get_by_role("heading", name=f"Join Meera Stores {RUN}")).to_be_visible()
        staff.get_by_label("Your name").fill("Ravi Kumar")
        staff.get_by_label("Choose a password", exact=True).fill("ravi staff passphrase")
        staff.get_by_role("button", name="Create account and join").click()
        expect(staff.get_by_role("heading", name="Dashboard")).to_be_visible()
        nav = staff.get_by_role("navigation", name="Main navigation")
        expect(nav.get_by_role("link", name="Sales")).to_be_visible()  # so the absence checks below are not vacuous
        expect(nav.get_by_role("link", name="Reorder planner")).to_have_count(0)
        expect(nav.get_by_role("link", name="Team")).to_have_count(0)
        expect(nav.get_by_role("link", name="Reports")).to_have_count(0)
        go(staff, "/inventory")
        expect(staff.get_by_text("Basmati rice 5 kg")).to_be_visible()
        expect(staff.get_by_role("button", name="Add product")).to_have_count(0)
        go(staff, "/reports")
        expect(staff.get_by_text("This page isn't part of your role.")).to_be_visible()
        # Staff can still do their job: record a sale.
        go(staff, "/sales")
        expect(staff.get_by_role("button", name="Import CSV")).to_have_count(0)
        staff.get_by_role("button", name="Record sale").click()
        d = staff.get_by_role("dialog")
        expect(d.get_by_label("Product").locator("option", has_text="Basmati")).to_have_count(1)
        d.get_by_label("Product").select_option(index=1)
        d.get_by_label("Quantity").fill("2")
        d.get_by_role("button", name="Record sale").click()
        toast(staff, "Sale recorded: 2 × Basmati rice 5 kg")

    @step("Team: role change and deactivation apply to the member straight away")
    def roles(page: Page):
        go(owner, "/team")
        owner.get_by_label("Role for Ravi Kumar").select_option("manager")
        toast(owner, "Ravi Kumar is now Manager")
        go(staff, "/")
        expect(staff.get_by_role("navigation", name="Main navigation").get_by_role("link", name="Reorder planner")).to_be_visible()
        owner.get_by_role("button", name="Deactivate").click()
        owner.get_by_role("dialog").get_by_role("button", name="Deactivate").click()
        toast(owner, "Ravi Kumar no longer has access")
        go(staff, "/inventory")
        expect(staff).to_have_url(re.compile(r"/onboarding$"))
        owner.get_by_role("button", name="Reactivate").click()
        toast(owner, "can sign in to this business again")

    @step("Isolation: a second business sees none of the first business's products or sales")
    def isolation(page: Page):
        expect(staff.get_by_role("heading", name="Welcome, Ravi")).to_be_visible()
        staff.get_by_label("Business name").fill(f"Ravi Mobiles {RUN}")
        staff.get_by_label("What does your business do?").select_option("Electronics")
        staff.get_by_label("Country").select_option("AE")
        expect(staff.get_by_label("Currency")).to_have_value("AED")
        staff.get_by_role("button", name="Create business").click()
        expect(staff.get_by_role("heading", name="Dashboard")).to_be_visible()
        go(staff, "/inventory")
        expect(staff.get_by_text("No products yet")).to_be_visible()
        go(staff, "/sales")
        expect(staff.get_by_text("Basmati")).to_have_count(0)
        # Reactivated access to the first business is available through the switcher.
        switcher = staff.locator(".account-switch select")
        expect(switcher.locator("option")).to_have_count(2)
        switcher.select_option(label=f"Meera Stores {RUN}")
        go(staff, "/inventory")
        expect(staff.get_by_text("Basmati rice 5 kg")).to_be_visible()

    @step("Account: change password, sign out, protected page needs sign-in, sign back in")
    def account(page: Page):
        go(owner, "/settings")
        owner.get_by_label("Current password", exact=True).fill(PASSWORD)
        owner.get_by_label("New password", exact=True).fill(NEW_PASSWORD)
        owner.get_by_label("Repeat new password", exact=True).fill(NEW_PASSWORD)
        owner.get_by_role("button", name="Change password").click()
        toast(owner, "Password changed")
        owner.get_by_role("button", name="Sign out").click()
        expect(owner.get_by_role("heading", name="Sign in")).to_be_visible()
        go(owner, "/team")
        expect(owner).to_have_url(re.compile(r"/login\?next=%2Fteam"))
        _sign_in(owner, OWNER_EMAIL, PASSWORD)
        expect(owner.get_by_role("alert")).to_contain_text("Incorrect email or password")
        owner.get_by_label("Password", exact=True).fill(NEW_PASSWORD)
        owner.get_by_role("button", name="Sign in").click()
        expect(owner.get_by_role("heading", name="Team")).to_be_visible()

    @step("Forgot password: request is accepted without revealing whether the account exists")
    def forgot(page: Page):
        anon_ctx = browser.new_context()
        anon = anon_ctx.new_page()
        attach(anon)
        go(anon, "/forgot-password")
        anon.get_by_label("Email").fill(f"nobody.{RUN}@shop.example")
        anon.get_by_role("button", name="Send reset link").click()
        expect(anon.get_by_text("If an account exists for")).to_be_visible()
        go(anon, "/reset-password#token=not-a-real-token-value-123")
        anon.get_by_label("New password", exact=True).fill("some new passphrase")
        anon.get_by_label("Repeat new password", exact=True).fill("some new passphrase")
        anon.get_by_role("button", name="Save new password").click()
        expect(anon.get_by_role("alert")).to_contain_text("invalid or has expired")
        anon_ctx.close()

    for fn in (onboarding, invite, roles, isolation, account, forgot):
        fn(owner)
    if SHOTS:
        owner.screenshot(path=str(SHOTS / "team.png"), full_page=True)
    owner_ctx.close()
    staff_ctx.close()


def mobile(browser):
    @step("Mobile: sign in, tab bar navigation and the full menu")
    def run(page: Page):
        go(page, "/login")
        _sign_in(page, OWNER_EMAIL, NEW_PASSWORD)
        expect(page.get_by_role("heading", name="Dashboard")).to_be_visible()
        tabs = page.get_by_role("navigation", name="Quick navigation")
        expect(tabs).to_be_visible()
        tabs.get_by_role("link", name="Stock").click()
        expect(page.get_by_role("heading", name="Inventory", exact=True)).to_be_visible()
        tabs.get_by_role("button", name=re.compile("More")).click()
        expect(page.locator(".shell.nav-open")).to_have_count(1)
        page.get_by_role("navigation", name="Main navigation").get_by_role("link", name="Team").click()
        expect(page.get_by_role("heading", name="Team")).to_be_visible()
        expect(page.locator(".shell.nav-open")).to_have_count(0)
        for path in ("/", "/inventory", "/sales", "/team", "/settings"):
            go(page, path)
            overflow = page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1")
            assert not overflow, f"{path} scrolls horizontally on mobile"

    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    p = ctx.new_page()
    p.set_default_timeout(TIMEOUT)
    attach(p)
    run(p)
    if SHOTS:
        go(p, "/inventory")
        p.screenshot(path=str(SHOTS / "mobile-inventory.png"))
    ctx.close()


EXPECTED_4XX = re.compile(r"/api/(products|suppliers|purchase-orders|sales)")


def attach(page: Page):
    # 401 is expected while signed out; 409/422 come from deliberate invalid input. A 403
    # would mean the UI called an API the role may not use, so it is reported.
    expected = ("401", "409", "422")
    page.on("console", lambda m: console_errors.append(f"{page.url}: {m.text}")
            if m.type == "error" and not any(code in m.text for code in expected) else None)
    page.on("pageerror", lambda e: console_errors.append(f"pageerror {page.url}: {e}"))
    page.on("response", lambda r: server_errors.append(f"{r.status} {r.url}") if r.status >= 500 else None)


def main() -> int:
    if SHOTS:
        SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1366, "height": 900}, accept_downloads=True)
        page = ctx.new_page()
        page.set_default_timeout(TIMEOUT)
        attach(page)
        for fn in (start_demo, dashboard, inventory_filters, add_product, product_drawer, delete_product, reorder_flow, po_cancel,
                   suppliers, sales, forecast, simulator, reports, assistant, keyboard, not_found):
            fn(page)
        ctx.close()
        accounts(browser)
        mobile(browser)
        browser.close()

    width = max(len(n) for n, _, _ in results)
    for name, ok, err in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name.ljust(width)}  {err}")
    print(f"\n{sum(ok for _, ok, _ in results)}/{len(results)} workflows passed")
    print("Console errors:", console_errors or "none")
    print("Server 5xx responses:", server_errors or "none")
    return 0 if all(ok for _, ok, _ in results) and not console_errors and not server_errors else 1


if __name__ == "__main__":
    sys.exit(main())
