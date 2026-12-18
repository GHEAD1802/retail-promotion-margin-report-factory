"""OPTIONAL Kafka streaming sketch — REFERENCE ONLY, NOT EXECUTED.

The runnable pipeline is batch (SQLite). This sketch shows the event shape
that would let price-mismatch leakage be detected near-real-time instead of
weekly: POS basket lines land on a topic keyed by store, a stream processor
joins each line against the promotion price file (compacted topic) and
emits an alert when charged < policy-expected. No Kafka dependency exists
in this repo and nothing here runs.

Event (JSON) on topic `pos.basket_lines.v2`:
{
  "line_id": "LINE-0000001", "transaction_id": "TXN-000001",
  "sale_date": "2025-01-10", "store_id": "STORE-01", "sku": "SKU-0001",
  "quantity": 2, "expected_unit_price": 8.00, "charged_unit_price": 6.80,
  "promo_id": "PROMO-001", "loyalty_discount_pct": 0.15
}
Alert rule (same policy assumption as the batch detector):
  promo_id != "" and loyalty_discount_pct > 0  -> discount_stacking
  charged < policy_expected - 0.01             -> price_mismatch
Schema evolution would use the same alias/drift policy as contracts.py,
enforced by a schema registry in a real deployment.
"""
