"""Historical noise-budget spline compatibility and common curve invariants.

Current application SG/spline policies are exercised in test_savgol_shared_curve
and test_spline_strain_scale. Retain this API for comparison reproducibility.
"""
import pickle
import unittest
from tests.widget_fixture import WidgetTestCase
import warnings
from unittest.mock import patch

import numpy as np
from scipy.optimize import brentq

from tensile.analysis.curve_fit import (fit_engineering_curve, evaluate_engineering_fit,
                               engineering_fit_roots)


class SharedEngineeringCurveTests(WidgetTestCase):
    def assert_available(self, fit):
        self.assertTrue(fit['available'], fit['reason'])
        self.assertTrue(np.isfinite(fit['y']).all())

    def test_exact_quadratic_uses_same_polynomial_for_peak_and_derivative(self):
        x = np.linspace(0, 12, 601)
        y = 800 - 10 * (x - 6.237)**2
        fit = fit_engineering_curve(x, y)
        self.assert_available(fit)
        self.assertEqual(fit['noise_sigma_mpa'], 0.)
        self.assertIn('interpolating limit', fit['noise_status'])
        np.testing.assert_allclose(engineering_fit_roots(fit, derivative=True), [6.237], atol=1e-10)
        q = np.array([.123, 4.231, 6.237, 11.346])
        stress, derivative = evaluate_engineering_fit(fit, q)
        np.testing.assert_allclose(stress, 800 - 10 * (q - 6.237)**2, atol=1e-9)
        np.testing.assert_allclose(derivative, -20 * (q - 6.237), atol=1e-8)
        np.testing.assert_allclose(derivative, fit['spline'](q, nu=1), atol=0.)

    def test_offset_line_intersections_are_exact_and_supported(self):
        x = np.linspace(0, 4, 81)
        fit = fit_engineering_curve(x, 4 * x - x*x)
        # 4x-x² = x+1 has two intersections inside the measured domain.
        expected = np.sort(np.roots([1., -3., 1.]))
        np.testing.assert_allclose(engineering_fit_roots(fit, 1., 1.), expected, atol=1e-10)
        np.testing.assert_allclose(engineering_fit_roots(fit, 0., 1., derivative=True), [1.5], atol=1e-10)
        self.assertEqual(len(engineering_fit_roots(fit, 0., 10.)), 0)

    def test_affine_and_constant_responses_have_no_isolated_stationary_root(self):
        x = np.array([0., .04, .1, .25, .9, 2.])
        for y in (300*x + 25., np.full(len(x), 500.)):
            fit = fit_engineering_curve(x, y)
            self.assert_available(fit)
            self.assertEqual(fit['noise_sigma_mpa'], 0.)
            self.assertEqual(len(engineering_fit_roots(fit, derivative=True)), 0)
            np.testing.assert_allclose(fit['y'], y, atol=1e-12)

    def test_raw_mode_is_linear_and_leaves_corner_derivative_undefined(self):
        fit = fit_engineering_curve([0., 1., 2.], [0., 4., 1.], smooth=False)
        q = np.array([0., .5, 1., 1.5, 2.])
        values, slopes = evaluate_engineering_fit(fit, q)
        np.testing.assert_array_equal(values, [0., 2., 4., 2.5, 1.])
        np.testing.assert_allclose(slopes, [4., 4., np.nan, -3., -3.], equal_nan=True)
        self.assertEqual(len(engineering_fit_roots(fit, derivative=True)), 0)
        np.testing.assert_allclose(engineering_fit_roots(fit, 0., 2.), [.5, 5/3])
        self.assertEqual(fit['spline'].c.shape[0], 2)

    def test_raw_flat_interval_does_not_supply_an_isolated_root(self):
        fit = fit_engineering_curve([0., 1., 2., 3.], [0., 1., 1., 2.], smooth=False)
        self.assertEqual(len(engineering_fit_roots(fit, 0., 1.)), 0)
        self.assertEqual(len(engineering_fit_roots(fit, derivative=True)), 0)

    def test_duplicate_precision_aggregation_preserves_raw_and_copies_inputs(self):
        x, y, w = np.array([0., 1., 1., 2.]), np.array([0., 2., 6., 8.]), np.array([1., 1., 3., 1.])
        fit = fit_engineering_curve(x, y, weights=w, smooth=False)
        np.testing.assert_array_equal(fit['segments'][0]['measured_y'], [0., 5., 8.])
        np.testing.assert_array_equal(fit['segments'][0]['weights'], [1., 4., 1.])
        np.testing.assert_array_equal(fit['segments'][0]['counts'], [1, 2, 1])
        x[:] = 99.; y[:] = 99.; w[:] = 99.
        np.testing.assert_array_equal(fit['raw_x'], [0., 1., 1., 2.])
        np.testing.assert_array_equal(fit['raw_y'], [0., 2., 6., 8.])
        np.testing.assert_array_equal(fit['raw_weights'], [1., 1., 3., 1.])

    def test_nonuniform_measured_coordinates_and_units_are_preserved(self):
        rng = np.random.default_rng(19)
        x = np.r_[0., np.sort(rng.uniform(0, 20, 599)), 20.]
        y = 900*(1-np.exp(-x/1.1))-2*x*x+rng.normal(0, .8, len(x))
        baseline = fit_engineering_curve(x, y)
        self.assert_available(baseline)
        np.testing.assert_array_equal(baseline['x'], x)
        query = np.linspace(.3, 19.7, 501)
        base_value, base_slope = evaluate_engineering_fit(baseline, query)
        for x_scale, x_offset, y_scale, y_offset in ((100., -2., 1e6, 500.), (.01, 10., .001, -5.)):
            fit = fit_engineering_curve(x*x_scale+x_offset, y*y_scale+y_offset)
            self.assert_available(fit)
            value, slope = evaluate_engineering_fit(fit, query*x_scale+x_offset)
            np.testing.assert_allclose((value-y_offset)/y_scale, base_value, atol=1e-6, rtol=1e-7)
            np.testing.assert_allclose(slope*x_scale/y_scale, base_slope, atol=1e-5, rtol=1e-6)

    def test_weighted_nonuniform_noise_estimate_accounts_for_precision(self):
        rng = np.random.default_rng(52)
        x = np.r_[0., np.sort(rng.uniform(0, 10, 3999)), 10.]
        weights = np.exp(rng.uniform(-1, 1, len(x)))
        weights /= weights.mean()
        y = 120*x + rng.normal(0, .7/np.sqrt(weights))
        fit = fit_engineering_curve(x, y, weights=weights)
        self.assert_available(fit)
        self.assertAlmostEqual(fit['noise_sigma_mpa'], .7, delta=.06)
        self.assertLess(fit['residual_sum_squares'], fit['residual_budget']*1.002)

    def test_uniform_replication_and_precision_rescaling_leave_fit_unchanged(self):
        rng = np.random.default_rng(5)
        x = np.linspace(0, 10, 301)
        y = 500 - 2*(x-6)**2 + rng.normal(0, .4, len(x))
        baseline = fit_engineering_curve(x, y)
        repeated = fit_engineering_curve(np.repeat(x, 3), np.repeat(y, 3))
        weighted = fit_engineering_curve(x, y, weights=np.full(len(x), 100.))
        self.assert_available(baseline)
        np.testing.assert_allclose(repeated['y'], baseline['y'], atol=1e-8)
        np.testing.assert_allclose(weighted['y'], baseline['y'], atol=1e-8)

    def test_quantized_zero_noise_does_not_invent_a_smoothing_floor(self):
        x = np.arange(101, dtype=float)
        y = np.floor(x/20.)
        fit = fit_engineering_curve(x, y)
        self.assert_available(fit)
        self.assertEqual(fit['noise_sigma_mpa'], 0.)
        self.assertEqual(fit['residual_budget'], 0.)
        self.assertIn('noise unresolved', fit['noise_status'])
        np.testing.assert_allclose(fit['y'], y, atol=1e-12)

    def test_unresolved_local_scale_uses_and_reports_resolved_global_estimate(self):
        x = np.linspace(0., 5., 501)
        y = 200*x
        y[151:] += np.random.default_rng(36).normal(0., .5, len(y)-151)
        fit = fit_engineering_curve(x, y)
        self.assert_available(fit)
        self.assertGreater(fit['noise_global_sigma_mpa'], 0.)
        self.assertGreater(fit['noise_global_fallback_points'], 100)
        self.assertIn('unresolved local estimates', fit['noise_status'])
        self.assertTrue(np.isfinite(fit['segments'][0]['precision_weights']).all())

    def test_dense_irregular_strain_keeps_every_measured_location(self):
        stress = np.linspace(0., 1000., 8000)
        strain = (100*(stress/110000.+np.maximum(stress-900., 0.)/2000.)
                  - .00015*np.minimum(stress, 300.))
        strain += np.random.default_rng(0).normal(0., .002, len(stress))
        x = np.r_[strain, strain[-1]+[.1, .11]]
        y = np.r_[stress, 500., 0.]
        order = np.argsort(x)
        fit = fit_engineering_curve(x[order], y[order])
        self.assert_available(fit)
        np.testing.assert_array_equal(fit['x'], x[order])
        self.assertLess(np.min(np.diff(fit['x'])), 2e-8)
        self.assertLessEqual(fit['residual_sum_squares'], fit['residual_budget']*1.002)
        roots = engineering_fit_roots(fit, 1100., -170.5)
        self.assertEqual(len(roots), 1)
        self.assertAlmostEqual(1100*roots[0]-170.5, 904., delta=.4)

    def test_strain_noise_does_not_create_an_extreme_intersample_stress_peak(self):
        # Equal strain error produces very different stress scatter in elastic
        # and plastic regions. A single global MAD previously forced thousands
        # of knots and >900 MPa peaks among ~350 MPa elastic observations.
        for case, seed in (('short', 3), ('short', 8), ('short', 9), ('low', 7)):
            with self.subTest(case=case, seed=seed):
                y = np.linspace(0., 900., 10000 if case == 'short' else 30000)
                if case == 'short':
                    x = 100*(np.minimum(y, 280.)/70000.+np.maximum(y-280., 0.)/110000.
                             + np.maximum(y-500., 0.)/2000.)
                    noise, slope, intercept, expected_yield = .006, 1100., -380., 504.
                else:
                    x = 100*(y/200000.+np.maximum(y-50., 0.)/2000.)
                    noise, slope, intercept, expected_yield = .0005, 2000., -400., 54.
                x += np.random.default_rng(seed).normal(0., noise, len(x))
                order = np.argsort(x)
                fit = fit_engineering_curve(x[order], y[order])
                self.assert_available(fit)
                candidates = np.r_[x[order][[0, -1]], engineering_fit_roots(fit, derivative=True)]
                fitted_stress = evaluate_engineering_fit(fit, candidates)[0]
                self.assertLess(np.max(fitted_stress), 900.5)
                roots = engineering_fit_roots(fit, slope, intercept)
                resolved = slope*roots+intercept
                self.assertEqual(len(resolved), 1)
                self.assertAlmostEqual(resolved[0], expected_yield, delta=.5)
                self.assertGreater(fit['noise_sigma_max_mpa']/fit['noise_sigma_min_mpa'], 20.)
                self.assertEqual(fit['noise_model'], 'Local MAD variance')
                if case == 'short':
                    # At the true offset crossing, local stress noise is
                    # .006pp × (1/(1/1100+1/20)) MPa/pp = .118 MPa.
                    # An additional mean of local variances previously bled
                    # elastic variance across the knee and doubled this.
                    crossing = .6+4*(1/1100+1/20)
                    local_sigma = fit['noise_sigma_mpa']/np.sqrt(fit['segments'][0]['precision_weights'])
                    self.assertLess(np.interp(crossing, fit['x'], local_sigma), .19)

    def test_noise_allowance_has_explicit_rms_semantics(self):
        rng = np.random.default_rng(5)
        x = np.linspace(0, 10, 301)
        y = 500 - 2*(x-6)**2 + rng.normal(0, .4, len(x))
        fits = [fit_engineering_curve(x, y, smoothing_strength=s) for s in (.8, 1., 1.2)]
        for strength, fit in zip((.8, 1., 1.2), fits):
            self.assert_available(fit)
            self.assertAlmostEqual(fit['residual_budget'], len(x)*(strength*fit['noise_sigma_mpa'])**2)
            self.assertLessEqual(fit['residual_sum_squares'], fit['residual_budget']*1.002)
        self.assertLess(fits[0]['residual_rms'], fits[-1]['residual_rms'])
        self.assertEqual(fit_engineering_curve(x, y)['smoothing_strength'], 1.1)

    def test_segment_labels_and_nonfinite_readings_prevent_gap_bridging(self):
        for x, y, labels in (([0.,1.,2.,5.,6.,7.], [0.,1.,2.,8.,7.,6.], [0,0,0,1,1,1]),
                             ([0.,1.,2.,np.nan,5.,6.,7.], [0.,1.,2.,3.,8.,7.,6.], None)):
            fit = fit_engineering_curve(x, y, segments=labels, smooth=False)
            self.assert_available(fit)
            self.assertEqual(fit['support'], [(0., 2.), (5., 7.)])
            self.assertIsNone(fit['spline'])
            value, slope = evaluate_engineering_fit(fit, [-1., 0., 3., 4., 5., 8.])
            np.testing.assert_allclose(value, [np.nan, 0., np.nan, np.nan, 8., np.nan], equal_nan=True)
            self.assertTrue(np.isnan(slope[[0, 2, 3, 5]]).all())
            self.assertEqual(len(engineering_fit_roots(fit, 0., 4.)), 0)

    def test_short_and_reversing_segments_have_explicit_unavailability(self):
        for x, y in (([0.,1.,2.,3.], [0.,1.,2.,1.]), ([0.,2.,1.,3.,4.], [0.,2.,1.,3.,4.])):
            fit = fit_engineering_curve(x, y)
            self.assertFalse(fit['available'])
            self.assertTrue(fit['reason'])
        fit = fit_engineering_curve([0.,1.,2.,1.,2.,3.], [0.,1.,2.,3.,4.,5.],
                                    segments=[0,0,0,1,1,1], smooth=False)
        self.assertIn('overlapping', fit['omitted_segments'][0]['reason'])
        self.assertEqual(fit['support'], [(0.,2.)])

    def test_invalid_inputs_are_rejected(self):
        for kwargs in ({'weights':[1.,0.,1.,1.,1.]}, {'weights':[1.,2.]},
                       {'segments':[1,2]}, {'smoothing_strength':0.}, {'smoothing_strength':np.nan}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                fit_engineering_curve(np.arange(5.), np.arange(5.), **kwargs)
        with self.assertRaises(ValueError):
            fit_engineering_curve([[0., 1.]], [[0., 1.]])

    def test_solver_nonconvergence_is_unavailable_not_silent_fallback(self):
        def failure(*args, **kwargs):
            warnings.warn('solver did not converge', RuntimeWarning)
        x = np.linspace(0, 10, 51)
        with patch('tensile_curve_fit.splrep', side_effect=failure):
            fit = fit_engineering_curve(x, np.sin(x))
        self.assertFalse(fit['available'])
        self.assertIn('did not converge', fit['reason'])
        self.assertIsNone(fit['spline'])

    def test_fitpack_failure_status_is_checked_even_without_warning(self):
        x = np.linspace(0, 10, 51)
        with patch('tensile_curve_fit.splrep', return_value=(None, 1., 3, 'not converged')):
            fit = fit_engineering_curve(x, np.sin(x))
        self.assertFalse(fit['available'])
        self.assertIn('did not converge', fit['reason'])

    def test_pickle_roundtrip_preserves_curve_roots_and_gap_semantics(self):
        x = np.linspace(0, 10, 201)
        fit = fit_engineering_curve(x, 800-(x-5.123)**2)
        restored = pickle.loads(pickle.dumps(fit))
        q = np.array([-1., 1.3, 5.123, 8.7, 11.])
        for actual, expected in zip(evaluate_engineering_fit(restored, q), evaluate_engineering_fit(fit, q)):
            np.testing.assert_allclose(actual, expected, equal_nan=True)
        np.testing.assert_array_equal(engineering_fit_roots(restored, derivative=True),
                                      engineering_fit_roots(fit, derivative=True))

    def test_analytic_derivative_matches_same_curve_finite_difference(self):
        rng = np.random.default_rng(27)
        x = np.linspace(0, 16, 801)
        y = 800-2*(x-8)**2+rng.normal(0, .75, len(x))
        fit = fit_engineering_curve(x, y)
        self.assert_available(fit)
        q, step = np.linspace(.3, 15.7, 401), 1e-5
        _, slope = evaluate_engineering_fit(fit, q)
        plus, _ = evaluate_engineering_fit(fit, q+step)
        minus, _ = evaluate_engineering_fit(fit, q-step)
        np.testing.assert_allclose(slope, (plus-minus)/(2*step), atol=1e-7, rtol=1e-7)

    def test_sharp_yield_knee_and_peak_accuracy_at_two_sample_counts(self):
        def stress(x):
            return np.where(x<.5,1200*x,600+180*(1-np.exp(-(x-.5)/2)))-7*np.maximum(x-7,0)**1.5
        def rate(x):
            return np.where(x<.5,1200,90*np.exp(-(x-.5)/2))-10.5*np.sqrt(np.maximum(x-7,0))
        true_peak = brentq(rate, 7, 8)
        true_yield = brentq(lambda x:stress(x)-1200*(x-.2), .5, 1)
        for n in (901,1501):
            x = np.linspace(0,18,n)
            y = stress(x)+np.random.default_rng(4).normal(0,.75,n)
            fit = fit_engineering_curve(x,y)
            self.assert_available(fit)
            roots = engineering_fit_roots(fit,derivative=True)
            roots = roots[(roots>1)&(roots<16)]
            self.assertEqual(len(roots),1)
            self.assertAlmostEqual(roots[0],true_peak,delta=.15)
            ys = engineering_fit_roots(fit,1200,-240)[0]
            self.assertLess(abs(1200*(ys-true_yield)),1.)
            q=np.linspace(true_peak-1.5,true_peak+1.5,601)
            _, slopes=evaluate_engineering_fit(fit,q)
            self.assertLess(np.sqrt(np.mean((slopes-rate(q))**2)),1.5)


if __name__ == '__main__':
    unittest.main()
