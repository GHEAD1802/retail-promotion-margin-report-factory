"""Data contracts and schema-drift handling.

Each source has an explicit contract: required fields, optional fields with
defaults, expected types, and known aliases from older schema versions.

Drift policy (documented, enforced here, tested in tests/test_contracts.py):
  * Renamed field arriving under a known alias  -> accepted, drift event logged.
  * Unknown extra field                         -> accepted, drift event logged,
                                                   field dropped (never silently
                                                   propagated downstream).
  * Missing optional field                      -> default applied, drift logged.
  * Missing required field / un-coercible type  -> record quarantined with a
                                                   reason; the batch continues.
  * Value outside a contract range (e.g. negative price) -> quarantined.

Nothing is silently dropped: every rejection lands in the quarantine table
with its raw payload, and every accepted-but-drifted record is counted.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Contract:
    required: dict[str, type]
    optional: dict[str, tuple[type, object]] = field(default_factory=dict)
    aliases: dict[str, str] = field(default_factory=dict)  # old name -> current
    ranges: dict[str, tuple[float, float]] = field(default_factory=dict)


CONTRACTS: dict[str, Contract] = {
    "products": Contract(
        required={"sku": str, "product_name": str, "category": str,
                  "subcategory": str, "brand": str, "base_price": float,
                  "unit_cost": float},
        optional={"popularity": (float, 1.0)},
        aliases={"product_id": "sku", "price": "base_price"},
        ranges={"base_price": (0.01, 10000), "unit_cost": (0.0, 10000)},
    ),
    "stores": Contract(
        required={"store_id": str, "store_name": str, "region": str, "format": str},
        aliases={"store": "store_id"},
    ),
    "product_versions": Contract(
        required={"sku": str, "product_name": str, "category": str,
                  "subcategory": str, "brand": str, "base_price": float,
                  "unit_cost": float, "effective_from": str},
        optional={"popularity": (float, 1.0)},
        aliases={"product_id": "sku"},
        ranges={"base_price": (0.01, 10000)},
    ),
    "store_versions": Contract(
        required={"store_id": str, "store_name": str, "region": str,
                  "format": str, "effective_from": str},
        aliases={"store": "store_id"},
    ),
    "promotions": Contract(
        required={"promo_id": str, "sku": str, "category": str, "subcategory": str,
                  "start_date": str, "end_date": str, "discount_pct": float,
                  "promo_type": str, "vendor_funding_pct": float},
        aliases={"product_id": "sku", "discount": "discount_pct"},
        ranges={"discount_pct": (0.0, 0.9), "vendor_funding_pct": (0.0, 1.0)},
    ),
    "basket_lines": Contract(
        required={"line_id": str, "transaction_id": str, "sale_date": str,
                  "store_id": str, "sku": str, "customer_id": str,
                  "quantity": int, "base_unit_price": float,
                  "expected_unit_price": float, "charged_unit_price": float,
                  "unit_cost": float},
        optional={"promo_id": (str, ""), "promo_discount_pct": (float, 0.0),
                  "loyalty_discount_pct": (float, 0.0), "channel": (str, "In-store")},
        # v1 POS extract used these names; v2 renamed them.
        aliases={"quantity_sold": "quantity", "price_paid": "charged_unit_price",
                 "unit_price": "charged_unit_price", "product_id": "sku",
                 "store": "store_id"},
        ranges={"quantity": (1, 1000), "charged_unit_price": (0.0, 10000),
                "expected_unit_price": (0.0, 10000)},
    ),
    "returns": Contract(
        required={"return_id": str, "line_id": str, "transaction_id": str,
                  "return_date": str, "store_id": str, "sku": str,
                  "customer_id": str, "quantity_returned": int,
                  "refund_unit_price": float, "charged_unit_price": float},
        optional={"promo_id": (str, ""), "reason": (str, "Unknown"),
                  "condition": (str, "Unknown")},
        aliases={"product_id": "sku", "refund_price": "refund_unit_price"},
        ranges={"quantity_returned": (1, 1000), "refund_unit_price": (0.0, 10000)},
    ),
    "inventory_snapshots": Contract(
        required={"snapshot_date": str, "store_id": str, "sku": str,
                  "on_hand_units": int, "reorder_point": int, "lead_time_days": int},
        aliases={"product_id": "sku", "on_hand": "on_hand_units"},
        ranges={"on_hand_units": (0, 100000), "lead_time_days": (0, 60)},
    ),
    "competitor_prices": Contract(
        required={"price_date": str, "competitor": str, "sku": str,
                  "competitor_unit_price": float},
        aliases={"product_id": "sku", "price": "competitor_unit_price"},
        ranges={"competitor_unit_price": (0.01, 10000)},
    ),
}


def _coerce(value, typ):
    if typ is str:
        return str(value)
    if typ is int:
        return int(float(value)) if isinstance(value, str) else int(value)
    if typ is float:
        return float(value)
    return value


def normalize_record(source: str, raw: dict) -> tuple[dict | None, list[str], str | None]:
    """Apply the contract for ``source`` to one raw record.

    Returns ``(clean_record_or_None, drift_events, quarantine_reason_or_None)``.
    """
    contract = CONTRACTS[source]
    drift: list[str] = []
    record = dict(raw)

    for old, new in contract.aliases.items():
        if old in record and new not in record:
            record[new] = record.pop(old)
            drift.append(f"renamed_field:{old}->{new}")
        elif old in record:
            record.pop(old)
            drift.append(f"duplicate_alias_dropped:{old}")

    known = set(contract.required) | set(contract.optional)
    for extra in sorted(set(record) - known):
        drift.append(f"unknown_field_dropped:{extra}")
        record.pop(extra)

    clean: dict = {}
    for name, typ in contract.required.items():
        if name not in record or record[name] in (None, ""):
            return None, drift, f"missing_required:{name}"
        try:
            clean[name] = _coerce(record[name], typ)
        except (TypeError, ValueError):
            return None, drift, f"type_error:{name}={record[name]!r}"
    for name, (typ, default) in contract.optional.items():
        if name not in record or record[name] is None:
            clean[name] = default
            drift.append(f"optional_defaulted:{name}")
        else:
            try:
                clean[name] = _coerce(record[name], typ)
            except (TypeError, ValueError):
                return None, drift, f"type_error:{name}={record[name]!r}"

    for name, (lo, hi) in contract.ranges.items():
        if name in clean and not (lo <= clean[name] <= hi):
            return None, drift, f"out_of_range:{name}={clean[name]} not in [{lo},{hi}]"
    return clean, drift, None


def validate_batch(source: str, rows: list[dict]) -> dict:
    """Validate a batch; return accepted rows, quarantine entries, drift counts."""
    accepted: list[dict] = []
    quarantined: list[dict] = []
    drift_counts: dict[str, int] = {}
    for raw in rows:
        clean, drift, reason = normalize_record(source, raw)
        for event in drift:
            drift_counts[event] = drift_counts.get(event, 0) + 1
        if clean is None:
            quarantined.append({"source": source, "reason": reason, "raw": raw})
        else:
            accepted.append(clean)
    return {"accepted": accepted, "quarantined": quarantined,
            "drift_counts": drift_counts}
