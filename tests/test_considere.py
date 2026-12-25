from copy import deepcopy
from contextlib import redirect_stdout
import csv
import io
import shutil
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

import numpy as np
from openpyxl import load_workbook

from selection_fixture import make_fixture
import tensile_core
from tensile_considere import FAMILY, SPECIMEN_FAMILY, REPRESENTATIVE_FAMILY, OVERLAY_FAMILY, compute_considere, first_necking_crossing, prepeak_specimen_curve
from tensile_plotly import figure_to_plotly
from tensile_workbench import TensileWorkbench


class ConsidereNumerics(unittest.TestCase):
    @staticmethod
    def landmark(end=.08):
        peak = 100 * np.expm1(end)
        x = np.linspace(.5, peak + 2., 301)
        y = 800 - 8 * (x - peak)**2
        return {'x': x, 'y': y, 'mean_uts': 800., 'knots': [x[0], x[6], peak]}

    def test_specimen_helper_uses_shared_fit_for_both_default_and_explicit_fit_requests(self):
        from tensile_uts import evaluate_uts_fit
        eng = np.linspace(0, .10, 1001)
        stress = np.minimum(115000*eng, 800 - 70000*(eng-.06013)**2)
        record = {'strain_pct': eng*100, 'stress_mpa': stress,
                  '_acquisition': {'strain': eng*100, 'stress': stress}}
        ordinary = prepeak_specimen_curve(tensile_core, record)
        explicit = prepeak_specimen_curve(tensile_core, record, include_fit=True)
        self.assertIn('uts_fit', ordinary)
        self.assertEqual(ordinary['uts_fit']['strain_pct'], explicit['uts_fit']['strain_pct'])
        fit = ordinary['uts_fit']
        self.assertGreater(fit['engineering_fit']['x'][0], 0.)
        result = compute_considere(tensile_core, ordinary, youngs_modulus_mpa=115000, num_points=400)
        engineering_x = 100*np.expm1(result['strain']/100)
        fitted_stress, _ = evaluate_uts_fit(fit, engineering_x)
        supported = np.isfinite(fitted_stress)
        np.testing.assert_allclose(result['stress'][supported],
                                   fitted_stress[supported]*(1+engineering_x[supported]/100), atol=1e-8)
        self.assertEqual(result['strain'][0], 0.)
        self.assertEqual(result['stress'][0], 0.)
        self.assertTrue(np.isnan(result['rate'][~supported]).all())
        self.assertAlmostEqual(result['uts_residual'], 0., places=7)
        self.assertAlmostEqual(result['strain'][-1], result['intersection'])

    def test_full_fit_keeps_postpeak_support_but_material_trace_ends_at_uts(self):
        eng = np.linspace(.02, .10, 801)
        stress = 800 - 125000*(eng-.06013)**2
        record = {'strain_pct': eng*100, 'stress_mpa': stress,
                  '_acquisition': {'strain': eng*100, 'stress': stress}}
        model = prepeak_specimen_curve(tensile_core, record)
        fit = model['uts_fit']
        self.assertGreater(fit['engineering_fit']['x'][-1], fit['strain_pct'])
        result = compute_considere(tensile_core, model, youngs_modulus_mpa=115000, num_points=400)
        self.assertAlmostEqual(result['strain'][-1], 100*np.log1p(fit['strain_pct']/100))
        self.assertAlmostEqual(result['uts_residual'], 0., places=7)
        self.assertFalse(np.any(result['strain'] > result['uts_strain']))

    def test_crossing_search_never_bridges_gaps(self):
        self.assertIsNone(first_necking_crossing([4, 5, 6, 7], [100, np.nan, -10, 20]))
        self.assertEqual(first_necking_crossing([4, 5], [100, 0]), 5)

    def test_inset_avoids_curve_segments_even_between_samples(self):
        from tensile_considere import inset_geometry
        empty, _ = inset_geometry([], (0, 10), (0, 10), 1.5)
        crowded, _ = inset_geometry([([0, 10], [6, 6])], (0, 10), (0, 10), 1.5)
        self.assertEqual(empty[2:], (.58, .54))
        self.assertLess(empty[1], .6)  # Largest frame would cross the curve.
        self.assertGreater(crowded[1], .6)
        self.assertLess(crowded[3], empty[3])
        self.assertAlmostEqual(empty[1]+empty[3], crowded[1]+crowded[3])
        self.assertAlmostEqual(empty[0]+empty[2], crowded[0]+crowded[2])


class ConsidereIntegration(unittest.TestCase):
    def test_landmark_context_derivative_only_log_inset_and_uts_bars(self):
        from tensile_exports import export_curves
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            root = Path(directory)
            make_fixture(root)
            app = TensileWorkbench(root)
            app.family_boxes[FAMILY].value = True
            app.controls['considere_layouts'].value = ('inset',)
            app.controls['considere_specimen_context'].value = 'rate'
            app.controls['considere_log_y'].value = True
            app.controls['considere_uts_bars'].value = True
            app.update(save=False)
            self.assertEqual(len(app._results), 1, app.details.value)
            view, = app._results
            figure = view['figure']
            group, = figure._considere_data
            individuals = figure._considere_specimen_context
            self.assertGreaterEqual(len(individuals), 2)
            ax, inset = figure.axes[0], figure._considere_inset
            for axis in (ax, inset):
                self.assertEqual(axis.get_yscale(), 'log')
                self.assertGreater(axis.get_ylim()[0], 0)
                self.assertEqual(len(axis.containers), 1)
                faint_curves = [line for line in axis.lines if line.get_alpha() == .20]
                self.assertEqual(len(faint_curves), len(individuals))
                self.assertTrue(all(line.get_linestyle() == '--' for line in faint_curves))
                self.assertEqual(sum(line.get_marker() == '^' for line in axis.lines), 1 + len(individuals))
            chart = figure_to_plotly(figure)
            self.assertEqual(chart.layout.yaxis.type, 'log')
            self.assertEqual(chart.layout.yaxis2.type, 'log')
            triangle = next(t for t in chart.data if t.error_y.array is not None and t.yaxis in (None, 'y'))
            engineering_uts = next(iter(figure._considere_data.values()))['uts_engineering_stress']
            self.assertIn('True stress at Calc UTS', triangle.hovertemplate)
            self.assertIn(f'Engineering Calc UTS: {engineering_uts:.2f} MPa', triangle.hovertemplate)
            self.assertIn('True stress', chart.layout.yaxis.title.text)
            self.assertIn('True stress', figure._considere_inset.get_ylabel())
            stress_sd = np.std([c['uts_stress'] for c in individuals.values()], ddof=1)
            strain_sd = np.std([c['uts_strain'] for c in individuals.values()], ddof=1)
            self.assertAlmostEqual(triangle.error_x.array[0], strain_sd)
            self.assertAlmostEqual(triangle.error_y.array[0], stress_sd)
            self.assertEqual(triangle.marker.symbol, 'triangle-up')
            self.assertGreater(next(s for s in chart.layout.shapes if s.name == 'Callout source').y1, 0)
            filename = root / 'overlay.xlsx'
            export_curves([view], app.session.engine, filename)
            with filename.open('rb') as source:
                book = load_workbook(source, read_only=True)
                self.assertIn('Considère specimen overlay', book.sheetnames)
                book.close()
            baseline = figure._considere_data[group]
            app.controls['considere_specimen_context'].value = 'both'
            app.controls['considere_log_y'].value = False
            app.update(save=False)
            ax2 = app._results[0]['figure'].axes[0]
            self.assertEqual(sum(line.get_alpha() == .20 for line in ax2.lines), 2*len(individuals))
            np.testing.assert_array_equal(app._results[0]['figure']._considere_data[group]['rate'], baseline['rate'])
            app.controls['considere_specimen_context'].value = 'off'
            app.update(save=False)
            ax3 = app._results[0]['figure'].axes[0]
            self.assertEqual(len(ax3.containers), 1)
            self.assertFalse(any(line.get_alpha() == .20 for line in ax3.lines))

    def test_side_by_side_restores_stage_aligned_group_and_shares_legend(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            root = Path(directory)
            make_fixture(root)
            app = TensileWorkbench(root)
            app.family_boxes[FAMILY].value = True
            app.controls['considere_layouts'].value = ('side_by_side',)
            app.controls['considere_specimen_context'].value = 'rate'
            app.update(save=False)
            view, = app._results
            fig = view['figure']
            ax, detail = fig.axes
            self.assertLess(ax.get_position().x1, detail.get_position().x0)
            self.assertEqual(detail.get_xlim(), fig._considere_window)
            self.assertTrue(fig._considere_specimen_context)
            self.assertTrue(all(abs(c['uts_residual']) < 1e-7 for c in fig._considere_specimen_context.values()))
            state = view['state']
            session = app.session
            spec = session.graphs[state['graph_index']]
            engine = session.engine
            records = session.analysis_records(state, spec, measured=True)
            models, *_ = engine.prepare_average_curves(spec, records, prepeak_only=True,
                landmark_points_per_stage=state['landmark_points'])
            wh = session._wh_settings(state, spec)
            for group, curve in fig._considere_data.items():
                expected = compute_considere(engine, models[group]['landmark'],
                    youngs_modulus_mpa=wh['youngs_modulus_mpa'], num_points=wh['num_points'],
                    min_plastic_strain_percent=wh['min_plastic_strain_percent'], **wh['wh_filter_settings'])
                self.assertNotEqual(curve['status'], 'Calc UTS crossing')
                np.testing.assert_array_equal(curve['rate'], expected['rate'])
                np.testing.assert_array_equal(curve['stress'], expected['stress'])
            chart = figure_to_plotly(fig, width=1000)
            self.assertLess(chart.layout.xaxis.domain[1], chart.layout.xaxis2.domain[0])
            self.assertEqual(tuple(chart.layout.xaxis2.range), detail.get_xlim())
            self.assertFalse(any(t.showlegend for t in chart.data if t.xaxis == 'x2'))
            self.assertEqual({t.legendgroup for t in chart.data if t.xaxis == 'x2'},
                             {t.legendgroup for t in chart.data if t.xaxis != 'x2'})

    def test_plot_settings_apply_once_on_close_with_or_without_live_preview(self):
        from unittest.mock import patch
        for live in (False, True):
            with self.subTest(live=live), tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
                root = Path(directory)
                make_fixture(root)
                app = TensileWorkbench(root)
                app.family_boxes[FAMILY].value = True
                app.controls['live_update'].value = live
                picker = app.plot_picker
                with patch.object(app, 'update') as update, patch.object(
                        app, 'save_current', wraps=app.save_current) as save, patch.object(
                        app, '_refresh_properties') as tables:
                    picker.open_settings(FAMILY)
                    app.title_inputs[FAMILY].value = 'First draft'
                    app.controls['considere_necking_auto'].value = False
                    self.assertFalse(app.controls['considere_necking_min'].disabled)
                    app.title_inputs[FAMILY].value = 'Final title'
                    update.assert_not_called()
                    save.assert_not_called()
                    tables.assert_not_called()
                    picker.settings_close.click()
                    self.assertFalse(picker.settings_open)
                    save.assert_called_once_with()
                    update.assert_called_once_with(save=False)
                    self.assertEqual(app._current()['definition']['workbench_titles'][FAMILY], 'Final title')
                    picker.open_settings(FAMILY)
                    picker.close_settings()
                    self.assertEqual(update.call_count, 1)
                    self.assertEqual(save.call_count, 1)

    def test_group_and_specimen_choices_share_a_card_and_settings(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            root = Path(directory)
            make_fixture(root)
            app = TensileWorkbench(root)
            picker = app.plot_picker
            group, individual = [app.family_boxes[key] for key in (FAMILY, SPECIMEN_FAMILY)]
            card = picker.cards[FAMILY]
            self.assertIs(card, picker.cards[SPECIMEN_FAMILY])
            self.assertEqual(card.children[0].children[1].children[-4:],
                             (group, individual, app.family_boxes[REPRESENTATIVE_FAMILY],
                              app.family_boxes[OVERLAY_FAMILY]))
            gear = picker.settings_buttons[FAMILY]
            self.assertIs(gear, picker.settings_buttons[SPECIMEN_FAMILY])
            self.assertTrue(gear.disabled)
            individual.value = True
            self.assertFalse(gear.disabled)
            self.assertEqual(app.state()['families'], [SPECIMEN_FAMILY])
            gear.click()
            self.assertTrue(picker.settings_open)
            self.assertEqual(app.plot_settings[FAMILY].layout.display, '')
            self.assertEqual(picker.settings_body.children, (app.plot_settings[FAMILY],))
            picker.close_settings()
            group.value = True
            self.assertEqual(app.state()['families'], [FAMILY, SPECIMEN_FAMILY])
            individual.value = False
            self.assertFalse(gear.disabled)
            group.value = False
            self.assertTrue(gear.disabled)

    def test_workbench_picker_views_groups_and_export(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            root = Path(directory)
            make_fixture(root)
            app = TensileWorkbench(root)
            group = 'Alloy A'
            app.family_boxes[FAMILY].value = True
            app.controls['show_both_versions'].value = True
            app.update(save=False)
            self.assertEqual(len(app._results), 1, app.details.value)
            full, = app._results
            self.assertLess(full['figure'].axes[0].get_xlim()[0], 1)
            app.considere_overview_x_min_auto.value = False
            app.controls['considere_min_true_strain'].value = 1
            app.update(save=False)
            cropped, = app._results
            self.assertEqual(cropped['figure'].axes[0].get_xlim()[0], 1)
            self.assertEqual(cropped['figure']._considere_rows, full['figure']._considere_rows)
            for curve in full['figure']._considere_data.values():
                self.assertLess(curve['strain'][0], .1)
                self.assertLess(curve['stress'][0], 20)
                self.assertTrue(np.isnan(curve['rate'][0]))
                self.assertEqual(curve['strain'][-1], curve['uts_strain'])
                self.assertEqual(curve['stress'][-1], curve['uts_stress'])
                if curve['uts_rate'] is not None:
                    self.assertAlmostEqual(curve['uts_residual'], curve['uts_rate'] - curve['uts_stress'])
            for column in ('strain', 'stress', 'rate'):
                np.testing.assert_array_equal(cropped['figure']._considere_data[group][column],
                                              full['figure']._considere_data[group][column])
            app.controls['considere_layouts'].value = ('necking',)
            app.update(save=False)
            automatic, = app._results
            left, right = automatic['figure'].axes[0].get_xlim()
            self.assertLess(left, automatic['figure']._considere_rows[0]['uts_strain'])
            self.assertGreater(right, automatic['figure']._considere_rows[0]['uts_strain'])
            self.assertNotEqual((left, right), (4, 8))
            app.controls['considere_necking_auto'].value = False
            self.assertFalse(app.controls['considere_necking_min'].disabled)
            app.update(save=False)
            zoom, = app._results
            self.assertEqual(zoom['figure'].axes[0].get_xlim(), (4, 8))
            self.assertEqual(zoom['figure']._considere_rows, full['figure']._considere_rows)
            self.assertIn('UTS and necking metrics are included', app.details.value)
            app.controls['considere_layouts'].value = ('inset',)
            app.update(save=False)
            combined, = app._results
            self.assertEqual(combined['figure'].axes[0].get_xlim()[0], 1)
            self.assertEqual(combined['figure']._considere_inset.get_xlim(), (4, 8))
            inset_chart = figure_to_plotly(combined['figure'])
            self.assertEqual(tuple(inset_chart.layout.xaxis2.range), (4, 8))
            shapes = {shape.name: shape for shape in inset_chart.layout.shapes}
            box = shapes['Callout source']
            self.assertEqual((box.x0, box.x1), tuple(inset_chart.layout.xaxis2.range))
            self.assertLess(box.y0, inset_chart.layout.yaxis2.range[0])
            self.assertGreater(box.y1, inset_chart.layout.yaxis2.range[1])
            frame = shapes['Inset frame']
            self.assertEqual(tuple(inset_chart.layout.xaxis.range), cropped['figure'].axes[0].get_xlim())
            self.assertEqual(tuple(inset_chart.layout.yaxis.range), cropped['figure'].axes[0].get_ylim())
            layout = inset_chart.layout
            width = layout.width - layout.margin.l - layout.margin.r
            height = layout.height - layout.margin.t - layout.margin.b
            self.assertAlmostEqual((1-frame.x1)*width, (1-frame.y1)*height)
            self.assertGreater((1-frame.x1)*width, 20)
            static_ax = combined['figure'].axes[0]
            source = next(p for p in static_ax.patches if hasattr(p, 'get_width') and not p.get_fill())
            self.assertEqual((source.get_x(), source.get_x()+source.get_width()), (4, 8))
            outer = next(p for p in static_ax.patches if hasattr(p, 'get_width') and p.get_fill())
            axes_box = static_ax.get_position()
            width_px = axes_box.width * combined['figure'].get_figwidth()
            height_px = axes_box.height * combined['figure'].get_figheight()
            self.assertAlmostEqual((1-outer.get_x()-outer.get_width())*width_px,
                                   (1-outer.get_y()-outer.get_height())*height_px)
            self.assertLess(frame.y0, inset_chart.layout.yaxis2.domain[0])
            self.assertLess(frame.x0, inset_chart.layout.xaxis2.domain[0])
            self.assertEqual(shapes['Inset grid'].line.dash, inset_chart.layout.xaxis.griddash)
            xlow, xhigh = inset_chart.layout.xaxis.range
            ylow, yhigh = inset_chart.layout.yaxis.range
            for side, frame_x in [('left', frame.x0), ('right', frame.x1)]:
                leader = shapes[f'Callout leader {side}']
                self.assertEqual(leader.line.dash, 'dash')
                self.assertAlmostEqual(leader.x1, xlow + frame_x * (xhigh-xlow))
                self.assertAlmostEqual(leader.y1, ylow + frame.y0 * (yhigh-ylow))
            self.assertFalse(inset_chart.layout.annotations)
            self.assertEqual(inset_chart.layout.xaxis2.layer, 'above traces')
            self.assertEqual(inset_chart.layout.margin.r, 25)
            self.assertTrue(all(trace.zorder in (None, 0) for trace in inset_chart.data))
            tabs = app.plot_settings[FAMILY]
            general, limits = tabs.children
            settings = general.children
            self.assertEqual(tuple(tabs.titles), ('General', 'Axis limits'))
            self.assertIn('tw-considere-axis-grid', limits._dom_classes)
            overview, necking = limits.children
            app._refresh_considere_axis_readouts(FAMILY)
            automatic_min, automatic_max = app._considere_axis_readouts['overview_x']
            self.assertTrue(automatic_max.disabled)
            self.assertAlmostEqual(float(automatic_max.value), full['figure']._considere_auto_base[0][1], places=3)
            self.assertEqual(overview.children[1:], (app.considere_overview_x_options,
                                                     app.axes['considere_overview_ylim'][3]))
            self.assertEqual(necking.children[1:], (app.considere_necking_options,
                                                    app.axes['considere_necking_ylim'][3]))
            maximum = app.controls['considere_max_true_strain']
            self.assertTrue(maximum.disabled)
            app.considere_overview_x_auto.value = False
            maximum.value = 7.25
            self.assertFalse(maximum.disabled)
            self.assertEqual(app.state()['considere_max_true_strain'], 7.25)
            app.considere_overview_x_auto.value = True
            self.assertEqual(app.state()['considere_max_true_strain'], 0)
            self.assertEqual(app.state()['considere_manual_max_true_strain'], 7.25)
            for row in (overview.children[1].children[-1], overview.children[2].children[-1], necking.children[1].children[-1],
                        necking.children[2].children[-1]):
                self.assertIn('tw-considere-axis-fields', row._dom_classes)
                self.assertEqual([field.description for field in row.children], ['Min:', 'Max:'])
            self.assertNotIn(app.considere_necking_options, settings)
            plastic = settings.index(app.controls['min_plastic_strain'])
            self.assertIn('(for calculation)', settings[plastic].description)
            self.assertNotIn(app.controls['considere_min_true_strain'], settings)
            static_inset = combined['figure']._considere_inset
            self.assertFalse(static_inset.get_title(loc='left'))
            self.assertTrue(all(line.get_visible() for line in static_inset.get_xgridlines()))
            self.assertEqual(len(combined['figure'].axes[0].patches), 4)
            bounds = {'considere_max_true_strain': 7.25, 'considere_overview_ylim': [600, 4000],
                      'considere_necking_ylim': [720, 1400]}
            custom = app.session.render({**combined['state'], **bounds})['figure']
            self.assertEqual(custom.axes[0].get_xlim(), (1, 7.25))
            zero = app.session.render({**combined['state'], **bounds, 'considere_min_true_strain': 0})['figure']
            self.assertEqual(zero.axes[0].get_xlim(), (0, 7.25))
            self.assertEqual(custom.axes[0].get_ylim(), (600, 4000))
            self.assertEqual(custom._considere_inset.get_ylim(), (720, 1400))
            self.assertEqual(tuple(figure_to_plotly(custom).layout.yaxis2.range), (720, 1400))
            neck_only = app.session.render({**zoom['state'], **bounds})['figure']
            self.assertEqual(neck_only.axes[0].get_ylim(), (720, 1400))
            self.assertEqual(neck_only.axes[0].get_xlim(), (4, 8))
            self.assertEqual(neck_only._considere_rows, full['figure']._considere_rows)
            from tensile_plotly import _track_detail_callout
            _track_detail_callout(inset_chart)
            inset_chart.layout.xaxis.range = (1, 3)
            self.assertFalse(box.visible)
            inset_chart.layout.xaxis.range = (2, 7)
            self.assertTrue(box.visible)
            self.assertEqual((box.x0, box.x1), (4, 8))
            self.assertEqual(sum(bool(trace.showlegend) for trace in inset_chart.data), 1)
            self.assertEqual({trace.legendgroup for trace in inset_chart.data if trace.mode != 'none'}, {group})
            self.assertIn('UTS and necking metrics are included', app.details.value)
            self.assertEqual(full['export_models'][group]['landmark']['shape_n'], 3)
            chart = figure_to_plotly(full['figure'])
            self.assertEqual([trace.line.dash for trace in chart.data[:2]], ['solid', 'dash'])
            self.assertEqual({trace.legendgroup for trace in chart.data}, {group})
            self.assertEqual(sum(bool(trace.showlegend) for trace in chart.data), 1)
            dest = app.session.export(app._results, include_tables=True)
            self.assertEqual(len(list(dest.glob('*considere*inset.png'))), 1)
            with next(dest.glob('*_considere.csv')).open(encoding='utf-8-sig') as file:
                rows = list(csv.DictReader(file))
            self.assertEqual([row['Group'] for row in rows], [group])
            self.assertAlmostEqual(float(rows[0]['True strain at UTS (%)']), full['figure']._considere_rows[0]['uts_strain'])
            with next(dest.glob('*_curves.xlsx')).open('rb') as file:
                sheet = load_workbook(file, read_only=True)['Considère curves']
                self.assertIn(group + ' · total true strain (%)', [cell.value for cell in next(sheet.rows)])

            self.assertTrue(app.save_current())
            reopened = TensileWorkbench(root)
            self.assertEqual(reopened.controls['considere_layouts'].value, ('inset',))
            self.assertEqual(reopened.controls['considere_min_true_strain'].value, 1)
            self.assertFalse(reopened.controls['considere_necking_auto'].value)

            app.considere_layout_boxes['full'].value = True
            app.update(save=False)
            self.assertEqual([r['state']['considere_region'] for r in app._results], ['full', 'inset'])
            app.considere_layout_boxes['necking'].value = True
            app.update(save=False)
            self.assertEqual([r['state']['considere_region'] for r in app._results], ['full', 'necking', 'inset'])
            self.assertNotIn('Residual at UTS (MPa)', app.details.value)
            all_dest = app.session.export(app._results, include_tables=True)
            self.assertEqual(len(list(all_dest.glob('*considere*.png'))), 3)
            self.assertEqual(len(list(all_dest.glob('*_considere.csv'))), 1)
            log = (all_dest / 'calculation_log.txt').read_text(encoding='utf-8')
            self.assertEqual(log.count('Residual at UTS (MPa)'), 1)
            self.assertIn('Considère crossing true strain (%)', log)

            # Shape exclusion keeps the specimen's valid landmark properties.
            project = deepcopy(app.session.project)
            project.setdefault('specimen_data_modes', {})['Alloy A/coupon_2.csv'] = {
                'mode': 'exclude_shape', 'reason': 'Synthetic shape exclusion'}
            app.session.set_project(project)
            revised = app.session.render(full['state'])['export_models'][group]['landmark']
            self.assertEqual(revised['shape_n'], 2)
            self.assertEqual(revised['property_counts']['UTS (MPa)'], 3)

    def test_long_static_legend_labels_do_not_squeeze_the_plot(self):
        from tensile_considere import render_considere
        landmark = ConsidereNumerics.landmark()
        models = {str(i): {'landmark': landmark,
                           'label': f'Group {i}: Long heat-treatment label with temperatures and duration (500 °C, 2 h, AC)'}
                  for i in range(4)}
        fig = render_considere(tensile_core, models, title='Considère', region='inset',
            color_map={group: 'tab:blue' for group in models}, youngs_modulus_mpa=115000,
            min_plastic_strain_percent=.2, num_points=100, wh_filter_settings={})
        self.addCleanup(tensile_core.plt.close, fig)
        self.assertGreater(fig.axes[0].get_position().width, .8)
        legend = fig.axes[0].get_legend()
        from matplotlib.legend import Legend
        standard_size = Legend(fig.axes[0], [], []).prop.get_size_in_points()
        self.assertTrue(all(label.get_fontsize() == standard_size for label in legend.get_texts()))
        fig.canvas.draw()
        self.assertEqual(len({round(label.get_window_extent().y0) for label in legend.get_texts()}), 2)
        narrow = figure_to_plotly(fig, width=640)
        self.assertEqual(narrow.layout.legend.font.size, 12)
        chart = figure_to_plotly(fig, width=1200)
        self.assertEqual(chart.layout.legend.font.size, 12)
        self.assertEqual(chart.layout.legend.entrywidthmode, 'pixels')
        self.assertTrue(all('<br>' not in trace.name for trace in chart.data if trace.showlegend))

    def test_overlay_uses_one_legend_entry_per_group_and_exports_exact_specimens(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            root = Path(directory)
            make_fixture(root)
            shutil.copytree(root / 'data/Alloy A', root / 'data/Alloy B')
            app = TensileWorkbench(root)
            app.controls['groups'].value = ('Alloy A', 'Alloy B')
            app.family_boxes[OVERLAY_FAMILY].value = True
            app.controls['considere_layouts'].value = ('full', 'inset')
            self.assertEqual(app.family_boxes[SPECIMEN_FAMILY].description, 'Specimens by group')
            self.assertEqual(app.family_boxes[OVERLAY_FAMILY].description, 'All specimens overlaid')
            self.assertEqual(app.title_inputs[SPECIMEN_FAMILY].description, 'Specimens by group title:')
            self.assertEqual(app.title_inputs[OVERLAY_FAMILY].description, 'All specimens overlaid title:')
            project = deepcopy(app.session.project)
            project['graphs'][0]['definition'].setdefault('workbench_titles', {})[OVERLAY_FAMILY] = 'B09 hardening'
            project['specimen_data_modes'] = {'Alloy B/coupon_3.csv': {
                'mode': 'exclude_shape', 'reason': 'Synthetic omission'}}
            project['uts_processing_group_overrides'] = {
                'Alloy B': {**app.session.uts_settings('Alloy B'), 'modulus_gpa': 99.}}
            app.session.set_project(project)
            app.update(save=False)
            self.assertEqual(len(app._results), 2, app.details.value)
            full, inset = app._results
            self.assertEqual([r['figure'].axes[0].get_title() for r in app._results], ['B09 hardening']*2)
            figure = full['figure']
            self.assertTrue(figure._considere_is_overlay)
            expected = {f'Alloy A/coupon_{i}.csv' for i in (1,2,3)}
            expected.update({f'Alloy B/coupon_{i}.csv' for i in (1,2)})
            self.assertEqual(set(figure._considere_data), expected)
            for curve in figure._considere_data.values():
                self.assertLess(curve['strain'][0], .1)
                self.assertLess(curve['stress'][0], 20)
                self.assertTrue(np.isnan(curve['rate'][0]))
                self.assertEqual(curve['strain'][-1], curve['intersection'])
                self.assertAlmostEqual(curve['stress'][-1], curve['rate'][-1], places=7)
            self.assertEqual(len(figure.axes[0].lines), 15)
            self.assertEqual(len(inset['figure']._considere_inset.lines), 15)
            self.assertEqual(figure.axes[0].get_legend_handles_labels()[1],
                             ['Alloy A (n=3)', 'Alloy B (n=2)'])
            self.assertEqual({row['modulus_gpa'] for row in figure._considere_rows
                              if row['group'] == 'Alloy B'}, {99})
            chart = figure_to_plotly(inset['figure'])
            self.assertEqual(sum(bool(t.showlegend) for t in chart.data), 2)
            self.assertEqual({t.legendgroup for t in chart.data if t.legendgroup is not None},
                             {'Alloy A', 'Alloy B'})
            app.session.engine.PLOT_DPI = 90
            dest = app.session.export(app._results, include_tables=True)
            self.assertEqual(len(list(dest.glob('*overlay*.png'))), 2)
            with next(dest.glob('*_considere_overlay.csv')).open(encoding='utf-8-sig') as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 5)
            self.assertEqual({row['Group'] for row in rows}, {'Alloy A', 'Alloy B'})
            self.assertTrue(all(row['Specimen'] for row in rows))
            book = load_workbook(next(dest.glob('*_curves.xlsx')), read_only=True)
            try:
                self.assertIn('Considère specimens', book.sheetnames)
            finally:
                book.close()

    def test_specimen_plots_are_per_group_and_keep_distinct_measured_peaks(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            root = Path(directory)
            make_fixture(root)
            shutil.copytree(root / 'data/Alloy A', root / 'data/Alloy B')
            app = TensileWorkbench(root)
            app.controls['groups'].value = ('Alloy A', 'Alloy B')
            app.family_boxes[SPECIMEN_FAMILY].value = True
            project = deepcopy(app.session.project)
            project.setdefault('specimen_data_modes', {}).update({
                'Alloy A/coupon_2.csv': {'mode': 'exclude_shape', 'reason': 'Synthetic shape exclusion'},
                'Alloy A/coupon_3.csv': {'mode': 'after_uts', 'reason': 'Synthetic post-peak AVE loss'},
                'Alloy B/coupon_1.csv': {'mode': 'exclude', 'reason': 'Synthetic full exclusion'},
            })
            app.session.set_project(project)
            app.update(save=False)
            self.assertEqual(app.controls['groups'].value, ('Alloy A', 'Alloy B'))
            self.assertEqual(len(app._results), 2, app.details.value)
            by_group = {view['state']['groups'][0]: view['figure'] for view in app._results
                        if view['state']['considere_region'] == 'full'}
            self.assertEqual(list(by_group), ['Alloy A', 'Alloy B'])
            self.assertEqual(set(by_group['Alloy A']._considere_data), {'Alloy A/coupon_1.csv', 'Alloy A/coupon_3.csv'})
            self.assertEqual(set(by_group['Alloy B']._considere_data), {'Alloy B/coupon_2.csv', 'Alloy B/coupon_3.csv'})
            rows = by_group['Alloy A']._considere_rows
            self.assertNotEqual(rows[0]['uts_stress'], rows[1]['uts_stress'])
            self.assertEqual({row['modulus_gpa'] for row in rows},
                             {app.session.uts_settings('Alloy A')['modulus_gpa']})
            chart = figure_to_plotly(by_group['Alloy A'])
            self.assertEqual(sum(bool(trace.showlegend) for trace in chart.data), 2)
            dest = app.session.export(app._results, include_tables=True)
            self.assertEqual(len(list(dest.glob('*considere*.png'))), 2)
            with next(dest.glob('*_considere_specimens.csv')).open(encoding='utf-8-sig') as file:
                self.assertEqual(len(list(csv.DictReader(file))), 4)
            with next(dest.glob('*_curves.xlsx')).open('rb') as file:
                book = load_workbook(file, read_only=True)
                self.assertIn('Considère specimens', book.sheetnames)
