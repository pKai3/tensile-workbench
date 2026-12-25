"""Synthetic parity of offset yield, raw elastic fits and the shared curve."""
from unittest.mock import patch
import unittest

import numpy as np

from tensile_curve_fit import fit_engineering_curve, evaluate_engineering_fit
from tensile_properties import specimen_calculation, specimen_uts, _offset_yield_crossing, stress_fit_diagnostics
from tensile_inspector import uts_inspection_figure
from tensile_uts import fit_uts


def synthetic_record(*, smooth=True):
    x = np.linspace(0., 12., 601)
    y = np.where(x <= .5, 1000*x, 500 + 35*(x-.5) - 3*(x-.5)**2)
    y += np.random.default_rng(91).normal(0., .5, len(x))
    y[0] = 0.
    return {'sample': 'synthetic', 'source_file': 'synthetic.csv',
            'source_sha256': '1'*64, 'strain_pct': x, 'stress_mpa': y,
            '_uts_processing': {'smooth': smooth}}


class SharedYieldCurveTests(unittest.TestCase):
    def test_yield_is_on_same_curve_and_offset_line_elastic_fit_remains_raw(self):
        record = synthetic_record()
        calc = specimen_calculation(record)
        raw = specimen_calculation({**record, '_uts_processing': {'smooth': False}})
        p = calc['properties']
        self.assertEqual(p['Yield status'], 'resolved')
        self.assertEqual(p['Fitted E (GPa)'], raw['properties']['Fitted E (GPa)'])
        self.assertEqual(p['Elastic intercept (MPa)'], raw['properties']['Elastic intercept (MPa)'])
        np.testing.assert_array_equal(calc['elastic_mask'], raw['elastic_mask'])
        strain = p['Yield strain (%)']
        stress = evaluate_engineering_fit(calc['uts']['engineering_fit'], strain)[0]
        self.assertAlmostEqual(float(stress), p['Yield (MPa)'], places=9)
        offset = 1000*p['Fitted E (GPa)']*(strain/100-.002) + p['Elastic intercept (MPa)']
        self.assertAlmostEqual(offset, p['Yield (MPa)'], places=8)
        self.assertLess(strain, calc['uts']['loading_end_pct'])

    def test_full_fit_is_reused_but_settings_and_source_invalidate(self):
        record = synthetic_record()
        with patch('tensile_properties.fit_uts', wraps=fit_uts) as calculate:
            first = specimen_uts(record, include_curve=True)
            self.assertIs(first, specimen_calculation(record)['uts'])
            self.assertIs(first, specimen_uts(record, include_curve=True))
            compact = specimen_uts(record)
            self.assertNotIn('curve', compact)
            self.assertNotIn('engineering_fit', compact)
            self.assertEqual(calculate.call_count, 1)
            record['_uts_processing'] = {'smooth': False}
            second = specimen_uts(record, include_curve=True)
            self.assertIsNot(second, first)
            record['source_sha256'] = '2'*64
            specimen_uts(record, include_curve=True)
            self.assertEqual(calculate.call_count, 3)

    def test_crossing_chooses_downward_root_and_never_bridges_a_gap(self):
        # E=100 MPa means an offset-line slope of 1 MPa/pp and intercept zero.
        x = np.arange(7., dtype=float)
        fit = fit_engineering_curve(x, x + [2, 1, -1, 1, -1, 1, 2], smooth=False)
        root, stress = _offset_yield_crossing({'engineering_fit': fit}, 100., .2, .1, 6.)
        self.assertAlmostEqual(root, 1.5)
        self.assertAlmostEqual(stress, 1.5)
        root, _ = _offset_yield_crossing({'engineering_fit': fit}, 100., .2, 2., 6.)
        self.assertAlmostEqual(root, 3.5)
        gap = fit_engineering_curve([0., 1., np.nan, 3., 4.], [2., 2., np.nan, 2., 3.], smooth=False)
        with self.assertRaisesRegex(ValueError, 'no valid'):
            _offset_yield_crossing({'engineering_fit': gap}, 100., .2, .1, 4.)

    def test_unresolved_peak_does_not_remove_offset_yield_support(self):
        record = synthetic_record(smooth=False)
        record['stress_mpa'] = np.where(record['strain_pct'] <= .5,
                                       1000*record['strain_pct'], 500+20*(record['strain_pct']-.5))
        calc = specimen_calculation(record)
        self.assertTrue(np.isnan(calc['properties']['UTS (MPa)']))
        self.assertEqual(calc['properties']['Yield status'], 'resolved')
        self.assertIn('engineering_fit', calc['uts'])

    def test_segment_diagnostics_pool_actual_local_scales_and_residuals(self):
        import json
        from tensile_inspector import uts_fit_diagnostics_html
        rng = np.random.default_rng(32)
        a, b = np.linspace(0., 1., 101), np.linspace(2., 4., 61)
        shared = fit_engineering_curve(np.r_[a, np.nan, b],
            np.r_[50*a + rng.normal(0., .2, len(a)), np.nan,
                  100+20*b + rng.normal(0., 2., len(b))])
        fit = {'engineering_fit': shared, 'settings': {'smooth': True}}
        diagnostics = stress_fit_diagnostics(fit)
        self.assertEqual(diagnostics['segment_count'], 2)
        self.assertTrue(np.isnan(diagnostics['noise_sigma_mpa']))
        pieces = shared['segments']
        local = np.concatenate([piece['noise_sigma_mpa']/np.sqrt(piece['precision_weights']) for piece in pieces])
        self.assertAlmostEqual(diagnostics['noise_sigma_median_mpa'], np.median(local))
        self.assertAlmostEqual(diagnostics['noise_sigma_min_mpa'], local.min())
        self.assertAlmostEqual(diagnostics['noise_sigma_max_mpa'], local.max())
        residuals = np.concatenate([piece['spline'](piece['x'])-piece['measured_y'] for piece in pieces])
        self.assertAlmostEqual(diagnostics['residual_unweighted_rms'], np.sqrt(np.mean(residuals**2)))
        audit = json.loads(diagnostics['segment_diagnostics'])
        self.assertEqual([item['points'] for item in audit], [len(a), len(b)])
        html = uts_fit_diagnostics_html(fit)
        self.assertIn('2 independently fitted acquisition segments', html)
        self.assertIn('Segment 1', html)
        self.assertIn('Segment 2', html)

    def test_valid_yield_survives_later_strain_dropout_or_gap(self):
        baseline = specimen_calculation(synthetic_record())['properties']
        for dropout in (True, False):
            with self.subTest(dropout=dropout):
                record = synthetic_record()
                if dropout:
                    record['strain_pct'][record['strain_pct'] > 2.] = np.nan
                else:
                    record['strain_pct'][101] = np.nan  # One missing reading at 2.02%.
                calc = specimen_calculation(record)
                p, fit = calc['properties'], calc['uts']
                self.assertEqual(p['Fitted E (GPa)'], baseline['Fitted E (GPa)'])
                self.assertEqual(p['Yield status'], 'resolved')
                self.assertTrue(.5 < p['Yield strain (%)'] < .9)
                stress = evaluate_engineering_fit(fit['engineering_fit'], p['Yield strain (%)'])[0]
                self.assertAlmostEqual(float(stress), p['Yield (MPa)'], places=8)
                self.assertAlmostEqual(p['Yield (MPa)'], 1000*p['Fitted E (GPa)']
                    * (p['Yield strain (%)']/100-.002) + p['Elastic intercept (MPa)'], places=8)
                if dropout:
                    self.assertTrue(np.isnan(p['UTS (MPa)']))
                    self.assertTrue(np.isnan(evaluate_engineering_fit(fit['engineering_fit'], 2.02)[0]))
                else:
                    self.assertTrue(np.isfinite(p['UTS (MPa)']))
                    self.assertGreater(len(fit['engineering_fit']['support']), 1)
                    self.assertTrue(np.isnan(evaluate_engineering_fit(fit['engineering_fit'], 2.02)[0]))

    def test_review_plot_preserves_gap_narrower_than_display_grid(self):
        from tensile_uts import fit_uts
        x = np.array([0., .1, .2, .3, .4, np.nan, .40001, .5, .6, .7, .8])
        y = 100.-100.*(x-.6)**2
        fit = fit_uts(x, y, include_curve=True)
        figure = uts_inspection_figure({'strain_pct': x, 'stress_mpa': y}, fit, full_curve=True)
        separator = 100.*np.log1p(.400005/100.)
        for name in ('Spline true stress', 'Spline derivative'):
            trace = next(trace for trace in figure.data if trace.name == name)
            rows = np.flatnonzero(np.isclose(np.asarray(trace.x), separator, rtol=0., atol=1e-12))
            self.assertEqual(len(rows), 1)
            self.assertTrue(np.isnan(np.asarray(trace.y)[rows[0]]))
            self.assertFalse(trace.connectgaps)

    def test_raw_mode_has_no_fitted_duplicate_or_invented_peak_derivative(self):
        record = synthetic_record(smooth=False)
        fit = specimen_uts(record, include_curve=True)
        figure = uts_inspection_figure(record, fit, full_curve=True)
        traces = {trace.name: trace for trace in figure.data}
        self.assertNotIn('Spline true stress', traces)
        self.assertNotIn('Filtered true stress', traces)
        self.assertIn('Raw-stress derivative', traces)
        self.assertIn('Calc UTS', traces)
        _, slope = evaluate_engineering_fit(fit['engineering_fit'], fit['strain_pct'])
        self.assertTrue(np.isnan(slope))
        rate = np.asarray(traces['Raw-stress derivative'].y, float)
        self.assertGreater(np.isfinite(rate).sum(), len(record['strain_pct']))
