import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from retail_report_factory.cli import run_pipeline
from retail_report_factory.generator import GeneratorConfig

SMALL = GeneratorConfig(seed=11, days=45, stores=4, products=40,
                        baskets_per_store_day=14)


class TestPipelineEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.summary = run_pipeline(Path(cls.tmp.name) / "out", SMALL)
        cls.db = sqlite3.connect(cls.summary["database"])
        cls.db.row_factory = sqlite3.Row

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.tmp.cleanup()

    def scalar(self, sql):
        return self.db.execute(sql).fetchone()[0]

    def test_medallion_layers_populated_and_consistent(self):
        bronze = self.scalar("SELECT COUNT(*) FROM bronze_basket_lines")
        silver = self.scalar("SELECT COUNT(*) FROM silver_basket_lines")
        gold = self.scalar("SELECT COUNT(*) FROM gold_fact_basket_line")
        self.assertGreater(bronze, 1000)
        self.assertEqual(silver, gold)
        self.assertEqual(bronze, silver)  # no quarantine/dupes in generated data

    def test_scd2_dimensions_have_history(self):
        # Every 6th product reprices mid-period -> more rows than SKUs,
        # exactly one current row per SKU, windows non-overlapping.
        total = self.scalar("SELECT COUNT(*) FROM dim_product_scd2")
        skus = self.scalar("SELECT COUNT(DISTINCT sku) FROM dim_product_scd2")
        current = self.scalar(
            "SELECT COUNT(*) FROM dim_product_scd2 WHERE is_current = 1")
        self.assertGreater(total, skus)
        self.assertEqual(current, skus)
        overlaps = self.scalar(
            "SELECT COUNT(*) FROM dim_product_scd2 a JOIN dim_product_scd2 b"
            " ON a.sku = b.sku AND a.product_sk < b.product_sk"
            " AND a.valid_from <= b.valid_to AND b.valid_from <= a.valid_to")
        self.assertEqual(overlaps, 0)

    def test_dq_gates_all_pass_and_recorded(self):
        results = self.summary["dq_results"]
        self.assertGreaterEqual(len(results), 10)
        self.assertTrue(all(r["status"] == "PASS" for r in results),
                        [r for r in results if r["status"] != "PASS"])
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM dq_results"),
                         len(results))

    def test_leakage_detected_by_type(self):
        by_type = self.summary["leakage_by_type"]
        self.assertGreater(by_type["discount_stacking"]["amount"], 0)
        self.assertGreater(by_type["price_mismatch_undercharge"]["amount"], 0)
        self.assertGreater(self.summary["kpis"]["leakage_total"], 0)
        # Overcharges tracked separately, not netted into leakage.
        self.assertGreaterEqual(self.summary["kpis"]["overcharge_total"], 0)
        # Leakage rate denominator is all expected sales, so rate stays small.
        self.assertLess(self.summary["kpis"]["leakage_rate_pct"], 5.0)

    def test_promo_performance_and_evidence_registry(self):
        promos = self.scalar("SELECT COUNT(*) FROM gold_promo_performance")
        self.assertGreater(promos, 0)
        # Injected demand shift: average lift is positive, substitutes fall.
        avg_lift, avg_sub = self.db.execute(
            "SELECT AVG(lift_pct), AVG(substitute_change_pct)"
            " FROM gold_promo_performance").fetchone()
        self.assertGreater(avg_lift, 0)
        self.assertLess(avg_sub, 0)
        evidence = self.scalar("SELECT COUNT(*) FROM evidence_registry")
        self.assertGreaterEqual(evidence, promos)  # one EV per promo + KPIs
        orphan = self.scalar(
            "SELECT COUNT(*) FROM gold_promo_performance p WHERE NOT EXISTS"
            " (SELECT 1 FROM evidence_registry e"
            "  WHERE e.evidence_id = p.evidence_id)")
        self.assertEqual(orphan, 0)

    def test_recommendations_carry_evidence_confidence_dq(self):
        recs = self.summary["recommendations"]
        self.assertGreaterEqual(len(recs), 3)
        known_evidence = {r[0] for r in self.db.execute(
            "SELECT evidence_id FROM evidence_registry")}
        for rec in recs:
            self.assertTrue(rec["evidence_ids"])
            for ev in rec["evidence_ids"]:
                self.assertIn(ev, known_evidence)
            self.assertTrue(rec["confidence"])
            self.assertIn("PASS", rec["dq_status"])

    def test_reports_contain_expected_sections(self):
        md = Path(self.summary["reports"]["markdown"]).read_text()
        html_text = Path(self.summary["reports"]["html"]).read_text()
        for section in ("SYNTHETIC DATA", "KPI summary", "Category KPIs",
                        "Promotion lift vs cannibalization",
                        "Top leaking promotions", "Returns pattern",
                        "Stockout risk", "Recommendations",
                        "Data quality gates",
                        "Method, assumptions and limitations",
                        "Lineage footer", "EV-LEAK-TOTAL",
                        "not causal"):
            self.assertIn(section, md, section)
            self.assertIn(section, html_text, section)
        # Every recommendation in the summary appears in the report.
        for rec in self.summary["recommendations"]:
            self.assertIn(rec["recommendation_id"], md)

    def test_lineage_edges_recorded(self):
        edges = self.scalar("SELECT COUNT(*) FROM lineage_edges")
        self.assertGreaterEqual(edges, 15)
        targets = {r[0] for r in self.db.execute(
            "SELECT target_object FROM lineage_edges")}
        for expected in ("silver_basket_lines", "gold_fact_basket_line",
                         "dim_product_scd2", "mart_category_kpi"):
            self.assertIn(expected, targets)

    def test_kpi_summary_json_written(self):
        path = Path(self.summary["reports"]["markdown"]).parent / "kpi_summary.json"
        data = json.loads(path.read_text())
        self.assertTrue(data["synthetic_data"])
        self.assertEqual(data["total_source_events"],
                         sum(data["source_counts"].values()))


if __name__ == "__main__":
    unittest.main()
