import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from retail_report_factory.contracts import normalize_record, validate_batch

VALID_LINE = {
    "line_id": "LINE-1", "transaction_id": "TXN-1", "sale_date": "2025-01-10",
    "store_id": "STORE-01", "sku": "SKU-0001", "customer_id": "CUST-0001",
    "quantity": 2, "base_unit_price": 10.0, "expected_unit_price": 8.0,
    "charged_unit_price": 8.0, "unit_cost": 6.0,
}


class TestContracts(unittest.TestCase):
    def test_valid_record_accepted_with_defaults(self):
        clean, drift, reason = normalize_record("basket_lines", dict(VALID_LINE))
        self.assertIsNone(reason)
        self.assertEqual(clean["promo_id"], "")       # optional defaulted
        self.assertEqual(clean["channel"], "In-store")
        self.assertTrue(any("optional_defaulted" in d for d in drift))

    def test_renamed_fields_from_old_schema_are_normalised(self):
        v1 = dict(VALID_LINE)
        v1["price_paid"] = v1.pop("charged_unit_price")
        v1["quantity_sold"] = v1.pop("quantity")
        v1["product_id"] = v1.pop("sku")
        clean, drift, reason = normalize_record("basket_lines", v1)
        self.assertIsNone(reason)
        self.assertEqual(clean["charged_unit_price"], 8.0)
        self.assertEqual(clean["quantity"], 2)
        self.assertEqual(clean["sku"], "SKU-0001")
        self.assertTrue(any("renamed_field" in d for d in drift))

    def test_unknown_extra_field_dropped_and_logged(self):
        rec = dict(VALID_LINE, mystery_column="x")
        clean, drift, reason = normalize_record("basket_lines", rec)
        self.assertIsNone(reason)
        self.assertNotIn("mystery_column", clean)
        self.assertIn("unknown_field_dropped:mystery_column", drift)

    def test_missing_required_field_quarantined(self):
        rec = dict(VALID_LINE)
        del rec["sku"]
        clean, _, reason = normalize_record("basket_lines", rec)
        self.assertIsNone(clean)
        self.assertEqual(reason, "missing_required:sku")

    def test_out_of_range_and_type_errors_quarantined(self):
        bad_qty = dict(VALID_LINE, quantity=0)
        clean, _, reason = normalize_record("basket_lines", bad_qty)
        self.assertIsNone(clean)
        self.assertTrue(reason.startswith("out_of_range:quantity"))
        bad_type = dict(VALID_LINE, charged_unit_price="not-a-price")
        clean, _, reason = normalize_record("basket_lines", bad_type)
        self.assertIsNone(clean)
        self.assertTrue(reason.startswith("type_error:charged_unit_price"))

    def test_batch_counts_accepted_quarantined_drift(self):
        rows = [dict(VALID_LINE), dict(VALID_LINE, line_id="LINE-2", quantity=-1),
                dict(VALID_LINE, line_id="LINE-3", extra=1)]
        result = validate_batch("basket_lines", rows)
        self.assertEqual(len(result["accepted"]), 2)
        self.assertEqual(len(result["quarantined"]), 1)
        self.assertIn("unknown_field_dropped:extra", result["drift_counts"])


if __name__ == "__main__":
    unittest.main()
