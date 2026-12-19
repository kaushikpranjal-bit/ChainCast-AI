"""Demo dataset for a fictional online retailer of electronics and home-office goods.

Generates 12 months of sales with weekly and annual seasonality, per-product trends,
channel mix and occasional promotions; purchase-order history with supplier-specific
lateness; and stock levels spread across healthy, low, out-of-stock, overstocked and
dead-stock states so that every feature has something meaningful to show.

The data is only ever written into a demo workspace (see services/demo.py), never
into a customer's business.
"""

from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
from sqlalchemy import insert
from sqlalchemy.orm import Session

from .database import bind_system
from .models import POStatus, Product, PurchaseOrder, Sale, Supplier

SUPPLIERS = [
    # name, contact, email, phone, country, lead time, reliability (probability of on-time delivery)
    ("Brightway Electronics Ltd", "Wei Chen", "orders@brightway-elec.example", "+86 755 2650 1180", "China", 21, 0.92),
    ("Pacific Rim Components", "Hana Mori", "supply@pacrim-components.example", "+81 3 5521 0042", "Japan", 14, 0.97),
    ("Nordlicht Home GmbH", "Jonas Weber", "vertrieb@nordlicht-home.example", "+49 30 4403 7710", "Germany", 10, 0.95),
    ("Keystone Office Supply", "Maria Alvarez", "accounts@keystone-office.example", "+1 412 555 0187", "United States", 5, 0.98),
    ("Monsoon Trading Co.", "Arjun Nair", "export@monsoontrading.example", "+91 22 4012 3399", "India", 28, 0.68),
    ("Harbor Lane Distributors", "Grace O'Neil", "hello@harborlane.example", "+1 206 555 0144", "United States", 7, 0.90),
]

# sku, name, category, cost, price, supplier index, base daily units, annual trend, moq, stock profile
PRODUCTS = [
    ("AUD-1001", "Wireless Earbuds Pro", "Audio", 28.50, 79.00, 0, 9.0, 0.25, 50, "low"),
    ("AUD-1002", "Over-Ear Noise Cancelling Headphones", "Audio", 62.00, 159.00, 0, 3.2, 0.10, 20, "healthy"),
    ("AUD-1003", "Portable Bluetooth Speaker", "Audio", 21.00, 54.99, 0, 5.5, -0.05, 40, "healthy"),
    ("AUD-1004", "USB Condenser Microphone", "Audio", 34.00, 89.00, 1, 1.8, 0.30, 12, "out"),
    ("AUD-1005", "Studio Monitor Speakers (Pair)", "Audio", 95.00, 229.00, 1, 0.6, 0.00, 6, "overstock"),
    ("AUD-1006", "Wired Earphones with Mic", "Audio", 3.10, 12.99, 4, 6.0, -0.35, 200, "healthy"),
    ("CMP-2001", "USB-C Hub 7-in-1", "Computer Accessories", 14.20, 39.99, 0, 11.0, 0.20, 100, "low"),
    ("CMP-2002", "Mechanical Keyboard TKL", "Computer Accessories", 38.00, 99.00, 1, 3.8, 0.15, 24, "healthy"),
    ("CMP-2003", "Wireless Ergonomic Mouse", "Computer Accessories", 12.40, 34.99, 1, 7.5, 0.05, 60, "healthy"),
    ("CMP-2004", "27\" Monitor Arm", "Computer Accessories", 22.00, 64.00, 4, 2.4, 0.10, 30, "low"),
    ("CMP-2005", "Laptop Cooling Pad", "Computer Accessories", 9.80, 29.99, 4, 1.5, -0.40, 50, "overstock"),
    ("CMP-2006", "1TB Portable SSD", "Computer Accessories", 52.00, 109.00, 1, 4.2, 0.35, 20, "out"),
    ("CMP-2007", "USB 3.0 Flash Drive 64GB", "Computer Accessories", 4.10, 12.49, 0, 8.0, -0.20, 250, "healthy"),
    ("CMP-2008", "Webcam 1080p with Privacy Cover", "Computer Accessories", 18.50, 49.00, 0, 3.0, -0.10, 40, "healthy"),
    ("SMH-3001", "Smart Plug (2-Pack)", "Smart Home", 9.00, 24.99, 0, 10.0, 0.30, 120, "healthy"),
    ("SMH-3002", "Wi-Fi Smart Bulb E27", "Smart Home", 5.20, 14.99, 0, 14.0, 0.20, 200, "low"),
    ("SMH-3003", "Video Doorbell", "Smart Home", 48.00, 119.00, 1, 2.2, 0.25, 15, "healthy"),
    ("SMH-3004", "Indoor Security Camera", "Smart Home", 19.00, 49.99, 0, 4.5, 0.15, 40, "healthy"),
    ("SMH-3005", "Smart Thermostat", "Smart Home", 72.00, 169.00, 2, 1.1, 0.05, 10, "overstock"),
    ("SMH-3006", "Motion Sensor", "Smart Home", 7.50, 21.99, 2, 2.8, 0.00, 50, "healthy"),
    ("SMH-3007", "Smart LED Strip 5m", "Smart Home", 11.00, 32.99, 0, 6.0, 0.10, 60, "healthy"),
    ("MOB-4001", "Fast Charger 30W USB-C", "Mobile Accessories", 6.80, 24.99, 0, 16.0, 0.10, 200, "healthy"),
    ("MOB-4002", "Braided USB-C Cable 2m", "Mobile Accessories", 1.90, 12.99, 4, 22.0, 0.05, 500, "low"),
    ("MOB-4003", "Magnetic Phone Car Mount", "Mobile Accessories", 4.60, 19.99, 4, 5.0, -0.10, 100, "healthy"),
    ("MOB-4004", "10,000mAh Power Bank", "Mobile Accessories", 11.50, 34.99, 0, 7.0, 0.00, 80, "healthy"),
    ("MOB-4005", "Clear Phone Case (Universal Fit)", "Mobile Accessories", 1.40, 14.99, 4, 0.0, 0.00, 300, "dead"),
    ("MOB-4006", "Wireless Charging Pad", "Mobile Accessories", 7.90, 27.99, 0, 4.0, -0.25, 100, "overstock"),
    ("MOB-4007", "Tempered Glass Screen Protector", "Mobile Accessories", 0.80, 9.99, 4, 12.0, 0.00, 500, "healthy"),
    ("HOF-5001", "Adjustable Laptop Stand", "Home Office", 13.00, 39.00, 3, 5.0, 0.05, 50, "healthy"),
    ("HOF-5002", "LED Desk Lamp with Wireless Charger", "Home Office", 17.00, 49.00, 2, 2.6, 0.00, 30, "healthy"),
    ("HOF-5003", "Ergonomic Mesh Office Chair", "Home Office", 88.00, 219.00, 5, 1.2, 0.10, 8, "low"),
    ("HOF-5004", "Desk Cable Management Kit", "Home Office", 3.80, 16.99, 3, 6.5, 0.15, 100, "healthy"),
    ("HOF-5005", "Felt Desk Mat 90x40cm", "Home Office", 6.20, 22.00, 5, 4.0, 0.00, 60, "healthy"),
    ("HOF-5006", "Under-Desk Footrest", "Home Office", 10.50, 29.00, 5, 1.6, -0.15, 30, "healthy"),
    ("HOF-5007", "Whiteboard 60x90cm", "Home Office", 15.00, 42.00, 3, 0.0, 0.00, 20, "dead"),
    ("HOF-5008", "Standing Desk Converter", "Home Office", 74.00, 179.00, 5, 0.9, 0.20, 6, "healthy"),
    ("HOF-5009", "Noise-Reducing Desk Divider", "Home Office", 24.00, 59.00, 2, 0.5, -0.30, 20, "overstock"),
    ("AUD-1007", "Kids Volume-Limited Headphones", "Audio", 9.50, 29.99, 4, 2.5, 0.00, 60, "healthy"),
    ("SMH-3008", "Smart Smoke Detector", "Smart Home", 26.00, 64.99, 2, 1.4, 0.10, 20, "low"),
    ("CMP-2009", "Laptop Sleeve 14\"", "Computer Accessories", 5.50, 24.00, 5, 3.5, 0.00, 60, "healthy"),
]

HISTORY_DAYS = 365
CHANNELS = ("Online", "Retail", "Wholesale")
CHANNEL_SPLIT = (0.62, 0.30, 0.08)
WEEKDAY_FACTOR = np.array([0.88, 0.92, 0.95, 1.0, 1.08, 1.22, 0.95])  # Mon..Sun


def _annual_factor(d: date) -> float:
    """Q4 holiday peak, January dip, mild summer lull."""
    doy = d.timetuple().tm_yday
    peak = 0.45 * math.exp(-((doy - 340) ** 2) / (2 * 18**2))
    back_to_school = 0.15 * math.exp(-((doy - 235) ** 2) / (2 * 12**2))
    jan_dip = -0.12 * math.exp(-((doy - 15) ** 2) / (2 * 12**2))
    return 1.0 + peak + back_to_school + jan_dip




def seed(db: Session, business_id: int, as_of: date | None = None, rng_seed: int = 42) -> dict:
    """Fill an empty business with sample data and commit. Returns row counts.

    Uses bulk inserts, which tenant-bound sessions refuse, so the session is
    switched to system mode for the duration and restored afterwards.
    """
    saved = dict(db.info)
    bind_system(db)
    try:
        return _seed(db, business_id, as_of or date.today(), rng_seed)
    finally:
        db.info.clear()
        db.info.update(saved)


def _seed(db: Session, business_id: int, as_of: date, rng_seed: int) -> dict:
    rng = np.random.default_rng(rng_seed)
    start = as_of - timedelta(days=HISTORY_DAYS)
    days = [start + timedelta(days=i) for i in range(HISTORY_DAYS)]  # ends yesterday

    suppliers = []
    for name, contact, email, phone, country, lead, rel in SUPPLIERS:
        s = Supplier(business_id=business_id, name=name, contact_name=contact, email=email, phone=phone,
                     country=country, lead_time_days=lead, reliability=rel)
        db.add(s)
        suppliers.append(s)
    db.flush()

    sale_rows: list[dict] = []
    po_rows: list[dict] = []
    products: list[Product] = []
    for sku, name, cat, cost, price, sup_idx, base, trend, moq, profile in PRODUCTS:
        supplier = suppliers[sup_idx]
        product = Product(business_id=business_id, sku=sku, name=name, category=cat,
                          unit_cost=cost, unit_price=price,
                          stock_on_hand=0, min_order_qty=moq, target_days_of_cover=30,
                          supplier_id=supplier.id)
        db.add(product)
        db.flush()
        products.append(product)

        # Dead-stock products sold early in the year, then stopped entirely.
        dead_after = HISTORY_DAYS - int(rng.integers(100, 160)) if profile == "dead" else None
        dead_base = 3.0 if profile == "dead" else base
        promo_days = set(rng.choice(HISTORY_DAYS, size=6, replace=False).tolist())
        recent_units = []
        for i, d in enumerate(days):
            if dead_after is not None and i >= dead_after:
                recent_units.append(0)
                continue
            progress = i / HISTORY_DAYS
            rate = (dead_base if dead_after is not None else base)
            rate *= (1 + trend * (progress - 0.5)) * WEEKDAY_FACTOR[d.weekday()] * _annual_factor(d)
            promo = any(0 <= i - p < 3 for p in promo_days)
            unit_price = round(price * 0.85, 2) if promo else price
            if promo:
                rate *= 1.6
            units = int(rng.poisson(max(rate, 0)))
            recent_units.append(units)
            if units == 0:
                continue
            split = rng.multinomial(units, CHANNEL_SPLIT)
            for channel, qty in zip(CHANNELS, split, strict=True):
                if qty:
                    channel_price = round(unit_price * 0.8, 2) if channel == "Wholesale" else unit_price
                    sale_rows.append({"business_id": business_id, "product_id": product.id,
                                      "sale_date": d, "quantity": int(qty),
                                      "unit_price": channel_price, "channel": channel})

        # Purchase history: replenishment roughly every 30-45 days for selling products.
        lead = supplier.lead_time_days
        total_units = sum(recent_units)
        if total_units > 0:
            order_day = int(rng.integers(5, 20))
            while order_day < HISTORY_DAYS - lead - 5:
                ordered = days[order_day]
                expected = ordered + timedelta(days=lead)
                late = rng.random() > supplier.reliability
                delay = int(rng.integers(2, 12)) if late else -int(rng.integers(0, 2))
                received = expected + timedelta(days=delay)
                window = recent_units[max(0, order_day - 30):order_day] or [base]
                qty = max(moq, int(math.ceil(np.mean(window) * 40 / moq) * moq))
                po_rows.append({"business_id": business_id, "product_id": product.id,
                                "supplier_id": supplier.id, "quantity": qty,
                                "unit_cost": cost, "status": POStatus.RECEIVED, "created_date": ordered,
                                "ordered_date": ordered, "expected_date": expected,
                                "received_date": min(received, as_of - timedelta(days=1))})
                order_day += int(rng.integers(30, 46))

        # Current stock, chosen so each health state is represented.
        recent_rate = float(np.mean(recent_units[-28:])) if recent_units else 0.0
        if profile == "out":
            stock = 0
        elif profile == "low":
            stock = int(recent_rate * rng.uniform(0.5, 1.4) * lead) + 1
        elif profile == "overstock":
            stock = int(max(recent_rate, 0.3) * rng.uniform(150, 260))
        elif profile == "dead":
            stock = int(rng.integers(80, 260))
        else:
            stock = int(recent_rate * (lead + rng.uniform(18, 40))) + int(rng.integers(5, 20))
        product.stock_on_hand = stock

        # Open orders in transit for some low/out products, so "on order" is meaningful.
        if profile in ("out", "low") and rng.random() < 0.5:
            ordered = as_of - timedelta(days=int(rng.integers(2, max(3, lead - 1))))
            qty = max(moq, int(math.ceil(max(recent_rate, 1) * 30 / moq) * moq))
            po_rows.append({"business_id": business_id, "product_id": product.id,
                                "supplier_id": supplier.id, "quantity": qty,
                            "unit_cost": cost, "status": POStatus.ORDERED, "created_date": ordered,
                            "ordered_date": ordered, "expected_date": ordered + timedelta(days=lead),
                            "received_date": None})

    # A draft awaiting approval.
    po_rows.append({"business_id": business_id, "product_id": products[2].id,
                    "supplier_id": products[2].supplier_id, "quantity": 120,
                    "unit_cost": products[2].unit_cost, "status": POStatus.DRAFT, "created_date": as_of,
                    "ordered_date": None, "expected_date": None, "received_date": None,
                    "notes": "Pre-holiday top-up, pending budget approval"})

    for row in po_rows:
        row.setdefault("notes", None)
    db.execute(insert(Sale), sale_rows)
    db.execute(insert(PurchaseOrder), po_rows)
    db.commit()
    return {"suppliers": len(suppliers), "products": len(products), "sales": len(sale_rows),
            "purchase_orders": len(po_rows)}

