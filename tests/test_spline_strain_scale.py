"""Strain-scale smoothing preserves broad structure and shared analytic slopes."""
import unittest
from tests.widget_fixture import WidgetTestCase
import numpy as np
from scipy.interpolate import make_smoothing_spline
from tensile.analysis.curve_fit import fit_engineering_curve, evaluate_engineering_fit, engineering_fit_roots
from tensile.storage.settings import uts_processing
from tensile.analysis.uts import fit_uts


class SplineStrainScaleTests(WidgetTestCase):
    def test_matches_weighted_natural_spline_and_analytic_derivative(self):
        x=np.linspace(1,9,1201);y=800-2*(x-5)**2+.2*np.sin(180*x)
        fit=fit_engineering_curve(x,y,spline_scale_pct=.5,spline_adaptive=False)
        span=x[-1]-x[0];u=(x-x[0])/span
        w=np.r_[np.diff(u)[0]/2,(u[2:]-u[:-2])/2,np.diff(u)[-1]/2]
        center=np.average(y,weights=w)
        expected=make_smoothing_spline(u,y-center,w=w,lam=(.5/(2*np.pi*span))**4)
        q=np.linspace(1,9,701);s,d=evaluate_engineering_fit(fit,q)
        np.testing.assert_allclose(s,expected((q-x[0])/span)+center,atol=1e-9)
        np.testing.assert_allclose(d,expected((q-x[0])/span,nu=1)/span,atol=1e-8)
        self.assertTrue(np.isnan(fit['noise_sigma_mpa']))

    def test_same_scale_is_insensitive_to_acquisition_density(self):
        def signal(x):return 800-2*(x-5)**2+.2*np.sin(180*x)
        x=np.linspace(1,9,2001)
        dense=np.unique(np.r_[x,np.linspace(3,4,8001)])
        a=fit_engineering_curve(x,signal(x),spline_scale_pct=.5,spline_adaptive=False)
        b=fit_engineering_curve(dense,signal(dense),spline_scale_pct=.5,spline_adaptive=False)
        q=np.linspace(1.3,8.7,501)
        sa,da=evaluate_engineering_fit(a,q);sb,db=evaluate_engineering_fit(b,q)
        np.testing.assert_allclose(sa,sb,atol=.002)
        np.testing.assert_allclose(da,db,atol=.03)

    def test_preserves_two_broad_maxima_while_suppressing_small_ripples(self):
        x=np.linspace(1,10,9001)
        broad=700+50*np.exp(-((x-3)/.8)**2)+45*np.exp(-((x-7)/1.1)**2)
        y=broad+.15*np.sin(220*x)
        fit=fit_uts(x,y,smoothing_method='spline',include_curve=True)
        maxima=fit['crossings']
        self.assertEqual(len(maxima),2)
        self.assertAlmostEqual(maxima[0]['strain_pct'],3,delta=.03)
        self.assertAlmostEqual(maxima[1]['strain_pct'],7,delta=.03)
        self.assertGreater(maxima[0]['stress_mpa'],maxima[1]['stress_mpa'])
        self.assertAlmostEqual(fit['strain_pct'],3,delta=.03)
        q=np.array([v['strain_pct']for v in maxima]);s,d=evaluate_engineering_fit(fit['engineering_fit'],q)
        np.testing.assert_allclose(d,0,atol=1e-8)
        np.testing.assert_allclose(s,[v['stress_mpa']for v in maxima])

    def test_automatic_guard_reduces_smoothing_at_a_sharp_drop(self):
        x=np.linspace(1,10,9001)
        y=700+.4*x-50*np.maximum(x-7,0)**.7
        manual=fit_engineering_curve(x,y,spline_scale_pct=.5,spline_adaptive=False)
        auto=fit_engineering_curve(x,y,spline_scale_pct=.5,spline_adaptive=True)
        p=auto['segments'][0];m=manual['segments'][0]
        self.assertGreater(m['spline_local_peak_overshoot_mpa'],m['spline_peak_guard_limit_mpa'])
        self.assertGreater(p['spline_scale_reductions'],0)
        self.assertLess(p['spline_effective_scale_pct'],.5)
        self.assertLessEqual(p['spline_local_peak_overshoot_mpa'],p['spline_peak_guard_limit_mpa'])
        self.assertGreaterEqual(p['spline_effective_scale_pct'],.05)

    def test_unmet_peak_guard_stops_at_floor_and_requires_review(self):
        x=np.linspace(1,10,9001)
        y=700+.4*x-100*np.maximum(x-7,0)**.7
        fit=fit_uts(x,y,smoothing_method='spline',include_curve=True)
        piece=fit['engineering_fit']['segments'][0]
        self.assertAlmostEqual(piece['spline_effective_scale_pct'],.05)
        self.assertFalse(piece['spline_peak_guard_satisfied'])
        self.assertGreater(piece['spline_local_peak_overshoot_mpa'],piece['spline_peak_guard_limit_mpa'])
        self.assertTrue(any('minimum scale' in reason for reason in fit['review_reasons']))

    def test_legacy_strength_does_not_control_application_spline(self):
        x=np.linspace(1,9,1601);y=800-2*(x-5)**2+.2*np.sin(180*x)
        a=fit_uts(x,y,smoothing_method='spline',smoothing_strength=1,include_curve=True)
        b=fit_uts(x,y,smoothing_method='spline',smoothing_strength=100,include_curve=True)
        for aa,bb in zip(a['curve'],b['curve']):np.testing.assert_array_equal(aa,bb)
        self.assertEqual(a['settings']['spline_scale_pct'],.5)
        self.assertTrue(a['settings']['spline_adaptive'])

    def test_settings_migrate_without_reinterpreting_or_mutating_saved_strength(self):
        saved={'uts_processing':{'smoothing_method':'spline','smoothing_strength':15}}
        settings=uts_processing(saved)
        self.assertEqual(settings['spline_scale_pct'],.5)
        self.assertEqual(settings['smoothing_strength'],15)
        self.assertNotIn('spline_scale_pct',saved['uts_processing'])
        for bad in ({'spline_scale_pct':0},{'spline_scale_pct':True},{'spline_adaptive':'yes'}):
            with self.subTest(bad=bad),self.assertRaises(ValueError):uts_processing({'uts_processing':bad})
