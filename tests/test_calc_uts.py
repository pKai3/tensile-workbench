import unittest
import numpy as np

from tensile_uts import fit_uts
from tensile_properties import specimen_calculation, uniform_curve


class CalcUtsTests(unittest.TestCase):
    def test_crossing_from_smooth_fit_not_highest_sample(self):
        x = np.linspace(0, 12, 1201)
        vertex = 6.237
        y = 800 - 10 * (x - vertex)**2
        u = fit_uts(x, y)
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
        self.assertAlmostEqual(fit_uts(x, 800 - (x - 5)**2)['strain_pct'], 5.)


if __name__ == '__main__':
    unittest.main()
