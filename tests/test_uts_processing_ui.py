from contextlib import redirect_stdout
from copy import deepcopy
import io
from pathlib import Path
import tempfile
import unittest
from tests.widget_fixture import WidgetTestCase
from unittest.mock import patch

import numpy as np

from selection_fixture import make_fixture
from tensile.plotting.considere import FAMILY
from tensile.ui.inspector import uts_inspection_figure
from tensile.analysis.uts import evaluate_uts_fit
from tensile.storage.settings import UTS_DEFAULTS
from tensile.storage.project import validate_project


class UtsProcessingControlsTests(WidgetTestCase):
    def test_method_controls_preview_save_and_propagate_to_plot_policy(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp)
            make_fixture(root)
            app = self.make_workbench(root)
            self.addCleanup(app.tables.clear)
            app.tables.show_group_uts()
            view = app.tables.uts_review
            c = view.uts_controls
            rows = view.uts_preprocessing.children[0].children
            positions = {key: next(i for i, row in enumerate(rows) if control in getattr(row, 'children', ()))
                         for key, control in c.items() if key in ('modulus_gpa', 'despike', 'median', 'smooth')}
            self.assertLess(positions['modulus_gpa'], positions['despike'])
            self.assertLess(positions['despike'], positions['median'])
            self.assertLess(positions['median'], positions['smooth'])
            self.assertEqual(c['smoothing_method'].value, 'savgol')
            self.assertEqual(c['smoothing_strength'].layout.display, 'none')
            self.assertFalse(c['sg_window_pct'].disabled)
            c['sg_window_pct'].value = 1.1
            c['sg_poly_order'].value = 3
            self.assertNotIn('peak_tolerance_pct', c)
            view.uts_preview.click()
            self.assertNotIn('uts_processing', app.store.data)
            self.assertTrue(all(e['calculation']['fit']['settings']['sg_window_pct'] == 1.1 for e in view.entries))
            view.uts_apply.click()
            state, spec = app.state(), app._current()['definition']
            policy = app.session._wh_settings(state, spec)['wh_filter_settings']['processing']
            self.assertEqual(policy['smoothing_method'], 'savgol')
            self.assertEqual(policy['sg_window_pct'], 1.1)
            self.assertEqual(policy['sg_poly_order'], 3)
            self.assertNotIn('peak_tolerance_pct', policy)
            c['smoothing_method'].value = 'spline'
            self.assertEqual(c['sg_window_pct'].layout.display, 'none')
            self.assertTrue(c['smoothing_strength'].disabled)
            self.assertFalse(c['spline_scale_pct'].disabled)
            c['spline_scale_pct'].value = .75
            c['spline_adaptive'].value = False
            view.uts_apply.click()
            self.assertEqual(app.session._wh_settings(state, spec)['wh_filter_settings']['processing']['smoothing_method'], 'spline')
            self.assertEqual(app.store.data['uts_processing']['sg_window_pct'], 1.1)
            self.assertEqual(app.store.data['uts_processing']['spline_scale_pct'], .75)
            self.assertFalse(app.store.data['uts_processing']['spline_adaptive'])
            self.assertEqual(app.session._wh_settings(state, spec)['wh_filter_settings']['processing']['spline_scale_pct'], .75)
            self.assertNotIn('peak_tolerance_pct', app.store.data['uts_processing'])

    def test_derivative_outlier_does_not_control_default_display_bounds(self):
        import plotly.graph_objects as go
        from tensile.ui.yield_review import GroupYieldReview
        for log in (False, True):
            figure = go.Figure([
                go.Scatter(x=[0., 4., 8.], y=[0., 700., 750.], name='Raw true stress'),
                go.Scatter(x=[1., 4., 8.], y=[40000., 800., -16000000.], name='Fitted derivative'),
                go.Scatter(x=[4.], y=[800.], name='Calc UTS')])
            if log:
                figure.update_yaxes(type='log')
            original = figure.to_json()
            bounds = GroupYieldReview._uts_ranges(figure)
            all_bounds = GroupYieldReview._uts_ranges(figure, all_values=True)
            self.assertEqual(bounds[0], all_bounds[0])
            lo, hi = 10**np.asarray(bounds[1]) if log else bounds[1]
            self.assertLess(hi, 6000.)
            self.assertGreaterEqual(hi, 800.)
            if not log:
                self.assertGreater(lo, -2000.)
                self.assertLess(all_bounds[1][0], -16000000.)
            else:
                self.assertGreater(10**all_bounds[1][1], 40000.)
            self.assertEqual(figure.to_json(), original)

    def test_all_values_reuses_traces_without_refitting_or_saving(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp)
            make_fixture(root)
            app = self.make_workbench(root)
            self.addCleanup(app.tables.clear)
            app.tables.show_group_uts()
            view = app.tables.uts_review
            view.uts_extent.value = 'full'
            saved = deepcopy(app.store.data)
            figures = [e['figure'] for e in view.entries]
            before = [[np.asarray(t.y).copy() for t in f.data] for f in figures]
            bounded = [tuple(f.layout.yaxis.range) for f in figures]
            self.assertIn('Derivative values extend', view.uts_range_note.value)
            with patch('tensile_yield_review.specimen_uts', side_effect=AssertionError('Unexpected refit')):
                view.uts_all_values.value = True
                for figure in figures:
                    values = np.concatenate([np.asarray(t.y, float) for t in figure.data])
                    self.assertLessEqual(figure.layout.yaxis.range[0], np.nanmin(values))
                    self.assertGreaterEqual(figure.layout.yaxis.range[1], np.nanmax(values))
                self.assertEqual(view.uts_range_note.value, '')
                view.uts_all_values.value = False
            self.assertEqual([tuple(f.layout.yaxis.range) for f in figures], bounded)
            for entry, figure, arrays in zip(view.entries, figures, before):
                self.assertIs(entry['figure'], figure)
                for trace, original in zip(figure.data, arrays):
                    np.testing.assert_array_equal(trace.y, original)
            self.assertEqual(app.store.data, saved)

    def test_matched_instron_uts_marker_uses_csv_peak_and_yield_review_colours(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp)
            make_fixture(root)
            app = self.make_workbench(root)
            self.addCleanup(app.tables.clear)
            view = app.tables.uts_review
            def match(group, record):
                # Exercise the Workbench's real UTS loader, not a substituted
                # loader that already has the reference attached.
                return {
                    'coupon_1': {'values': {'uts': 772.25, 'uniform': 6.45}},
                    'coupon_2': {'values': {}, 'candidate_values': {'uts': 850.0}},
                }.get(record['sample'], {'values': {}})

            with patch.object(app.session.instron, 'match', side_effect=match) as lookup:
                app.tables.show_group_uts()
                self.assertTrue(lookup.called)
            first, missing, _ = view.entries
            fit = first['calculation']['fit']
            traces = {trace.name: trace for trace in first['figure'].data}
            self.assertEqual(traces['Raw true stress'].marker.color, '#334155')
            self.assertEqual(traces['Fitted true stress'].line.color, '#16a085')
            self.assertEqual(traces['Fitted derivative'].line.color, '#d97706')
            self.assertEqual(traces['Calc UTS'].marker.color, '#d97706')
            marker = traces['Instron UTS']
            self.assertEqual(marker.marker.symbol, 'triangle-up-open')
            self.assertEqual(marker.marker.color, '#dc2626')
            self.assertGreater(marker.marker.size, traces['Calc UTS'].marker.size)
            self.assertGreater(marker.zorder, traces['Calc UTS'].zorder or 0)
            self.assertEqual(traces['Calc UTS'].marker.symbol, 'triangle-up')
            strain = .0645
            self.assertNotAlmostEqual(fit['raw_strain_pct'], 6.45)
            self.assertAlmostEqual(marker.x[0], 100 * np.log1p(strain))
            self.assertAlmostEqual(marker.y[0], 772.25 * (1 + strain))
            self.assertEqual(marker.customdata[0][0], 772.25)
            self.assertIn('Instron uniform EL (engineering)', marker.hovertemplate)
            self.assertIn('Instron UTS 772.25 MPa (engineering) · uniform EL 6.45% (reported)',
                          view.grid.children[0].children[0].value)
            proxy = uts_inspection_figure(app.session._load(view.group.value)[0], fit, reported_uts=772.25).data[-1]
            self.assertAlmostEqual(proxy.x[0], 100 * np.log1p(fit['raw_strain_pct']/100))
            self.assertIn('CSV peak engineering strain', proxy.hovertemplate)
            self.assertNotIn('Instron UTS', [trace.name for trace in missing['figure'].data])
            self.assertIn('Instron UTS unavailable', view.grid.children[1].children[0].value)
            record = app.session._load(view.group.value)[0]
            overlap = uts_inspection_figure(record, {**fit, 'raw_strain_pct': fit['strain_pct']},
                                            reported_uts=fit['stress_mpa'])
            calc, instron = overlap.data[-2:]
            np.testing.assert_allclose(calc.x, instron.x)
            np.testing.assert_allclose(calc.y, instron.y)
            self.assertGreater(instron.zorder, calc.zorder or 0)
            no_strain = uts_inspection_figure(record, {**fit, 'raw_strain_pct': np.nan}, reported_uts=772.25)
            self.assertNotIn('Instron UTS', [trace.name for trace in no_strain.data])
            for shared in (False, True):
                view.shared_axes.value = shared
                self.assertLessEqual(first['figure'].layout.xaxis.range[0], marker.x[0])
                self.assertGreaterEqual(first['figure'].layout.xaxis.range[1], marker.x[0])
                self.assertGreaterEqual(first['figure'].layout.yaxis.range[1], marker.y[0])

    def test_uts_full_curve_view_preserves_crossing_and_does_not_save(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp)
            make_fixture(root)
            app = self.make_workbench(root)
            self.addCleanup(app.tables.clear)
            app.tables.show_group_uts()
            view = app.tables.uts_review
            saved = deepcopy(app.store.data)
            view.uts_controls['smoothing_method'].value = 'spline'
            view.uts_controls['spline_scale_pct'].value = .75
            view.uts_preview.click()
            self.assertEqual(view.uts_extent.value, 'zoom')
            # Full numeric range is now an explicit display option.
            view.uts_all_values.value = True
            zoom_bounds = view.entries[0]['figure'].layout.xaxis.range
            zoom_raw = view.entries[0]['figure'].data[0]
            zoom_cross = next(t for t in view.entries[0]['figure'].data if t.name == 'Calc UTS')
            zoom_rate = next(t for t in view.entries[0]['figure'].data if t.name == 'Fitted derivative')
            view.uts_extent.value = 'full'
            full = view.entries[0]['figure']
            raw = full.data[0]
            cross = next(t for t in full.data if t.name == 'Calc UTS')
            full_rate = next(t for t in full.data if t.name == 'Fitted derivative')
            full_fit = next(t for t in full.data if t.name == 'Fitted true stress')
            fit = view.entries[0]['calculation']['fit']
            strain_grid = fit['curve'][0]
            self.assertAlmostEqual(full_rate.x[0], 100*np.log1p(strain_grid[0]/100))
            self.assertAlmostEqual(full_fit.x[-1], 100*np.log1p(strain_grid[-1]/100))
            self.assertEqual(min(full_rate.x), min(zoom_rate.x))
            self.assertEqual(max(full_rate.x), max(zoom_rate.x))
            self.assertLess(min(zoom_rate.x), zoom_bounds[0])
            self.assertGreater(max(zoom_rate.x), zoom_bounds[1])
            self.assertGreater(full_rate.x[-1], cross.x[0])
            self.assertAlmostEqual(full_rate.x[-1], full_fit.x[-1])
            self.assertGreaterEqual(full.layout.yaxis.range[1], max(full_rate.y))
            self.assertEqual(raw.mode, 'lines')
            self.assertFalse(raw.connectgaps)
            self.assertEqual(raw.x[0], 0)
            np.testing.assert_allclose(raw.x, zoom_raw.x)
            np.testing.assert_allclose(raw.y, zoom_raw.y)
            self.assertLess(min(raw.x), zoom_bounds[0])
            self.assertGreater(max(raw.x), zoom_bounds[1])
            np.testing.assert_allclose(cross.x, zoom_cross.x)
            np.testing.assert_allclose(cross.y, zoom_cross.y)
            self.assertGreaterEqual(full.layout.xaxis.range[1], raw.x[-1])
            self.assertEqual(view.uts_full_note.layout.display, '')
            view.uts_extent.value = 'zoom'
            np.testing.assert_allclose(view.entries[0]['figure'].data[0].x, zoom_raw.x)
            self.assertEqual(view.uts_full_note.layout.display, 'none')
            for extent in ('zoom', 'full'):
                view.uts_extent.value = extent
                linear = view.entries[0]['figure']
                baseline = [np.asarray(t.y, float).copy() for t in linear.data]
                view.uts_log_y.value = True
                logarithmic = view.entries[0]['figure']
                self.assertEqual(logarithmic.layout.yaxis.type, 'log')
                for original, trace in zip(baseline, logarithmic.data):
                    np.testing.assert_allclose(trace.y, np.where(original > 0, original, np.nan))
                xr = logarithmic.layout.xaxis.range
                highest = max(np.nanmax(v[(np.asarray(t.x) >= xr[0]) &
                                           (np.asarray(t.x) <= xr[1])])
                              for t, v in zip(logarithmic.data, baseline))
                view.shared_axes.value = False
                view.reset.click()
                self.assertGreaterEqual(10**logarithmic.layout.yaxis.range[1], highest)
                view.uts_log_y.value = False
                self.assertEqual(view.entries[0]['figure'].layout.yaxis.type, 'linear')
                for original, trace in zip(baseline, view.entries[0]['figure'].data):
                    np.testing.assert_allclose(trace.y, original)
            self.assertEqual(app.store.data, saved)

    def test_stress_focus_keeps_full_strain_and_aligns_engineering_by_sample(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp)
            make_fixture(root)
            app = self.make_workbench(root)
            self.addCleanup(app.tables.clear)
            app.tables.show_group_uts()
            view = app.tables.uts_review
            saved = deepcopy(app.store.data)
            self.assertIsNone(view.uts_preprocessing.selected_index)
            self.assertEqual(view.uts_preprocessing.get_title(0), 'Preprocessing settings')
            toolbar_index = next(i for i, row in enumerate(view.ui.children)
                                 if view.uts_extent in getattr(row, 'children', ()))
            self.assertLess(view.ui.children.index(view.uts_preprocessing), toolbar_index)
            self.assertFalse(view.uts_engineering.value)
            view.uts_extent.value = 'full'
            full = view.entries[0]['figure']
            full_x, full_y = full.layout.xaxis.range, full.layout.yaxis.range
            view.uts_extent.value = 'focus'
            focus = view.entries[0]['figure']
            self.assertEqual(view.uts_full_note.layout.display, '')
            self.assertEqual(focus.layout.xaxis.range, full_x)
            self.assertLess(np.ptp(focus.layout.yaxis.range), np.ptp(full_y))
            marker = next(t for t in focus.data if t.name == 'Calc UTS')
            self.assertLess(focus.layout.yaxis.range[0], marker.y[0])
            self.assertGreater(focus.layout.yaxis.range[1], marker.y[0])
            for name in ('Raw true stress', 'Fitted true stress', 'Fitted derivative', 'Calc UTS'):
                a = next(t for t in full.data if t.name == name)
                b = next(t for t in focus.data if t.name == name)
                np.testing.assert_allclose(a.x, b.x)
                np.testing.assert_allclose(a.y, b.y)
            view.uts_engineering.value = True
            overlaid = {t.name: t for t in view.entries[0]['figure'].data}
            true, engineering = overlaid['Raw true stress'], overlaid['Engineering stress']
            np.testing.assert_allclose(engineering.x, true.x)
            np.testing.assert_allclose(engineering.y * np.exp(np.asarray(true.x)/100), true.y)
            np.testing.assert_allclose(100*np.log1p(np.asarray(engineering.customdata)/100), true.x)
            self.assertIn('Engineering strain', engineering.hovertemplate)
            self.assertFalse(engineering.connectgaps)
            self.assertIn('Engineering stress', view.legend.value)
            lin = view.entries[0]['figure'].layout.yaxis.range
            view.uts_log_y.value = True
            np.testing.assert_allclose(10**np.asarray(view.entries[0]['figure'].layout.yaxis.range), lin)
            view.uts_engineering.value = False
            self.assertNotIn('Engineering stress', [t.name for t in view.entries[0]['figure'].data])
            self.assertNotIn('Engineering stress', view.legend.value)
            self.assertEqual(app.store.data, saved)

    def test_reset_auto_clears_manual_limits_and_resets_zoom_without_apply(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp)
            make_fixture(root)
            app = self.make_workbench(root)
            self.addCleanup(app.tables.clear)
            app.tables.show_group_uts()
            view = app.tables.uts_review
            view.uts_extent.value = 'focus'
            view.uts_limits_button.value = True
            original = [(e['figure'].layout.xaxis.range, e['figure'].layout.yaxis.range)
                        for e in view.entries]
            first = view.entries[0]['figure']
            fields = [f for pair in view.uts_axis_fields.values() for f in pair]
            for field, value in zip(fields, ('4', '10', '500', '900')):
                field.value = value
            view.uts_limits_apply.click()
            first.update_xaxes(range=[5., 7.])
            first.update_yaxes(range=[700., 800.])
            view.uts_limits_reset.click()
            self.assertTrue(all(not f.value for f in fields))
            self.assertIsNot(first, view.entries[0]['figure'])
            self.assertEqual([(e['figure'].layout.xaxis.range, e['figure'].layout.yaxis.range)
                              for e in view.entries], original)

    def test_display_axis_limits_apply_reset_and_validate_log_units(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp)
            make_fixture(root)
            app = self.make_workbench(root)
            self.addCleanup(app.tables.clear)
            app.tables.show_group_uts()
            view = app.tables.uts_review
            saved = deepcopy(app.store.data)
            view.uts_limits_button.value = True
            auto_x = tuple(view.entries[0]['figure'].layout.xaxis.range)
            self.assertTrue(view.uts_axis_fields[0][0].placeholder.startswith('Auto: '))
            fields = [field for pair in view.uts_axis_fields.values() for field in pair]
            for field, value in zip(fields, ('4', '9', '150', '2400')):
                field.value = value
            view.uts_limits_apply.click()
            for shared in (True, False):
                view.shared_axes.value = shared
                for entry in view.entries:
                    self.assertEqual(tuple(entry['figure'].layout.xaxis.range), (4, 9))
                    self.assertEqual(tuple(entry['figure'].layout.yaxis.range), (150, 2400))
            view.uts_extent.value = 'full'
            self.assertTrue(all(not field.value for field in fields))
            view.uts_extent.value = 'zoom'
            self.assertEqual(tuple(view.entries[0]['figure'].layout.xaxis.range), (4, 9))
            view.uts_log_y.value = True
            self.assertEqual(tuple(view.entries[0]['figure'].layout.xaxis.range), (4, 9))
            fields[2].value, fields[3].value = '0', '10000'
            view.uts_limits_apply.click()
            self.assertIn('greater than zero', view.uts_limits_note.value)
            fields[2].value = '100'
            view.uts_limits_apply.click()
            self.assertEqual(tuple(view.entries[0]['figure'].layout.yaxis.range), (2, 4))
            view.uts_limits_reset.click()
            self.assertTrue(all(not field.value for field in fields))
            self.assertNotEqual(tuple(view.entries[0]['figure'].layout.yaxis.range), (2, 4))
            view.shared_axes.value = True
            view.uts_log_y.value = False
            self.assertEqual(tuple(view.entries[0]['figure'].layout.xaxis.range), auto_x)
            self.assertEqual(tuple(view.entries[0]['figure'].layout.yaxis.range), (150, 2400))
            view.uts_limits_reset.click()
            self.assertNotEqual(tuple(view.entries[0]['figure'].layout.yaxis.range), (150, 2400))
            self.assertEqual(app.store.data, saved)

    def test_group_preview_apply_and_inspect(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp)
            make_fixture(root)
            app = self.make_workbench(root)
            self.addCleanup(app.tables.clear)
            self.assertNotIn('processing', app.workspace_tool_buttons)
            self.assertNotIn('poly_order', app.controls)
            app.tables.show_group_uts()
            view = app.tables.uts_review
            self.assertEqual(app.tables.tabs.get_title(app.tables.tabs.selected_index), 'Group UTS fits')
            self.assertEqual(len(view.entries), 3)
            settings = view.uts_controls
            self.assertEqual(settings['spline_scale_pct'].value, UTS_DEFAULTS['spline_scale_pct'])
            self.assertNotIn('domain', settings)
            self.assertNotIn('window_pct', settings)
            self.assertNotIn('poly_order', settings)
            state, spec = app.state(), app._current()['definition']
            before = app.session.property_tables(state, spec)
            first = before['tensile_samples'].iloc[0]
            settings['smoothing_method'].value = 'spline'
            settings['spline_scale_pct'].value = 4.
            settings['modulus_gpa'].value = 130.
            settings['despike'].value = True
            settings['median'].value = True
            view.uts_preview.click()
            self.assertIn('Preview only', view.uts_status.value)
            self.assertNotIn('uts_processing', app.store.data)
            self.assertTrue(all(entry['calculation']['fit']['settings']['spline_scale_pct'] == 4. for entry in view.entries))
            view.uts_apply.click()
            self.assertIn('Analysis defaults saved', view.uts_status.value)
            self.assertEqual(app.store.data['uts_processing']['spline_scale_pct'], 4.)
            self.assertEqual(app.session._wh_settings(state, spec)['wh_filter_settings']['processing']['spline_scale_pct'], 4)
            self.assertEqual(app.session._wh_settings({**state, 'modulus_gpa': 40.}, spec)['youngs_modulus_mpa'], 130000.)
            self.assertNotIn('poly_order', app._current()['settings'])
            after = app.session.property_tables(state, spec)
            self.assertFalse(np.isclose(first['Uniform Elongation (%)'],
                                        after['tensile_samples'].iloc[0]['Uniform Elongation (%)']))
            self.assertTrue((after['specimen_diagnostics']['Calc UTS spline requested scale (pp)'] == 4).all())
            diagnostics = after['specimen_diagnostics']
            for field in ('Calc UTS weighted stress fit RMS (MPa)',
                          'Calc UTS unweighted stress fit RMS (MPa)',
                          'Calc UTS spline effective scale (pp)'):
                self.assertTrue(diagnostics[field].notna().all(), field)
            self.assertTrue(diagnostics['Calc UTS standardized stress noise scale (MPa)'].isna().all())
            plot = app.session.render({**state, 'family': FAMILY, 'graph_index': app._index()})
            row = plot['figure']._considere_rows[0]
            self.assertNotEqual(row['status'], 'Calc UTS')
            self.assertAlmostEqual(row['uts_residual'], row['uts_rate'] - row['uts_stress'])
            model = plot['export_models'][state['groups'][0]]
            group_fit = app.session.engine.shared_landmark_fit(
                model['landmark'], app.session.uts_settings(state['groups'][0]))
            self.assertAlmostEqual(row['uts_strain'], 100*np.log1p(group_fit['strain_pct']/100))
            self.assertEqual(row['status'], 'Shared selected stress-slope crossing')
            self.assertEqual(plot['specimen_fit_policy']['uts_processing']['spline_scale_pct'], 4)
            button = view.grid.children[0].children[-1]
            self.assertEqual(button.description, 'Inspect / adjust')
            button.click()
            inspector = app.tables.inspector
            self.assertEqual(inspector.choice.value, first['Specimen ID'])
            self.assertEqual(inspector.view.value, 'uts')
            self.assertEqual(app.tables.tabs.get_title(app.tables.tabs.selected_index), 'Calculation inspector')
            self.assertIn('scale 4', inspector.uts_summary.value)
            self.assertIn('Original engineering stress', inspector.uts_summary.value)
            self.assertIn('<details><summary>Shared-curve diagnostics</summary>', inspector.uts_summary.value)
            self.assertIn('Strain-cell weights', inspector.uts_summary.value)
            self.assertIn('Strain-weighted stress RMS:', inspector.uts_summary.value)
            self.assertIn('per-reading RMS:', inspector.uts_summary.value)
            self.assertNotIn('<details open', inspector.uts_summary.value)
            self.assertEqual(inspector.uts_chart.data[-1].name, 'Calc UTS')
            self.assertAlmostEqual(inspector.uts_chart.data[-1].x[0],
                100*np.log1p(after['tensile_samples'].iloc[0]['Uniform Elongation (%)']/100))
            inspector.uts_settings_button.click()
            self.assertEqual(app.tables.tabs.get_title(app.tables.tabs.selected_index), 'Group UTS fits')
            rejected = deepcopy(app.store.data)
            rejected['uts_processing']['spline_scale_pct'] = 101
            with self.assertRaisesRegex(ValueError, 'spline_scale_pct'):
                validate_project(rejected)

    def test_group_smoothing_inherits_and_overrides_across_calculations(self):
        import json
        import shutil
        from tensile.storage.settings import UTS_GROUP_OVERRIDES, uts_processing
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp)
            project = make_fixture(root)
            other = root / 'data' / 'Alloy B'
            shutil.copytree(root / 'data' / 'Alloy A', other)
            for path in other.glob('*.csv'):
                lines = path.read_text().splitlines()
                lines[2:] = [line.rsplit(',', 1)[0] + ',' + str(float(line.rsplit(',', 1)[1]) * .99)
                             for line in lines[2:]]
                path.write_text('\n'.join(lines))
            for graph in project['graphs']:
                graph['settings']['groups'] = ['Alloy A', 'Alloy B']
            for name in ('tensile_workbench_defaults.json', 'tensile_workbench.project.json'):
                (root / name).write_text(json.dumps(project))
            app = self.make_workbench(root)
            self.addCleanup(app.tables.clear)
            app.tables.show_group_uts()
            view = app.tables.uts_review
            view.group.value = 'Alloy A'
            view.uts_scope.value = 'group'
            view.uts_controls['smoothing_method'].value = 'spline'
            view.uts_controls['spline_scale_pct'].value = 4
            view.uts_controls['modulus_gpa'].value = 125.
            view.uts_controls['median'].value = True
            view.uts_controls['smooth'].value = False
            self.assertTrue(view.uts_controls['spline_scale_pct'].disabled)
            view.uts_preview.click()
            self.assertNotIn(UTS_GROUP_OVERRIDES, app.store.data)
            self.assertEqual(view.entries[0]['calculation']['fit']['settings']['spline_scale_pct'], 4)
            view.uts_apply.click()
            self.assertIn('Group override saved', view.uts_status.value)
            self.assertEqual(app.store.data[UTS_GROUP_OVERRIDES]['Alloy A']['spline_scale_pct'], 4)
            self.assertEqual(app.session._load('Alloy A')[0]['_uts_processing']['spline_scale_pct'], 4)
            self.assertEqual(app.session._load('Alloy B')[0]['_uts_processing']['spline_scale_pct'], UTS_DEFAULTS['spline_scale_pct'])
            view.group.value = 'Alloy B'
            self.assertIn('inherits', view.uts_status.value)
            self.assertEqual(view.uts_controls['spline_scale_pct'].value, UTS_DEFAULTS['spline_scale_pct'])
            view.uts_controls['smoothing_method'].value = 'spline'
            view.uts_controls['spline_scale_pct'].value = 3
            view.uts_controls['modulus_gpa'].value = 118.
            view.uts_apply.click()
            state, spec = app.state(), app._current()['definition']
            wh = app.session._wh_settings({**state, 'modulus_gpa': 40.}, spec)
            self.assertEqual(wh['youngs_modulus_mpa'], 118000.)
            self.assertEqual(wh['youngs_modulus_overrides'], {'Alloy A': 125000.})
            self.assertEqual(wh['wh_filter_settings']['processing']['spline_scale_pct'], 3)
            self.assertEqual(wh['wh_filter_overrides']['Alloy A']['processing']['spline_scale_pct'], 4)
            self.assertTrue(wh['wh_filter_overrides']['Alloy A']['processing']['median'])
            self.assertFalse(wh['wh_filter_overrides']['Alloy A']['processing']['smooth'])
            self.assertTrue(wh['wh_filter_settings']['processing']['smooth'])
            self.assertNotIn('Alloy B', wh['wh_filter_overrides'])
            for family in ('work_hardening', 'work_hardening_landmark', FAMILY):
                app.session.render({**state, 'family': family, 'graph_index': app._index()})
            app.graph.value = '1'
            self.assertEqual(app.session.uts_settings('Alloy A')['spline_scale_pct'], 4)
            app.tables.show_group_uts()
            view.group.value = 'Alloy A'
            self.assertEqual(view.uts_scope.value, 'group')
            self.assertEqual(view.uts_controls['spline_scale_pct'].value, 4)
            view.uts_clear.click()
            self.assertNotIn(UTS_GROUP_OVERRIDES, app.store.data)
            self.assertEqual(view.uts_controls['spline_scale_pct'].value, 3)
            self.assertEqual(app.session.uts_settings('Alloy A'), uts_processing(app.store.data))
