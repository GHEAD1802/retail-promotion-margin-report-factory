import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from retail_report_factory.generator import GeneratorConfig, generate_all

SMALL = GeneratorConfig(seed=7, days=35, stores=4, products=32,
                        baskets_per_store_day=12)


class TestGenerator(unittest.TestCase):
    def test_deterministic_for_same_seed(self):
        a, b = generate_all(SMALL), generate_all(SMALL)
        self.assertEqual(a["basket_lines"], b["basket_lines"])
        self.assertEqual(a["promotions"], b["promotions"])
        self.assertEqual(a["returns"], b["returns"])

    def test_different_seed_differs(self):
        a = generate_all(SMALL)
        b = generate_all(GeneratorConfig(seed=8, days=35, stores=4, products=32,
                                         baskets_per_store_day=12))
        self.assertNotEqual(a["basket_lines"][:20], b["basket_lines"][:20])

    def test_scale_and_shapes(self):
        d = generate_all(SMALL)
        self.assertEqual(len(d["products"]), 32)
        self.assertEqual(len(d["stores"]), 4)
        self.assertGreater(len(d["basket_lines"]), 1000)
        self.assertGreater(len(d["inventory_snapshots"]), 0)
        self.assertGreater(len(d["competitor_prices"]), 0)
        line = d["basket_lines"][0]
        for field in ("line_id", "sale_date", "store_id", "sku", "quantity",
                      "expected_unit_price", "charged_unit_price"):
            self.assertIn(field, line)
        # Line IDs unique.
        ids = [r["line_id"] for r in d["basket_lines"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_promoted_lines_priced_at_discount(self):
        d = generate_all(SMALL)
        promo_lines = [r for r in d["basket_lines"] if r["promo_id"]]
        self.assertTrue(promo_lines)
        for r in promo_lines:
            self.assertAlmostEqual(
                r["expected_unit_price"],
                r["base_unit_price"] * (1 - r["promo_discount_pct"]),
                delta=0.011)  # cent-level rounding tolerance

    def test_returns_reference_real_lines(self):
        d = generate_all(SMALL)
        line_ids = {r["line_id"] for r in d["basket_lines"]}
        self.assertTrue(all(r["line_id"] in line_ids for r in d["returns"]))


if __name__ == "__main__":
    unittest.main()
