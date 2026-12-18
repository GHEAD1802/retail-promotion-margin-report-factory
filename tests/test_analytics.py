import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from retail_report_factory.analytics import (
    cannibalization_ratio, confidence_label, leakage_rate, lift_pct,
    stockout_risk)


class TestScoringFunctions(unittest.TestCase):
    def test_lift_pct(self):
        self.assertEqual(lift_pct(10.0, 15.0), 50.0)
        self.assertEqual(lift_pct(10.0, 5.0), -50.0)
        self.assertIsNone(lift_pct(0.0, 5.0))

    def test_cannibalization_ratio(self):
        # Gain 10/day, substitutes lose 6/day -> 60% cannibalized.
        self.assertEqual(cannibalization_ratio(10.0, -6.0), 0.6)
        # Substitutes also grew -> no cannibalization.
        self.assertEqual(cannibalization_ratio(10.0, 2.0), 0.0)
        # No promoted gain -> ratio meaningless, reported as 0.
        self.assertEqual(cannibalization_ratio(0.0, -6.0), 0.0)
        self.assertEqual(cannibalization_ratio(-3.0, -6.0), 0.0)
        # Substitutes lost more than the gain -> ratio above 1.
        self.assertGreater(cannibalization_ratio(5.0, -8.0), 1.0)

    def test_leakage_rate(self):
        self.assertAlmostEqual(leakage_rate(50.0, 10000.0), 0.005)
        self.assertEqual(leakage_rate(50.0, 0.0), 0.0)

    def test_stockout_risk_levels(self):
        self.assertEqual(stockout_risk(0.0, 3)[0], "CRITICAL")
        self.assertEqual(stockout_risk(1.0, 4)[0], "CRITICAL")   # cover << lead
        self.assertEqual(stockout_risk(3.0, 4)[0], "HIGH")       # cover < lead
        self.assertEqual(stockout_risk(6.0, 4)[0], "MEDIUM")
        self.assertEqual(stockout_risk(30.0, 4)[0], "LOW")
        # Score decreases as cover grows.
        self.assertGreater(stockout_risk(1.0, 4)[1], stockout_risk(10.0, 4)[1])

    def test_confidence_never_claims_causal_strength(self):
        self.assertEqual(confidence_label(1000, 14, True),
                         "Medium-High (observational)")
        self.assertEqual(confidence_label(1000, 14, False), "Low")  # DQ failed
        self.assertEqual(confidence_label(10, 14, True), "Low")     # thin evidence
        self.assertEqual(confidence_label(150, 14, True),
                         "Medium (observational)")


if __name__ == "__main__":
    unittest.main()
