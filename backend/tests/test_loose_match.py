import unittest

from castfit.loose_match import evaluate, measured_dimensions, standard_distances

COHORT_L = [
    {"code": "E-12", "span_mm": 52, "depth_mm": 39, "crown_mm": 18, "heel_mm": 14},
    {"code": "E-13", "span_mm": 48, "depth_mm": 42, "crown_mm": 17, "heel_mm": 15},
    {"code": "E-14", "span_mm": 53, "depth_mm": 41, "crown_mm": 21, "heel_mm": 13},
    {"code": "E-15", "span_mm": 49, "depth_mm": 44, "crown_mm": 19, "heel_mm": 16},
    {"code": "E-16", "span_mm": 51, "depth_mm": 38, "crown_mm": 17, "heel_mm": 11},
]


def find_row(code, **dims):
    defaults = {"span_mm": None, "depth_mm": None, "crown_mm": None, "heel_mm": None}
    defaults.update(dims)
    return {"code": code, **defaults}


class LooseMatchTests(unittest.TestCase):
    def test_three_dimensions_participate_only_on_shared_axes(self):
        find = find_row("L-1", span_mm=52.2, depth_mm=39.1, crown_mm=18.0)
        self.assertEqual(measured_dimensions(find),
                         ["span_mm", "depth_mm", "crown_mm"])
        scored, reason = standard_distances(find, COHORT_L)
        self.assertIsNone(reason)
        self.assertEqual(scored[0]["cast"], "E-12")

    def test_close_and_clear_lead_auto_claims(self):
        find = find_row("L-1", span_mm=52.2, depth_mm=39.1, crown_mm=18.0, heel_mm=14.1)
        _, decision = evaluate(find, COHORT_L, set())
        self.assertTrue(decision["eligible"])
        self.assertEqual(decision["nearest_cast"], "E-12")
        self.assertLessEqual(decision["nearest_distance"], decision["limit"])
        self.assertGreaterEqual(decision["lead_gap"], decision["margin_threshold"])

    def test_distance_over_limit_goes_pending(self):
        find = find_row("L-1", span_mm=70, depth_mm=60, crown_mm=40, heel_mm=35)
        _, decision = evaluate(find, COHORT_L, set())
        self.assertFalse(decision["eligible"])
        self.assertIn("上限", decision["reason"])

    def test_collision_even_when_metrics_pass(self):
        find = find_row("L-1", span_mm=52.2, depth_mm=39.1, crown_mm=18.0, heel_mm=14.1)
        _, decision = evaluate(find, COHORT_L, {"E-12"})
        self.assertFalse(decision["eligible"])
        self.assertIn("核认", decision["reason"])

    def test_tiny_lead_gap_blocks_auto_claim(self):
        # 落在 E-12 与 E-16 之间，最近距离合格但领先分差过小
        find = find_row("L-1", span_mm=51.5, depth_mm=38.5, crown_mm=17.5, heel_mm=12.5)
        _, decision = evaluate(find, COHORT_L, set())
        self.assertFalse(decision["eligible"])
        self.assertIn("门槛", decision["reason"])

    def test_short_cohort_rejected(self):
        find = find_row("L-1", span_mm=52, depth_mm=39, crown_mm=18)
        _, decision = evaluate(find, COHORT_L[:1], set())
        self.assertFalse(decision["eligible"])
        self.assertIn("基准", decision["reason"])

    def test_zero_variance_rejected(self):
        flat = [{"code": c, "span_mm": 50, "depth_mm": 40, "crown_mm": 18, "heel_mm": 14}
                for c in ("E-1", "E-2", "E-3")]
        find = find_row("L-1", span_mm=50, depth_mm=40, crown_mm=18)
        _, decision = evaluate(find, flat, set())
        self.assertFalse(decision["eligible"])
        self.assertIn("离散度", decision["reason"])


if __name__ == "__main__":
    unittest.main()
