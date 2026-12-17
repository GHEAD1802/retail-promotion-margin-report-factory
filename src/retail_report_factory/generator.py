"""Deterministic synthetic data generator.

SYNTHETIC DATA ONLY. Every product, store, customer, price and event in this
module is invented by a seeded random-number generator. Patterns such as
discount stacking, price mismatches and concentrated returns are *injected*
so the detection logic downstream has something to find; they are not
observations of any real retailer, and finding them again downstream is not
evidence about the real world.

Demand model (deliberately simple, documented so lift numbers can be read
honestly):
  * Each SKU has a base popularity weight.
  * While a promotion is active, the promoted SKU's weight is multiplied by
    ``1 + 6 * discount_pct`` (a 25% discount roughly triples its weight).
  * Non-promoted SKUs in the same subcategory (the "substitutes") have their
    weight multiplied by 0.55 during that promotion -- this is the injected
    cannibalization signal.
  * Weekends lift Snacks/Beverages/Bakery weights by 25% (a confounder the
    observational baseline method does not fully remove; see docs).

Pricing model:
  * ``expected_unit_price`` = base price after the promotion discount only.
    Policy assumption: loyalty/coupon discounts must NOT stack on a
    promotion. Injected stacking therefore shows up as charged < expected
    with a non-zero loyalty discount on a promoted line.
  * Injected price-file mismatches show up as charged != expected with no
    discount component that explains the gap.
  * A small pool of synthetic customers returns far more often, sometimes
    for a refund above the price paid (injected returns-leakage pattern).
"""
from __future__ import annotations

import bisect
import random
from dataclasses import dataclass
from datetime import date, timedelta

CATEGORIES: dict[str, list[str]] = {
    "Pantry": ["Pasta & Grains", "Canned Goods", "Sauces"],
    "Dairy & Eggs": ["Milk", "Cheese", "Yogurt"],
    "Beverages": ["Coffee & Tea", "Juice", "Soft Drinks"],
    "Snacks": ["Chips", "Nuts & Bars", "Cookies"],
    "Frozen": ["Frozen Meals", "Ice Cream", "Frozen Veg"],
    "Household": ["Cleaning", "Paper Goods", "Laundry"],
    "Personal Care": ["Hair Care", "Skin Care", "Oral Care"],
    "Bakery": ["Bread", "Pastries", "Cakes"],
}
REGIONS = ["North", "South", "East", "West"]
BRANDS = ["Brand A", "Brand B", "Brand C", "Store Brand", "Brand D"]
WEEKEND_CATEGORIES = {"Snacks", "Beverages", "Bakery"}


@dataclass(frozen=True)
class GeneratorConfig:
    seed: int = 42
    days: int = 90
    stores: int = 12
    products: int = 120
    baskets_per_store_day: int = 28
    start_date: date = date(2025, 1, 6)  # a Monday
    customers: int = 800

    @property
    def end_date(self) -> date:
        return self.start_date + timedelta(days=self.days - 1)


def _money(x: float) -> float:
    return round(x + 1e-9, 2)


def generate_all(config: GeneratorConfig | None = None) -> dict[str, list[dict]]:
    """Return all synthetic source datasets as lists of plain dicts."""
    cfg = config or GeneratorConfig()
    rng = random.Random(cfg.seed)
    cat_names = list(CATEGORIES)

    # ---- dimensions -------------------------------------------------------
    products: list[dict] = []
    for i in range(cfg.products):
        category = cat_names[i % len(cat_names)]
        subcategory = CATEGORIES[category][(i // len(cat_names)) % 3]
        base_price = _money(rng.uniform(1.49, 24.99))
        margin_rate = rng.uniform(0.18, 0.45)
        products.append({
            "sku": f"SKU-{i + 1:04d}",
            "product_name": f"Synthetic {subcategory} Item {i + 1}",
            "category": category,
            "subcategory": subcategory,
            "brand": BRANDS[i % len(BRANDS)],
            "base_price": base_price,
            "unit_cost": _money(base_price * (1 - margin_rate)),
            "popularity": round(rng.uniform(0.3, 3.0), 4),
        })

    stores: list[dict] = []
    for i in range(cfg.stores):
        stores.append({
            "store_id": f"STORE-{i + 1:02d}",
            "store_name": f"Synthetic Store {i + 1}",
            "region": REGIONS[i % len(REGIONS)],
            "format": "Supercentre" if i % 3 == 0 else "Neighbourhood",
        })

    # SCD2 source versions: a slice of products gets a mid-period price change
    # and two stores change format, so the silver layer has real history to
    # model instead of a single snapshot.
    mid = cfg.start_date + timedelta(days=cfg.days // 2)
    product_versions: list[dict] = []
    for idx, p in enumerate(products):
        product_versions.append({**p, "effective_from": cfg.start_date.isoformat()})
        if idx % 6 == 0:  # every 6th SKU reprices mid-period
            new_price = _money(p["base_price"] * rng.choice([0.94, 1.05, 1.08]))
            product_versions.append({
                **p, "base_price": new_price,
                "effective_from": mid.isoformat(),
            })
    store_versions: list[dict] = []
    for idx, s in enumerate(stores):
        store_versions.append({**s, "effective_from": cfg.start_date.isoformat()})
        if idx in (1, 5):
            store_versions.append({
                **s, "format": "Supercentre",
                "effective_from": mid.isoformat(),
            })

    # ---- promotions --------------------------------------------------------
    promo_count = max(6, min(60, cfg.products // 2))
    promo_skus = rng.sample(products, k=min(promo_count, len(products)))
    promotions: list[dict] = []
    for i, p in enumerate(promo_skus):
        duration = rng.choice([7, 10, 14])
        latest_start = max(15, cfg.days - duration - 3)
        start_offset = rng.randint(15, latest_start)
        start = cfg.start_date + timedelta(days=start_offset)
        promotions.append({
            "promo_id": f"PROMO-{i + 1:03d}",
            "sku": p["sku"],
            "category": p["category"],
            "subcategory": p["subcategory"],
            "start_date": start.isoformat(),
            "end_date": (start + timedelta(days=duration - 1)).isoformat(),
            "discount_pct": rng.choice([0.10, 0.15, 0.20, 0.25, 0.30, 0.40]),
            "promo_type": rng.choice(["Price Cut", "Feature", "Display + Price Cut"]),
            "vendor_funding_pct": rng.choice([0.0, 0.25, 0.5, 0.75]),
        })
    promo_by_sku = {p["promo_id"]: p for p in promotions}
    product_by_sku = {p["sku"]: p for p in products}

    def active_promos(on: date) -> list[dict]:
        iso = on.isoformat()
        return [p for p in promotions if p["start_date"] <= iso <= p["end_date"]]

    # ---- basket lines ------------------------------------------------------
    abuse_customers = {f"CUST-{i:04d}" for i in rng.sample(range(1, cfg.customers + 1), k=12)}
    basket_lines: list[dict] = []
    line_seq = 0
    txn_seq = 0
    for day_offset in range(cfg.days):
        on = cfg.start_date + timedelta(days=day_offset)
        active = active_promos(on)
        active_by_sku = {p["sku"]: p for p in active}
        cannibalized_subcats = {(p["category"], p["subcategory"]) for p in active}
        weekend = on.weekday() >= 5

        weights: list[float] = []
        for p in products:
            w = p["popularity"]
            promo = active_by_sku.get(p["sku"])
            if promo:
                w *= 1 + 6 * promo["discount_pct"]
            elif (p["category"], p["subcategory"]) in cannibalized_subcats:
                w *= 0.55  # injected cannibalization of substitutes
            if weekend and p["category"] in WEEKEND_CATEGORIES:
                w *= 1.25
            weights.append(w)
        cumulative: list[float] = []
        total = 0.0
        for w in weights:
            total += w
            cumulative.append(total)

        for store in stores:
            baskets_today = max(1, int(rng.gauss(cfg.baskets_per_store_day,
                                                 cfg.baskets_per_store_day * 0.15)))
            for _ in range(baskets_today):
                txn_seq += 1
                customer = f"CUST-{rng.randint(1, cfg.customers):04d}"
                n_lines = rng.choices([1, 2, 3, 4, 5], weights=[25, 35, 22, 12, 6])[0]
                seen: set[str] = set()
                for _line in range(n_lines):
                    pick = bisect.bisect_left(cumulative, rng.random() * total)
                    product = products[min(pick, len(products) - 1)]
                    if product["sku"] in seen:
                        continue
                    seen.add(product["sku"])
                    line_seq += 1
                    promo = active_by_sku.get(product["sku"])
                    discount = promo["discount_pct"] if promo else 0.0
                    expected = _money(product["base_price"] * (1 - discount))
                    loyalty_pct = 0.0
                    charged = expected
                    if promo and rng.random() < 0.04:
                        # Injected discount stacking (policy: must not stack).
                        loyalty_pct = rng.choice([0.10, 0.15, 0.20])
                        charged = _money(expected * (1 - loyalty_pct))
                    elif rng.random() < 0.012:
                        # Injected price-file mismatch, unexplained by discounts.
                        charged = _money(expected * rng.choice([0.82, 0.88, 0.93, 1.07]))
                    elif not promo and rng.random() < 0.05:
                        # Legitimate loyalty discount on a non-promoted line.
                        loyalty_pct = rng.choice([0.05, 0.10])
                        charged = _money(expected * (1 - loyalty_pct))
                    qty = rng.choices([1, 2, 3, 4],
                                      weights=[55, 28, 11, 6] if promo else [70, 20, 7, 3])[0]
                    basket_lines.append({
                        "line_id": f"LINE-{line_seq:07d}",
                        "transaction_id": f"TXN-{txn_seq:06d}",
                        "sale_date": on.isoformat(),
                        "store_id": store["store_id"],
                        "sku": product["sku"],
                        "customer_id": customer,
                        "quantity": qty,
                        "base_unit_price": product["base_price"],
                        "expected_unit_price": expected,
                        "charged_unit_price": charged,
                        "unit_cost": product["unit_cost"],
                        "promo_id": promo["promo_id"] if promo else "",
                        "promo_discount_pct": discount,
                        "loyalty_discount_pct": loyalty_pct,
                        "channel": rng.choices(["In-store", "Online pickup"], weights=[88, 12])[0],
                    })

    # ---- returns -----------------------------------------------------------
    returns: list[dict] = []
    ret_seq = 0
    for line in basket_lines:
        is_abuse = line["customer_id"] in abuse_customers
        p_return = 0.22 if is_abuse else 0.018
        if rng.random() >= p_return:
            continue
        ret_seq += 1
        sale = date.fromisoformat(line["sale_date"])
        return_date = min(cfg.end_date, sale + timedelta(days=rng.randint(1, 21)))
        refund_unit = line["charged_unit_price"]
        if is_abuse and rng.random() < 0.35:
            # Injected: refund above price paid (e.g. refunded at base price).
            refund_unit = _money(max(line["base_unit_price"], refund_unit * 1.15))
        returns.append({
            "return_id": f"RET-{ret_seq:06d}",
            "line_id": line["line_id"],
            "transaction_id": line["transaction_id"],
            "return_date": return_date.isoformat(),
            "store_id": line["store_id"],
            "sku": line["sku"],
            "customer_id": line["customer_id"],
            "quantity_returned": 1,
            "refund_unit_price": refund_unit,
            "charged_unit_price": line["charged_unit_price"],
            "promo_id": line["promo_id"],
            "reason": rng.choice(["Changed mind", "Damaged", "Wrong item", "Quality"]),
            "condition": rng.choices(["Resalable", "Damaged", "Opened"], weights=[60, 20, 20])[0],
        })

    # ---- inventory snapshots (every 3 days) --------------------------------
    inventory: list[dict] = []
    for day_offset in range(0, cfg.days, 3):
        on = cfg.start_date + timedelta(days=day_offset)
        active_skus = {p["sku"] for p in active_promos(on)}
        for store in stores:
            for p in products:
                base_stock = 3 + p["popularity"] * 7
                if p["sku"] in active_skus:
                    base_stock *= rng.uniform(0.05, 0.45)  # promo depletion
                on_hand = max(0, int(rng.gauss(base_stock, base_stock * 0.35)))
                inventory.append({
                    "snapshot_date": on.isoformat(),
                    "store_id": store["store_id"],
                    "sku": p["sku"],
                    "on_hand_units": on_hand,
                    "reorder_point": int(6 + p["popularity"] * 6),
                    "lead_time_days": rng.choice([2, 3, 4, 5]),
                })

    # ---- competitor prices (weekly, 3 synthetic competitors) ---------------
    competitor_prices: list[dict] = []
    for day_offset in range(0, cfg.days, 7):
        on = cfg.start_date + timedelta(days=day_offset)
        for comp in ("Competitor A", "Competitor B", "Competitor C"):
            for p in products:
                competitor_prices.append({
                    "price_date": on.isoformat(),
                    "competitor": comp,
                    "sku": p["sku"],
                    "competitor_unit_price": _money(p["base_price"] * rng.uniform(0.88, 1.12)),
                })

    # A few deliberately malformed / drifted raw records are NOT injected here;
    # schema-drift handling is exercised in contracts.py and its tests so the
    # generated source data stays clean and counts stay exact.
    _ = promo_by_sku, product_by_sku  # lookups kept for readability of intent
    return {
        "products": products,
        "stores": stores,
        "product_versions": product_versions,
        "store_versions": store_versions,
        "promotions": promotions,
        "basket_lines": basket_lines,
        "returns": returns,
        "inventory_snapshots": inventory,
        "competitor_prices": competitor_prices,
    }


def dataset_counts(datasets: dict[str, list[dict]]) -> dict[str, int]:
    return {name: len(rows) for name, rows in datasets.items()}
