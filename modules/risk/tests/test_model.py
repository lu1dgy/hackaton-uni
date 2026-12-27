import unittest
from modules.risk.engine import analyze, load_settings
from modules.risk.model import classify
from datetime import datetime, timedelta, UTC


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.cfg = load_settings()
        self.cfg.update(ndci_level=0.1, ndci_increase=0.05, max_observation_age_hours=240)
        self.now = datetime(2026, 1, 30, tzinfo=UTC)

    def case(self, *values, age=1, gap=72):
        def stamp(hours):
            return (self.now - timedelta(hours=hours)).isoformat().replace("+00:00", "Z")
        request = dict(reservoir_id="new", lat=-25, lon=-40, horizon_hours=24, as_of=stamp(0))
        obs = [dict(observed_at=stamp(age+i*gap), metric="ndci", unit="1", value=v,
                    valid_pixels=25, total_pixels=25) for i, v in enumerate(values)]
        return analyze(request, {}, dict(mode="live", available_at=stamp(0), observations=obs),
                       settings=self.cfg)

    def test_exact_thresholds(self):
        risk, info = self.case(0.1, 0.05)
        self.assertEqual(risk["status"], "priority")
        self.assertTrue(info["review_needed"])

    def test_level_only(self):
        self.assertEqual(self.case(0.15, 0.16)[0]["status"], "watch")

    def test_growth_only(self):
        self.assertEqual(self.case(-0.02, -0.1)[0]["status"], "watch")

    def test_routine(self):
        risk, info = self.case(0.09, 0.041)
        self.assertEqual(risk["status"], "routine")
        self.assertFalse(info["review_needed"])

    def test_single(self):
        self.assertEqual(self.case(0.2)[0]["status"], "watch")
        self.assertIsNone(self.case(0.01)[1]["review_needed"])

    def test_old_baseline(self):
        self.assertEqual(self.case(0.0, -0.3, gap=505)[0]["status"], "unknown")

    def test_expiry(self):
        self.assertEqual(self.case(0.2, 0.0, age=239)[0]["valid_until"], "2026-01-30T01:00:00Z")
        self.assertEqual(self.case(0.2, 0.0, age=240)[0]["status"], "unknown")

    def test_out_of_bounds(self):
        self.assertEqual(self.case(1.1)[0]["status"], "unknown")

    def test_threshold_change(self):
        self.cfg["ndci_increase"] = 0.2
        self.assertEqual(self.case(0.06, 0.0)[0]["status"], "routine")

    def test_unknown_explains_limits(self):
        self.cfg.update(max_observation_age_hours=48, max_pair_gap_hours=96)
        for values, options, words in [
            ((0.2,), {"age": 48}, ("устарел", "моложе 48 ч")),
            ((0.0, 0.0), {"gap": 97}, ("97", "96 ч")),
            ((0.0,), {}, ("второй", "другую дату")),
            ((0.0, 0.0), {"gap": 1}, ("один день",)),
            ((1.1,), {}, ("NDCI", "от −1 до 1")),
        ]:
            with self.subTest(values=values, options=options):
                risk, _ = self.case(*values, **options)
                self.assertEqual(risk["status"], "unknown")
                for word in words:
                    self.assertIn(word, " ".join(risk["reasons"]))
