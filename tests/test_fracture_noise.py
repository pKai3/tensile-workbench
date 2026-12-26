"""Noise-estimator controls with known signals and synthetic measurements only."""
import unittest
from tests.widget_fixture import WidgetTestCase
from statistics import NormalDist
import numpy as np

from tensile.analysis.fracture import _load_noise_estimate, detect_drop_onset, fracture_audit


class FractureNoiseTests(WidgetTestCase):
    def test_gaussian_scale_with_regular_and_irregular_times(self):
        rng = np.random.default_rng(527)
        for irregular in (False, True):
            time = (np.r_[0., np.cumsum(rng.uniform(.2, 1.8, 39999))]
                    if irregular else np.arange(40000, dtype=float))
            for sigma in (.001, .05):
                signal = .07 * time + rng.normal(0., sigma, len(time))
                estimate = _load_noise_estimate(signal, np.ones(len(time) - 1, bool), time=time)
                with self.subTest(irregular=irregular, sigma=sigma):
                    self.assertAlmostEqual(estimate['noise_estimate_fraction'], sigma, delta=.03 * sigma)
                    self.assertEqual(estimate['noise_estimate_status'], 'Estimated')

    def test_linear_time_trend_does_not_create_noise_on_irregular_grid(self):
        rng = np.random.default_rng(483)
        time = np.r_[0., np.cumsum(rng.uniform(.1, 2., 999))]
        estimate = _load_noise_estimate(4. + .3 * time, np.ones(999, bool), time=time)
        self.assertLess(estimate['noise_estimate_fraction'], 1e-12)
        self.assertEqual(estimate['noise_estimate_basis'], 'Acquisition time')

    def test_affine_signal_and_time_changes_preserve_expected_scale(self):
        rng = np.random.default_rng(82)
        time = np.r_[0., np.cumsum(rng.uniform(.4, 2., 4999))]
        noise = rng.normal(0., .003, len(time))
        valid = np.ones(len(time) - 1, bool)
        base = _load_noise_estimate(noise, valid, time=time)['noise_estimate_fraction']
        changed = _load_noise_estimate(7. * noise + .1 * time + 3., valid,
                                       time=20. * time + 500.)['noise_estimate_fraction']
        self.assertAlmostEqual(changed, 7. * base, delta=1e-11)

    def test_equal_spacing_matches_centered_second_difference_estimator(self):
        rng = np.random.default_rng(901)
        y = np.linspace(0., 1., 2000) + rng.normal(0., .01, 2000)
        second = np.diff(y, n=2)
        expected = np.median(np.abs(second - np.median(second))) / (NormalDist().inv_cdf(.75) * np.sqrt(6))
        valid = np.ones(len(y) - 1, bool)
        for time in (None, np.arange(len(y)) * .02):
            estimate = _load_noise_estimate(y, valid, time=time)
            self.assertAlmostEqual(estimate['noise_estimate_fraction'], expected, delta=1e-12)

    def test_gap_neighbours_are_not_noise_samples(self):
        y = np.r_[np.arange(12, dtype=float), 1000. + 2 * np.arange(12, dtype=float)]
        valid = np.ones(len(y) - 1, bool)
        valid[11] = False
        estimate = _load_noise_estimate(y, valid)
        self.assertEqual(estimate['noise_triplet_count'], 20)
        self.assertEqual(estimate['noise_estimate_fraction'], 0.)

    def test_insufficient_support_is_distinct_from_estimated_zero(self):
        insufficient = _load_noise_estimate(np.arange(6.), np.ones(5, bool))
        zero = _load_noise_estimate(np.arange(7.), np.ones(6, bool))
        self.assertEqual(insufficient['noise_triplet_count'], 4)
        self.assertEqual(insufficient['noise_estimate_status'], 'Unavailable')
        self.assertTrue(np.isnan(insufficient['noise_estimate_fraction']))
        self.assertEqual(zero['noise_estimate_status'], 'Estimated')
        self.assertEqual(zero['noise_estimate_fraction'], 0.)

    def test_endpoint_and_audit_expose_insufficient_noise_support(self):
        force = np.array([0., 20., 100., 99., 0.])
        strain = np.arange(1., 6.)
        time = np.arange(5, dtype=float)
        endpoint = detect_drop_onset(strain, force, time=time)
        self.assertEqual(endpoint['status'], 'Detected')
        self.assertTrue(endpoint['review_required'])
        self.assertIn('noise estimate unavailable', endpoint['review_reason'])
        self.assertTrue(np.isnan(endpoint['noise_floor_fraction']))
        record = {'sample': 'synthetic', 'strain_pct': strain, 'stress_mpa': force,
                  '_acquisition': {'strain': strain, 'stress': force, 'force': force,
                                   'time': time, 'peak': 2, 'force_channel': 'Force'}}
        audit = fracture_audit(record)
        self.assertEqual(audit['Fracture noise estimate status'], 'Unavailable')
        self.assertTrue(np.isnan(audit['Fracture noise estimate (% of peak)']))
        self.assertEqual(audit['Fracture noise contiguous triples'], 3)
        self.assertTrue(audit['Fracture review required'])

    def test_time_gaps_exclude_noise_triples_in_detector(self):
        force = np.r_[np.linspace(0., 100., 30), np.linspace(99., 30., 30)]
        time = np.arange(len(force), dtype=float)
        time[15:] += 100.
        endpoint = detect_drop_onset(np.arange(1., len(force) + 1), force, time=time)
        self.assertEqual(endpoint['noise_triplet_count'], len(force) - 4)
        self.assertEqual(endpoint['noise_estimate_basis'], 'Acquisition time')


if __name__ == '__main__':
    unittest.main()
