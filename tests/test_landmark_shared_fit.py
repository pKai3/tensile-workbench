"""Landmark hardening must be the derivative of the aligned specimen fits."""
from copy import deepcopy
from contextlib import redirect_stdout
import io
from pathlib import Path
import tempfile
import unittest
from tests.widget_fixture import WidgetTestCase
from unittest.mock import patch

import numpy as np
from scipy.interpolate import PPoly

import tensile.analysis.core as core
from tensile.plotting.considere import compute_considere
from tensile.analysis.curve_fit import evaluate_engineering_fit
from tensile.analysis.landmark_fit import compose_landmark_fit
from tensile.analysis.uts import evaluate_uts_fit


def specimen(peak=6., height=800., curvature=12., support=(1., 9.)):
    a, b = support
    poly = PPoly([[0.], [-curvature], [2*curvature*(peak-a)],
                  [height-curvature*(a-peak)**2]], [a, b], extrapolate=False)
    shared = {'smooth': True, 'segments': [dict(spline=poly, domain=(a, b), x=np.array([a, b]))]}
    return dict(engineering_fit=shared, strain_pct=peak, stress_mpa=height, settings={'smooth': True})


def model(components, target=(0., 2., 6.), transforms=((1., 0.), (1., 0.))):
    x = np.linspace(0, target[-1], 101)
    return dict(knots=target, fit_components=components, fit_stage_transforms=transforms,
                x=x, y=np.minimum(1150*x, 800.), mean_uts=800.)


class LandmarkSharedFitTests(WidgetTestCase):
    def test_identical_contributors_preserve_their_curve_and_derivative_without_refitting(self):
        source = specimen()
        mean = model([dict(fit=source, knots=(0., 2., 6.)) for _ in range(3)])
        with patch.object(core, 'fit_uts', side_effect=AssertionError('Synthetic mean was smoothed')):
            fit = core.shared_landmark_fit(mean, {'smoothing_strength': 20.})
        x = np.linspace(1., 6., 331)
        expected = evaluate_uts_fit(source, x)
        actual = evaluate_uts_fit(fit, x)
        np.testing.assert_allclose(actual, expected, atol=1e-10)
        self.assertAlmostEqual(fit['strain_pct'], 6.)

    def test_mean_derivative_includes_each_strain_mapping_and_stage_stress_scale(self):
        items = [dict(fit=specimen(peak=5., height=770.), knots=(0., 1.5, 5.)),
                 dict(fit=specimen(peak=7., height=830.), knots=(0., 2.5, 7.))]
        mean = model(items, transforms=((1., 0.), (1.1, -80.)))
        fit = compose_landmark_fit(mean, {})
        x = np.linspace(2.1, 6., 77)
        stresses, slopes = [], []
        for item in items:
            a, b = item['knots'][1:]
            scale = (b-a)/4.
            y, dy = evaluate_uts_fit(item['fit'], a+(x-2.)*scale)
            stresses.append(y)
            slopes.append(dy*scale)
        y, dy = evaluate_uts_fit(fit, x)
        np.testing.assert_allclose(y, 1.1*np.mean(stresses, axis=0)-80., atol=1e-9)
        np.testing.assert_allclose(dy, 1.1*np.mean(slopes, axis=0), atol=1e-9)
        self.assertAlmostEqual(dy[-1], 0., places=9)
        # Independently differentiate the constructed stress, including scaling.
        delta = 1e-5
        numerical = (evaluate_uts_fit(fit, x[:-1]+delta)[0]-evaluate_uts_fit(fit, x[:-1]-delta)[0])/(2*delta)
        np.testing.assert_allclose(dy[:-1], numerical, atol=1e-7)

    def test_missing_contributor_support_leaves_gap_instead_of_changing_population(self):
        complete = specimen()
        broken = deepcopy(complete)
        poly = broken['engineering_fit']['segments'][0]['spline']
        broken['engineering_fit']['segments'] = [dict(spline=poly, domain=span, x=np.array(span))
                                                  for span in ((1., 3.), (4., 9.))]
        mean = model([dict(fit=fit, knots=(0., 2., 6.)) for fit in (complete, broken)])
        fit = compose_landmark_fit(mean, {})
        y, dy = evaluate_uts_fit(fit, np.array([2.5, 3.5, 4.5]))
        self.assertTrue(np.isnan(y[1]) and np.isnan(dy[1]))
        self.assertTrue(np.isfinite(y[[0, 2]]).all())

    def test_considere_retains_elastic_stress_and_shares_plastic_derivative_with_wh(self):
        mean = model([dict(fit=specimen(), knots=(0., 2., 6.))])
        kwargs = dict(youngs_modulus_mpa=115000., num_points=400, min_plastic_strain_percent=.2)
        wh = core.compute_landmark_work_hardening_curve(mean, **kwargs)
        co = compute_considere(core, mean, **kwargs)
        count = len(co['strain'])-len(wh[0])
        self.assertGreater(count, 0)
        self.assertEqual(co['strain'][0], 0.)
        self.assertEqual(co['stress'][0], 0.)
        self.assertTrue(np.isnan(co['rate'][:count]).all())
        valid = np.isfinite(wh[1])
        np.testing.assert_allclose(wh[2], co['stress'][count:])
        np.testing.assert_allclose(wh[1][valid]/(1+wh[1][valid]/115000), co['rate'][count:][valid])
        self.assertAlmostEqual(co['uts_residual'], 0., places=9)

    def test_real_preparation_path_never_refits_mean_or_depends_on_stage_sampling(self):
        from selection_fixture import make_fixture
        from tensile.app.workbench import PreviewSession
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            root = Path(directory)
            project = make_fixture(root)
            session = PreviewSession(root, project=project)
            spec = session.graphs[0]
            records = session.included_records(['Alloy A'], spec)
            fits = []
            with patch.object(session.engine, 'fit_uts', side_effect=AssertionError('Mean was refitted')):
                for count in (19, 400):
                    models, *_ = session.engine.prepare_average_curves(spec, records,
                        landmark_points_per_stage=count, prepeak_only=True)
                    mean = models['Alloy A']['landmark']
                    self.assertEqual(len(mean['fit_components']), 3)
                    fits.append(session.engine.shared_landmark_fit(mean, session.uts_settings()))
            start = max(f['engineering_fit']['x'][0] for f in fits)
            x = np.linspace(start, fits[0]['strain_pct'], 143)
            np.testing.assert_allclose(evaluate_uts_fit(fits[0], x), evaluate_uts_fit(fits[1], x),
                                       atol=1e-8, rtol=1e-10)

    def test_raw_peak_corner_does_not_become_smooth_after_alignment(self):
        from tensile.analysis.uts import fit_uts
        x = np.array([2., 3., 4., 5., 6., 7., 8.])
        source = fit_uts(x, [400., 500., 600., 700., 600., 500., 400.], smooth=False, include_curve=True)
        mean = model([dict(fit=source, knots=(0., 3., 5.))], target=(0., 3., 5.))
        fit = compose_landmark_fit(mean, {})
        self.assertEqual(fit['strain_pct'], 5.)
        self.assertTrue(np.isnan(evaluate_uts_fit(fit, np.array([5.]))[1][0]))
        result = compute_considere(core, {**mean, 'uts_fit': fit}, youngs_modulus_mpa=115000.)
        self.assertIsNone(result['intersection'])

    def test_mixed_sg_and_spline_group_preserves_each_methods_own_slope(self):
        from tensile.analysis.uts import fit_uts
        x=np.linspace(1,10,2001)
        items=[]
        for method,peak in (('savgol',5.),('spline',7.)):
            fit=fit_uts(x,800-4*(x-peak)**2+.1*np.sin(80*x),smoothing_method=method)
            items.append(dict(fit=fit,knots=(0.,2.,fit['strain_pct'])))
        mean=model(items,transforms=((1.,0.),(1.1,-80.)))
        fit=compose_landmark_fit(mean,{})
        q=np.linspace(2.1,5.9,137);values=[];slopes=[]
        for item in items:
            a,b=item['knots'][1:];scale=(b-a)/4
            y,d=evaluate_uts_fit(item['fit'],a+scale*(q-2))
            values.append(y);slopes.append(d*scale)
        y,d=evaluate_uts_fit(fit,q)
        np.testing.assert_allclose(y,1.1*np.mean(values,axis=0)-80,atol=1e-8)
        np.testing.assert_allclose(d,1.1*np.mean(slopes,axis=0),atol=1e-8)


if __name__ == '__main__':
    unittest.main()
