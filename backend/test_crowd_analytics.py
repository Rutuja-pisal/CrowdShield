import unittest
from crowd_analytics import CrowdAnalytics, VideoClock, validate_calibration


class AnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.engine = CrowdAnalytics(1000, 500, dict(width_m=10, depth_m=5))

    def test_clock(self):
        clock = VideoClock(10)
        self.assertEqual(clock.read(1200), 0)
        self.assertAlmostEqual(clock.read(1350), .15)
        self.assertAlmostEqual(clock.read(1350), .25)
        self.assertAlmostEqual(clock.read(float('nan')), .35)
        self.assertAlmostEqual(VideoClock(0).read(0), 0)

    def test_invalid_calibration(self):
        for c in ({}, dict(width_m=0, depth_m=10), dict(width_m=1, depth_m=float('inf'))):
            with self.assertRaises(ValueError):
                validate_calibration(c)

    def test_units_and_history(self):
        engine = CrowdAnalytics(1000, 500)
        first = engine.update(0, [(10,0)], [1])
        self.assertEqual((first['density'], first['density_unit']), (2, 'people/MP'))
        self.assertIsNone(first['mean_speed'])
        result = engine.update(.5, [(20,0)], [1])
        self.assertEqual((result['mean_speed'], result['speed_unit']), (20, 'px/s'))
        self.assertIsNone(engine.update(.5, [(22,0)], [1])['mean_speed'])
        self.assertIsNone(engine.update(1, [], [])['mean_speed'])
        self.assertIsNone(engine.update(1.5, [(300,0)], [1])['mean_speed'])
        self.assertIsNone(engine.update(2, [(300,0)], [None])['slow_ids'])

    def test_calibrated_vectors(self):
        self.engine.update(0, [(0,0),(200,0),(900,0),(400,0)], [1,2,3,4])
        r = self.engine.update(.5, [(50,0),(150,0),(750,0),(400,0)], [1,2,3,4])
        self.assertEqual(r['density'], .08)
        self.assertEqual(r['mean_speed'], 1.25)
        self.assertEqual(r['slow_ids'], [4])
        self.assertEqual(r['fast_ids'], [3])
        self.assertEqual(r['opposing_ids'], [1,2])

    def test_growth_queue_compression_and_approach(self):
        for i in range(11):
            points = [(x,0) for x in ([0,100,200,300] if i == 0 else [0,30,60,90])]
            if i > 0:
                points.append((600 - 40*i,0))
            r = self.engine.update(i/2, points, range(len(points)))
            if i < 10:
                self.assertIsNone(r['growth_per_sec'])
        self.assertEqual(r['growth_per_sec'], .2)
        self.assertTrue(r['congested'])
        self.assertTrue(r['compression'])
        self.assertTrue(r['bottleneck'])
        self.assertEqual(self.engine.update(5.5, [], [])['growth_5s'], -5)
        self.assertIsNone(self.engine.update(20, [], [])['growth_5s'])

    def test_unrelated_clusters_do_not_accumulate(self):
        for i in range(11):
            # Two groups alternate between stationary and moving.
            a = max(0, i - 5) * 40
            b = 900 - min(i, 5) * 40
            points = [(base + j * 10, 0) for base in (a, b) for j in range(4)]
            r = self.engine.update(i / 2, points, range(8))
        self.assertFalse(r['congested'])
