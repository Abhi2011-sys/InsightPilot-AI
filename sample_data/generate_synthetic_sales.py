"""Generate the reproducible synthetic Indian skincare sales example.

Run with: python sample_data/generate_synthetic_sales.py
The CSV contains fictional customers and transactions only.
"""

import csv
from datetime import date, timedelta
from pathlib import Path
import random


SEED = 20261213
ROW_COUNT = 5_000
OUTPUT = Path(__file__).with_name("synthetic_indian_skincare_sales.csv")
PRODUCTS = {
    "Sunscreen": [("Daily Shield SPF 50", 649, 210), ("Matte Sun Gel SPF 40", 579, 185),
                  ("Tinted Mineral Sunscreen", 799, 286), ("Kids Sun Lotion SPF 30", 525, 170)],
    "Serum": [("Vitamin C Brightening Serum", 899, 305), ("Hyaluronic Hydration Serum", 749, 248),
              ("Niacinamide 10% Serum", 699, 225), ("Retinol Night Repair Serum", 999, 352)],
    "Moisturizer": [("Barrier Repair Cream", 749, 251), ("Oil Free Gel Moisturizer", 599, 193),
                    ("Ceramide Daily Lotion", 679, 228), ("Overnight Recovery Cream", 849, 292)],
    "Facewash": [("Gentle Hydrating Cleanser", 399, 126), ("Salicylic Clear Facewash", 449, 145),
                 ("Vitamin C Foaming Cleanser", 429, 139), ("Neem Purifying Facewash", 349, 108)],
    "Toner": [("Rosewater Calming Toner", 399, 119), ("PHA Gentle Exfoliating Toner", 649, 211),
              ("Green Tea Balancing Toner", 499, 163), ("Hydrating Essence Toner", 599, 194)],
}
REGIONS = ["Maharashtra", "Delhi", "Karnataka", "Tamil Nadu", "Telangana", "Gujarat",
           "West Bengal", "Rajasthan", "Uttar Pradesh", "Kerala", "Punjab", "Madhya Pradesh"]
CHANNELS = ["Shopify Store", "Amazon India", "Flipkart", "Instagram Shop", "Myntra", "Retail Partner"]
HEADERS = ["Order ID", "Order Date", "Product Name", "Product Category", "Quantity",
           "Unit Price", "Revenue", "Unit Cost", "Discount", "Customer ID", "Region", "Sales Channel", "Data Label"]


def build_rows() -> list[list[str]]:
    rng = random.Random(SEED)
    start = date(2024, 1, 1)
    end = date(2025, 12, 31)
    day_span = (end - start).days
    rows: list[list[str]] = []
    order_number = 100_001
    while len(rows) < ROW_COUNT:
        order_date = start + timedelta(days=rng.randrange(day_span + 1))
        region = rng.choice(REGIONS)
        customer_id = f"SYN-CUST-{rng.randint(1, 1850):05d}"
        channel = rng.choices(CHANNELS, weights=[40, 22, 15, 9, 8, 6], k=1)[0]
        line_count = min(rng.choices([1, 2, 3], weights=[60, 32, 8], k=1)[0], ROW_COUNT - len(rows))
        products_used: set[str] = set()
        for _ in range(line_count):
            available = [(category, item) for category, products in PRODUCTS.items()
                         for item in products if item[0] not in products_used]
            category, (product_name, list_price, unit_cost) = rng.choice(available)
            products_used.add(product_name)
            quantity = rng.choices([1, 2, 3, 4, 5], weights=[49, 28, 13, 7, 3], k=1)[0]
            discount_rate = rng.choices([0, 0.05, 0.10, 0.15, 0.20], weights=[48, 20, 18, 10, 4], k=1)[0]
            discount = round(list_price * quantity * discount_rate, 2)
            rows.append([
                f"SYN-{order_number}", order_date.isoformat(), product_name, category,
                str(quantity), f"{list_price:.2f}", f"{list_price * quantity - discount:.2f}",
                f"{unit_cost:.2f}", f"{discount:.2f}",
                customer_id, region, channel,
                "SYNTHETIC SAMPLE - FICTIONAL DATA - NOT REAL SALES OR CUSTOMERS",
            ])
        order_number += 1
    return rows


if __name__ == "__main__":
    with OUTPUT.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(HEADERS)
        writer.writerows(build_rows())
    print(f"Wrote {ROW_COUNT:,} synthetic rows to {OUTPUT}")
