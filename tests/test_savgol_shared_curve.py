"""Direct SG stress fitting, shared consumers, and honest review diagnostics."""
import unittest
from unittest.mock import patch
import numpy as np
from scipy.signal import savgol_filter
from tensile_curve_fit import _savgol_piece, fit_engineering_curve, evaluate_engineering_fit
from tensile_settings import uts_processing
from tensile_uts import fit_uts
import tensile_core as core
from tensile_considere import compute_considere


class SavgolSharedCurveTests(unittest.TestCase):
    def test_standard_sg_projection_matches_scipy_including_end_windows(self):
        x=np.linspace(2,10,801)
        y=800-4*(x-6)**2+.2*np.sin(83*x)
        for order in (1,2,3,4,5):
            with self.subTest(order=order):
                curve,d=_savgol_piece(x,y,np.ones(len(x)),.75,order)
                expected=savgol_filter(y,d['sg_window_points'],order,mode='interp')
                np.testing.assert_allclose(curve(x),expected,atol=1e-6,rtol=1e-8)
                self.assertTrue(np.isnan(d['noise_sigma_mpa']))
                slope=savgol_filter(y,d['sg_window_points'],order,deriv=1,delta=x[1]-x[0],mode='interp')
                np.testing.assert_allclose(d['slope_curve'](x),slope,atol=1e-6,rtol=1e-6)
                np.testing.assert_allclose(d['sg_coefficients'][0],curve(x),atol=1e-10)
                np.testing.assert_allclose(d['sg_coefficients'][1],d['slope_curve'](x),atol=1e-10)

    def test_wide_high_order_sg_reproduces_polynomial_without_anchor(self):
        x=np.linspace(1,10,10001)
        y=700+2*x-.3*x*x+.002*x**5
        curve,d=_savgol_piece(x,y,np.ones(len(x)),5.,5)
        np.testing.assert_allclose(curve(x),y,atol=1e-8)
        np.testing.assert_allclose(d['slope_curve'](x[2:-2]),2-.6*x[2:-2]+.01*x[2:-2]**4,atol=1e-5)
        self.assertGreater(d['sg_window_points'],5000)

    def test_direct_sg_removes_peak_noise_without_reanchoring_to_raw_maximum(self):
        x=np.linspace(2,10,4001)
        y=800-4*(x-6)**2+.2*np.sin(80*x)
        fit=fit_uts(x,y,include_curve=True,sg_window_pct=.75)
        self.assertEqual(fit['method'],'savgol')
        self.assertLess(fit['stress_mpa'],np.max(y)-.1)
        self.assertAlmostEqual(fit['stress_mpa'],800,delta=.03)
        self.assertTrue(np.isnan(fit['engineering_fit']['noise_sigma_mpa']))
        # Latent spline strength cannot affect the SG curve.
        other=fit_uts(x,y,include_curve=True,smoothing_strength=100,sg_window_pct=.75)
        np.testing.assert_array_equal(fit['curve'][1],other['curve'][1])

    def test_both_methods_share_exact_fit_between_wh_and_considere(self):
        x=np.linspace(2,10,801);y=800-4*(x-6.023)**2+.01*np.sin(x*29)
        for method in ('savgol','spline'):
            with self.subTest(method=method):
                fit=fit_uts(x,y,include_curve=True,smoothing_method=method)
                model={'x':x,'y':y,'knots':(2.,3.,fit['loading_end_pct']), 'mean_uts':fit['stress_mpa'],'uts_fit':fit}
                with patch.object(core,'fit_uts',side_effect=AssertionError('Unexpected independent fit')):
                    wh=core.compute_work_hardening_curve(x,y,uts_fit=fit,youngs_modulus_mpa=115000,num_points=400)
                    con=compute_considere(core,model,youngs_modulus_mpa=115000,num_points=400)
                np.testing.assert_allclose(wh[2],con['stress'])
                np.testing.assert_allclose(wh[1]/(1+wh[1]/115000),con['rate'])
                self.assertAlmostEqual(con['uts_residual'],0,places=6)

    def test_settings_default_migration_validation_and_group_override(self):
        self.assertEqual(uts_processing({})['smoothing_method'],'savgol')
        self.assertNotIn('peak_tolerance_pct',uts_processing({}))
        self.assertNotIn('peak_tolerance_pct',uts_processing({'uts_processing':{'peak_tolerance_pct':1.}}))
        migrated=uts_processing({'uts_processing':{'smoothing_strength':15,'window_pct':1.2,'poly_order':3}})
        self.assertEqual(migrated['sg_window_pct'],.75)
        self.assertEqual(migrated['sg_poly_order'],2)
        self.assertEqual(migrated['smoothing_strength'],15)
        for bad in ({'sg_window_pct':0},{'sg_poly_order':2.5},{'sg_poly_order':True},{'smoothing_method':'unknown'}):
            with self.subTest(bad=bad),self.assertRaises(ValueError):uts_processing({'uts_processing':bad})
        project={'uts_processing':{'sg_window_pct':1.},'uts_processing_group_overrides':{'A':{'smoothing_method':'spline'}}}
        self.assertEqual(uts_processing(project,'A')['smoothing_method'],'spline')
        self.assertEqual(uts_processing(project,'B')['smoothing_method'],'savgol')

    def test_confirmed_recoil_trims_entire_returning_branch(self):
        x=np.linspace(2,9,701);y=800-4*(x-6)**2
        x=np.r_[x,np.linspace(8.999,8.88,140)]
        y=np.r_[y,np.linspace(y[-1]-5,550,140)]
        for method in ('savgol','spline'):
            fit=fit_uts(x,y,smoothing_method=method,include_curve=True)
            self.assertAlmostEqual(fit['strain_pct'],6,delta=.01)
            self.assertEqual(fit['fit_rows'][-1],700)
            self.assertEqual(fit['reversal_count'],1)
            self.assertTrue(any('Strain reversal' in note for note in fit['review_reasons']))

    def test_zero_and_multiple_crossings_remain_explicit(self):
        x=np.linspace(2,10,2001)
        unresolved=fit_uts(x,500+10*x)
        self.assertEqual(unresolved['strain_pct'], 10.)
        self.assertFalse(unresolved['crossing_resolved'])
        self.assertEqual(unresolved['downward_crossing_count'],0)
        self.assertFalse(unresolved['reason'])
        self.assertIn('maximum_fallback', unresolved['selection_kind'])
        fit=fit_uts(x,800-.2*((x-4)*(x-8))**2)
        self.assertGreater(fit['downward_crossing_count'],1)
        self.assertTrue(any('highest-stress crossing' in note for note in fit['review_reasons']))

    def test_highest_crossing_ignores_retired_allowances(self):
        x=np.linspace(2,10,4001)
        # Test both half-percent and sub-0.1% lower secondary peaks.
        for tilt in (1., .1):
            y=800-.4*((x-4)*(x-8))**2-tilt*(x-4)
            for method in ('savgol','spline'):
                for retired in (0., .1, 1.):
                    with self.subTest(tilt=tilt,method=method,retired=retired):
                        fit=fit_uts(x,y,smoothing_method=method,peak_tolerance_pct=retired,include_curve=True)
                        self.assertLess(fit['strain_pct'],5)
                        self.assertEqual(fit['stress_mpa'],max(c['stress_mpa'] for c in fit['crossings']))
                        self.assertEqual(fit['stress_mpa'],fit['highest_crossing_stress_mpa'])
                        self.assertNotIn('peak_tolerance_pct',fit['settings'])
                        value,slope=evaluate_engineering_fit(fit['engineering_fit'],np.array([fit['strain_pct']]))
                        self.assertAlmostEqual(value[0],fit['stress_mpa'])
                        self.assertAlmostEqual(slope[0],0.,places=9)
                        self.assertEqual(sum(c['selected'] for c in fit['crossings']),1)

    def test_saved_group_allowance_cannot_restore_retired_selection(self):
        from copy import deepcopy
        project={'uts_processing':{'peak_tolerance_pct':1.,'sg_window_pct':.55},
                 'uts_processing_group_overrides':{'A':{'peak_tolerance_pct':.1}}}
        saved=deepcopy(project)
        for group in ('A','B'):
            settings=uts_processing(project,group)
            self.assertNotIn('peak_tolerance_pct',settings)
            self.assertEqual(settings['sg_window_pct'],.55)
        self.assertEqual(project,saved)

    def test_sg_slope_is_not_taken_from_display_interpolator(self):
        x=np.linspace(2,10,4001);y=800-4*(x-6)**2+.2*np.sin(80*x)
        fit=fit_engineering_curve(x,y,smoothing_method='savgol',sg_window_pct=.75)
        piece=fit['segments'][0]
        _,slope=evaluate_engineering_fit(fit,x)
        np.testing.assert_allclose(slope,piece['sg_coefficients'][1])
        self.assertGreater(np.max(abs(slope-piece['spline'](x,nu=1))),.1)
        self.assertEqual(piece['spline'].c.shape[0],2)  # Connecting lines, no cubic.

    def test_sg_keeps_missing_support_missing(self):
        x=np.r_[np.linspace(2,4,31),np.nan,np.linspace(6,9,31)]
        fit=fit_engineering_curve(x,500+10*x,smoothing_method='savgol')
        self.assertEqual(len(fit['segments']),2)
        y,d=evaluate_engineering_fit(fit,np.array([3.,5.,7.]))
        self.assertTrue(np.isnan(y[1]) and np.isnan(d[1]))
        np.testing.assert_allclose(d[[0,2]],10,atol=1e-9)

    def test_supported_sg_crossing_in_shifted_end_window_is_flagged(self):
        x=np.linspace(2,6.1,1001);y=800-4*(x-6)**2
        fit=fit_uts(x,y,sg_window_pct=.4)
        self.assertAlmostEqual(fit['strain_pct'],6,places=7)
        self.assertTrue(any('SG end window' in note for note in fit['review_reasons']))
