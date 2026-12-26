import unittest
from tests.widget_fixture import WidgetTestCase
import numpy as np

from tensile.analysis.uts import fit_uts, evaluate_uts_fit, true_plastic_strain_pct
from tensile.analysis.properties import specimen_calculation, uniform_curve
from tensile.analysis.filters import local_polynomial_derivative, uniform_polynomial_derivative


class CalcUtsTests(WidgetTestCase):
    def test_maximum_uses_the_shared_curve_and_exact_derivative(self):
        x = np.linspace(0, 12, 1201)
        vertex = 6.237
        y = 800 - 10 * (x - vertex)**2
        fit = fit_uts(x, y, include_curve=True)
        self.assertFalse(fit['reason'])
        self.assertAlmostEqual(fit['strain_pct'], vertex, delta=.005)
        self.assertAlmostEqual(fit['stress_mpa'], 800, delta=.02)
        self.assertNotEqual(fit['strain_pct'], fit['raw_strain_pct'])
        stress, slope = evaluate_uts_fit(fit, fit['strain_pct'])
        self.assertAlmostEqual(float(stress), fit['stress_mpa'], places=9)
        self.assertAlmostEqual(float(slope), 0., places=7)
        # The total-true-strain derivative equals true stress at that same root.
        stretch = 1+fit['strain_pct']/100
        self.assertAlmostEqual(float(stretch*stress+stretch**2*100*slope), float(stretch*stress), places=6)
        record = {'sample': 'quadratic', 'source_file': 'synthetic.csv', 'strain_pct': x, 'stress_mpa': y}
        props = specimen_calculation(record)['properties']
        px, py = uniform_curve(record)
        self.assertEqual((px[-1], py[-1]), (props['Uniform elongation (%)'], props['UTS (MPa)']))
        self.assertTrue((px[:-1] < px[-1]).all())

    def test_shared_curve_excludes_elastic_support(self):
        x = np.linspace(0., 12., 1201)
        y = np.minimum(1150*x, 800-6*(x-7)**2)
        fit = fit_uts(x, y, include_curve=True)
        self.assertFalse(fit['reason'])
        self.assertGreater(fit['engineering_fit']['x'][0], .5)
        value, slope = evaluate_uts_fit(fit, np.array([.1, .2, .3]))
        self.assertTrue(np.isnan(value).all())
        self.assertTrue(np.isnan(slope).all())

    def test_maximum_fallback_is_labelled_and_invalid_data_stays_unresolved(self):
        x = np.linspace(0, 10, 1001)
        y = 50*x
        for xx, yy, kwargs in ((x, y, {}), (x, 800-(x-5)**2, {'last_row': 500}),
                               (np.full_like(x, np.nan), y, {})):
            with self.subTest(kwargs=kwargs):
                fit = fit_uts(xx, yy, include_curve=True, **kwargs)
                self.assertFalse(fit['crossing_resolved'])
                if np.isfinite(xx).any():
                    self.assertFalse(fit['reason'])
                    self.assertTrue(np.isfinite(fit['stress_mpa']))
                    self.assertIn('maximum_fallback', fit['selection_kind'])
                    self.assertTrue(any('necking is not confirmed' in note for note in fit['review_reasons']))
                    self.assertLessEqual(fit['strain_pct'], xx[kwargs.get('last_row', -1)])
                else:
                    self.assertEqual(fit['selection_kind'], 'unresolved')
                    self.assertTrue(fit['reason'])
                    self.assertTrue(np.isnan(fit['stress_mpa']))
                self.assertEqual(fit['raw_stress_mpa'], np.max(yy))
        rising = fit_uts(x, y, include_curve=True)
        self.assertIn('engineering_fit', rising)
        self.assertTrue(np.isfinite(evaluate_uts_fit(rising, 3.)[0]))

    def test_small_strain_reversal_does_not_truncate_the_fit(self):
        x = np.linspace(0, 10, 1001)
        x[[490, 491, 509, 510]] = x[[491, 490, 510, 509]]
        self.assertAlmostEqual(fit_uts(x, 800-(x-5)**2)['strain_pct'], 5., delta=.001)

    def test_smoothing_off_keeps_stress_and_does_not_invent_a_stationary_peak(self):
        x = np.linspace(0, 10, 101)
        y = 800-(x-5.03)**2
        fit = fit_uts(x, y, smooth=False, include_curve=True)
        self.assertFalse(fit['reason'])
        stress, slope = evaluate_uts_fit(fit, x)
        plastic = true_plastic_strain_pct(x, y, 115000.) >= .2
        np.testing.assert_array_equal(stress[plastic], y[plastic])
        self.assertTrue(np.isnan(stress[~plastic]).all())
        self.assertEqual(fit['strain_pct'], x[np.argmax(y)])
        self.assertEqual(fit['stress_mpa'], np.max(y))
        self.assertTrue(np.isnan(slope[np.argmax(y)]))

    def test_gap_near_peak_is_not_bridged(self):
        x = np.linspace(0, 10, 101)
        y = 800-(x-5)**2
        x[49] = np.nan
        fit = fit_uts(x, y, include_curve=True)
        self.assertFalse(fit['crossing_resolved'])
        self.assertTrue(np.isfinite(fit['stress_mpa']))
        if 'engineering_fit' in fit:
            self.assertTrue(np.isfinite(evaluate_uts_fit(fit, 4.)[0]))
            self.assertTrue(np.isnan(evaluate_uts_fit(fit, 4.9)[0]))
            self.assertTrue(np.isnan(fit['curve'][0]).any())

    def test_raw_plateau_reports_latest_supported_maximum_without_smooth_crossing(self):
        x = np.arange(9., dtype=float)
        y = np.array([100., 200., 400., 600., 600., 600., 550., 400., 200.])
        fit = fit_uts(x, y, smooth=False, include_curve=True)
        self.assertFalse(fit['reason'])
        self.assertEqual((fit['strain_pct'], fit['stress_mpa']), (5., 600.))
        self.assertTrue(np.isnan(evaluate_uts_fit(fit, 3.)[1]))

    def test_hampel_operates_on_stress_before_the_shared_fit(self):
        x = np.linspace(0, 10, 501)
        y = 800-(x-5)**2
        y[251] += 100
        fit = fit_uts(x, y, despike=True, despike_window=.3, include_curve=True)
        self.assertGreater(fit['despiked_points'], 0)
        self.assertLess(abs(fit['stress_mpa']-800), .2)
        self.assertEqual(fit['raw_stress_mpa'], y[251])

    def test_legacy_polynomial_utility_remains_numerically_unchanged(self):
        x = np.linspace(.2, 8., 800)
        y = 550+50*x+3*np.sin(5*x)
        for order in range(1, 6):
            np.testing.assert_allclose(uniform_polynomial_derivative(x,y,97,order),
                local_polynomial_derivative(x,y,97,order), rtol=1e-9, atol=1e-9)


if __name__ == '__main__':
    unittest.main()
