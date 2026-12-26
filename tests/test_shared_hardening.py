"""One engineering fit supplies stress, UTS and both hardening coordinates."""
from copy import deepcopy
from pathlib import Path
import unittest
from tests.widget_fixture import WidgetTestCase
from unittest.mock import patch

import numpy as np

import tensile.analysis.core as core
from tensile.plotting.considere import compute_considere
from tensile.analysis.curve_fit import fit_engineering_curve
from tensile.analysis.uts import evaluate_uts_fit, fit_uts


class SharedHardeningTests(WidgetTestCase):
    @staticmethod
    def parabola():
        x = np.linspace(2., 10., 401)
        return x, 800 - 12 * (x - 6.013)**2

    def fit(self):
        return fit_uts(*self.parabola(), include_curve=True)

    @staticmethod
    def model(fit, x, y):
        return {'x': x, 'y': y, 'knots': (x[0], 3., fit['loading_end_pct']),
                'mean_uts': fit['stress_mpa'], 'uts_fit': fit}

    def test_chain_rule_matches_finite_difference_in_total_and_plastic_strain(self):
        fit = fit_uts(*self.parabola(), include_curve=True, smoothing_method='spline')
        for modulus in (90000., 115000.):
            with self.subTest(modulus=modulus):
                response = core.fitted_true_response(fit, youngs_modulus_mpa=modulus,
                    num_points=1501, min_plastic_strain_percent=.2)
                # Numerical differences independently check percent conversion
                # and the elastic correction; neither is used by the calculation.
                query = response['engineering_strain'][5:-5]
                left, right = query - 1e-5, query + 1e-5
                sl = evaluate_uts_fit(fit, left)[0] * (1 + left/100)
                sr = evaluate_uts_fit(fit, right)[0] * (1 + right/100)
                el, er = np.log1p(left/100), np.log1p(right/100)
                total_numeric = (sr-sl)/(er-el)
                plastic_numeric = (sr-sl)/((er-sr/modulus)-(el-sl/modulus))
                np.testing.assert_allclose(response['rate'][5:-5], total_numeric, atol=.001)
                np.testing.assert_allclose(response['plastic_rate'][5:-5], plastic_numeric, atol=.002)
                self.assertAlmostEqual(response['stress'][-1], response['rate'][-1], places=7)

    def test_specimen_wh_and_considere_consume_the_identical_fit_without_refitting(self):
        for method in ('savgol', 'spline'):
            for noisy in (False, True):
                with self.subTest(method=method, noisy=noisy):
                    x, y = self.parabola()
                    if noisy:
                        x = np.linspace(2., 10., 801)
                        y = 800 - 4*(x-6.023)**2 + .01*np.sin(x*29)
                    fit = fit_uts(x, y, include_curve=True, smoothing_method=method)
                    model = self.model(fit, x, y)
                    with patch.object(core, 'fit_uts', side_effect=AssertionError('The specimen was refitted')):
                        plastic_x, plastic_rate, stress = core.compute_work_hardening_curve(
                            x[:20], y[:20] + 1000, uts_fit=fit, youngs_modulus_mpa=115000,
                            min_plastic_strain_percent=.2, num_points=400,
                            processing={'smooth': False})
                        result = compute_considere(core, model, youngs_modulus_mpa=115000,
                            min_plastic_strain_percent=.2, num_points=400, processing={'smooth': False})
                    np.testing.assert_allclose(stress, result['stress'])
                    np.testing.assert_allclose(plastic_x, result['strain'] - 100 * stress / 115000)
                    np.testing.assert_allclose(plastic_rate / (1 + plastic_rate / 115000), result['rate'])
                    self.assertAlmostEqual(result['uts_residual'], 0., places=7)
                    self.assertLessEqual(result['strain'].max(), 100*np.log1p(fit['strain_pct']/100))

    def test_group_wh_and_considere_share_one_fit_and_do_not_force_mean_landmark(self):
        x, y = self.parabola()
        mean_endpoint = 5.8
        before = x < mean_endpoint
        mean = {'x': np.r_[x[before], mean_endpoint], 'y': np.r_[y[before], 799.],
                'knots': (x[0], 3., mean_endpoint), 'mean_uts': 799., 'fit_support': (x, y)}
        with patch.object(core, 'fit_uts', wraps=fit_uts) as fitter:
            wh = core.compute_landmark_work_hardening_curve(mean, youngs_modulus_mpa=115000,
                min_plastic_strain_percent=.2, num_points=400)
            result = compute_considere(core, mean, youngs_modulus_mpa=115000,
                min_plastic_strain_percent=.2, num_points=400)
            self.assertEqual(fitter.call_count, 1)
        self.assertGreater(result['uts_strain'], 100*np.log1p(mean_endpoint/100))
        np.testing.assert_allclose(wh[2], result['stress'])
        np.testing.assert_allclose(wh[1] / (1 + wh[1] / 115000), result['rate'])

    def test_display_density_changes_neither_the_fit_nor_the_uts_landmark(self):
        fit = self.fit()
        x, y = self.parabola()
        model = self.model(fit, x, y)
        results = [compute_considere(core, model, youngs_modulus_mpa=115000, num_points=count)
                   for count in (75, 1500)]
        for field in ('uts_strain', 'uts_stress', 'uts_rate', 'uts_residual', 'intersection'):
            self.assertEqual(results[0][field], results[1][field])
        self.assertIs(model['uts_fit'], fit)

    def test_rising_response_uses_flagged_maximum_without_inventing_a_crossing(self):
        x = np.linspace(2., 5., 101)
        y = 500 + 20*x
        fit = fit_uts(x, y, include_curve=True)
        self.assertEqual(fit['strain_pct'], 5.)
        self.assertFalse(fit['crossing_resolved'])
        model = self.model(fit, x, y)
        result = compute_considere(core, model, youngs_modulus_mpa=115000, num_points=150)
        self.assertIsNotNone(result)
        self.assertAlmostEqual(result['uts_strain'], 100*np.log1p(.05))
        self.assertIsNone(result['intersection'])
        self.assertGreater(result['uts_rate'], result['uts_stress'])
        self.assertGreater(result['uts_residual'], 1000)
        self.assertIn('Maximum-stress fallback', result['status'])
        self.assertTrue(np.isfinite(result['rate']).all())
        self.assertLessEqual(result['strain'].max(), 100*np.log1p(x[-1]/100))

    def test_nonphysical_plastic_coordinate_masks_rate_instead_of_clipping_denominator(self):
        fit = self.fit()
        response = core.fitted_true_response(fit, youngs_modulus_mpa=500., num_points=150)
        bad = response['rate'] >= 500.
        self.assertTrue(bad.any())
        self.assertTrue(np.isnan(response['plastic_rate'][bad]).all())
        self.assertTrue(np.isnan(response['plastic_strain'][bad]).all())
        self.assertTrue(np.isfinite(response['rate'][bad]).all())

    def test_raw_corner_has_no_invented_considere_derivative(self):
        x = np.array([2., 3., 4., 5., 6., 7., 8.])
        y = np.array([400., 500., 600., 700., 600., 500., 400.])
        fit = fit_uts(x, y, include_curve=True, smooth=False)
        result = compute_considere(core, self.model(fit, x, y), youngs_modulus_mpa=115000)
        self.assertEqual(fit['strain_pct'], 5.)
        self.assertIsNone(result['uts_rate'])
        self.assertIsNone(result['intersection'])
        self.assertIn('derivative undefined', result['status'])
        # A display grid coinciding with measurement corners still includes
        # interval interiors, where the raw linear derivative is defined.
        response = core.fitted_true_response(fit, youngs_modulus_mpa=115000, num_points=4)
        self.assertTrue(np.isfinite(response['plastic_rate']).any())
        curve = response['plastic_strain'], response['plastic_rate']
        self.assertIsNotNone(core.average_hardening_curves([curve], num_points=50))
        figure = core.render_work_hardening_plot({'A': [(x, y)]}, Path('unused.png'), {'A': '#336699'},
            youngs_modulus_mpa=115000, specimen_fits={'A': [fit]}, preview=True,
            wh_filter_settings={'processing': {'smooth': False}})
        self.assertIsNotNone(figure)
        self.addCleanup(core.plt.close, figure)
        self.assertTrue(np.isfinite(figure._export_wh[0][-1]).any())

    def test_support_gaps_remain_gaps_in_wh_and_specimen_rate_average(self):
        x = np.r_[np.linspace(2, 4, 11), np.nan, np.linspace(6, 8, 11)]
        y = 500 + 20*x
        shared = fit_engineering_curve(x, y)
        fit = {'engineering_fit': shared, 'curve': (shared['x'], shared['y'], shared['slopes']),
               'strain_pct': np.nan, 'stress_mpa': np.nan, 'loading_end_pct': 8.,
               'settings': {'smooth': True}, 'reason': 'Synthetic gap'}
        response = core.fitted_true_response(fit, youngs_modulus_mpa=115000, num_points=40)
        gap = (response['engineering_strain'] > 4) & (response['engineering_strain'] < 6)
        self.assertTrue(gap.any())
        self.assertTrue(np.isnan(response['plastic_rate'][gap]).all())
        curve = response['plastic_strain'], response['plastic_rate']
        grid, mean = core.average_hardening_curves([curve, deepcopy(curve)], num_points=100)
        self.assertTrue(np.isnan(mean).any())
        self.assertTrue(np.isfinite(mean).any())


if __name__ == '__main__':
    unittest.main()
