import unittest
import numpy as np

from tensile_uts import (MIN_FIT_PLASTIC_STRAIN_PCT, fit_uts, true_plastic_strain_pct)
from tensile_properties import specimen_calculation, uniform_curve
from tensile_filters import local_polynomial_derivative, uniform_polynomial_derivative


class CalcUtsTests(unittest.TestCase):
    def test_crossing_from_smooth_fit_not_highest_sample(self):
        x = np.linspace(0, 12, 1201)
        vertex = 6.237
        y = 800 - 10 * (x - vertex)**2
        u = fit_uts(x, y, domain='engineering')
        self.assertFalse(u['reason'])
        self.assertAlmostEqual(u['strain_pct'], vertex, places=7)
        self.assertAlmostEqual(u['stress_mpa'], 800, places=7)
        self.assertNotEqual(u['strain_pct'], u['raw_strain_pct'])
        eps = np.log1p(vertex / 100)
        true_stress = lambda t: np.exp(t) * (800 - 10 * (100 * np.expm1(t) - vertex)**2)
        h = 1e-7
        self.assertAlmostEqual(true_stress(eps), (true_stress(eps+h) - true_stress(eps-h)) / (2*h), places=4)
        record = {'sample': 'quadratic', 'source_file': 'synthetic.csv', 'strain_pct': x, 'stress_mpa': y}
        props = specimen_calculation(record)['properties']
        px, py = uniform_curve(record)
        self.assertEqual((px[-1], py[-1]), (props['Uniform elongation (%)'], props['UTS (MPa)']))
        self.assertTrue((px[:-1] < px[-1]).all())

    def test_engineering_derivative_does_not_use_elastic_measurements(self):
        x = np.linspace(0., 12., 1201)
        plastic_branch = 800 - 6 * (x - 7)**2
        y = np.where(x < .48, 1150*x, plastic_branch)
        altered = y.copy()
        altered[x < .35] *= .5
        fit = fit_uts(x, y, domain='engineering', include_curve=True)
        other = fit_uts(x, altered, domain='engineering', include_curve=True)
        self.assertFalse(fit['reason'])
        x0 = fit['curve'][0][0]
        p0 = true_plastic_strain_pct(x0, np.interp(x0, x, y), 115000.)
        self.assertGreaterEqual(p0, MIN_FIT_PLASTIC_STRAIN_PCT)
        np.testing.assert_allclose(fit['curve'], other['curve'])
        self.assertEqual(fit['strain_pct'], other['strain_pct'])

    def test_no_fabricated_crossing_or_fallback(self):
        x = np.linspace(0, 10, 1001)
        y = 50 * x
        for xx, yy, kwargs in ((x, y, {}), (x, 800 - (x-5)**2, {'last_row': 500}),
                               (np.full_like(x, np.nan), y, {})):
            with self.subTest(kwargs=kwargs):
                u = fit_uts(xx, yy, **kwargs)
                self.assertTrue(u['reason'])
                self.assertTrue(np.isnan(u['stress_mpa']))
                self.assertEqual(u['raw_stress_mpa'], np.max(yy))

    def test_small_strain_reversal_does_not_truncate_the_fit(self):
        x = np.linspace(0, 10, 1001)
        x[[490, 491, 509, 510]] = x[[491, 490, 510, 509]]
        self.assertAlmostEqual(fit_uts(x, 800 - (x - 5)**2)['strain_pct'], 5., delta=.001)

    def test_uniform_derivative_matches_original_work_hardening_method(self):
        x = np.linspace(.2, 8., 800)
        y = 550 + 50*x + 3*np.sin(5*x)
        for order in range(1, 6):
            np.testing.assert_allclose(uniform_polynomial_derivative(x,y,97,order),
                local_polynomial_derivative(x,y,97,order), rtol=1e-9, atol=1e-9)


if __name__ == '__main__':
    unittest.main()
